# Copyright (c) 2026, Aakvatech and Contributors
# See license.txt
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.report.claim_auto_submission_status.claim_auto_submission_status import execute
from hms_tz.nhif.api import healthcare_utils

COMPANY = "_Test Auto Submit Company"
FILTERS = {
	"reference_doctype": "NHIF Patient Claim",
	"company": COMPANY,
	"claim_year": 2026,
	"claim_month": 12,
}


def insert_claim(
	name, doctype="NHIF Patient Claim", docstatus=0, ready=1, claim_month=12, reviewed_by="Administrator"
):
	claim = frappe.new_doc(doctype)
	claim.update(
		{
			"name": name,
			"company": COMPANY,
			"patient": "_Test Patient",
			"is_ready_for_auto_submission": ready,
			"docstatus": docstatus,
			"total_amount": 1000,
			"reviewed_by": reviewed_by,
			"claim_month": claim_month,
			"claim_year": 2026,
		}
	)
	claim.db_insert()


def add_comment(claim, text, doctype="NHIF Patient Claim"):
	frappe.get_doc(
		{
			"doctype": "Comment",
			"comment_type": "Comment",
			"reference_doctype": doctype,
			"reference_name": claim,
			"content": text,
		}
	).insert(ignore_permissions=True)


class TestInsuranceClaimAutoSubmissionReport(FrappeTestCase):
	def setUp(self):
		insert_claim("_ASR-SUCCESSFUL", docstatus=1)
		insert_claim("_ASR-FAILED", reviewed_by="Someone Else")
		insert_claim("_ASR-CANCELLED", docstatus=2)
		insert_claim("_ASR-NOT-MARKED", ready=0)
		insert_claim("_ASR-OTHER-MONTH", claim_month=11)
		insert_claim("_ASR-JUBILEE", doctype="Jubilee Patient Claim")

	def tearDown(self):
		frappe.db.rollback()

	def test_lists_marked_claims_with_status_and_summary(self):
		add_comment("_ASR-FAILED", "old error")
		add_comment("_ASR-FAILED", "Auto submission failed: <b>Patient signature is required</b>")
		_columns, rows, _message, _chart, summary = execute(FILTERS)

		self.assertEqual(
			{row.name: row.status for row in rows}, {"_ASR-SUCCESSFUL": "Successful", "_ASR-FAILED": "Failed"}
		)
		failed = next(row for row in rows if row.name == "_ASR-FAILED")
		self.assertEqual(failed.remarks, "Auto submission failed: Patient signature is required")
		self.assertEqual([card["value"] for card in summary], [1, 1, 2])

	def test_status_filter(self):
		_columns, rows, *_ = execute({**FILTERS, "status": "Failed"})
		self.assertEqual([row.name for row in rows], ["_ASR-FAILED"])
		_columns, rows, *_ = execute({**FILTERS, "status": "Successful"})
		self.assertEqual([row.name for row in rows], ["_ASR-SUCCESSFUL"])

	def test_reviewed_by_filter_matches_full_name(self):
		_columns, rows, *_ = execute({**FILTERS, "reviewed_by": "Administrator"})
		self.assertEqual([row.name for row in rows], ["_ASR-SUCCESSFUL"])

	def test_jubilee_claims(self):
		add_comment("_ASR-JUBILEE", "Jubilee rejected the claim", doctype="Jubilee Patient Claim")
		_columns, rows, *_ = execute({**FILTERS, "reference_doctype": "Jubilee Patient Claim"})
		self.assertEqual(
			[(row.name, row.remarks) for row in rows], [("_ASR-JUBILEE", "Jubilee rejected the claim")]
		)

	def test_other_doctypes_are_refused(self):
		self.assertRaises(frappe.ValidationError, execute, {**FILTERS, "reference_doctype": "User"})


class TestAutoSubmissionKeepsError(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	@patch.object(healthcare_utils.frappe.db, "commit")
	@patch.object(healthcare_utils.frappe.db, "rollback")
	def test_failed_claim_is_rolled_back_and_commented(self, rollback, commit):
		claim = frappe._dict(name="_ASR-FAILS")
		comments = []
		failing = frappe._dict(
			submit=lambda: frappe.throw("NHIF is down"),
			add_comment=lambda **kwargs: comments.append(kwargs["text"]),
		)
		setting = frappe._dict(company=COMPANY, submit_claim_month=12, submit_claim_year=2026)
		with (
			patch.object(healthcare_utils.frappe, "get_all", return_value=[claim]),
			patch.object(healthcare_utils.frappe, "get_doc", return_value=failing),
			patch("hms_tz.nhif.doctype.nhif_response_log.nhif_response_log.add_log"),
		):
			healthcare_utils.enqueue_auto_sending_of_patient_claims(setting)

		rollback.assert_called_once()
		self.assertEqual(comments, ["Auto submission failed: NHIF is down"])

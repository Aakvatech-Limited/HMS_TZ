# Copyright (c) 2026, Aakvatech and Contributors
# See license.txt

from unittest.mock import MagicMock

from frappe.tests.utils import FrappeTestCase

from hms_tz.nhif.api.patient_encounter import clear_stale_preapprovals_on_drug_change


class Row:
	"""Lightweight stand-in for a Drug Prescription child row."""

	def __init__(self, name, drug_code, **kwargs):
		self.name = name
		self.drug_code = drug_code
		self.preapproval_no = kwargs.get("preapproval_no", "")
		self.preapproval_status = kwargs.get("preapproval_status", "")
		self.rejection_reason_code = kwargs.get("rejection_reason_code", "")
		self.rejection_details = kwargs.get("rejection_details", "")
		self.preapproval_cancel_remarks = kwargs.get("preapproval_cancel_remarks", "")


def make_doc(current_rows, previous_rows=None):
	"""Build a minimal doc mock with get_doc_before_save() wired up."""
	doc = MagicMock()
	doc.drug_prescription = current_rows

	if previous_rows is None:
		doc.get_doc_before_save.return_value = None
	else:
		previous = MagicMock()
		previous.drug_prescription = previous_rows
		doc.get_doc_before_save.return_value = previous

	return doc


class TestClearStalePreapprovalOnDrugChange(FrappeTestCase):
	def test_clears_all_fields_when_drug_changes(self):
		"""All five preapproval fields are cleared when the drug on a row changes."""
		old = Row(
			"r1",
			"Drug A",
			preapproval_no="PA-001",
			preapproval_status="Accepted",
			rejection_reason_code="R01",
			rejection_details="Some reason",
			preapproval_cancel_remarks="Note",
		)
		new = Row(
			"r1",
			"Drug B",
			preapproval_no="PA-001",
			preapproval_status="Accepted",
			rejection_reason_code="R01",
			rejection_details="Some reason",
			preapproval_cancel_remarks="Note",
		)

		clear_stale_preapprovals_on_drug_change(make_doc([new], [old]), "validate")

		self.assertEqual(new.preapproval_no, "")
		self.assertEqual(new.preapproval_status, "")
		self.assertEqual(new.rejection_reason_code, "")
		self.assertEqual(new.rejection_details, "")
		self.assertEqual(new.preapproval_cancel_remarks, "")

	def test_no_clear_when_drug_unchanged(self):
		"""Preapproval fields are left untouched when the drug code does not change."""
		old = Row("r1", "Drug A", preapproval_no="PA-001", preapproval_status="Accepted")
		new = Row("r1", "Drug A", preapproval_no="PA-001", preapproval_status="Accepted")

		clear_stale_preapprovals_on_drug_change(make_doc([new], [old]), "validate")

		self.assertEqual(new.preapproval_no, "PA-001")
		self.assertEqual(new.preapproval_status, "Accepted")

	def test_no_clear_when_old_row_had_no_preapproval(self):
		"""Changing the drug on a row that never had a preapproval does nothing."""
		old = Row("r1", "Drug A")  # no preapproval_no
		new = Row("r1", "Drug B")

		clear_stale_preapprovals_on_drug_change(make_doc([new], [old]), "validate")

		self.assertEqual(new.preapproval_no, "")  # stays empty, no error

	def test_no_clear_for_new_doc(self):
		"""A new document (no previous save) is skipped without error."""
		new = Row("r1", "Drug A")
		clear_stale_preapprovals_on_drug_change(make_doc([new], previous_rows=None), "validate")
		self.assertEqual(new.preapproval_no, "")

	def test_only_changed_row_is_cleared(self):
		"""When multiple rows exist, only the row whose drug changed is cleared."""
		old1 = Row("r1", "Drug A", preapproval_no="PA-001", preapproval_status="Accepted")
		old2 = Row("r2", "Drug B", preapproval_no="PA-002", preapproval_status="Accepted")
		new1 = Row("r1", "Drug X", preapproval_no="PA-001", preapproval_status="Accepted")  # drug changed
		new2 = Row("r2", "Drug B", preapproval_no="PA-002", preapproval_status="Accepted")  # unchanged

		clear_stale_preapprovals_on_drug_change(make_doc([new1, new2], [old1, old2]), "validate")

		self.assertEqual(new1.preapproval_no, "")  # cleared
		self.assertEqual(new2.preapproval_no, "PA-002")  # untouched

	def test_new_row_with_no_match_in_previous(self):
		"""A newly added row (not in previous doc) is skipped — it has no prior approval to clear."""
		old = Row("r1", "Drug A", preapproval_no="PA-001")
		new_existing = Row("r1", "Drug A", preapproval_no="PA-001")
		new_added = Row("r2", "Drug B")  # brand new row

		clear_stale_preapprovals_on_drug_change(make_doc([new_existing, new_added], [old]), "validate")

		self.assertEqual(new_existing.preapproval_no, "PA-001")  # unchanged
		self.assertEqual(new_added.preapproval_no, "")  # no previous row to compare against

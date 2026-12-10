# Copyright (c) 2026, Aakvatech and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.utils import get_fullname, strip_html

CLAIM_DOCTYPES = ("NHIF Patient Claim", "Jubilee Patient Claim")
STATUS_BY_DOCSTATUS = {0: "Failed", 1: "Successful"}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if filters.reference_doctype not in CLAIM_DOCTYPES:
		frappe.throw(_("Reference DocType must be one of: {0}").format(", ".join(CLAIM_DOCTYPES)))
	frappe.has_permission(filters.reference_doctype, "read", throw=True)

	claims = get_claims(filters)
	add_remarks(filters.reference_doctype, claims)
	return get_columns(filters.reference_doctype), claims, None, None, get_summary(claims)


def get_claims(filters):
	"""Claims marked for auto submission, not cancelled: submitted ones succeeded, drafts failed."""
	claim = DocType(filters.reference_doctype)
	query = (
		frappe.qb.from_(claim)
		.select(
			claim.name,
			claim.docstatus,
			claim.claim_year,
			claim.claim_month,
			claim.folio_no,
			claim.patient_name,
			claim.authorization_no,
			claim.total_amount,
			claim.reviewed_by,
			claim.modified,
		)
		.where(
			(claim.company == filters.company)
			& (claim.is_ready_for_auto_submission == 1)
			& (claim.docstatus < 2)
		)
		.orderby(claim.modified, order=frappe.qb.desc)
	)
	if filters.claim_year:
		query = query.where(claim.claim_year == filters.claim_year)
	if filters.reviewed_by:
		query = query.where(claim.reviewed_by == get_fullname(filters.reviewed_by))
	if filters.claim_month:
		query = query.where(claim.claim_month == filters.claim_month)
	if filters.status in STATUS_BY_DOCSTATUS.values():
		docstatus = {status: docstatus for docstatus, status in STATUS_BY_DOCSTATUS.items()}[filters.status]
		query = query.where(claim.docstatus == docstatus)

	claims = query.run(as_dict=True)
	for row in claims:
		row.status = STATUS_BY_DOCSTATUS[row.docstatus]
	return claims


def add_remarks(reference_doctype, claims):
	"""The last comment on each failed claim, where the submission errors are kept."""
	failed = [row.name for row in claims if row.docstatus == 0]
	if not failed:
		return

	comment = DocType("Comment")
	comments = (
		frappe.qb.from_(comment)
		.select(comment.reference_name, comment.content)
		.where(
			(comment.comment_type == "Comment")
			& (comment.reference_doctype == reference_doctype)
			& (comment.reference_name.isin(failed))
		)
		.orderby(comment.creation)
	).run(as_dict=True)

	latest = {row.reference_name: row.content for row in comments}
	for row in claims:
		if content := latest.get(row.name):
			row.remarks = " ".join(strip_html(content).split())


def get_summary(claims):
	successful = sum(1 for row in claims if row.docstatus == 1)
	return [
		{"label": _("Failed (Draft)"), "value": len(claims) - successful, "indicator": "Red"},
		{"label": _("Successful"), "value": successful, "indicator": "Green"},
		{"label": _("Total Claims (Auto Submission)"), "value": len(claims), "indicator": "Blue"},
	]


def get_columns(reference_doctype):
	return [
		{
			"fieldname": "name",
			"label": _("Claim"),
			"fieldtype": "Link",
			"options": reference_doctype,
			"width": 160,
		},
		{"fieldname": "claim_year", "label": _("Claim Year"), "fieldtype": "Int", "width": 90},
		{"fieldname": "claim_month", "label": _("Claim Month"), "fieldtype": "Int", "width": 100},
		{"fieldname": "folio_no", "label": _("Folio No"), "fieldtype": "Int", "width": 90},
		{"fieldname": "patient_name", "label": _("Patient Name"), "fieldtype": "Data", "width": 170},
		{"fieldname": "authorization_no", "label": _("Authorization No"), "fieldtype": "Data", "width": 140},
		{"fieldname": "total_amount", "label": _("Total Amount"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "reviewed_by", "label": _("Reviewed By"), "fieldtype": "Data", "width": 150},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "modified", "label": _("Last Updated"), "fieldtype": "Datetime", "width": 160},
		{"fieldname": "remarks", "label": _("Last Error (Comment)"), "fieldtype": "Data", "width": 400},
	]

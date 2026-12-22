import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, nowdate

from hms_tz.api.item_tax import add_item_taxes, apply_item_tax_template, get_exempt_item_tax_template
from hms_tz.hms_tz.doctype.patient.patient import get_patient_customer
from hms_tz.nhif.api.healthcare_utils import get_healthcare_services_to_invoice, set_healthcare_services
from hms_tz.nhif.api.patient_appointment import validate_deposit_covers
from hms_tz.nhif.doctype.patient_discount_request.patient_discount_request import (
	get_patient_discount_request,
)

# The Desk "Get Items From Healthcare Services" dialog offers encounters of the last 7 days.
ENCOUNTER_DAYS = 7
DISCOUNT_ON = ("Grand Total", "Net Total", "Single Items")


@frappe.whitelist(methods=["GET"])
def get_unpaid_services(patient: str, company: str) -> list[dict]:
	"""Cash services ordered in the patient's recent encounters that no invoice holds yet."""
	frappe.has_permission("Sales Invoice", "create", throw=True)
	frappe.has_permission("Patient", "read", patient, throw=True)
	encounters = frappe.get_all(
		"Patient Encounter",
		filters={
			"patient": patient,
			"company": company,
			"docstatus": 1,
			"duplicated": 0,
			"encounter_date": [">", add_days(nowdate(), -ENCOUNTER_DAYS)],
		},
		fields=["name", "reference_encounter"],
		order_by="encounter_date desc",
	)
	# One call per encounter chain: the helper already collects every encounter of the chain.
	chains = {row.reference_encounter or row.name: row.name for row in encounters}
	on_draft = get_references_on_draft_invoices(patient)
	services = []
	for encounter in chains.values():
		for service in get_healthcare_services_to_invoice(encounter=encounter):
			if service["reference_name"] in on_draft:
				continue
			service["amount"] = flt(service["rate"]) * flt(service["qty"])
			services.append(service)
	return services


def get_references_on_draft_invoices(patient):
	invoice = frappe.qb.DocType("Sales Invoice")
	item = frappe.qb.DocType("Sales Invoice Item")
	rows = (
		frappe.qb.from_(item)
		.inner_join(invoice)
		.on(invoice.name == item.parent)
		.select(item.reference_dn)
		.where((invoice.patient == patient) & (invoice.docstatus == 0) & item.reference_dn.isnotnull())
	).run(pluck=True)
	return set(rows)


def create_draft_invoice(patient, company, references):
	"""Draft Sales Invoice for the chosen services, built from the server's own copy of them."""
	services = {row["reference_name"]: row for row in get_unpaid_services(patient, company)}
	chosen = [services[name] for name in references if name in services]
	if not chosen or len(chosen) != len(references):
		frappe.throw(_("Some services are no longer unpaid. Reload the list and choose again."))

	invoice = frappe.new_doc("Sales Invoice")
	invoice.patient = patient
	invoice.customer = get_patient_customer(patient)
	invoice.company = company
	checked_values = [
		{
			"item": row["service"],
			"qty": row["qty"],
			"rate": row["rate"],
			"dt": row["reference_type"],
			"dn": row["reference_name"],
			"description": None,
			"service_request": row.get("service_request"),
		}
		for row in chosen
	]
	name = set_healthcare_services(invoice.as_json(), json.dumps(checked_values))
	set_default_item_tax_template(name)
	return name


def set_default_item_tax_template(invoice):
	"""Give the new draft the exempt template when the company has one; the receptionist may change it."""
	doc = frappe.get_doc("Sales Invoice", invoice)
	template = get_exempt_item_tax_template(doc.company)
	if not template:
		return
	apply_item_tax_template(doc, template)
	add_item_taxes(doc)
	doc.save()


def get_draft_invoice(invoice=None, patient=None, company=None, references=None):
	"""The named draft invoice, or a new draft for the chosen services."""
	if not invoice:
		if not (patient and company and references):
			frappe.throw(_("Choose an invoice or the services to invoice"))
		invoice = create_draft_invoice(patient, company, references)
	doc = frappe.get_doc("Sales Invoice", invoice)
	doc.check_permission("write")
	if doc.docstatus != 0:
		frappe.throw(_("Invoice {0} is not a draft").format(invoice))
	return doc


@frappe.whitelist(methods=["GET"])
def get_draft_invoices(patient: str, company: str) -> list[dict]:
	"""The patient's draft invoices with the state of their discount request."""
	invoices = frappe.get_list(
		"Sales Invoice",
		filters={"patient": patient, "company": company, "docstatus": 0},
		fields=["name", "posting_date", "grand_total", "rounded_total", "hms_tz_discount_status"],
		order_by="creation desc",
	)
	for invoice in invoices:
		invoice["amount_to_pay"] = flt(invoice.rounded_total) or flt(invoice.grand_total)
		invoice["discount"] = get_discount_state(invoice.name)
		invoice["items"] = frappe.get_all(
			"Sales Invoice Item",
			filters={"parent": invoice.name},
			fields=["name", "item_name", "qty", "amount", "reference_dt", "reference_dn"],
			order_by="idx",
		)
	return invoices


def get_discount_state(invoice):
	"""Pending, Approved or Rejected; a submitted request with no discount means rejected."""
	request = frappe.db.get_value(
		"Patient Discount Request",
		{"sales_invoice": invoice, "docstatus": ["<", 2]},
		["docstatus", "total_discounted_amount"],
		as_dict=True,
		order_by="creation desc",
	)
	if not request:
		return None
	if request.docstatus == 0:
		return "Pending"
	return "Approved" if flt(request.total_discounted_amount) > 0 else "Rejected"


@frappe.whitelist(methods=["POST"])
def request_discount(
	apply_discount_on: str,
	discount_reason: str,
	discount_percent: float = 0,
	discount_amount: float = 0,
	discount_references: list[str] | None = None,
	invoice: str | None = None,
	patient: str | None = None,
	company: str | None = None,
	references: list[str] | None = None,
) -> dict:
	"""Raise a Patient Discount Request, as the Desk discount dialog does, on a draft or on a new draft for the chosen services."""
	if apply_discount_on not in DISCOUNT_ON:
		frappe.throw(_("Apply discount on must be one of {0}").format(", ".join(DISCOUNT_ON)))
	if (flt(discount_percent) > 0) == (flt(discount_amount) > 0):
		frappe.throw(_("Give either a discount percentage or a discount amount"))
	doc = get_draft_invoice(invoice, patient, company, references)
	if get_discount_state(doc.name):
		frappe.throw(_("Invoice {0} already has a discount request").format(doc.name))

	data = {
		"patient": doc.patient,
		"customer": doc.customer,
		"company": doc.company,
		"sales_invoice": doc.name,
		"payment_type": "Cash",
		"apply_discount_on": apply_discount_on,
		"discount_criteria": "Discount Based on Percentage"
		if flt(discount_percent) > 0
		else "Discount Based on Actual Amount",
		"discount_percent": flt(discount_percent),
		"discount_amount": flt(discount_amount),
		"discount_reason": discount_reason,
	}
	if apply_discount_on == "Single Items":
		data["items"] = get_discount_rows(doc, discount_references or [], discount_percent, discount_amount)
	return {"invoice": doc.name, "request": get_patient_discount_request(data)}


def get_discount_rows(doc, discount_references, discount_percent, discount_amount):
	"""Rows as the Desk dialog builds them: the discount is a percentage of, or a fixed amount off, each item."""
	rows = [row for row in doc.items if row.reference_dn in discount_references]
	if not rows:
		frappe.throw(_("Choose at least one item to discount"))
	items = []
	for row in rows:
		discount = flt(row.amount) * flt(discount_percent) / 100 if discount_percent else flt(discount_amount)
		items.append(
			{
				"reference_dt": row.reference_dt or "",
				"item_code": row.item_code,
				"actual_price": flt(row.amount),
				"discount_amount": discount,
				"amount_after_discount": flt(row.amount) - discount,
				"sales_invoice": doc.name,
				"si_detail": row.name,
			}
		)
	return items


@frappe.whitelist(methods=["POST"])
def pay_invoice(
	invoice: str | None = None,
	mops: list | None = None,
	pay_from_deposit: bool = False,
	patient: str | None = None,
	company: str | None = None,
	references: list[str] | None = None,
) -> dict:
	"""Pay a draft invoice, or a new draft for the chosen services, in full and submit it."""
	if invoice and get_discount_state(invoice) == "Pending":
		frappe.throw(_("The discount request on invoice {0} is still pending").format(invoice))
	mops = [mop for mop in mops or [] if flt(mop.get("amount")) > 0]
	if pay_from_deposit == bool(mops):
		frappe.throw(_("Pay either from the deposit or with modes of payment, not both"))
	doc = get_draft_invoice(invoice, patient, company, references)

	doc.set("payments", [])
	if pay_from_deposit:
		validate_deposit_covers(doc.customer, doc.company, flt(doc.rounded_total) or doc.grand_total)
		doc.is_pos = 0
		doc.allocate_advances_automatically = 1
	else:
		doc.is_pos = 1
		for mop in mops:
			doc.append(
				"payments",
				{
					"mode_of_payment": mop.get("mode_of_payment"),
					"amount": flt(mop.get("amount")),
					"reference_no": mop.get("payment_reference"),
				},
			)
	doc.save()
	# Advances are set during validate, after the totals; recalculate to see what is left.
	doc.calculate_taxes_and_totals()
	if flt(doc.outstanding_amount) > 0:
		frappe.throw(
			_("Invoice {0} is not paid in full; {1} is still outstanding").format(
				doc.name, frappe.format(doc.outstanding_amount, {"fieldtype": "Currency"})
			)
		)
	doc.submit()
	return {"name": doc.name, "paid": flt(doc.rounded_total) or flt(doc.grand_total)}

import importlib.util

import frappe
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import flt, getdate

from hms_tz.api.make_payments import get_discount_state
from hms_tz.api.sales_orders import apply_draft_edits, get_item

INVOICE_STATUSES = {"Draft": 0, "Submitted": 1}
# A day of invoices for one user fits; the dialog is not a report.
MY_INVOICES_LIMIT = 200
# How each VFD app sends a submitted invoice to TRA, first installed wins; the Backend caller skips the desk preview.
# csf_tz took over vfd_providers in version 16, so it comes last and serves once vfd_providers is gone.
VFD_SENDERS = {
	"vfd_tz": ("vfd_tz.vfd_tz.api.sales_invoice.enqueue_posting_vfd_invoice", {}),
	"vfd_providers": ("vfd_providers.utils.utils.generate_tra_vfd", {"caller": "Backend"}),
	"csf_tz": ("csf_tz.vfd_support.utils.generate_tra_vfd", {"caller": "Backend"}),
}
INVOICE_FIELDS = [
	"name",
	"company",
	"customer",
	"customer_name",
	"patient",
	"patient_name",
	"posting_date",
	"selling_price_list",
	"grand_total",
	"rounded_total",
	"outstanding_amount",
	"docstatus",
]


@frappe.whitelist(methods=["GET"])
def get_my_invoices(
	company: str,
	from_date: str,
	to_date: str,
	status: str | None = None,
	patient: str | None = None,
	customer: str | None = None,
	vfd_status: str | None = None,
) -> dict:
	"""Sales Invoices that the user made between two dates, newest first; no status means draft and submitted."""
	if status and status not in INVOICE_STATUSES:
		frappe.throw(_("Status must be one of {0}").format(", ".join(INVOICE_STATUSES)))
	filters = {
		"owner": frappe.session.user,
		"company": company,
		"posting_date": ["between", [getdate(from_date), getdate(to_date)]],
		"docstatus": ["in", [INVOICE_STATUSES[status]] if status else list(INVOICE_STATUSES.values())],
	}
	filters.update({key: value for key, value in {"patient": patient, "customer": customer}.items() if value})
	vfd_statuses = get_vfd_statuses()
	fields = [*INVOICE_FIELDS, "hms_tz_discount_status"]
	if vfd_statuses:
		fields += ["vfd_status", "is_not_vfd_invoice"]
		if vfd_status:
			filters["vfd_status"] = vfd_status
	invoices = frappe.get_list(
		"Sales Invoice",
		filters=filters,
		fields=fields,
		order_by="creation desc",
		limit_page_length=MY_INVOICES_LIMIT,
	)
	set_items_count(invoices)
	can_generate = bool(get_vfd_app())
	for invoice in invoices:
		invoice["amount_to_pay"] = flt(invoice.rounded_total) or flt(invoice.grand_total)
		invoice["needs_vfd"] = can_generate and needs_vfd(invoice)
	return {
		"invoices": invoices,
		"vfd_statuses": vfd_statuses,
		"can_pay": bool(frappe.has_permission("Sales Invoice", "create")),
	}


def get_vfd_statuses():
	"""VFD Status options when a VFD app adds the field to Sales Invoice, else an empty list."""
	field = frappe.get_meta("Sales Invoice").get_field("vfd_status")
	return [option for option in (field.options or "").split("\n") if option] if field else []


def get_vfd_app():
	"""The installed app that sends invoices to TRA, else None."""
	installed = frappe.get_installed_apps()
	return next((app for app in VFD_SENDERS if app in installed and has_sender(app)), None)


def has_sender(app):
	"""Whether the app's version has the send method; csf_tz has it only from version 16."""
	module, _method = VFD_SENDERS[app][0].rsplit(".", 1)
	try:
		return bool(importlib.util.find_spec(module))
	except ModuleNotFoundError:
		return False


def needs_vfd(invoice):
	"""A submitted VFD invoice that TRA has not yet accepted."""
	return (
		invoice.get("docstatus") == 1
		and not invoice.get("is_not_vfd_invoice")
		and invoice.get("vfd_status") != "Success"
	)


def set_items_count(invoices):
	if not invoices:
		return
	item = frappe.qb.DocType("Sales Invoice Item")
	counts = dict(
		(
			frappe.qb.from_(item)
			.select(item.parent, Count(item.name))
			.where(item.parent.isin([invoice.name for invoice in invoices]))
			.groupby(item.parent)
		).run()
	)
	for invoice in invoices:
		invoice["items_count"] = counts.get(invoice.name, 0)


@frappe.whitelist(methods=["GET"])
def get_invoice(name: str) -> dict:
	"""A Sales Invoice with its items and the actions the user may run on it."""
	doc = frappe.get_doc("Sales Invoice", name)
	doc.check_permission("read")
	invoice = {field: doc.get(field) for field in INVOICE_FIELDS}
	invoice["vfd_status"] = doc.get("vfd_status")
	invoice["needs_vfd"] = bool(get_vfd_app()) and needs_vfd(doc)
	invoice["items"] = [get_item(row) for row in doc.items]
	templates = {row.item_tax_template for row in doc.items}
	invoice["item_tax_template"] = templates.pop() if len(templates) == 1 else None
	invoice["amount_to_pay"] = flt(doc.rounded_total) or flt(doc.grand_total)
	invoice["discount"] = get_discount_state(doc.name) if doc.docstatus == 0 else None
	is_draft = doc.docstatus == 0 and invoice["discount"] != "Pending"
	invoice["can_edit"] = is_draft and bool(doc.has_permission("write"))
	invoice["can_edit_items"] = invoice["can_edit"] and not get_lock_message(doc)
	can_create_invoice = frappe.has_permission("Sales Invoice", "create")
	invoice["can_pay"] = is_draft and bool(can_create_invoice)
	return invoice


def get_lock_message(doc):
	"""Rows billed from services or a sales order must not change here; None for a walk-in sale."""
	if any(row.reference_dn or row.sales_order for row in doc.items):
		return _("Invoice {0} bills services or a sales order; its items cannot change here").format(doc.name)


@frappe.whitelist(methods=["POST"])
def save_invoice(
	invoice: str,
	price_list: str,
	items: list[dict],
	item_tax_template: str | None = None,
	patient_name: str | None = None,
) -> dict:
	"""Save the receptionist's edits to a draft invoice in one go, as for a draft sales order."""
	doc = frappe.get_doc("Sales Invoice", invoice)
	doc.check_permission("write")
	if doc.docstatus != 0:
		frappe.throw(_("Sales Invoice {0} is not a draft").format(invoice))
	if get_discount_state(doc.name) == "Pending":
		frappe.throw(_("The discount request on invoice {0} is still pending").format(invoice))
	apply_draft_edits(doc, price_list, items, item_tax_template, patient_name, get_lock_message(doc))
	doc.save()
	return get_invoice(doc.name)


@frappe.whitelist(methods=["POST"])
def generate_vfd(invoice: str) -> dict:
	"""Send a submitted invoice to TRA through the installed VFD app."""
	doc = frappe.get_doc("Sales Invoice", invoice)
	doc.check_permission("write")
	app = get_vfd_app()
	if not app:
		frappe.throw(_("No VFD app is installed"))
	if not needs_vfd(doc):
		frappe.throw(_("Invoice {0} does not need a VFD receipt").format(invoice))
	method, options = VFD_SENDERS[app]
	frappe.get_attr(method)(doc.name, **options)
	return get_invoice(doc.name)

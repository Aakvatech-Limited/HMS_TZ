import frappe
from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import flt, getdate

from hms_tz.nhif.api.sales_order import get_stock_availability
from hms_tz.nhif.doctype.medication_change_request.medication_change_request import (
	create_medication_change_request_from_so,
)

ORDER_STATUSES = {"Draft": 0, "Submitted": 1}
# A busy day has hundreds of orders; the dialog loads them a page at a time.
SALES_ORDERS_PAGE_LENGTH = 50
ORDER_FIELDS = [
	"name",
	"company",
	"customer",
	"patient",
	"patient_name",
	"transaction_date",
	"set_warehouse",
	"grand_total",
	"rounded_total",
	"docstatus",
	"per_billed",
	"status",
	"patient_encounter",
	"selling_price_list",
	"customer_name",
	"allow_med_change_request",
	"med_change_request_status",
	"med_change_request_comment",
]
ITEM_FIELDS = [
	"name",
	"item_code",
	"item_name",
	"qty",
	"rate",
	"amount",
	"warehouse",
	"reference_dt",
	"dosage_info",
]


@frappe.whitelist(methods=["GET"])
def get_sales_orders(
	company: str,
	from_date: str,
	to_date: str,
	status: str = "Draft",
	customer: str | None = None,
	patient: str | None = None,
	warehouse: str | None = None,
	start: int = 0,
) -> dict:
	"""One page of Sales Orders in a period, newest first, and whether more follow."""
	if status not in ORDER_STATUSES:
		frappe.throw(_("Status must be one of {0}").format(", ".join(ORDER_STATUSES)))
	filters = [
		["Sales Order", "company", "=", company],
		["Sales Order", "docstatus", "=", ORDER_STATUSES[status]],
		["Sales Order", "transaction_date", "between", [getdate(from_date), getdate(to_date)]],
	]
	if status == "Submitted":
		filters.append(["Sales Order", "per_billed", "<", 100])
		filters.append(["Sales Order", "status", "!=", "Closed"])
	if customer:
		filters.append(["Sales Order", "customer", "=", customer])
	if patient:
		filters.append(["Sales Order", "patient", "=", patient])
	if warehouse:
		filters.append(["Sales Order Item", "warehouse", "=", warehouse])
	orders = frappe.get_list(
		"Sales Order",
		filters=filters,
		fields=[
			"name",
			"patient",
			"patient_name",
			"customer",
			"customer_name",
			"transaction_date",
			"grand_total",
			"docstatus",
			"status",
			"med_change_request_status",
		],
		order_by="`tabSales Order`.creation desc",
		limit_start=start,
		limit_page_length=SALES_ORDERS_PAGE_LENGTH + 1,
		distinct=True,
	)
	has_more = len(orders) > SALES_ORDERS_PAGE_LENGTH
	orders = orders[:SALES_ORDERS_PAGE_LENGTH]
	set_items_count(orders)
	return {
		"orders": orders,
		"has_more": has_more,
		"can_submit": bool(frappe.has_permission("Sales Order", "submit")),
		"can_bill": bool(frappe.has_permission("Sales Invoice", "create")),
	}


def set_items_count(orders):
	if not orders:
		return
	item = frappe.qb.DocType("Sales Order Item")
	counts = dict(
		(
			frappe.qb.from_(item)
			.select(item.parent, Count(item.name))
			.where(item.parent.isin([order.name for order in orders]))
			.groupby(item.parent)
		).run()
	)
	for order in orders:
		order["items_count"] = counts.get(order.name, 0)


@frappe.whitelist(methods=["GET"])
def get_sales_order(name: str) -> dict:
	"""A Sales Order with its items and the actions the user may run on it."""
	doc = get_order(name, "read")
	order = {field: doc.get(field) for field in ORDER_FIELDS}
	order["items"] = [get_item(row) for row in doc.items]
	order["amount_to_pay"] = flt(doc.rounded_total) or flt(doc.grand_total)
	order["can_edit"] = doc.docstatus == 0 and bool(doc.has_permission("write"))
	order["can_submit"] = doc.docstatus == 0 and bool(doc.has_permission("submit"))
	can_create_invoice = frappe.has_permission("Sales Invoice", "create")
	order["can_invoice"] = bool(
		doc.docstatus == 1 and flt(doc.per_billed) < 100 and doc.status != "Closed" and can_create_invoice
	)
	order["draft_invoice"] = get_draft_invoice_of(doc.name)
	return order


def get_item(row):
	"""An order row with the stock in its warehouse; None when the item keeps no stock."""
	item = {field: row.get(field) for field in ITEM_FIELDS}
	is_stock_item = frappe.get_cached_value("Item", row.item_code, "is_stock_item")
	item["available_qty"] = (
		flt(get_stock_availability(row.item_code, row.warehouse)) if is_stock_item and row.warehouse else None
	)
	# Submit refuses a drug that keeps no stock and any stock item short in its warehouse.
	item["is_short"] = (
		flt(row.qty) > item["available_qty"]
		if item["available_qty"] is not None
		else row.reference_dt == "Drug Prescription"
	)
	return item


def get_order(name, permission):
	doc = frappe.get_doc("Sales Order", name)
	doc.check_permission(permission)
	return doc


def get_draft_invoice_of(sales_order):
	invoice = frappe.qb.DocType("Sales Invoice")
	item = frappe.qb.DocType("Sales Invoice Item")
	rows = (
		frappe.qb.from_(item)
		.inner_join(invoice)
		.on(invoice.name == item.parent)
		.select(invoice.name)
		.where((item.sales_order == sales_order) & (invoice.docstatus == 0))
		.limit(1)
	).run(pluck=True)
	return rows[0] if rows else None


def get_draft_order(name):
	doc = get_order(name, "write")
	if doc.docstatus != 0:
		frappe.throw(_("Sales Order {0} is not a draft").format(name))
	return doc


@frappe.whitelist(methods=["POST"])
def set_item_warehouse(sales_order: str, item: str, warehouse: str) -> dict:
	"""Move one item of a draft order to another warehouse; validate checks the stock there."""
	doc = get_draft_order(sales_order)
	frappe.has_permission("Warehouse", "read", warehouse, throw=True)
	row = next((row for row in doc.items if row.name == item), None)
	if not row:
		frappe.throw(_("Item {0} is not on Sales Order {1}").format(item, sales_order))
	row.warehouse = warehouse
	doc.save()
	return get_sales_order(doc.name)


@frappe.whitelist(methods=["POST"])
def submit_sales_order(name: str) -> dict:
	doc = get_draft_order(name)
	doc.submit()
	return get_sales_order(doc.name)


@frappe.whitelist(methods=["POST"])
def request_medication_change(sales_order: str, comment: str) -> dict:
	"""Ask the doctor to change the drugs of a draft order, as the Sales Order form does."""
	frappe.has_permission("Medication Change Request", "create", throw=True)
	doc = get_draft_order(sales_order)
	if not doc.allow_med_change_request:
		frappe.throw(_("Sales Order {0} does not allow a medication change request").format(sales_order))
	if doc.med_change_request_status == "Pending":
		frappe.throw(_("Sales Order {0} already has a pending medication change request").format(sales_order))
	if not (comment or "").strip():
		frappe.throw(_("Write the items to change"))
	doc.med_change_request_comment = comment.strip()
	doc.save()
	request = create_medication_change_request_from_so(doc.doctype, doc.name)
	return {"name": request, "sales_order": get_sales_order(doc.name)}


@frappe.whitelist(methods=["POST"])
def create_invoice(sales_order: str) -> dict:
	"""Draft Sales Invoice for the unbilled part of a submitted order, ready to pay."""
	frappe.has_permission("Sales Invoice", "create", throw=True)
	doc = get_order(sales_order, "read")
	if doc.docstatus != 1:
		frappe.throw(_("Submit Sales Order {0} before you invoice it").format(sales_order))
	invoice = get_draft_invoice_of(doc.name)
	if not invoice:
		invoice_doc = make_sales_invoice(doc.name)
		invoice_doc.patient = doc.patient
		invoice_doc.insert()
		invoice = invoice_doc.name
	return frappe.get_value(
		"Sales Invoice",
		invoice,
		["name", "patient", "company", "rounded_total", "grand_total"],
		as_dict=True,
	)

import frappe
from erpnext.controllers.accounts_controller import add_taxes_from_tax_template
from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice
from erpnext.stock.get_item_details import get_item_tax_map
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import flt, getdate, today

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
	status: str | None = None,
	customer: str | None = None,
	patient: str | None = None,
	warehouse: str | None = None,
	start: int = 0,
) -> dict:
	"""One page of Sales Orders in a period, newest first, and whether more follow.

	No status lists drafts and submitted orders still to invoice."""
	if status and status not in ORDER_STATUSES:
		frappe.throw(_("Status must be one of {0}").format(", ".join(ORDER_STATUSES)))
	filters = [
		["Sales Order", "company", "=", company],
		[
			"Sales Order",
			"docstatus",
			"in",
			[ORDER_STATUSES[status]] if status else list(ORDER_STATUSES.values()),
		],
		["Sales Order", "transaction_date", "between", [getdate(from_date), getdate(to_date)]],
	]
	if status != "Draft":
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
		"can_create": bool(frappe.has_permission("Sales Order", "create")),
		"default_price_list": get_default_price_list(company),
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
	templates = {row.item_tax_template for row in doc.items}
	order["item_tax_template"] = templates.pop() if len(templates) == 1 else None
	order["amount_to_pay"] = flt(doc.rounded_total) or flt(doc.grand_total)
	order["can_edit"] = doc.docstatus == 0 and bool(doc.has_permission("write"))
	order["can_edit_items"] = order["can_edit"] and not doc.patient_encounter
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
def save_sales_order(
	sales_order: str,
	price_list: str,
	items: list[dict],
	item_tax_template: str | None = None,
	patient_name: str | None = None,
) -> dict:
	"""Save the receptionist's edits to a draft order in one go.

	Rows carry their name when they are already on the order. An order from a doctor's
	prescription may only move its rows to other warehouses."""
	doc = get_draft_order(sales_order)
	locked = (
		_("Sales Order {0} comes from a doctor's prescription; request a medication change instead").format(
			doc.name
		)
		if doc.patient_encounter
		else None
	)
	apply_draft_edits(doc, price_list, items, item_tax_template, patient_name, locked)
	doc.save()
	return get_sales_order(doc.name)


def apply_draft_edits(doc, price_list, items, item_tax_template, patient_name, locked=None):
	"""Apply a receptionist's edits to a draft Sales Order or Sales Invoice; the caller saves.

	When `locked` is a message, the rows must keep their items and quantities."""
	set_order_items(doc, items, locked)
	if price_list != doc.selling_price_list:
		doc.selling_price_list = price_list
		for row in doc.items:
			# set_missing_values fills only empty fields, so clear the old rates first.
			row.price_list_rate = row.rate = None
	if not doc.patient:
		doc.patient_name = (patient_name or "").strip() or None
	doc.set_missing_values()
	if item_tax_template:
		apply_item_tax_template(doc, item_tax_template)
	add_item_taxes(doc)
	check_prices(doc)


def set_order_items(doc, items, locked=None):
	"""Update, add and drop rows as sent; locked rows keep their items and quantities."""
	current = {row.name: row for row in doc.items}
	sent = {item.get("name") for item in items if item.get("name")}
	is_unchanged = (
		sent == set(current)
		and len(items) == len(current)
		and all(flt(item.get("qty")) == flt(current[item["name"]].qty) for item in items)
	)
	if locked and not is_unchanged:
		frappe.throw(locked)
	if not items:
		frappe.throw(_("{0} needs at least one item").format(_(doc.doctype)))
	for warehouse in {item.get("warehouse") for item in items}:
		frappe.has_permission("Warehouse", "select", warehouse, throw=True)
	rows = []
	for item in items:
		if flt(item.get("qty")) <= 0:
			frappe.throw(_("Quantity must be more than 0"))
		row = current.get(item.get("name"))
		if not row:
			if not frappe.get_cached_value("Item", item.get("item_code"), "is_stock_item"):
				frappe.throw(_("Only stock items can be sold here: {0}").format(item.get("item_code")))
			row = frappe.new_doc(doc.meta.get_field("items").options, parent_doc=doc, parentfield="items")
			row.item_code = item.get("item_code")
		row.qty = flt(item.get("qty"))
		row.warehouse = item.get("warehouse")
		rows.append(row)
	doc.set("items", rows)


def check_prices(doc):
	"""Refuse items the order's price list has no price for, rather than sell them at 0."""
	unpriced = [row.item_code for row in doc.items if not flt(row.price_list_rate)]
	if unpriced:
		frappe.throw(
			_("No price on {0} for: {1}").format(doc.selling_price_list, ", ".join(unpriced)),
			title=_("Missing price"),
		)


def apply_item_tax_template(doc, item_tax_template):
	"""Set the template and its tax rates on every row, replacing each item's own template."""
	item_tax_rate = get_item_tax_map(doc.company, item_tax_template, as_json=True)
	for row in doc.items:
		row.item_tax_template = item_tax_template
		row.item_tax_rate = item_tax_rate


def add_item_taxes(doc):
	"""Add the tax rows the items' templates name, as the form does; VFD refuses an invoice without them."""
	for row in doc.items:
		add_taxes_from_tax_template(row, doc, db_insert=False)


@frappe.whitelist(methods=["POST"])
def submit_sales_order(name: str) -> dict:
	doc = get_draft_order(name)
	doc.submit()
	return get_sales_order(doc.name)


@frappe.whitelist(methods=["POST"])
def request_medication_change(sales_order: str, comment: str) -> dict:
	"""Ask the doctor to change the drugs of a draft order, as the Sales Order form does.

	Whoever may edit the order may ask: the request is created without permission checks,
	since only practitioners get access to Medication Change Request."""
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


@frappe.whitelist(methods=["GET"])
def get_sales_items(price_list: str, warehouse: str, item_codes: str) -> dict:
	"""Name, rate on the price list and stock in the warehouse of each stock item, for a new order."""
	frappe.has_permission("Sales Order", "create", throw=True)
	item_codes = frappe.parse_json(item_codes)
	items = frappe.get_all(
		"Item",
		filters={"name": ["in", item_codes], "is_stock_item": 1},
		fields=["name", "item_name", "stock_uom"],
	)
	prices = dict(
		frappe.get_all(
			"Item Price",
			filters={"price_list": price_list, "item_code": ["in", item_codes], "selling": 1},
			fields=["item_code", "price_list_rate"],
			as_list=True,
		)
	)
	return {
		item.name: {
			"item_name": item.item_name,
			"uom": item.stock_uom,
			"rate": flt(prices.get(item.name)),
			"available_qty": flt(get_stock_availability(item.name, warehouse)),
		}
		for item in items
	}


def get_default_price_list(company):
	"""The price list a walk-in pays: the company's default, else the selling default."""
	return frappe.get_cached_value("Company", company, "default_price_list") or frappe.db.get_single_value(
		"Selling Settings", "selling_price_list"
	)


@frappe.whitelist(methods=["POST"])
def create_sales_order(
	company: str,
	customer: str,
	price_list: str,
	warehouse: str,
	items: list[dict],
	patient_name: str | None = None,
	mobile: str | None = None,
	item_tax_template: str | None = None,
) -> dict:
	"""Draft Sales Order for a walk-in buyer who is not a patient; a row's own warehouse overrides the order's."""
	frappe.has_permission("Sales Order", "create", throw=True)
	frappe.has_permission("Warehouse", "select", warehouse, throw=True)
	rows = [row for row in items or [] if flt(row.get("qty")) > 0]
	if not rows:
		frappe.throw(_("Add at least one item with a quantity"))
	doc = frappe.new_doc("Sales Order")
	doc.update(
		{
			"company": company,
			"customer": customer,
			"patient_name": (patient_name or "").strip() or None,
			"contact_mobile": (mobile or "").strip() or None,
			"transaction_date": today(),
			"delivery_date": today(),
			"set_warehouse": warehouse,
			"selling_price_list": price_list,
		}
	)
	for row in rows:
		row_warehouse = row.get("warehouse") or warehouse
		frappe.has_permission("Warehouse", "select", row_warehouse, throw=True)
		doc.append(
			"items",
			{"item_code": row.get("item_code"), "qty": flt(row.get("qty")), "warehouse": row_warehouse},
		)
	doc.set_missing_values()
	if item_tax_template:
		apply_item_tax_template(doc, item_tax_template)
	add_item_taxes(doc)
	not_stock = frappe.get_all(
		"Item",
		filters={"name": ["in", [row.item_code for row in doc.items]], "is_stock_item": 0},
		pluck="name",
	)
	if not_stock:
		frappe.throw(_("Only stock items can be sold here: {0}").format(", ".join(not_stock)))
	check_prices(doc)
	doc.insert()
	return get_sales_order(doc.name)

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from hms_tz.api import reception, sales_orders
from hms_tz.tests.utils import insert

COMPANY = "_Test SO Dialog Clinic"
STORE = "_Test SO Dialog Store"
ORDER = "_Test SO Dialog Order"


def insert_order(name, items=1, **values):
	order = {
		"company": COMPANY,
		"customer": "_Test SO Dialog Customer",
		"patient": "_Test SO Dialog Patient",
		"patient_name": "Test Patient",
		"patient_encounter": "_Test SO Dialog PE",
		"transaction_date": today(),
		"docstatus": 0,
		"grand_total": 3000,
		**values,
	}
	insert("Sales Order", name, **order)
	for index in range(items):
		insert(
			"Sales Order Item",
			f"{name} item {index}",
			parent=name,
			parenttype="Sales Order",
			parentfield="items",
			item_code="_Test SO Dialog Drug",
			warehouse=STORE,
			qty=1,
		)


class TestSalesOrders(FrappeTestCase):
	def setUp(self):
		insert("Company", COMPANY, company_name=COMPANY, abbr="_TSOD", default_currency="TZS")
		insert_order(ORDER, items=2)

	def tearDown(self):
		frappe.clear_document_cache("Item", "_Test SO Dialog Drug")
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def list_orders(self, **filters):
		filters.setdefault("status", "Draft")
		return sales_orders.get_sales_orders(COMPANY, today(), today(), **filters)["orders"]

	def test_lists_draft_orders_of_the_period_with_items_count(self):
		insert_order("_Test SO Dialog Submitted", docstatus=1)
		insert_order("_Test SO Dialog Old", transaction_date=add_days(today(), -3))

		orders = self.list_orders()

		self.assertEqual([order.name for order in orders], [ORDER])
		self.assertEqual(orders[0]["items_count"], 2)

	def test_direct_sale_orders_are_listed_and_open(self):
		insert_order("_Test SO Dialog Direct", patient_encounter=None)

		self.assertIn("_Test SO Dialog Direct", [order.name for order in self.list_orders()])
		self.assertFalse(sales_orders.get_sales_order("_Test SO Dialog Direct")["allow_med_change_request"])

	def test_orders_load_a_page_at_a_time(self):
		page_length = sales_orders.SALES_ORDERS_PAGE_LENGTH
		for index in range(page_length):
			insert_order(f"_Test SO Dialog Page {index}", items=0)

		first = sales_orders.get_sales_orders(COMPANY, today(), today())
		second = sales_orders.get_sales_orders(COMPANY, today(), today(), start=page_length)

		self.assertEqual(len(first["orders"]), page_length)
		self.assertTrue(first["has_more"])
		self.assertEqual(len(second["orders"]), 1)
		self.assertFalse(second["has_more"])

	def test_submitted_lists_only_orders_still_to_bill(self):
		insert_order("_Test SO Dialog To Bill", docstatus=1, per_billed=0, status="To Bill")
		insert_order("_Test SO Dialog Billed", docstatus=1, per_billed=100, status="Completed")
		insert_order("_Test SO Dialog Closed", docstatus=1, per_billed=0, status="Closed")

		orders = self.list_orders(status="Submitted")

		self.assertEqual([order.name for order in orders], ["_Test SO Dialog To Bill"])

	def test_filters_by_patient_customer_and_warehouse(self):
		insert_order("_Test SO Dialog Other", patient="_Test Other Patient", customer="_Test Other Customer")

		self.assertEqual(len(self.list_orders(patient="_Test Other Patient")), 1)
		self.assertEqual(len(self.list_orders(customer="_Test Other Customer")), 1)
		self.assertEqual(len(self.list_orders(warehouse=STORE)), 2)
		self.assertEqual(self.list_orders(warehouse="_Test Unused Store"), [])

	def test_no_status_lists_drafts_and_orders_still_to_invoice(self):
		insert_order("_Test SO Dialog To Bill", docstatus=1, per_billed=0, status="To Bill")
		insert_order("_Test SO Dialog Billed", docstatus=1, per_billed=100, status="Completed")

		names = {order.name for order in self.list_orders(status="")}

		self.assertEqual(names, {ORDER, "_Test SO Dialog To Bill"})

	def test_unknown_status_is_refused(self):
		self.assertRaises(frappe.ValidationError, self.list_orders, status="Cancelled")

	def test_order_shows_items_and_actions(self):
		order = sales_orders.get_sales_order(ORDER)

		self.assertEqual(len(order["items"]), 2)
		self.assertEqual(order["items"][0]["warehouse"], STORE)
		self.assertTrue(order["can_edit"])
		self.assertFalse(order["can_invoice"])
		self.assertIsNone(order["draft_invoice"])

	def save(self, order, items, price_list="_Test SO Dialog Cash"):
		return sales_orders.save_sales_order(order, price_list, items)

	def row(self, order, index=0, **values):
		return {
			"name": f"{order} item {index}",
			"item_code": "_Test SO Dialog Drug",
			"qty": 1,
			"warehouse": STORE,
			**values,
		}

	def test_submitted_order_cannot_change(self):
		insert_order("_Test SO Dialog Submitted", docstatus=1)

		with self.assertRaisesRegex(frappe.ValidationError, "is not a draft"):
			self.save("_Test SO Dialog Submitted", [self.row("_Test SO Dialog Submitted")])

	def test_only_stock_items_are_added_to_a_draft(self):
		insert_order("_Test SO Dialog Direct", patient_encounter=None)
		insert("Item", "_Test SO Dialog Service", item_name="Service", stock_uom="Nos", is_stock_item=0)
		new_row = {"item_code": "_Test SO Dialog Service", "qty": 1, "warehouse": STORE}

		with self.assertRaisesRegex(frappe.ValidationError, "Only stock items"):
			self.save("_Test SO Dialog Direct", [self.row("_Test SO Dialog Direct"), new_row])

	def test_prescription_items_change_only_by_request(self):
		rows = [self.row(ORDER, 0), self.row(ORDER, 1)]
		new_row = {"item_code": "_Test SO Dialog Drug", "qty": 1, "warehouse": STORE}
		for items in ([self.row(ORDER, 0, qty=5), rows[1]], [rows[0]], [*rows, new_row]):
			with self.assertRaisesRegex(frappe.ValidationError, "request a medication change"):
				self.save(ORDER, items)
		self.assertFalse(sales_orders.get_sales_order(ORDER)["can_edit_items"])

	def test_walk_in_order_keeps_an_item(self):
		insert_order("_Test SO Dialog Direct", patient_encounter=None)

		with self.assertRaisesRegex(frappe.ValidationError, "at least one item"):
			self.save("_Test SO Dialog Direct", [])

	def test_items_without_a_price_are_refused(self):
		order = frappe.get_doc("Sales Order", ORDER)
		order.selling_price_list = "_Test SO Dialog Cash"

		with self.assertRaisesRegex(frappe.ValidationError, "No price on _Test SO Dialog Cash"):
			sales_orders.check_prices(order)

	def test_order_shows_the_tax_template_its_items_share(self):
		frappe.db.set_value("Sales Order Item", {"parent": ORDER}, "item_tax_template", "_Test SO Dialog Tax")

		self.assertEqual(sales_orders.get_sales_order(ORDER)["item_tax_template"], "_Test SO Dialog Tax")

	def test_medication_change_needs_an_order_that_allows_it(self):
		self.assertRaises(frappe.ValidationError, sales_orders.request_medication_change, ORDER, "Change it")

	def test_second_pending_medication_change_is_refused(self):
		frappe.db.set_value(
			"Sales Order", ORDER, {"allow_med_change_request": 1, "med_change_request_status": "Pending"}
		)
		self.assertRaises(frappe.ValidationError, sales_orders.request_medication_change, ORDER, "Change it")

	def test_draft_order_cannot_be_invoiced(self):
		self.assertRaises(frappe.ValidationError, sales_orders.create_invoice, ORDER)

	def test_draft_invoice_of_order_is_found(self):
		insert("Sales Invoice", "_Test SO Dialog SINV", docstatus=0, company=COMPANY)
		insert(
			"Sales Invoice Item",
			"_Test SO Dialog SINV item",
			parent="_Test SO Dialog SINV",
			parenttype="Sales Invoice",
			parentfield="items",
			sales_order=ORDER,
		)

		self.assertEqual(sales_orders.get_draft_invoice_of(ORDER), "_Test SO Dialog SINV")

	def test_summary_offers_orders_to_users_who_read_them(self):
		self.assertTrue(reception.get_reception_summary(COMPANY)["can_view_sales_orders"])

	def test_list_tells_whether_user_may_submit_and_bill(self):
		page = sales_orders.get_sales_orders(COMPANY, today(), today())

		self.assertTrue(page["can_submit"])
		self.assertTrue(page["can_bill"])
		self.assertEqual(page["orders"][0]["status"], "Draft")

	def test_stock_item_short_in_its_warehouse_is_flagged(self):
		insert("Item", "_Test SO Dialog Drug", item_name="_Test SO Dialog Drug", is_stock_item=1)
		row = frappe._dict(
			item_code="_Test SO Dialog Drug", warehouse=STORE, qty=2, reference_dt="Drug Prescription"
		)

		item = sales_orders.get_item(row)

		self.assertEqual(item["available_qty"], 0)
		self.assertTrue(item["is_short"])

	def test_drug_that_keeps_no_stock_is_flagged(self):
		insert("Item", "_Test SO Dialog Drug", item_name="_Test SO Dialog Drug", is_stock_item=0)
		drug = frappe._dict(
			item_code="_Test SO Dialog Drug", warehouse=STORE, qty=1, reference_dt="Drug Prescription"
		)
		lab = frappe._dict(
			item_code="_Test SO Dialog Drug", warehouse=STORE, qty=1, reference_dt="Lab Prescription"
		)

		self.assertIsNone(sales_orders.get_item(drug)["available_qty"])
		self.assertTrue(sales_orders.get_item(drug)["is_short"])
		self.assertFalse(sales_orders.get_item(lab)["is_short"])

	def test_new_order_items_are_stock_items_with_their_price(self):
		insert("Item", "_Test SO Dialog Syrup", item_name="Syrup", stock_uom="Nos", is_stock_item=1)
		insert("Item", "_Test SO Dialog Service", item_name="Service", stock_uom="Nos", is_stock_item=0)
		insert(
			"Item Price",
			"_Test SO Dialog Syrup price",
			item_code="_Test SO Dialog Syrup",
			price_list="_Test SO Dialog Cash",
			price_list_rate=2500,
			selling=1,
		)

		items = sales_orders.get_sales_items(
			"_Test SO Dialog Cash", STORE, '["_Test SO Dialog Syrup", "_Test SO Dialog Service"]'
		)

		self.assertEqual(list(items), ["_Test SO Dialog Syrup"])
		self.assertEqual(
			(items["_Test SO Dialog Syrup"]["rate"], items["_Test SO Dialog Syrup"]["available_qty"]),
			(2500, 0),
		)

	def test_new_order_needs_a_quantity(self):
		with self.assertRaisesRegex(frappe.ValidationError, "at least one item"):
			sales_orders.create_sales_order(
				COMPANY,
				"_Test SO Dialog Customer",
				"_Test SO Dialog Cash",
				STORE,
				[{"item_code": "_Test SO Dialog Drug", "qty": 0}],
			)

	def test_list_offers_the_company_price_list(self):
		insert("HMS TZ Setting", COMPANY, company=COMPANY, default_price_list="_Test SO Dialog Cash")

		page = sales_orders.get_sales_orders(COMPANY, today(), today())

		self.assertEqual(page["default_price_list"], "_Test SO Dialog Cash")

	def test_list_has_no_price_list_without_the_hms_tz_setting_value(self):
		frappe.db.set_single_value("Selling Settings", "selling_price_list", "_Test SO Dialog Selling")

		page = sales_orders.get_sales_orders(COMPANY, today(), today())

		self.assertIsNone(page["default_price_list"])

	def test_item_tax_template_adds_its_tax_rows(self):
		frappe.db.set_single_value("Accounts Settings", "add_taxes_from_item_tax_template", 1)
		order = frappe.new_doc("Sales Order")
		order.append(
			"items", {"item_code": "_Test SO Dialog Drug", "item_tax_rate": '{"_Test VAT - _TSOD": 0}'}
		)
		order.append(
			"items", {"item_code": "_Test SO Dialog Drug", "item_tax_rate": '{"_Test VAT - _TSOD": 0}'}
		)

		sales_orders.add_item_taxes(order)

		self.assertEqual([tax.account_head for tax in order.taxes], ["_Test VAT - _TSOD"])

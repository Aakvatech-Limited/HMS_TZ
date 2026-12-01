import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.consumable_record.consumable_api import get_items_with_stock

WAREHOUSE = "_Test CIS Ward"


class TestConsumableItemStock(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.item_group = frappe.db.get_value("Item Group", {"is_group": 0})
		self.make_item("_Test CIS In Stock", 5)
		self.make_item("_Test CIS Empty", 0)
		self.make_item("_Test CIS Other Ward", 5, warehouse="_Test CIS Other")

	def tearDown(self):
		frappe.db.rollback()

	def make_item(self, item_code, actual_qty, warehouse=WAREHOUSE):
		frappe.db.delete("Item", item_code)
		frappe.db.delete("Bin", {"item_code": item_code})
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_group": self.item_group,
				"stock_uom": "Nos",
				"is_stock_item": 1,
			}
		).db_insert()
		bin = frappe.new_doc("Bin")
		bin.update({"item_code": item_code, "warehouse": warehouse, "actual_qty": actual_qty})
		bin.db_insert()

	def search(self, **filters):
		results = get_items_with_stock(
			"Item", "_Test CIS", "name", 0, 20, {"warehouse": WAREHOUSE, **filters}
		)
		return [(row[0], row[2]) for row in results]

	def test_lists_all_items_with_stock_of_the_warehouse_first(self):
		self.assertEqual(
			self.search(),
			[
				("_Test CIS In Stock", "Stock: 5.0 Nos"),
				("_Test CIS Empty", "Stock: 0.0 Nos"),
				("_Test CIS Other Ward", "Stock: 0.0 Nos"),
			],
		)

	def test_filters_by_item_group(self):
		self.assertEqual(self.search(item_group="_Test CIS No Such Group"), [])

	def test_needs_a_warehouse(self):
		with self.assertRaises(frappe.ValidationError):
			get_items_with_stock("Item", "", "name", 0, 20, {})

	def make_record(self, item_code, qty_requested, conversion_factor=1):
		record = frappe.new_doc("Consumable Record")
		record.append(
			"items",
			{
				"item_code": item_code,
				"warehouse": WAREHOUSE,
				"is_stock_item": 1,
				"qty_requested": qty_requested,
				"conversion_factor": conversion_factor,
			},
		)
		return record

	def test_record_stops_when_stock_is_short(self):
		with self.assertRaises(frappe.ValidationError):
			self.make_record("_Test CIS Empty", 1).validate_stock_available()
		with self.assertRaises(frappe.ValidationError):
			self.make_record("_Test CIS In Stock", 1, conversion_factor=10).validate_stock_available()

	def test_record_sums_rows_of_the_same_item(self):
		record = self.make_record("_Test CIS In Stock", 3)
		record.append(
			"items",
			{
				"item_code": "_Test CIS In Stock",
				"warehouse": WAREHOUSE,
				"is_stock_item": 1,
				"qty_requested": 3,
				"conversion_factor": 1,
			},
		)
		with self.assertRaises(frappe.ValidationError):
			record.validate_stock_available()

	def test_record_passes_when_stock_is_enough(self):
		self.make_record("_Test CIS In Stock", 5).validate_stock_available()

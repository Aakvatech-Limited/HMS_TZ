import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.consumable_record.consumable_api import get_uom_conversion_factor

ITEM = "_Test Consumable Gloves"


class TestConsumableUOM(FrappeTestCase):
	def setUp(self):
		for uom in ("Nos", "Box", "Pair"):
			if not frappe.db.exists("UOM", uom):
				frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert()
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": ITEM,
				"item_group": frappe.db.get_value("Item Group", {"is_group": 0}),
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"uoms": [{"uom": "Nos", "conversion_factor": 1}, {"uom": "Box", "conversion_factor": 10}],
			}
		).insert()

	def tearDown(self):
		frappe.db.rollback()

	def test_conversion_factor_comes_from_item_uom_table(self):
		self.assertEqual(get_uom_conversion_factor(ITEM, "Nos"), 1)
		self.assertEqual(get_uom_conversion_factor(ITEM, "Box"), 10)

	def test_uom_missing_from_item_is_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			get_uom_conversion_factor(ITEM, "Pair")

	def test_record_sets_stock_uom_and_conversion_factor(self):
		record = frappe.new_doc("Consumable Record")
		record.append("items", {"item_code": ITEM, "qty_requested": 2})
		record.append("items", {"item_code": ITEM, "uom": "Box", "qty_requested": 1})

		record.set_conversion_factors()

		self.assertEqual(
			[(item.uom, item.conversion_factor) for item in record.items], [("Nos", 1), ("Box", 10)]
		)

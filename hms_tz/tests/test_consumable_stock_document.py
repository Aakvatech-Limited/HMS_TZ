from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase


class TestConsumableStockDocument(FrappeTestCase):
	def setUp(self):
		self.settings = frappe.get_all("HMS TZ Setting", fields=["name", "company"], limit=1)
		if not self.settings:
			self.skipTest("Needs an HMS TZ Setting")
		self.company = self.settings[0].company

	def tearDown(self):
		frappe.db.rollback()

	def set_settings(self, stock_document, auto_submit):
		frappe.db.set_value(
			"HMS TZ Setting",
			self.settings[0].name,
			{
				"consumable_stock_document": stock_document,
				"auto_submit_consumable_stock_document": auto_submit,
			},
		)

	def make_record(self):
		record = frappe.new_doc("Consumable Record")
		record.update(
			{
				"name": "_Test CSD Record",
				"company": self.company,
				"patient": "_Test CSD Patient",
				"patient_name": "Test Patient",
			}
		)
		record.append(
			"items",
			{
				"item_code": "_Test CSD Gloves",
				"warehouse": "_Test CSD Ward",
				"is_stock_item": 1,
				"uom": "Box",
				"conversion_factor": 10,
				"qty_requested": 2,
			},
		)
		return record

	def create_stock_document(self, record, getter):
		stock_doc = MagicMock(doctype="Stock Entry", docstatus=0)
		stock_doc.name = "_Test CSD Stock Doc"
		with patch.object(record, "db_set") as db_set, patch.object(record, getter, return_value=[stock_doc]):
			record.create_stock_document()
		return stock_doc, db_set

	def test_stock_entry_setting_issues_by_stock_entry(self):
		self.set_settings("Stock Entry", 0)
		record = self.make_record()
		with patch.object(record, "get_stock_entry", return_value=MagicMock()) as get_stock_entry:
			with patch.object(record, "db_set") as db_set:
				record.create_stock_document()
		get_stock_entry.assert_called_once()
		self.assertEqual(db_set.call_args_list[0].args[0], "stock_entry")

	def test_delivery_note_setting_issues_by_delivery_note(self):
		self.set_settings("Delivery Note", 0)
		stock_doc, db_set = self.create_stock_document(self.make_record(), "get_delivery_notes")
		stock_doc.insert.assert_called_once()
		stock_doc.submit.assert_not_called()
		db_set.assert_any_call("delivery_note", "_Test CSD Stock Doc")

	def test_auto_submit_submits_stock_document(self):
		self.set_settings("Delivery Note", 1)
		stock_doc, _ = self.create_stock_document(self.make_record(), "get_delivery_notes")
		stock_doc.submit.assert_called_once()

	def test_stock_entry_issues_items_in_their_uom(self):
		stock_entry = self.make_record().get_stock_entry(self.make_record().items)

		self.assertEqual(stock_entry.purpose, "Material Issue")
		item = stock_entry.items[0]
		self.assertEqual(
			(item.s_warehouse, item.qty, item.uom, item.conversion_factor), ("_Test CSD Ward", 2, "Box", 10)
		)

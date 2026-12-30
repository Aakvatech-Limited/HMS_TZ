import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.setup_screens.price_list import PriceList
from hms_tz.tests.setup_template_helpers import COMPANY, column, prepare_company, upload_csv

PRICE_LIST = "_Test Setup Price List"
STEP = "Price List"


class TestSetupPriceLists(FrappeTestCase):
	def setUp(self):
		frappe.db.delete("Price List", {"name": ["like", f"{PRICE_LIST}%"]})
		prepare_company()
		self.screen = PriceList(COMPANY)
		self.labels = {field["fieldname"]: field["label"] for field in self.screen.fields}

	def values(self, name=PRICE_LIST, **values):
		return {"price_list_name": name, "currency": "INR", "selling": 1, **values}

	def upload(self, *rows):
		fieldnames = ("price_list_name", "currency", "selling", "buying")
		header = [self.labels[fieldname] for fieldname in fieldnames]
		return upload_csv([header, *[list(row) for row in rows]], "price_lists.csv")

	def test_screen_asks_the_name_currency_and_sides(self):
		self.assertEqual(set(self.labels), {"price_list_name", "currency", "selling", "buying", "enabled"})
		fields = {field["fieldname"]: field for field in self.screen.fields}
		self.assertEqual(fields["price_list_name"]["set_only_once"], 1)

	def test_saving_a_price_list_ticks_the_step(self):
		name = self.screen.save(self.values())
		self.assertEqual(name, PRICE_LIST)
		self.assertEqual(frappe.db.get_value("Price List", name, "enabled"), 1)
		self.assertTrue(get_setup_status(COMPANY).get_step(STEP).completed)
		self.assertIn(name, [record.name for record in self.screen.get_records()["records"]])

	def test_changing_a_price_list_keeps_its_name(self):
		name = self.screen.save(self.values())
		self.screen.save(self.values(f"{PRICE_LIST} Renamed", buying=1, enabled=0), name=name)
		price_list = frappe.get_doc("Price List", name)
		self.assertEqual(
			(price_list.price_list_name, price_list.buying, price_list.enabled), (PRICE_LIST, 1, 0)
		)

	def test_a_price_list_needs_a_name_a_currency_and_a_side(self):
		for field in ("price_list_name", "currency"):
			with self.assertRaisesRegex(frappe.ValidationError, self.labels[field]):
				self.screen.save(self.values(**{field: ""}))
		with self.assertRaisesRegex(frappe.ValidationError, "Buying or Selling"):
			self.screen.save(self.values(selling=0, buying=0))

	def test_template_holds_the_screen_fields(self):
		header = self.screen.get_exporter(file_type="CSV").get_csv_array_for_export()[0]
		for label in self.labels.values():
			column(header, label)

	def test_import_adds_price_lists_reports_bad_rows_and_changes_them_again(self):
		rows = [(f"{PRICE_LIST} A", "INR", 1, 0), (f"{PRICE_LIST} B", "INR", 0, 0)]
		result = self.screen.import_file(self.upload(*rows))
		self.assertEqual(result["added"], 1)
		self.assertEqual([error["row"] for error in result["errors"]], [3])
		self.assertTrue(get_setup_status(COMPANY).get_step(STEP).completed)

		result = self.screen.import_file(self.upload((f"{PRICE_LIST} A", "USD", 0, 1)))
		self.assertEqual((result["added"], result["changed"], result["errors"]), (0, 1, []))
		values = frappe.db.get_value("Price List", f"{PRICE_LIST} A", ["currency", "selling", "buying"])
		self.assertEqual(values, ("USD", 0, 1))

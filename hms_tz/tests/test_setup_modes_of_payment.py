import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.setup_screens.mode_of_payment import ModeOfPayment
from hms_tz.tests.setup_template_helpers import (
	COMPANY,
	OTHER_COMPANY,
	column,
	prepare_company,
	upload_csv,
)

MODE = "_Test Setup Mode"
STEP = "Mode of Payment"
ACCOUNT = "Cash - _TC"
OTHER_ACCOUNT = "Cash - _TC1"
PRICE_LIST = "Standard Selling"


class TestSetupModesOfPayment(FrappeTestCase):
	def setUp(self):
		for doctype, field in (("Mode of Payment Account", "parent"), ("Mode of Payment", "name")):
			frappe.db.delete(doctype, {field: ["like", f"{MODE}%"]})
		prepare_company()
		self.screen = ModeOfPayment(COMPANY)
		self.labels = {field["fieldname"]: field["label"] for field in self.screen.fields}

	def values(self, name=MODE, **values):
		return {"mode_of_payment": name, "type": "Cash", "default_account": ACCOUNT, **values}

	def upload(self, *rows):
		fieldnames = ("mode_of_payment", "type", "price_list", "default_account")
		# Company table columns are headed with the table too, so the headers come from the template.
		template = self.get_template_header()
		header = [template[column(template, self.labels[fieldname])] for fieldname in fieldnames]
		return upload_csv([header, *[list(row) for row in rows]], "modes_of_payment.csv")

	def get_template_header(self):
		return self.screen.get_exporter(file_type="CSV").get_csv_array_for_export()[0]

	def get_accounts(self, name=MODE):
		doc = frappe.get_doc("Mode of Payment", name)
		return {row.company: row.default_account for row in doc.accounts}

	def test_screen_asks_the_price_list_and_the_company_account(self):
		fields = {field["fieldname"]: field for field in self.screen.fields}
		self.assertEqual(fields["price_list"]["options"], "Price List")
		self.assertEqual(fields["default_account"]["reqd"], 1)
		self.assertEqual(fields["mode_of_payment"]["set_only_once"], 1)

	def test_saving_keeps_the_price_list_and_account_and_ticks_the_step(self):
		name = self.screen.save(self.values(price_list=PRICE_LIST))
		self.assertEqual(frappe.db.get_value("Mode of Payment", name, "price_list"), PRICE_LIST)
		self.assertEqual(self.get_accounts(), {COMPANY: ACCOUNT})
		self.assertTrue(get_setup_status(COMPANY).get_step(STEP).completed)
		record = next(row for row in self.screen.get_records()["records"] if row.name == name)
		self.assertEqual((record.price_list, record.default_account), (PRICE_LIST, ACCOUNT))

	def test_changing_a_mode_leaves_the_account_of_another_company(self):
		name = ModeOfPayment(OTHER_COMPANY).save_record(self.values(default_account=OTHER_ACCOUNT))
		self.screen.save(self.values(), name=name)
		self.assertEqual(self.get_accounts(), {OTHER_COMPANY: OTHER_ACCOUNT, COMPANY: ACCOUNT})

	def test_a_mode_needs_an_account_of_the_company(self):
		with self.assertRaisesRegex(frappe.ValidationError, self.labels["default_account"]):
			self.screen.save(self.values(default_account=""))
		with self.assertRaises(frappe.ValidationError):
			self.screen.save(self.values(default_account=OTHER_ACCOUNT))

	def test_template_holds_the_price_list_and_account_columns(self):
		header = self.get_template_header()
		column(header, self.labels["price_list"])
		column(header, self.labels["default_account"])

	def test_import_adds_modes_reports_bad_rows_and_changes_them_again(self):
		rows = [(f"{MODE} A", "Cash", PRICE_LIST, ACCOUNT), (f"{MODE} B", "Cash", "", "")]
		result = self.screen.import_file(self.upload(*rows))
		self.assertEqual(result["added"], 1)
		self.assertEqual([error["row"] for error in result["errors"]], [3])
		self.assertEqual(
			frappe.db.get_value("Mode of Payment", f"{MODE} A", "price_list"),
			PRICE_LIST,
		)
		self.assertTrue(get_setup_status(COMPANY).get_step(STEP).completed)

		result = self.screen.import_file(self.upload((f"{MODE} A", "Bank", PRICE_LIST, "_Test Bank - _TC")))
		self.assertEqual((result["added"], result["changed"], result["errors"]), (0, 1, []))
		self.assertEqual(self.get_accounts(f"{MODE} A"), {COMPANY: "_Test Bank - _TC"})

	def test_template_leaves_out_the_accounts_of_other_companies(self):
		ModeOfPayment(OTHER_COMPANY).save_record(self.values(default_account=OTHER_ACCOUNT))
		self.screen.save(self.values(), name=MODE)
		exporter = self.screen.get_exporter(samples="all", file_type="CSV")
		cells = [cell for row in exporter.get_csv_array_for_export() for cell in row]
		self.assertIn(ACCOUNT, cells)
		self.assertNotIn(OTHER_ACCOUNT, cells)

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.setup_records.catalogue_entries import DATA_FILES, NAME_FIELDS, load_templates
from hms_tz.hms_tz.setup_records.creator import StarterCatalogue
from hms_tz.hms_tz.setup_records.renamed_rows import get_renamed
from hms_tz.tests.setup_template_helpers import COMPANY, delete_items, delete_templates, prepare_company

LAB = "Lab Test Template"
THERAPY = "Therapy Type"
CUSTOMER = "_Test Customer"
CONSULTATION = "_Starter follow up consultation of the general practitioner"
STARTER_ROWS = {
	"Consultation": [{"item_name": CONSULTATION, "nhif_code": "T-STARTER-GP"}],
	LAB: [
		{
			"lab_test_code": "_STARTER-HB",
			"nhif_code": "T-STARTER-HB",
			"lab_test_name": "_Starter Haemoglobin",
			"lab_test_template_type": "Single",
			"lab_test_group": "Laboratory",
			"department": "_Starter Lab Department",
			"normal_test_templates": [
				{"lab_test_event": "Hb", "lab_test_uom": "_Starter g/dL", "normal_range": "12-16"}
			],
		}
	],
	THERAPY: [
		{"therapy_type": "_Starter Massage", "item_code": "_Starter Massage", "item_group": "Services"}
	],
}
NAMES = {LAB: ["_STARTER-HB"], THERAPY: ["_Starter Massage"]}


def load_rows(doctype):
	return STARTER_ROWS.get(doctype, [])


class TestStarterCatalogue(FrappeTestCase):
	def setUp(self):
		prepare_company()
		self.setting = frappe.db.get_value("HMS TZ Setting", {"company": COMPANY})
		get_setup_status(self.setting)
		frappe.db.set_value(
			"HMS TZ Setting", self.setting, {"enable_nhif_api": 0, "nhif_customer_name": CUSTOMER}
		)
		for target in ("creator", "catalogue_entries"):
			patcher = patch(f"hms_tz.hms_tz.setup_records.{target}.load_templates", load_rows)
			patcher.start()
			self.addCleanup(patcher.stop)
		self.addCleanup(self.delete_test_templates)

	def delete_test_templates(self):
		for doctype, names in NAMES.items():
			delete_templates(doctype, names, names)
		delete_items([CONSULTATION])

	def create_all(self):
		"""Create every starter row and return how many were created."""
		catalogue = StarterCatalogue(COMPANY)
		return sum(
			catalogue.create(doctype, [row[NAME_FIELDS[doctype]] for row in rows])[0]
			for doctype, rows in STARTER_ROWS.items()
		)

	def test_creates_templates_without_price_or_company_options_and_never_again(self):
		self.assertEqual(self.create_all(), 3)
		template = frappe.get_doc(LAB, "_STARTER-HB")
		self.assertTrue(template.item)
		self.assertEqual((template.is_billable, template.company_options), (0, []))
		self.assertEqual(template.normal_test_templates[0].normal_range, "12-16")
		self.assertTrue(frappe.db.exists("Medical Department", "_Starter Lab Department"))
		self.assertEqual(self.create_all(), 0)

	def test_only_the_chosen_rows_are_created(self):
		self.assertEqual(StarterCatalogue(COMPANY).create(THERAPY, ["_Starter Massage"]), (1, {}))
		self.assertFalse(frappe.db.exists(LAB, "_STARTER-HB"))

	def test_a_run_again_keeps_the_edits_of_the_facility(self):
		self.create_all()
		frappe.db.set_value(LAB, "_STARTER-HB", "lab_test_name", "Edited name")
		self.create_all()
		self.assertEqual(frappe.db.get_value(LAB, "_STARTER-HB", "lab_test_name"), "Edited name")

	def test_rows_sharing_a_code_do_not_block_each_other(self):
		first = STARTER_ROWS[THERAPY][0]
		second = {**first, "therapy_type": "_Starter Heat", "item_code": "_Starter Heat"}
		rows = [{**first, "nhif_code": "T-SHARED"}, {**second, "nhif_code": "T-SHARED"}]
		self.addCleanup(delete_templates, THERAPY, ["_Starter Heat"], ["_Starter Heat"])
		with patch.dict(STARTER_ROWS, {THERAPY: rows}):
			catalogue = StarterCatalogue(COMPANY)
			self.assertEqual(catalogue.create(THERAPY, ["_Starter Massage"]), (1, {}))
			self.assertEqual(StarterCatalogue(COMPANY).create(THERAPY, ["_Starter Heat"]), (1, {}))

	def get_nhif_codes(self, template):
		item = frappe.db.get_value(LAB, template, "item")
		return frappe.get_all(
			"Item Customer Detail",
			filters={"parenttype": "Item", "parent": item, "customer_name": CUSTOMER},
			pluck="ref_code",
		)

	def test_a_new_template_takes_the_nhif_code_of_its_row(self):
		self.create_all()
		self.assertEqual(self.get_nhif_codes("_STARTER-HB"), ["T-STARTER-HB"])

	def test_a_row_without_an_nhif_code_is_created_without_one(self):
		rows = [{**STARTER_ROWS[LAB][0], "nhif_code": ""}]
		with patch.dict(STARTER_ROWS, {LAB: rows}):
			self.assertEqual(StarterCatalogue(COMPANY).create(LAB, NAMES[LAB]), (1, {}))
		self.assertEqual(self.get_nhif_codes("_STARTER-HB"), [])

	def test_a_template_without_an_item_is_not_taken_as_renamed(self):
		self.create_all()
		frappe.db.set_value(LAB, "_STARTER-HB", "item", None)
		self.assertEqual(get_renamed(LAB), {})

	def test_the_shipped_rows_hold_no_hospital_placeholder_code(self):
		for doctype in DATA_FILES:
			codes = [row.get("nhif_code") or "" for row in load_templates(doctype)]
			self.assertEqual(
				[code for code in codes if code.startswith("SHM") or code == "999999"], [], doctype
			)

	def test_a_consultation_item_takes_its_code_and_fills_the_visit_type(self):
		frappe.db.set_value("Appointment Type", "Normal Visit", "gp_followup_item", None)
		self.create_all()
		self.assertEqual(
			frappe.get_all("Item Customer Detail", filters={"parent": CONSULTATION}, pluck="ref_code"),
			["T-STARTER-GP"],
		)
		self.assertEqual(
			frappe.db.get_value("Appointment Type", "Normal Visit", "gp_followup_item"), CONSULTATION
		)

	def test_an_item_that_holds_another_code_keeps_it(self):
		self.create_all()
		catalogue = StarterCatalogue(COMPANY)
		catalogue.add_nhif_code(LAB, "_STARTER-HB", "T-OTHER")
		self.assertEqual(self.get_nhif_codes("_STARTER-HB"), ["T-STARTER-HB"])

	def test_a_service_whose_nhif_code_an_item_holds_is_not_created(self):
		self.create_all()
		rows = [{**STARTER_ROWS[LAB][0], "lab_test_code": "_STARTER-AGAIN"}]
		with patch.dict(STARTER_ROWS, {LAB: rows}):
			self.assertEqual(self.create_all(), 0)
		self.assertFalse(frappe.db.exists(LAB, "_STARTER-AGAIN"))

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api.setup_run import save_catalogue_choices
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import NHIFTemplateCreator
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_mapping import create_nhif_templates
from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.setup_records.creator import StarterCatalogue, create_starter_catalogue
from hms_tz.tests.setup_template_helpers import COMPANY, delete_items, delete_templates, prepare_company
from hms_tz.tests.test_standard_records import FakeProgress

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
		patcher = patch("hms_tz.hms_tz.setup_records.creator.load_templates", load_rows)
		patcher.start()
		self.addCleanup(patcher.stop)
		self.addCleanup(self.delete_test_templates)

	def delete_test_templates(self):
		for doctype, names in NAMES.items():
			delete_templates(doctype, names, names)
		delete_items([CONSULTATION])

	def run_step(self):
		progress = FakeProgress()
		return create_starter_catalogue(self.setting, progress), progress

	def test_creates_templates_without_price_or_company_options_and_never_again(self):
		result, progress = self.run_step()
		self.assertEqual(result, "2 starter templates in 5 service groups, 1 consultation items")
		self.assertEqual(progress.added, 3)
		template = frappe.get_doc(LAB, "_STARTER-HB")
		self.assertTrue(template.item)
		self.assertEqual((template.is_billable, template.company_options), (0, []))
		self.assertEqual(template.normal_test_templates[0].normal_range, "12-16")
		self.assertTrue(frappe.db.exists("Medical Department", "_Starter Lab Department"))
		self.assertEqual(self.run_step()[1].added, 0)

	def test_a_run_again_keeps_the_edits_of_the_facility(self):
		self.run_step()
		frappe.db.set_value(LAB, "_STARTER-HB", "lab_test_name", "Edited name")
		self.run_step()
		self.assertEqual(frappe.db.get_value(LAB, "_STARTER-HB", "lab_test_name"), "Edited name")

	def test_only_offered_service_groups_are_created(self):
		frappe.db.set_value("Setup Status", self.setting, "offers_lab_tests", 0)
		self.assertEqual(self.run_step()[1].added, 2)
		self.assertFalse(frappe.db.exists(LAB, "_STARTER-HB"))

	def test_new_templates_keep_their_setup_steps_open_until_they_have_service_units(self):
		self.run_step()
		status = get_setup_status(self.setting)
		status.mark_steps_with_records()
		self.assertFalse(status.get_step(LAB).completed)
		self.assertFalse(status.get_step(THERAPY).completed)

	def get_nhif_codes(self, template):
		item = frappe.db.get_value(LAB, template, "item")
		return frappe.get_all(
			"Item Customer Detail",
			filters={"parenttype": "Item", "parent": item, "customer_name": CUSTOMER},
			pluck="ref_code",
		)

	def test_a_new_template_takes_the_nhif_code_of_its_row(self):
		self.run_step()
		self.assertEqual(self.get_nhif_codes("_STARTER-HB"), ["T-STARTER-HB"])

	def test_a_consultation_item_takes_its_code_and_fills_the_visit_type(self):
		frappe.db.set_value("Appointment Type", "Normal Visit", "gp_followup_item", None)
		self.run_step()
		self.assertEqual(
			frappe.get_all("Item Customer Detail", filters={"parent": CONSULTATION}, pluck="ref_code"),
			["T-STARTER-GP"],
		)
		self.assertEqual(
			frappe.db.get_value("Appointment Type", "Normal Visit", "gp_followup_item"), CONSULTATION
		)

	def test_an_item_that_holds_another_code_keeps_it(self):
		self.run_step()
		catalogue = StarterCatalogue(self.setting, FakeProgress())
		catalogue.nhif = NHIFTemplateCreator(COMPANY)
		catalogue.add_nhif_code(LAB, "_STARTER-HB", "T-OTHER")
		self.assertEqual(self.get_nhif_codes("_STARTER-HB"), ["T-STARTER-HB"])

	def test_a_service_whose_nhif_code_an_item_holds_is_not_created(self):
		self.run_step()
		rows = [{**STARTER_ROWS[LAB][0], "lab_test_code": "_STARTER-AGAIN"}]
		with patch.dict(STARTER_ROWS, {LAB: rows}):
			self.assertEqual(self.run_step()[1].added, 0)
		self.assertFalse(frappe.db.exists(LAB, "_STARTER-AGAIN"))

	def test_the_step_does_nothing_when_nhif_is_on(self):
		frappe.db.set_value("HMS TZ Setting", self.setting, "enable_nhif_api", 1)
		result, progress = self.run_step()
		self.assertEqual(result, "Skipped: NHIF is on, so templates are built from NHIF items")
		self.assertEqual(progress.added, 0)

	def test_the_nhif_step_only_lists_proposals_beside_starter_templates_without_a_code(self):
		self.run_step()
		frappe.db.set_value("HMS TZ Setting", self.setting, "enable_nhif_api", 1)
		frappe.get_doc({"doctype": "NHIF Price Package", "company": COMPANY, "itemcode": "T-NONE"}).insert(
			ignore_permissions=True
		)
		frappe.get_doc(
			{"doctype": "NHIF Item", "itemcode": "T-NONE", "itemname": "_Starter NHIF", "isactive": 1}
		).insert(ignore_permissions=True)
		progress = FakeProgress()
		result = create_nhif_templates(self.setting, progress)
		self.assertIn("nothing was created", result)
		self.assertEqual(progress.added, 0)

	def test_the_page_saves_the_groups_offered(self):
		save_catalogue_choices(COMPANY, offers='{"offers_radiology": 0}')
		status = get_setup_status(self.setting)
		self.assertEqual((status.offers_radiology, status.offers_lab_tests), (0, 1))
		with self.assertRaisesRegex(frappe.ValidationError, "not a service group"):
			save_catalogue_choices(COMPANY, offers='{"disabled": 1}')

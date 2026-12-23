from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api.setup_run import save_catalogue_choices
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_mapping import (
	classify_new_nhif_items,
	create_nhif_templates,
)
from hms_tz.hms_tz.doctype.setup_status.catalogue import (
	NHIF_SOURCE,
	STARTER_SOURCE,
	get_catalogue_source,
	set_catalogue_source,
)
from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.setup_records.creator import SERVICE_GROUPS, create_starter_catalogue
from hms_tz.patches.lock_nhif_catalogue_source import execute as lock_nhif_catalogue_source
from hms_tz.tests.setup_template_helpers import COMPANY, delete_templates, prepare_company
from hms_tz.tests.test_standard_records import FakeProgress

LAB = "Lab Test Template"
THERAPY = "Therapy Type"
STARTER_ROWS = {
	LAB: [
		{
			"lab_test_code": "_STARTER-HB",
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
		frappe.db.set_value("Setup Status", self.setting, "catalogue_source", STARTER_SOURCE)
		patcher = patch("hms_tz.hms_tz.setup_records.creator.load_templates", load_rows)
		patcher.start()
		self.addCleanup(patcher.stop)
		self.addCleanup(self.delete_test_templates)

	def delete_test_templates(self):
		for doctype, names in NAMES.items():
			delete_templates(doctype, names, names)

	def run_step(self):
		progress = FakeProgress()
		return create_starter_catalogue(self.setting, progress), progress

	def test_creates_templates_without_price_or_company_options_and_never_again(self):
		result, progress = self.run_step()
		self.assertEqual(result, "2 starter templates in 5 service groups")
		self.assertEqual(progress.added, 2)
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
		self.assertEqual(self.run_step()[1].added, 1)
		self.assertFalse(frappe.db.exists(LAB, "_STARTER-HB"))

	def test_new_templates_keep_their_setup_steps_open_until_they_have_service_units(self):
		self.run_step()
		status = get_setup_status(self.setting)
		status.mark_steps_with_records()
		self.assertFalse(status.get_step(LAB).completed)
		self.assertFalse(status.get_step(THERAPY).completed)

	def test_the_step_does_nothing_when_nhif_items_are_the_source(self):
		frappe.db.set_value("Setup Status", self.setting, "catalogue_source", NHIF_SOURCE)
		result, progress = self.run_step()
		self.assertEqual(result, "Skipped: the catalogue source is NHIF items")
		self.assertEqual(progress.added, 0)
		self.assertFalse(frappe.db.exists(LAB, "_STARTER-HB"))

	def test_the_source_defaults_to_nhif_only_when_nhif_is_on(self):
		frappe.db.set_value("Setup Status", self.setting, "catalogue_source", "")
		frappe.db.set_value("HMS TZ Setting", self.setting, "enable_nhif_api", 0)
		self.assertEqual(get_catalogue_source(self.setting), STARTER_SOURCE)
		frappe.db.set_value("HMS TZ Setting", self.setting, "enable_nhif_api", 1)
		self.assertEqual(get_catalogue_source(self.setting), NHIF_SOURCE)

	def test_the_nhif_step_skips_when_the_starter_catalogue_is_the_source(self):
		self.assertEqual(
			create_nhif_templates(self.setting, FakeProgress()),
			"Skipped: the catalogue source is Starter catalogue",
		)
		with self.assertRaisesRegex(frappe.ValidationError, "is Starter catalogue, not NHIF items"):
			classify_new_nhif_items(COMPANY)

	def test_the_source_is_blocked_once_the_other_source_created_records_even_after_a_run_again(self):
		self.run_step()
		self.assertEqual(self.run_step()[1].added, 0)
		set_catalogue_source(self.setting, STARTER_SOURCE)
		with self.assertRaisesRegex(frappe.ValidationError, "already created from Starter catalogue"):
			set_catalogue_source(self.setting, NHIF_SOURCE)

	def test_a_source_that_created_nothing_can_still_be_changed(self):
		for _doctype, _name_field, flag in SERVICE_GROUPS:
			frappe.db.set_value("Setup Status", self.setting, flag, 0)
		self.run_step()
		set_catalogue_source(self.setting, NHIF_SOURCE)
		self.assertEqual(get_catalogue_source(self.setting), NHIF_SOURCE)

	def test_the_patch_locks_nhif_for_a_setting_whose_nhif_step_created_records(self):
		status = get_setup_status(self.setting)
		status.append("run_steps", {"step": "nhif_templates", "label": "NHIF templates", "added": 4})
		status.save()
		lock_nhif_catalogue_source()
		with self.assertRaisesRegex(frappe.ValidationError, "already created from NHIF items"):
			set_catalogue_source(self.setting, STARTER_SOURCE)

	def test_the_page_saves_the_source_and_the_groups_offered(self):
		save_catalogue_choices(COMPANY, source=NHIF_SOURCE, offers='{"offers_radiology": 0}')
		status = get_setup_status(self.setting)
		self.assertEqual(status.catalogue_source, NHIF_SOURCE)
		self.assertEqual((status.offers_radiology, status.offers_lab_tests), (0, 1))
		with self.assertRaisesRegex(frappe.ValidationError, "not a service group"):
			save_catalogue_choices(COMPANY, offers='{"disabled": 1}')

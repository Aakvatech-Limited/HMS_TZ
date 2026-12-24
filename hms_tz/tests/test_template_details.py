from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api.setup_records import get_screen
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import NHIFTemplateCreator
from hms_tz.hms_tz.setup_records.template_details import TemplateDetails, fill_template_details
from hms_tz.tests.setup_template_helpers import COMPANY, delete_templates, prepare_company

LAB = "Lab Test Template"
NAME = "_DETAIL-ALP"
ROW = {
	"lab_test_code": "Other name",
	"nhif_code": "T-DETAIL",
	"lab_test_name": "Never copied",
	"lab_test_template_type": "Descriptive",
	"lab_test_normal_range": "1 to 150",
	"m_min_range": 1.0,
	"m_max_range": 150.0,
	"descriptive_test_templates": [{"particulars": "Appearance"}],
}


class TestTemplateDetails(FrappeTestCase):
	def setUp(self):
		prepare_company()
		patcher = patch(
			"hms_tz.hms_tz.setup_records.catalogue_entries.load_templates", return_value=[dict(ROW)]
		)
		patcher.start()
		self.addCleanup(patcher.stop)
		self.addCleanup(delete_templates, LAB, [NAME], [NAME])
		template = frappe.get_doc(
			{
				"doctype": LAB,
				"lab_test_code": NAME,
				"lab_test_name": NAME,
				"lab_test_group": "Laboratory",
				"lab_test_template_type": "Single",
				"is_billable": 0,
			}
		)
		template.flags.ignore_mandatory = True
		template.insert()

	def test_the_row_of_the_nhif_code_gives_details_but_no_name(self):
		self.assertTrue(TemplateDetails().fill(LAB, NAME, "T-DETAIL"))
		template = frappe.get_doc(LAB, NAME)
		self.assertEqual(template.lab_test_name, NAME)
		self.assertEqual(template.lab_test_template_type, "Descriptive")
		self.assertEqual((template.m_min_range, template.m_max_range), (1.0, 150.0))
		self.assertEqual([row.particulars for row in template.descriptive_test_templates], ["Appearance"])
		self.assertFalse(TemplateDetails().fill(LAB, NAME, "T-DETAIL"))

	def test_a_template_with_a_range_keeps_its_ranges_and_gets_no_other(self):
		frappe.db.set_value(LAB, NAME, "m_max_range", 99)
		TemplateDetails().fill(LAB, NAME, "T-DETAIL")
		template = frappe.get_doc(LAB, NAME)
		self.assertEqual((template.m_min_range, template.m_max_range), (0, 99))
		self.assertFalse(template.lab_test_normal_range)
		self.assertEqual(template.lab_test_template_type, "Single")
		self.assertFalse(template.descriptive_test_templates)

	def test_a_template_without_a_row_is_left_alone(self):
		self.assertFalse(TemplateDetails().fill(LAB, NAME))

	def test_a_template_built_from_an_nhif_item_takes_the_details(self):
		new_name = "_DETAIL-NHIF"
		self.addCleanup(delete_templates, LAB, [new_name], [new_name])
		frappe.db.set_value("HMS TZ Setting", COMPANY, "nhif_customer_name", "_Test Customer")
		NHIFTemplateCreator(COMPANY).add_template(LAB, new_name, {}, "T-DETAIL")
		template = frappe.get_doc(LAB, new_name)
		self.assertEqual((template.lab_test_name, template.m_max_range), (new_name, 150.0))
		self.assertEqual(template.lab_test_template_type, "Descriptive")

	def test_the_action_reports_what_it_filled(self):
		frappe.db.set_value(LAB, {"name": ["!=", NAME]}, "disabled", 1)
		item = frappe.db.get_value(LAB, NAME, "item")
		with patch(
			"hms_tz.hms_tz.setup_records.template_details.get_coded_items", return_value={item: "T-DETAIL"}
		):
			self.assertEqual(fill_template_details(COMPANY, LAB), "1 templates filled, 0 failed")

	def test_template_screens_offer_the_action(self):
		screen = get_screen("lab_templates", COMPANY)
		self.assertEqual(screen.action_groups[0]["actions"][0]["key"], f"fill_template_details:{LAB}")
		self.assertEqual(screen.get_action(f"fill_template_details:{LAB}")["kwargs"], {"doctype": LAB})

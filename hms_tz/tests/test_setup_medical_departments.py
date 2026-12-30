import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.setup_screens.medical_department import MedicalDepartment
from hms_tz.tests.setup_template_helpers import COMPANY, column, prepare_company, upload_csv

DEPARTMENT = "_Test Setup Department"
STEP = "Medical Department"


class TestSetupMedicalDepartments(FrappeTestCase):
	def setUp(self):
		frappe.db.delete("Medical Department", {"name": ["like", f"{DEPARTMENT}%"]})
		prepare_company()
		self.screen = MedicalDepartment(COMPANY)
		self.labels = {field["fieldname"]: field["label"] for field in self.screen.fields}

	def upload(self, *rows):
		header = [self.labels["department"], self.labels["is_main"], self.labels["main_department"]]
		return upload_csv([header, *[list(row) for row in rows]], "medical_departments.csv")

	def test_saving_a_department_ticks_the_step(self):
		name = self.screen.save({"department": DEPARTMENT, "is_main": 1, "icon": "heart"})
		self.assertEqual(name, DEPARTMENT)
		self.assertEqual(frappe.db.get_value("Medical Department", name, "icon"), "heart")
		self.assertTrue(get_setup_status(COMPANY).get_step(STEP).completed)
		self.assertIn(name, [record.name for record in self.screen.get_records()["records"]])

	def test_changing_a_department_keeps_its_name(self):
		name = self.screen.save({"department": DEPARTMENT})
		self.screen.save({"department": f"{DEPARTMENT} Renamed", "is_main": 1}, name=name)
		department = frappe.get_doc("Medical Department", name)
		self.assertEqual((department.department, department.is_main), (DEPARTMENT, 1))

	def test_a_department_needs_a_name(self):
		with self.assertRaisesRegex(frappe.ValidationError, self.labels["department"]):
			self.screen.save({"department": ""})

	def test_template_holds_the_screen_fields(self):
		header = self.screen.get_exporter(file_type="CSV").get_csv_array_for_export()[0]
		for label in self.labels.values():
			column(header, label)
		self.assertNotIn("patient_care_type", self.labels)
		self.assertNotIn("Patient Care Type", header)

	def test_import_adds_departments_reports_bad_rows_and_changes_them_again(self):
		main = f"{DEPARTMENT} Main"
		child = f"{DEPARTMENT} Child"
		result = self.screen.import_file(
			self.upload((main, 1, ""), (child, 0, main), (f"{DEPARTMENT} Bad", 0, "_Test No Department"))
		)
		self.assertEqual(result["added"], 2)
		self.assertEqual([error["row"] for error in result["errors"]], [4])
		self.assertEqual(frappe.db.get_value("Medical Department", child, "main_department"), main)

		result = self.screen.import_file(self.upload((child, 1, "")))
		self.assertEqual((result["added"], result["changed"], result["errors"]), (0, 1, []))
		self.assertEqual(frappe.db.get_value("Medical Department", child, "is_main"), 1)

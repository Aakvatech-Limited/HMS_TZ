import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils.csvutils import to_csv

from hms_tz.api.setup_records import (
	download_records_template,
	get_company_records,
	get_screen_fields,
	import_company_records,
	save_company_record,
)
from hms_tz.tests import test_setup_doctors as doctors


class TestSetupBypassVitals(FrappeTestCase):
	setUp = doctors.TestSetupDoctors.setUp
	doctor_values = doctors.TestSetupDoctors.doctor_values

	def import_row(self, header, *extra):
		row = ["NID-MCT-1", "_Test Setup Doctor MCT-1", "TSD", "MCT-1", doctors.ITEM, 18000, *extra]
		file = frappe.get_doc(
			{"doctype": "File", "file_name": "bypass.csv", "content": to_csv([header, row]), "is_private": 1}
		).insert()
		result = import_company_records("doctors", doctors.COMPANY, file.file_url)
		self.assertEqual((result["changed"], result["errors"]), (1, []))

	def get_bypass_vitals(self):
		(record,) = [
			record
			for record in get_company_records("doctors", doctors.COMPANY)["records"]
			if record.tz_mct_code == "MCT-1"
		]
		return record.bypass_vitals

	def test_bypass_vitals_is_a_check_on_the_form_and_list(self):
		fields = {field["fieldname"]: field for field in get_screen_fields("doctors")["fields"]}
		self.assertEqual(fields["bypass_vitals"]["fieldtype"], "Check")
		name = save_company_record("doctors", doctors.COMPANY, self.doctor_values(bypass_vitals=1))
		self.assertEqual(self.get_bypass_vitals(), 1)
		save_company_record("doctors", doctors.COMPANY, self.doctor_values(bypass_vitals=0), name=name)
		self.assertEqual(self.get_bypass_vitals(), 0)

	def test_template_import_sets_or_keeps_bypass_vitals(self):
		save_company_record("doctors", doctors.COMPANY, self.doctor_values(bypass_vitals=1))
		download_records_template("doctors", doctors.COMPANY, samples="0", file_type="CSV")
		self.assertIn("Bypass Vitals", frappe.response["result"])
		self.import_row(doctors.HEADER)
		self.assertEqual(self.get_bypass_vitals(), 1)
		self.import_row([*doctors.HEADER, "Bypass Vitals"], "")
		self.assertEqual(self.get_bypass_vitals(), 1)
		self.import_row([*doctors.HEADER, "Bypass Vitals"], 0)
		self.assertEqual(self.get_bypass_vitals(), 0)

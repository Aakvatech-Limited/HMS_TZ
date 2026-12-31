import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.setup_status import clinic_rules
from hms_tz.hms_tz.doctype.setup_status.clinic_rules import set_clinic_rules
from hms_tz.hms_tz.doctype.setup_status.setup_runner import SETUP_RUNNER_STEPS
from hms_tz.tests.setup_template_helpers import COMPANY, get_service_unit


class FakeProgress:
	def __init__(self):
		self.added = 0

	def set_total(self, total):
		self.total = total

	def advance(self, count=1, added=0):
		self.added += added


class TestSetupClinicRules(FrappeTestCase):
	def setUp(self):
		frappe.delete_doc_if_exists("Setup Status", COMPANY)
		frappe.delete_doc_if_exists("HMS TZ Setting", COMPANY)
		self.setting = frappe.get_doc(
			{"doctype": "HMS TZ Setting", "company": COMPANY, "facility_code": "TEST"}
		).insert()
		self.pharmacy = get_service_unit(COMPANY, "_Test Rules Pharmacy")
		frappe.db.set_value("Healthcare Service Unit", self.pharmacy, "service_unit_type", "Pharmacy")
		frappe.get_doc("Healthcare Settings").update({"enable_free_follow_ups": 0, "valid_days": 0}).save()

	def run_step(self):
		progress = FakeProgress()
		return set_clinic_rules(self.setting.name, progress), progress

	def test_step_runs_before_the_workflows(self):
		self.assertEqual(SETUP_RUNNER_STEPS[-3]["key"], "clinic_rules")

	def test_clinic_values_are_set_on_existing_fields(self):
		self.run_step()
		healthcare_settings = frappe.get_doc("Healthcare Settings")
		for fieldname, value in clinic_rules.HEALTHCARE_SETTINGS_RULES.items():
			self.assertEqual(int(healthcare_settings.get(fieldname)), value, fieldname)
		setting = frappe.get_doc("HMS TZ Setting", self.setting.name)
		self.assertEqual(setting.cancel_appointment_after, 2)
		self.assertEqual(setting.allow_cash_inpatient_deposit, 0)
		self.assertEqual(setting.enable_auto_submit_of_claims, 0)
		self.assertEqual(setting.opd_cash_pharmacy, self.pharmacy)
		self.assertEqual(setting.ipd_insurance_pharmacy, self.pharmacy)

	def test_a_value_the_manager_changed_is_kept(self):
		frappe.db.set_value("HMS TZ Setting", self.setting.name, "cancel_appointment_after", 5)
		self.run_step()
		self.assertEqual(
			frappe.db.get_value("HMS TZ Setting", self.setting.name, "cancel_appointment_after"), 5
		)

	def test_a_second_run_adds_nothing(self):
		self.run_step()
		_, progress = self.run_step()
		self.assertEqual(progress.added, 0)

	def test_missing_pharmacy_is_reported_not_guessed(self):
		frappe.db.set_value("Healthcare Service Unit", self.pharmacy, "disabled", 1)
		result, _ = self.run_step()
		setting = frappe.get_doc("HMS TZ Setting", self.setting.name)
		self.assertFalse(setting.opd_cash_pharmacy)
		self.assertFalse(setting.auto_set_pharmacy_on_patient_encounter)
		self.assertIn("3 to set by hand", result)

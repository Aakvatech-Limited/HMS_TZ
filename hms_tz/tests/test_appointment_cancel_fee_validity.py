import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api.appointment import cancel_fee_validity


class TestAppointmentCancelFeeValidity(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_cancel_finds_the_fee_validity_of_the_appointment(self):
		appointment = frappe.db.get_value(
			"Patient Appointment", {}, ["name", "patient", "practitioner"], as_dict=True
		)
		if not appointment:
			self.skipTest("No Patient Appointment on this site")
		fee_validity = frappe.get_doc(
			{
				"doctype": "Fee Validity",
				"patient": appointment.patient,
				"practitioner": appointment.practitioner,
				"start_date": "2030-01-01",
				"valid_till": "2030-01-08",
				"max_visits": 1,
				"status": "Active",
				"reference_dt": "Patient Appointment",
				"reference_dn": appointment.name,
			}
		).insert(ignore_permissions=True)

		cancel_fee_validity(appointment.name)

		self.assertEqual(frappe.db.get_value("Fee Validity", fee_validity.name, "status"), "Cancelled")

	def test_appointment_without_fee_validity_is_ignored(self):
		cancel_fee_validity("_Test Appointment Without Fee Validity")

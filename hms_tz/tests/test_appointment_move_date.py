import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import date_diff

from hms_tz.api.appointment import move_fee_validity, validate_date_changeable


class TestAppointmentMoveDate(FrappeTestCase):
	def test_authorized_appointment_keeps_its_date(self):
		appointment = frappe._dict(name="_Test Move Authorized", authorization_number="AUTH-1")

		self.assertRaises(frappe.ValidationError, validate_date_changeable, appointment)

	def test_unauthorized_appointment_without_encounter_can_move(self):
		validate_date_changeable(frappe._dict(name="_Test Move Open", authorization_number=None))

	def test_appointment_with_encounter_keeps_its_date(self):
		appointment_name = frappe.db.get_value(
			"Patient Encounter", {"appointment": ["is", "set"], "docstatus": ["<", 2]}, "appointment"
		)
		if not appointment_name:
			self.skipTest("No Patient Encounter linked to an appointment on this site")

		appointment = frappe._dict(name=appointment_name, authorization_number=None)
		self.assertRaises(frappe.ValidationError, validate_date_changeable, appointment)

	def test_fee_validity_follows_the_moved_appointment(self):
		fee_validity = frappe.get_all(
			"Fee Validity",
			filters={"patient_appointment": ["is", "set"], "status": ["!=", "Cancelled"]},
			fields=["name", "patient_appointment", "start_date", "valid_till"],
			limit=1,
		)
		if not fee_validity:
			self.skipTest("No Fee Validity linked to an appointment on this site")
		fee_validity = fee_validity[0]
		valid_days = date_diff(fee_validity.valid_till, fee_validity.start_date)

		move_fee_validity(fee_validity.patient_appointment, "2030-01-10")

		moved = frappe.db.get_value(
			"Fee Validity", fee_validity.name, ["start_date", "valid_till"], as_dict=True
		)
		self.assertEqual(str(moved.start_date), "2030-01-10")
		self.assertEqual(date_diff(moved.valid_till, moved.start_date), valid_days)
		frappe.db.rollback()

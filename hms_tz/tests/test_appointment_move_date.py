import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, date_diff, nowdate

from hms_tz.api.appointment import MOVED_FROM, move_fee_validity, validate_date_changeable


def appointment(name, **values):
	return frappe._dict({"name": name, "appointment_date": nowdate(), "authorization_number": None, **values})


class TestAppointmentMoveDate(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_past_appointment_keeps_its_date(self):
		past = appointment("_Test Move Past")
		past.appointment_date = add_days(nowdate(), -1)

		self.assertRaisesRegex(frappe.ValidationError, "is in the past", validate_date_changeable, past)

	def test_paid_appointment_moves_only_once(self):
		paid = appointment("_Test Move Paid", ref_sales_invoice="_Test SINV")
		validate_date_changeable(paid)

		frappe.get_doc(
			doctype="Comment",
			comment_type="Info",
			reference_doctype="Patient Appointment",
			reference_name=paid.name,
			content=f"{MOVED_FROM} 2030-01-01 10:00:00 to 2030-01-02 10:00:00",
		).insert(ignore_permissions=True, ignore_links=True)

		self.assertRaisesRegex(frappe.ValidationError, "already moved once", validate_date_changeable, paid)
		validate_date_changeable(appointment(paid.name))

	def test_authorized_appointment_keeps_its_date(self):
		authorized = appointment("_Test Move Authorized", authorization_number="AUTH-1")

		self.assertRaises(frappe.ValidationError, validate_date_changeable, authorized)

	def test_unauthorized_appointment_without_encounter_can_move(self):
		validate_date_changeable(appointment("_Test Move Open"))

	def test_appointment_with_encounter_keeps_its_date(self):
		appointment_name = frappe.db.get_value(
			"Patient Encounter", {"appointment": ["is", "set"], "docstatus": ["<", 2]}, "appointment"
		)
		if not appointment_name:
			self.skipTest("No Patient Encounter linked to an appointment on this site")

		self.assertRaises(frappe.ValidationError, validate_date_changeable, appointment(appointment_name))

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

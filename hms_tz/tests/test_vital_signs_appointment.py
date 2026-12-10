# Copyright (c) 2026, Aakvatech and Contributors
# See license.txt
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.nhif.api import patient_appointment, vital_signs

APPOINTMENT = "_Test Vital Signs Appointment"


def check(**appointment):
	"""Run the check against an appointment with the given values."""
	values = frappe._dict(appointment)
	doc = frappe._dict(appointment=APPOINTMENT, flags=frappe._dict())
	with patch.object(vital_signs.frappe.db, "get_value", return_value=values):
		vital_signs.validate_appointment(doc)


class TestVitalSignsAppointment(FrappeTestCase):
	def test_insurance_needs_authorization_number(self):
		self.assertRaisesRegex(
			frappe.ValidationError, "Authorization Number", check, insurance_subscription="HIS-1"
		)
		check(insurance_subscription="HIS-1", authorization_number="AUTH-1")

	def test_cash_needs_invoice(self):
		self.assertRaisesRegex(frappe.ValidationError, "not invoiced", check, mode_of_payment="Cash")
		self.assertRaises(frappe.ValidationError, check, mode_of_payment="Cash", invoiced=1)
		check(mode_of_payment="Cash", invoiced=1, ref_sales_invoice="SINV-1")

	def test_free_cash_visits_need_no_sales_invoice(self):
		check(mode_of_payment="Cash", invoiced=1, follow_up=1)
		check(mode_of_payment="Cash", invoiced=1, has_no_consultation_charges=1)

	def test_insurance_rule_wins_over_mode_of_payment(self):
		check(insurance_subscription="HIS-1", authorization_number="AUTH-1", mode_of_payment="Cash")

	def test_cancelled_appointment_is_refused(self):
		self.assertRaisesRegex(frappe.ValidationError, "cancelled", check, status="Cancelled")
		self.assertRaisesRegex(
			frappe.ValidationError,
			"cancelled",
			check,
			status="Cancelled",
			insurance_subscription="HIS-1",
			authorization_number="AUTH-1",
		)

	def test_other_appointments_are_allowed(self):
		check()
		vital_signs.validate_appointment(frappe._dict(appointment=None, flags=frappe._dict()))

	def test_unsaved_appointment_values_are_used(self):
		"""During the appointment save, the database still has the old values."""
		saved = frappe._dict(insurance_subscription="HIS-1")
		unsaved = frappe._dict(insurance_subscription="HIS-1", authorization_number="AUTH-1")
		doc = frappe._dict(appointment=APPOINTMENT, flags=frappe._dict(appointment=unsaved))
		with patch.object(vital_signs.frappe.db, "get_value", return_value=saved):
			vital_signs.validate_appointment(doc)

	@patch.object(patient_appointment, "validate_has_no_consultation", new=lambda doc, method: None)
	def test_make_vital_passes_the_appointment_being_saved(self):
		appointment = frappe._dict(
			name=APPOINTMENT,
			patient="_Test Patient",
			company="_Test Company",
			invoiced=1,
			db_update=MagicMock(),
		)
		vital = MagicMock(flags=frappe._dict(), name="VS-1")
		with (
			patch.object(patient_appointment.frappe, "get_doc", return_value=vital),
			patch.object(patient_appointment.frappe, "msgprint"),
		):
			patient_appointment.make_vital(appointment, "validate")
		self.assertIs(vital.flags.appointment, appointment)
		vital.save.assert_called_once()

	def test_runs_before_insert(self):
		self.assertIn(
			"hms_tz.nhif.api.vital_signs.before_insert",
			frappe.get_hooks("doc_events")["Vital Signs"]["before_insert"],
		)

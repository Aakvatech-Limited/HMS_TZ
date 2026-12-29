# Copyright (c) 2026, Aakvatech and Contributors
# See license.txt
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api import appointment as appointment_api
from hms_tz.hms_tz.doctype.patient_appointment import patient_appointment
from hms_tz.nhif.api import patient_appointment as nhif_appointment

COMPANY = "_Test Unit Clinic"
DATE = "2026-12-29"  # a Tuesday
UNIT_COMPANIES = {"Room Here": COMPANY, "Room Elsewhere": "_Test Other Clinic", "Room Of Monday": COMPANY}


def get_cached_value(doctype, name, fieldname):
	return UNIT_COMPANIES[name]


def get_cached_doc(doctype, name):
	if doctype == "Practitioner Schedule":
		return frappe._dict(time_slots=[frappe._dict(day="Tuesday")])
	rows = [frappe._dict(service_unit=unit, schedule="All Days") for unit in ("Room Elsewhere", "Room Here")]
	return frappe._dict(practitioner_schedules=rows)


@patch.object(patient_appointment, "get_present_event", new=lambda practitioner, date: "")
@patch.object(nhif_appointment.frappe, "get_cached_value", new=get_cached_value)
@patch.object(nhif_appointment.frappe, "get_cached_doc", new=get_cached_doc)
class TestAppointmentServiceUnit(FrappeTestCase):
	def booked_unit(self, **values):
		doc = frappe._dict(company=COMPANY, appointment_date=DATE, practitioner="_Test Doctor")
		doc.update(values)
		nhif_appointment.set_service_unit(doc)
		return doc.service_unit

	def test_takes_the_scheduled_unit_of_the_company(self):
		self.assertEqual(self.booked_unit(), "Room Here")

	def test_skips_a_repeating_event_of_another_weekday(self):
		monday_event = frappe._dict(
			service_unit="Room Of Monday", repeat_this_event=1, repeat_on="Every Week", from_date="2026-12-28"
		)
		with patch.object(patient_appointment, "get_present_event", return_value=[monday_event]):
			self.assertEqual(self.booked_unit(), "Room Here")

	def test_keeps_the_unit_of_the_picked_slot(self):
		self.assertEqual(self.booked_unit(service_unit="Picked Room"), "Picked Room")

	def test_department_booking_gets_no_unit(self):
		self.assertIsNone(self.booked_unit(practitioner=None))

	def test_unit_follows_a_new_practitioner(self):
		doc = frappe._dict(name="_Test Appointment", company=COMPANY, service_unit="Old Room")
		with patch.object(appointment_api.frappe.db, "set_value") as set_value:
			appointment_api.set_service_unit_of_practitioner(doc, "_Test Doctor", DATE)
		set_value.assert_called_once()
		self.assertEqual(doc.service_unit, "Room Here")

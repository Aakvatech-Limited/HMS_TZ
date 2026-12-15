from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_datetime

from hms_tz.jubilee.api import healthcare_utils

ENABLED = "_Test Jubilee Enabled Company"
DISABLED = "_Test Jubilee Disabled Company"
AUTO_CREATE_DISABLED = "_Test Jubilee Auto Create Disabled Company"
NOW = get_datetime("2026-01-15 13:30:00")
TO_DATE = "2026-01-15 01:30:00"
TODAY = "2026-01-15"
YESTERDAY = "2026-01-14"


def make_setting(company, enable_jubilee_api, enable_auto_create_of_jubilee_claims=1):
	frappe.get_doc(
		doctype="HMS TZ Setting",
		name=company,
		company=company,
		enable_jubilee_api=enable_jubilee_api,
		enable_auto_create_of_jubilee_claims=enable_auto_create_of_jubilee_claims,
	).db_insert()


def make_appointment(
	company, insurance_company="Jubilee Insurance", appointment_datetime=f"{YESTERDAY} 09:00:00"
):
	name = frappe.generate_hash()
	frappe.get_doc(
		doctype="Patient Appointment",
		name=name,
		company=company,
		status="Closed",
		insurance_company=insurance_company,
		appointment_date=get_datetime(appointment_datetime).date(),
		appointment_datetime=appointment_datetime,
	).db_insert()
	frappe.get_doc(
		doctype="Patient Encounter",
		name=frappe.generate_hash(),
		appointment=name,
		docstatus=1,
		duplicated=0,
	).db_insert()
	return name


def make_inpatient(company, appointment, status, discharge_date=None):
	frappe.get_doc(
		doctype="Inpatient Record",
		name=frappe.generate_hash(),
		company=company,
		insurance_company="Jubilee Insurance",
		patient_appointment=appointment,
		status=status,
		discharge_date=discharge_date,
	).db_insert()


class TestAutoCreateJubileePatientClaims(FrappeTestCase):
	def setUp(self):
		frappe.db.delete("HMS TZ Setting", {"enable_jubilee_api": 1})
		make_setting(ENABLED, 1)
		make_setting(DISABLED, 0)
		make_setting(AUTO_CREATE_DISABLED, 1, enable_auto_create_of_jubilee_claims=0)

	def tearDown(self):
		frappe.db.rollback()

	def get_claimed_appointments(self, now=NOW):
		with (
			patch.object(healthcare_utils, "now_datetime", return_value=now),
			patch.object(healthcare_utils, "create_jubilee_patient_claims") as create_claims,
		):
			healthcare_utils.auto_create_jubilee_patient_claims()
		return set().union(*(call.args[0] for call in create_claims.call_args_list))

	def test_claims_only_companies_with_jubilee_api_and_auto_create_enabled(self):
		enabled_appointment = make_appointment(ENABLED)
		make_appointment(DISABLED)
		make_appointment(AUTO_CREATE_DISABLED)

		self.assertEqual(self.get_claimed_appointments(), {enabled_appointment})

	def test_matches_insurance_companies_containing_jubilee(self):
		jubilee_branch = make_appointment(ENABLED, insurance_company="The Jubilee Insurance (T) Ltd")
		make_appointment(ENABLED, insurance_company="NHIF")

		self.assertEqual(self.get_claimed_appointments(), {jubilee_branch})

	def test_skips_ongoing_and_claims_discharged_inpatients(self):
		ongoing = make_appointment(ENABLED)
		make_inpatient(ENABLED, ongoing, "Admitted")
		discharged = make_appointment(ENABLED, appointment_datetime="2025-12-20 09:00:00")
		make_inpatient(ENABLED, discharged, "Discharged", discharge_date=YESTERDAY)

		self.assertEqual(self.get_claimed_appointments(), {discharged})

	def test_claims_appointments_only_up_to_12_hours_before_now(self):
		at_to_date = make_appointment(ENABLED, appointment_datetime=TO_DATE)
		make_appointment(ENABLED, appointment_datetime=f"{TODAY} 01:31:00")

		self.assertEqual(self.get_claimed_appointments(), {at_to_date})

	def test_claims_previous_month_appointments_after_month_change(self):
		last_month = make_appointment(ENABLED, appointment_datetime="2026-01-31 14:00:00")
		make_appointment(ENABLED, appointment_datetime="2025-12-31 14:00:00")

		self.assertEqual(self.get_claimed_appointments(get_datetime("2026-02-02 13:30:00")), {last_month})

	def test_claims_inpatients_discharged_up_to_to_date_day(self):
		on_to_date_day = make_appointment(ENABLED, appointment_datetime="2026-01-05 09:00:00")
		make_inpatient(ENABLED, on_to_date_day, "Discharged", discharge_date=TODAY)
		after_to_date_day = make_appointment(ENABLED, appointment_datetime="2026-01-06 09:00:00")
		make_inpatient(ENABLED, after_to_date_day, "Discharged", discharge_date="2026-01-16")

		self.assertEqual(self.get_claimed_appointments(get_datetime("2026-01-16 01:30:00")), {on_to_date_day})

	def test_enqueue_skips_when_previous_run_is_still_queued(self):
		with patch.object(healthcare_utils.frappe, "enqueue") as enqueue:
			healthcare_utils.enqueue_auto_create_jubilee_patient_claims()

		self.assertEqual(enqueue.call_args.kwargs["job_id"], "auto_create_jubilee_patient_claims")
		self.assertTrue(enqueue.call_args.kwargs["deduplicate"])

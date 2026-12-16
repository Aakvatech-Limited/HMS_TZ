from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api import appointment as appointment_api
from hms_tz.api import practitioner as practitioner_api
from hms_tz.nhif.api import patient_appointment as nhif_appointment
from hms_tz.nhif.api import patient_encounter as nhif_encounter
from hms_tz.patches.custom_fields import add_icon_to_medical_department as department_icons

COMPANY = "_Test Department Clinic"
GP = "General Practitioner (GP)"
SPECIALIST = "Specialist"
VISIT_TYPE = frappe._dict(
	gp_followup_item="GP Followup",
	gp_fasttrack_item="GP Fasttrack",
	specialist_followup_item="Specialist Followup",
	specialist_fasttrack_item="Specialist Fasttrack",
	super_specialist_followup_item="Super Specialist Followup",
	super_specialist_fasttrack_item="Super Specialist Fasttrack",
)


def doctor(department, op_item):
	return frappe._dict(department=department, op_consulting_charge_item=op_item)


def appointment(department="General", billing_item=GP):
	return frappe._dict(department=department, billing_item=billing_item, appointment_type="Follow Up")


class TestLevelVisitTypeItems(FrappeTestCase):
	def test_items_follow_the_level_in_the_consulting_item(self):
		self.assertEqual(
			nhif_appointment.get_level_visit_type_items(VISIT_TYPE, GP), ("GP Followup", "GP Fasttrack")
		)

	def test_super_specialist_is_not_read_as_specialist(self):
		self.assertEqual(
			nhif_appointment.get_level_visit_type_items(VISIT_TYPE, "Super Specialist"),
			("Super Specialist Followup", "Super Specialist Fasttrack"),
		)

	def test_item_without_a_level_has_no_visit_type_items(self):
		self.assertEqual(
			nhif_appointment.get_level_visit_type_items(VISIT_TYPE, "Physiotherapy Consultation"),
			(None, None),
		)


@patch.object(nhif_appointment, "get_visit_type_details", new=lambda appointment_type: VISIT_TYPE)
class TestPractitionerForAppointment(FrappeTestCase):
	def level_items(self, consulting_item, appointment_type="Follow Up"):
		with patch.object(nhif_appointment.frappe.db, "get_value", return_value=consulting_item):
			return nhif_appointment.get_practitioner_level_items("_Test Doctor", appointment_type)

	def test_level_covers_op_item_and_its_visit_type_items(self):
		self.assertEqual(self.level_items(GP), {GP, "GP Followup", "GP Fasttrack"})

	def test_level_without_visit_type_is_op_item_only(self):
		self.assertEqual(self.level_items(GP, appointment_type=None), {GP})

	def validate(self, doctor_department, level_items, booked=None):
		with (
			patch.object(nhif_appointment.frappe.db, "get_value", return_value=doctor_department),
			patch.object(nhif_appointment, "get_practitioner_level_items", return_value=level_items),
		):
			nhif_appointment.validate_practitioner_for_appointment("_Test Doctor", booked or appointment())

	def test_practitioner_of_another_department_is_refused(self):
		with self.assertRaisesRegex(frappe.ValidationError, "is not in this department"):
			self.validate("Cardiology", {GP})

	def test_practitioner_of_another_level_is_refused(self):
		with self.assertRaisesRegex(frappe.ValidationError, "is not of this level"):
			self.validate("General", {SPECIALIST})

	def test_practitioner_of_the_department_and_level_passes(self):
		self.validate("General", {GP, "GP Followup"}, appointment(billing_item="GP Followup"))


class TestFirstEncounterOnly(FrappeTestCase):
	def test_follow_up_encounter_is_not_checked(self):
		encounter = frappe._dict(appointment="_Test Appointment", encounter_type="Ongoing")
		self.assertIsNone(nhif_encounter.get_department_appointment(encounter))

	def test_encounter_without_appointment_is_not_checked(self):
		encounter = frappe._dict(appointment=None, encounter_type="Initial")
		self.assertIsNone(nhif_encounter.get_department_appointment(encounter))


class TestAppointmentPractitionerRule(FrappeTestCase):
	def check(self, by_department, **values):
		with patch.object(nhif_appointment, "is_booking_by_department", return_value=by_department):
			nhif_appointment.validate_practitioner_or_department(
				frappe._dict(company=COMPANY, **values), None
			)

	def test_practitioner_is_required_when_not_booking_by_department(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Healthcare Practitioner is required"):
			self.check(False)

	def test_department_booking_needs_the_department(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Medical Department is required"):
			self.check(True)

	def test_department_booking_needs_no_practitioner(self):
		self.check(True, department="General")


@patch.object(
	practitioner_api,
	"get_practitioners",
	new=lambda company, status="Active": [
		doctor("General", SPECIALIST),
		doctor("General", GP),
		doctor("Cardiology", "Super Specialist"),
		doctor(None, GP),
		doctor("Dental", None),
	],
)
class TestDepartmentBooking(FrappeTestCase):
	def test_columns_are_departments_of_doctors_with_their_levels(self):
		data = practitioner_api.get_department_list(COMPANY, "2026-12-16")
		self.assertTrue(data["by_department"])
		self.assertEqual(
			[(column["name"], column["levels"], column["is_available"]) for column in data["practitioners"]],
			[
				("Cardiology", ["Super Specialist"], True),
				("Dental", [], False),
				("General", [GP, SPECIALIST], True),
			],
		)

	def test_levels_are_those_of_the_department(self):
		self.assertEqual(appointment_api.get_department_levels(COMPANY, "Cardiology"), ["Super Specialist"])

	def charge_item(self, level, department="General", by_department=True):
		with patch.object(appointment_api, "is_booking_by_department", return_value=by_department):
			return appointment_api.get_booking_charge_item(COMPANY, "Normal Visit", None, level, department)

	def test_level_of_the_department_is_the_billing_item(self):
		self.assertEqual(self.charge_item(GP), GP)

	def test_level_of_another_department_is_refused(self):
		with self.assertRaisesRegex(frappe.ValidationError, "is not a practitioner level of department"):
			self.charge_item("Super Specialist")

	def test_no_practitioner_is_refused_when_not_booking_by_department(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Healthcare Practitioner is required"):
			self.charge_item(GP, by_department=False)


class TestMedicalDepartmentIcons(FrappeTestCase):
	def test_icon_follows_the_department_name(self):
		self.assertEqual(department_icons.get_icon_for_name("Accident And Emergency Care"), "ambulance")
		self.assertEqual(department_icons.get_icon_for_name("Optometrist"), "glasses")
		self.assertEqual(department_icons.get_icon_for_name("Ent"), "ear")

	def test_short_names_match_whole_words_only(self):
		self.assertIsNone(department_icons.get_icon_for_name("Internal Medicine"))

	def test_every_matched_icon_is_an_option(self):
		icons = set(department_icons.get_icons())
		matched = {icon for _fragment, icon in department_icons.NAME_ICONS} | set(
			department_icons.WORD_ICONS.values()
		)
		self.assertLessEqual(matched | {"stethoscope"}, icons)


class TestVitalSignsSync(FrappeTestCase):
	def test_sync_writes_practitioner_to_vital_signs(self):
		vital_signs = frappe.get_doc(
			{
				"doctype": "Vital Signs",
				"patient": frappe.get_all("Patient", limit=1, pluck="name")[0],
				"appointment": "_Test Department Appointment",
				"signs_date": frappe.utils.nowdate(),
			}
		)
		vital_signs.flags.ignore_links = True
		vital_signs.flags.ignore_mandatory = True
		vital_signs.flags.ignore_validate = True
		vital_signs.db_insert()

		nhif_appointment.update_appointment_vital_signs(
			"_Test Department Appointment",
			{"practitioner_name": "Dr Test", "department": "Cardiology"},
		)

		self.assertEqual(
			frappe.db.get_value(
				"Vital Signs", vital_signs.name, ["healthcare_practitioner", "medical_department"]
			),
			("Dr Test", "Cardiology"),
		)

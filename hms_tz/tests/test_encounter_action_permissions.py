import json

import frappe
from frappe.permissions import add_permission, update_permission_property
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.patient_encounter.patient_encounter import create_patient_referral
from hms_tz.nhif.api import patient_encounter
from hms_tz.nhif.doctype.nhif_stg.nhif_stg import get_stg_rows
from hms_tz.nhif.nhif_api.healthcare_practitioner import get_nhif_practitioner_login_status
from hms_tz.tests.utils import insert

OUTSIDER = "_test_encounter_outsider@example.com"
DOCTOR = "_test_encounter_doctor@example.com"
IT_USER = "_test_encounter_it@example.com"
ENCOUNTER = "_Test Encounter Action Permissions"
PRACTITIONER = "_Test Encounter Action Practitioner"
TEMPLATE_DOCTYPES = (
	"Medication",
	"Lab Test Template",
	"Radiology Examination Template",
	"Clinical Procedure Template",
	"Therapy Type",
	"Therapy Plan Template",
)


def insert_user(email, role):
	insert("User", email, email=email, first_name=email.split("@")[0], enabled=1, user_type="System User")
	insert(
		"Has Role", f"{email}-{role}", parent=email, parenttype="User", parentfield="roles", idx=1, role=role
	)
	frappe.clear_cache(user=email)


class TestEncounterActionPermissions(FrappeTestCase):
	def setUp(self):
		insert_user(OUTSIDER, "Accounts User")
		insert("Patient Encounter", ENCOUNTER, docstatus=1, encounter_type="Ongoing", patient="_Test Patient")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_cache(user=OUTSIDER)
		frappe.clear_cache(user=DOCTOR)
		frappe.clear_cache(user=IT_USER)

	def test_user_without_encounter_access_cannot_act_on_it(self):
		frappe.set_user(OUTSIDER)
		encounter_json = json.dumps({"doctype": "Patient Encounter", "name": ENCOUNTER})
		referral_args = json.dumps({"patient": "_Test Patient", "patient_encounter": ENCOUNTER})

		for action in (
			lambda: patient_encounter.duplicate_encounter(ENCOUNTER),
			lambda: patient_encounter.finalized_encounter(ENCOUNTER),
			lambda: patient_encounter.undo_finalized_encounter(ENCOUNTER),
			lambda: patient_encounter.get_encounter_cost_estimate(encounter_json),
			lambda: create_patient_referral(referral_args),
		):
			with self.assertRaises(frappe.PermissionError):
				action()

		self.assertEqual(frappe.db.get_value("Patient Encounter", ENCOUNTER, "encounter_type"), "Ongoing")

	def test_claims_finalize_without_the_user_check(self):
		insert("Patient", "_Test Encounter Action Patient", first_name="Action", sex="Female")
		frappe.db.set_value("Patient Encounter", ENCOUNTER, "patient", "_Test Encounter Action Patient")
		frappe.set_user(OUTSIDER)

		frappe.flags.finalize_from_claim = True
		try:
			patient_encounter.finalized_encounter(ENCOUNTER)
		finally:
			frappe.flags.finalize_from_claim = False

		self.assertEqual(
			frappe.db.get_value("Patient Encounter", ENCOUNTER, ["encounter_type", "finalized"]),
			("Final", 1),
		)

	def test_undo_final_needs_write_not_submit(self):
		role = "_Test Encounter Undo Final"
		insert("Role", role, role_name=role, desk_access=1)
		add_permission("Patient Encounter", role)
		update_permission_property("Patient Encounter", role, 0, "write", 1)
		insert_user(IT_USER, role)
		frappe.db.set_value("Patient Encounter", ENCOUNTER, {"encounter_type": "Final", "finalized": 1})
		frappe.set_user(IT_USER)

		self.assertFalse(frappe.has_permission("Patient Encounter", "submit", ENCOUNTER))
		patient_encounter.undo_finalized_encounter(ENCOUNTER)

		self.assertEqual(
			frappe.db.get_value("Patient Encounter", ENCOUNTER, ["encounter_type", "finalized"]),
			("Ongoing", 0),
		)
		self.assertTrue(
			frappe.db.exists(
				"Comment",
				{
					"reference_doctype": "Patient Encounter",
					"reference_name": ENCOUNTER,
					"comment_type": "Info",
					"comment_email": IT_USER,
					"content": ["like", "Undid Set as Final%"],
				},
			)
		)

	def test_duplicate_names_the_missing_create_permission(self):
		role = "_Test Encounter Read Only"
		insert("Role", role, role_name=role, desk_access=1)
		add_permission("Patient Encounter", role)
		insert_user(IT_USER, role)
		frappe.set_user(IT_USER)

		with self.assertRaisesRegex(frappe.PermissionError, "need Create permission on Patient Encounter"):
			patient_encounter.duplicate_encounter(ENCOUNTER)

	def test_referral_needs_its_encounter(self):
		with self.assertRaisesRegex(frappe.ValidationError, "needs the patient encounter"):
			create_patient_referral(json.dumps({"patient": "_Test Patient"}))

	def test_nhif_status_names_the_missing_company(self):
		insert_user(DOCTOR, "Physician")
		insert("Healthcare Practitioner", PRACTITIONER, first_name="Action", user_id=DOCTOR, status="Active")
		frappe.clear_cache()
		frappe.set_user(DOCTOR)

		with self.assertRaisesRegex(frappe.ValidationError, "Set the company on Healthcare Practitioner"):
			get_nhif_practitioner_login_status()

	def test_nhif_status_names_the_missing_setting(self):
		insert_user(DOCTOR, "Physician")
		insert(
			"Healthcare Practitioner",
			PRACTITIONER,
			first_name="Action",
			user_id=DOCTOR,
			status="Active",
			hms_tz_company="_Test Company Without HMS TZ Setting",
		)
		frappe.clear_cache()
		frappe.set_user(DOCTOR)

		with self.assertRaisesRegex(frappe.ValidationError, "Create the HMS TZ Setting"):
			get_nhif_practitioner_login_status()

	def test_stg_rows_carry_name_and_item_code(self):
		insert(
			"NHIF STG",
			"_Test STG Row",
			code_value="_Test STG Code",
			code="T01",
			stg_type="Investigation",
			service_type="Lab Test Template",
			service_name="_Test STG Lab",
			item_code="_Test STG Item",
			disabled=0,
		)

		rows = get_stg_rows({"_Test STG Code": frappe._dict(definition="Test")})

		self.assertEqual(
			[(row.name, row.code, row.item_code, row.definition) for row in rows],
			[("_Test STG Row", "T01", "_Test STG Item", "Test")],
		)

	def test_templates_have_is_not_available_inhouse(self):
		for doctype in TEMPLATE_DOCTYPES:
			self.assertTrue(frappe.get_meta(doctype).has_field("is_not_available_inhouse"), doctype)

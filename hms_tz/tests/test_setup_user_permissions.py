import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils.csvutils import to_csv

from hms_tz.api.setup_records import (
	assign_service_unit,
	download_records_template,
	get_company_records,
	get_record_child_rows,
	get_screen_fields,
	import_company_records,
	run_screen_action,
	save_company_record,
)
from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.setup_screens.user_permission import search_applicable_doctypes

SCREEN = "user_permissions"
COMPANY = "_Test Company"
STAFF = "_test_setup_permission@example.com"


class TestSetupUserPermissions(FrappeTestCase):
	def setUp(self):
		frappe.db.delete("User Permission", {"user": STAFF})
		frappe.delete_doc_if_exists("User", STAFF, force=1)
		frappe.delete_doc_if_exists("Setup Status", COMPANY)
		frappe.delete_doc_if_exists("HMS TZ Setting", COMPANY)
		frappe.get_doc({"doctype": "HMS TZ Setting", "company": COMPANY, "facility_code": "TEST"}).insert()
		frappe.get_doc(
			{"doctype": "User", "email": STAFF, "first_name": "Test", "send_welcome_email": 0}
		).insert().add_roles("Accounts User")
		get_company_records(SCREEN, COMPANY)

	def tearDown(self):
		frappe.set_user("Administrator")

	def values(self, **values):
		return {
			"user": STAFF,
			"allow": "Company",
			"for_value": COMPANY,
			"apply_to_all_doctypes": 1,
			**values,
		}

	def save(self, values, name=None):
		return save_company_record(SCREEN, COMPANY, frappe.as_json(values), name=name)

	def upload(self, *rows):
		fields = get_screen_fields(SCREEN)["fields"]
		labels = {field["fieldname"]: field["label"] for field in fields}
		fieldnames = ("user", "allow", "for_value", "is_default", "apply_to_all_doctypes")
		content = to_csv([[labels[fieldname] for fieldname in fieldnames], *[list(row) for row in rows]])
		file = frappe.get_doc(
			{"doctype": "File", "file_name": "permissions.csv", "content": content, "is_private": 1}
		)
		return file.insert().file_url

	def count(self):
		return frappe.db.count("User Permission", {"user": STAFF})

	def test_a_user_without_the_permission_is_refused_on_every_route(self):
		name = self.save(self.values())
		file_url = self.upload((STAFF, "Company", "_Test Company 1", 0, 1))
		frappe.set_user(STAFF)
		routes = {
			"fields": lambda: get_screen_fields(SCREEN),
			"list": lambda: get_company_records(SCREEN, COMPANY),
			"add": lambda: self.save(self.values(for_value="_Test Company 1")),
			"change": lambda: self.save({"for_value": "_Test Company 1"}, name=name),
			"download": lambda: download_records_template(SCREEN, COMPANY, samples="all"),
			"import": lambda: import_company_records(SCREEN, COMPANY, file_url),
			"child rows": lambda: get_record_child_rows(SCREEN, COMPANY, name),
		}
		for route, call in routes.items():
			with self.subTest(route=route):
				self.assertRaises(frappe.PermissionError, call)
		for call in (
			lambda: assign_service_unit(SCREEN, COMPANY, "Any"),
			lambda: run_screen_action(SCREEN, COMPANY, "any"),
		):
			self.assertRaises((frappe.PermissionError, frappe.ValidationError), call)
		self.assertEqual(self.count(), 1)
		self.assertEqual(frappe.db.get_value("User Permission", name, "for_value"), COMPANY)

	def test_adding_and_changing_a_permission_ticks_the_step(self):
		name = self.save(self.values())
		self.assertTrue(get_setup_status(COMPANY).get_step("User Permission").completed)
		self.save(self.values(is_default=1, apply_to_all_doctypes=0, applicable_for="Account"), name=name)
		permission = frappe.get_doc("User Permission", name)
		self.assertEqual((permission.is_default, permission.applicable_for), (1, "Account"))
		records = get_company_records(SCREEN, COMPANY)["records"]
		self.assertIn(name, [record.name for record in records])

	def test_the_value_must_exist_and_applicable_for_is_needed(self):
		with self.assertRaises(frappe.ValidationError):
			self.save(self.values(for_value="_No Such Company"))
		with self.assertRaisesRegex(frappe.ValidationError, "Applicable For"):
			self.save(self.values(apply_to_all_doctypes=0))

	def test_applicable_for_only_takes_linked_doctypes(self):
		offered = [row["value"] for row in search_applicable_doctypes(filters={"allow": "Company"})]
		self.assertTrue(offered)
		self.assertEqual(search_applicable_doctypes(filters={}), [])
		with self.assertRaisesRegex(frappe.ValidationError, "is not linked to Company"):
			self.save(self.values(apply_to_all_doctypes=0, applicable_for="Language"))

	def test_import_adds_then_changes_the_same_permission(self):
		result = import_company_records(SCREEN, COMPANY, self.upload((STAFF, "Company", COMPANY, 0, 1)))
		self.assertEqual((result["added"], result["errors"]), (1, []))
		result = import_company_records(SCREEN, COMPANY, self.upload((STAFF, "Company", COMPANY, 1, 1)))
		self.assertEqual((result["added"], result["changed"], result["errors"]), (0, 1, []))
		self.assertEqual(self.count(), 1)
		self.assertEqual(frappe.db.get_value("User Permission", {"user": STAFF}, "is_default"), 1)

	def test_template_lists_the_permissions(self):
		self.save(self.values())
		download_records_template(SCREEN, COMPANY, samples="all", file_type="CSV")
		self.assertIn(STAFF, frappe.response["result"])

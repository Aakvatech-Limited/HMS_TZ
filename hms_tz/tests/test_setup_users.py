import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils.csvutils import to_csv
from frappe.utils.password import check_password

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

SCREEN = "users"
COMPANY = "_Test Company"
STAFF = "_test_setup_staff@example.com"
DESK = "_test_setup_desk@example.com"
MANAGER = "_test_setup_user_manager@example.com"
WEBSITE = "_test_setup_website@example.com"
MANAGER_ROLE = "_Test Setup User Manager"
PASSWORD = "Xq7#rtuv-9fLm-2026"


def make_user(email, *roles):
	user = frappe.get_doc({"doctype": "User", "email": email, "first_name": "Test", "send_welcome_email": 0})
	user.roles = []
	for role in roles:
		user.append("roles", {"role": role})
	return user.insert()


def make_user_manager():
	"""A user who may create and change users, but not their roles (permission level 1)."""
	if not frappe.db.exists("Role", MANAGER_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": MANAGER_ROLE, "desk_access": 1}).insert()
	frappe.permissions.add_permission("User", MANAGER_ROLE, 0)
	for permission in ("write", "create"):
		frappe.permissions.update_permission_property("User", MANAGER_ROLE, 0, permission, 1)
	frappe.permissions.add_permission("HMS TZ Setting", MANAGER_ROLE, 0)
	make_user(MANAGER, MANAGER_ROLE)


class TestSetupUsers(FrappeTestCase):
	def setUp(self):
		for email in (STAFF, DESK, MANAGER, WEBSITE):
			frappe.delete_doc_if_exists("User", email, force=1)
		frappe.delete_doc_if_exists("Setup Status", COMPANY)
		frappe.delete_doc_if_exists("HMS TZ Setting", COMPANY)
		frappe.get_doc({"doctype": "HMS TZ Setting", "company": COMPANY, "facility_code": "TEST"}).insert()
		frappe.flags.mute_emails = True
		get_company_records(SCREEN, COMPANY)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.flags.mute_emails = False
		frappe.clear_cache(doctype="User")
		frappe.clear_cache(doctype="HMS TZ Setting")

	def values(self, **values):
		return {
			"email": STAFF,
			"first_name": "Setup",
			"send_welcome_email": 0,
			"new_password": PASSWORD,
			"role_profile": "",
			"role_names": "Accounts User",
			**values,
		}

	def save(self, values, name=None):
		return save_company_record(SCREEN, COMPANY, frappe.as_json(values), name=name)

	def listed(self):
		return {record.name: record for record in get_company_records(SCREEN, COMPANY)["records"]}

	def roles(self, email=STAFF):
		return set(frappe.get_all("Has Role", {"parent": email, "parenttype": "User"}, pluck="role"))

	def upload(self, content):
		file = frappe.get_doc(
			{"doctype": "File", "file_name": "users.csv", "content": content, "is_private": 1}
		)
		return file.insert(ignore_permissions=True).file_url

	def template(self, *rows):
		labels = ["Email", "First Name", "Send Welcome Email", "Role (Roles Assigned)"]
		return self.upload(to_csv([labels, *[list(row) for row in rows]]))

	def assert_every_route_is_refused(self):
		file_url = self.template((STAFF, "Setup", 0, "System Manager"))
		routes = {
			"fields": lambda: get_screen_fields(SCREEN),
			"list": lambda: get_company_records(SCREEN, COMPANY),
			"add": lambda: self.save(self.values(role_names="System Manager")),
			"change": lambda: self.save({"first_name": "Changed"}, name=frappe.session.user),
			"download": lambda: download_records_template(SCREEN, COMPANY, samples="all"),
			"import": lambda: import_company_records(SCREEN, COMPANY, file_url),
			"assign": lambda: assign_service_unit(SCREEN, COMPANY, "Any"),
			"action": lambda: run_screen_action(SCREEN, COMPANY, "any"),
			"child rows": lambda: get_record_child_rows(SCREEN, COMPANY, "Administrator"),
		}
		for route, call in routes.items():
			with (
				self.subTest(route=route),
				self.assertRaises((frappe.PermissionError, frappe.ValidationError)) as refused,
			):
				call()
			if route not in ("assign", "action"):
				self.assertIsInstance(refused.exception, frappe.PermissionError, route)

	def test_a_desk_user_is_refused_on_every_route(self):
		# A desk user can read their own User through a share, which must not open the screen.
		make_user(DESK, "Accounts User")
		frappe.set_user(DESK)
		self.assertTrue(frappe.has_permission("User", "read"))
		self.assert_every_route_is_refused()
		self.assertFalse(frappe.db.exists("User", STAFF))
		self.assertNotIn("System Manager", self.roles(DESK))

	def test_a_guest_is_refused_on_every_route(self):
		frappe.set_user("Guest")
		for call in (
			lambda: get_screen_fields(SCREEN),
			lambda: get_company_records(SCREEN, COMPANY),
			lambda: self.save(self.values()),
		):
			self.assertRaises(frappe.PermissionError, call)

	def test_adding_a_user_gives_login_and_roles_and_ticks_the_step(self):
		name = self.save(self.values(role_names="Accounts User, Sales User"))
		self.assertEqual(self.roles(), {"Accounts User", "Sales User"})
		self.assertEqual(check_password(STAFF, PASSWORD), STAFF)
		record = self.listed()[name]
		self.assertEqual(record.role_names, "Accounts User, Sales User")
		self.assertNotIn("new_password", record)
		self.assertTrue(get_setup_status(COMPANY).get_step("User").completed)

	def test_a_role_profile_gives_its_roles(self):
		self.save(self.values(role_profile="Accounts", role_names=""))
		self.assertIn("Accounts User", self.roles())
		self.assertEqual(self.listed()[STAFF].role_profile, "Accounts")
		with self.assertRaisesRegex(frappe.ValidationError, "not both"):
			self.save({"role_names": "System Manager"}, name=STAFF)
		self.save({"role_profile": "", "role_names": "Sales User"}, name=STAFF)
		self.assertEqual(self.roles(), {"Sales User"})

	def test_a_new_user_needs_a_way_in_and_a_desk_role(self):
		with self.assertRaisesRegex(frappe.ValidationError, "password"):
			self.save(self.values(new_password=""))
		with self.assertRaisesRegex(frappe.ValidationError, "desk access"):
			self.save(self.values(role_names=""))
		with self.assertRaisesRegex(frappe.ValidationError, "cannot be given"):
			self.save(self.values(role_names="Administrator"))

	def test_website_and_standard_users_are_neither_listed_nor_changed(self):
		make_user(WEBSITE)
		listed = self.listed()
		self.assertFalse({WEBSITE, "Administrator", "Guest"} & set(listed))
		for name in (WEBSITE, "Guest", "Administrator"):
			with self.subTest(name=name), self.assertRaisesRegex(frappe.ValidationError, "not a staff"):
				self.save({"first_name": "Changed", "role_names": "System Manager"}, name=name)

	def test_a_manager_without_the_role_permission_level_cannot_touch_roles(self):
		make_user(STAFF, "Accounts User")
		make_user_manager()
		frappe.set_user(MANAGER)
		self.assertNotIn("role_names", [field["fieldname"] for field in get_screen_fields(SCREEN)["fields"]])
		self.assertNotIn("role_names", self.listed()[STAFF])
		self.save({"first_name": "Renamed", "role_names": "System Manager"}, name=STAFF)
		self.save({"first_name": "Self", "role_names": "System Manager"}, name=MANAGER)
		self.assertEqual(self.roles(), {"Accounts User"})
		self.assertEqual(self.roles(MANAGER), {MANAGER_ROLE})

	def test_import_adds_and_changes_users_and_reports_bad_rows(self):
		# A template holds no password, so importing new users needs the welcome email.
		self.addCleanup(frappe.conf.pop, "mail_server", None)
		frappe.conf.mail_server = "smtp.example.com"
		make_user(WEBSITE)
		rows = [(STAFF, "Imported", 1, "Accounts User"), (WEBSITE, "Web", 0, "System Manager")]
		result = import_company_records(SCREEN, COMPANY, self.template(*rows))
		self.assertEqual((result["added"], [error["row"] for error in result["errors"]]), (1, [3]))
		self.assertEqual(self.roles(), {"Accounts User"})
		self.assertEqual(self.roles(WEBSITE), set())
		result = import_company_records(SCREEN, COMPANY, self.template((STAFF, "Changed", 0, "Sales User")))
		self.assertEqual((result["changed"], result["errors"]), (1, []))
		self.assertEqual(self.roles(), {"Sales User"})

	def test_template_holds_roles_and_never_a_password(self):
		make_user(STAFF, "Accounts User")
		make_user(WEBSITE)
		download_records_template(SCREEN, COMPANY, samples="all", file_type="CSV")
		content = frappe.response["result"]
		self.assertIn("Role (Roles Assigned)", content)
		self.assertNotIn("Password", content)
		self.assertIn(STAFF, content)
		self.assertNotIn(WEBSITE, content)

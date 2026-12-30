import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils.csvutils import to_csv
from frappe.utils.password import check_password

from hms_tz.api.setup_records import (
	download_records_template,
	get_company_records,
	get_screen_fields,
	import_company_records,
	save_company_record,
)
from hms_tz.tests.test_setup_doctors import COMPANY, DOCTOR, TestSetupDoctors

LOGIN = "_test_doctor_login@example.com"
DESK = "_test_doctor_login_desk@example.com"
PASSWORD = "Xq7#rtuv-9fLm-2026"


class TestSetupUserLogins(FrappeTestCase):
	def setUp(self):
		for email in (LOGIN, DESK):
			frappe.delete_doc_if_exists("User", email, force=1)
		frappe.db.set_value("Email Account", {"default_outgoing": 1}, "default_outgoing", 0)
		self.addCleanup(frappe.set_user, "Administrator")
		self.addCleanup(self.set_email_account, False)
		self.set_email_account(False)
		TestSetupDoctors.setUp(self)

	def set_email_account(self, is_available):
		if is_available:
			frappe.conf.mail_server = "smtp.example.com"
		else:
			frappe.conf.pop("mail_server", None)

	def save(self, name=None, **values):
		values = TestSetupDoctors.doctor_values(self, mobile_phone="0700000123", **values)
		return save_company_record("doctors", COMPANY, frappe.as_json(values), name=name)

	def user_id(self, name):
		return frappe.db.get_value("Healthcare Practitioner", name, "user_id")

	def fieldnames(self, screen):
		return {field["fieldname"] for field in get_screen_fields(screen)["fields"]}

	def test_password_fields_show_only_without_an_email_account(self):
		self.assertTrue({"login_email", "login_password"} <= self.fieldnames("doctors"))
		self.assertIn("new_password", self.fieldnames("users"))
		self.set_email_account(True)
		self.assertIn("login_email", self.fieldnames("doctors"))
		self.assertNotIn("login_password", self.fieldnames("doctors"))
		self.assertNotIn("new_password", self.fieldnames("users"))
		self.assertNotIn("send_welcome_email", self.fieldnames("users"))

	def test_without_email_a_password_is_required_and_set(self):
		with self.assertRaisesRegex(frappe.ValidationError, "password"):
			self.save(login_email=LOGIN)
		frappe.db.delete("Healthcare Practitioner", {"first_name": ["like", f"{DOCTOR}%"]})
		name = self.save(login_email=LOGIN.upper(), login_password=PASSWORD)
		self.assertEqual(self.user_id(name), LOGIN)
		user = frappe.get_doc("User", LOGIN)
		self.assertEqual((user.user_type, user.mobile_no), ("System User", "0700000123"))
		self.assertEqual(user.send_welcome_email, 0)
		self.assertIn("Physician", [row.role for row in user.roles])
		self.assertEqual(check_password(LOGIN, PASSWORD), LOGIN)
		record = get_company_records("doctors", COMPANY)["records"][0]
		self.assertEqual(record.user_id, LOGIN)
		self.assertNotIn("login_password", record)

	def test_with_email_the_welcome_email_is_sent_and_no_password_taken(self):
		self.set_email_account(True)
		with self.assertRaisesRegex(frappe.ValidationError, "Passwords are not set"):
			self.save(login_email=LOGIN, login_password=PASSWORD)
		frappe.db.delete("Healthcare Practitioner", {"first_name": ["like", f"{DOCTOR}%"]})
		name = self.save(login_email=LOGIN)
		self.assertEqual(self.user_id(name), LOGIN)
		self.assertEqual(frappe.db.get_value("User", LOGIN, "send_welcome_email"), 1)

	def test_a_linked_practitioner_creates_nothing_again(self):
		name = self.save(login_email=LOGIN, login_password=PASSWORD)
		self.save(name=name, login_email=DESK, login_password=PASSWORD)
		self.assertEqual(self.user_id(name), LOGIN)
		self.assertFalse(frappe.db.exists("User", DESK))

	def test_an_existing_staff_user_is_linked_unchanged(self):
		user = frappe.get_doc({"doctype": "User", "email": LOGIN, "first_name": "Kept"})
		user.send_welcome_email = 0
		user.append("roles", {"role": "Accounts User"})
		user.insert()
		name = self.save(login_email=LOGIN)
		user = frappe.get_doc("User", LOGIN)
		self.assertEqual(self.user_id(name), LOGIN)
		self.assertEqual((user.first_name, [row.role for row in user.roles]), ("Kept", ["Accounts User"]))

	def test_a_caller_who_may_not_create_users_sees_no_fields_and_is_refused(self):
		frappe.get_doc(
			{"doctype": "User", "email": DESK, "first_name": "Desk", "send_welcome_email": 0}
		).insert().add_roles("Nursing User")
		frappe.set_user(DESK)
		self.assertFalse({"user_id", "login_email", "login_password"} & self.fieldnames("doctors"))
		with self.assertRaises(frappe.PermissionError):
			self.save(login_email=LOGIN, login_password=PASSWORD)
		self.assertFalse(frappe.db.exists("User", LOGIN))
		self.assertFalse(frappe.db.exists("Healthcare Practitioner", {"tz_mct_code": "MCT-1"}))

	def test_import_and_template_leave_logins_out(self):
		self.save(login_email=LOGIN, login_password=PASSWORD)
		download_records_template("doctors", COMPANY, samples="all", file_type="CSV")
		self.assertNotIn("Login", frappe.response["result"])
		self.assertNotIn(LOGIN, frappe.response["result"])

	def test_user_import_without_email_refuses_new_users_without_a_password(self):
		content = to_csv([["Email", "First Name", "Role (Roles Assigned)"], [LOGIN, "A", "Accounts User"]])
		file = frappe.get_doc(
			{"doctype": "File", "file_name": "logins.csv", "content": content, "is_private": 1}
		).insert()
		result = import_company_records("users", COMPANY, file.file_url)
		self.assertEqual((result["added"], len(result["errors"])), (0, 1))
		self.set_email_account(True)
		self.assertEqual(import_company_records("users", COMPANY, file.file_url)["added"], 1)

import base64
import socketserver
import threading
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api.setup_records import (
	download_records_template,
	get_company_records,
	get_screen_fields,
	import_company_records,
	save_company_record,
)
from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.tests.setup_template_helpers import COMPANY, prepare_company, upload_csv

SCREEN = "email_accounts"
ADDRESS = "_test_setup_mail@example.com"
STAFF = "_test_setup_mail_staff@example.com"
PASSWORD = "dummy-password"


class SMTPHandler(socketserver.StreamRequestHandler):
	def handle(self):
		self.reply("220 localhost dummy")
		for line in self.rfile:
			command, *args = line.decode().split()
			if command.upper() == "AUTH":
				password = base64.b64decode(args[1]).decode().split("\0")[-1]
				self.server.logins.append(password)
				self.reply("235 ok" if password == PASSWORD else "535 bad login")
			elif command.upper() == "EHLO":
				self.reply("250-localhost\r\n250 AUTH PLAIN")
			elif command.upper() == "QUIT":
				return self.reply("221 bye")
			else:
				self.reply("250 ok")

	def reply(self, text):
		self.wfile.write(f"{text}\r\n".encode())


class SMTPListener(socketserver.ThreadingTCPServer):
	daemon_threads = True

	def __init__(self):
		super().__init__(("127.0.0.1", 0), SMTPHandler)
		self.logins = []
		threading.Thread(target=self.serve_forever, daemon=True).start()


class TestSetupEmailAccounts(FrappeTestCase):
	def setUp(self):
		frappe.db.delete("Email Account", {"email_id": ADDRESS})
		prepare_company()
		self.smtp = SMTPListener()
		self.addCleanup(self.smtp.server_close)
		self.addCleanup(self.smtp.shutdown)
		# The controller skips its SMTP connection while testing.
		patcher = patch.object(frappe, "in_test", False)
		patcher.start()
		self.addCleanup(patcher.stop)

	def tearDown(self):
		frappe.set_user("Administrator")

	def values(self, **values):
		return {
			"email_id": ADDRESS,
			"email_account_name": "_Test Setup Mail",
			"password": PASSWORD,
			"smtp_server": "127.0.0.1",
			"smtp_port": str(self.smtp.server_address[1]),
			"enable_outgoing": 1,
			**values,
		}

	def save(self, values, name=None):
		return save_company_record(SCREEN, COMPANY, frappe.as_json(values), name=name)

	def is_step_done(self):
		status = get_setup_status(COMPANY)
		status.mark_steps_with_records()
		return bool(status.get_step("Email Account").completed)

	def stored_password(self, name):
		return frappe.get_doc("Email Account", name).get_password()

	def test_saving_checks_the_login_and_never_returns_the_password(self):
		name = self.save(self.values())
		self.assertEqual(self.smtp.logins, [PASSWORD])
		self.assertEqual(self.stored_password(name), PASSWORD)
		records = get_company_records(SCREEN, COMPANY)["records"]
		record = next(record for record in records if record.name == name)
		self.assertNotIn("password", record)

	def test_a_blank_password_keeps_the_stored_one(self):
		name = self.save(self.values())
		self.save(self.values(password="", default_outgoing=1), name=name)
		self.assertEqual(self.smtp.logins, [PASSWORD, PASSWORD])
		self.assertEqual(self.stored_password(name), PASSWORD)

	def test_a_new_account_without_a_password_asks_for_it(self):
		values = self.values(password="", smtp_server="smtp.example.com")
		self.assertRaisesRegex(frappe.ValidationError, "Enter the password", self.save, values)

	def test_a_refused_login_and_an_unreachable_server_show_an_error(self):
		with self.assertRaisesRegex(frappe.ValidationError, "login credentials"):
			self.save(self.values(password="wrong-dummy-password"))
		self.smtp.shutdown()
		self.smtp.server_close()
		with self.assertRaisesRegex(frappe.ValidationError, "Invalid Outgoing Mail Server or Port"):
			self.save(self.values())
		self.assertFalse(frappe.db.exists("Email Account", {"email_id": ADDRESS}))

	def test_the_step_needs_the_default_outgoing_account(self):
		frappe.db.set_value("Email Account", {"enable_outgoing": 1}, "enable_outgoing", 0)
		name = self.save(self.values(enable_outgoing=0))
		self.assertFalse(self.is_step_done())
		self.save(self.values(), name=name)
		self.assertFalse(self.is_step_done())
		self.save(self.values(default_outgoing=1), name=name)
		self.assertTrue(self.is_step_done())
		self.save(self.values(enable_outgoing=0), name=name)
		self.assertFalse(self.is_step_done())

	def test_a_service_fills_its_smtp_server(self):
		values = self.values(service="GMail", smtp_server="", smtp_port="", enable_outgoing=0)
		account = frappe.get_doc("Email Account", self.save(values))
		self.assertEqual(
			(account.smtp_server, account.smtp_port, account.use_tls), ("smtp.gmail.com", "587", 1)
		)

	def test_accounts_are_added_by_form_only(self):
		screen = get_screen_fields(SCREEN)
		self.assertEqual((screen["has_add_actions"], screen["has_import"]), (1, 0))
		file_url = upload_csv([["Email Address"], [ADDRESS]], "email_accounts.csv")
		for call in (
			lambda: download_records_template(SCREEN, COMPANY, samples="all"),
			lambda: import_company_records(SCREEN, COMPANY, file_url),
		):
			self.assertRaisesRegex(frappe.ValidationError, "not imported from a template", call)

	def test_a_user_without_the_permission_is_refused(self):
		frappe.get_doc(
			{"doctype": "User", "email": STAFF, "first_name": "Test", "send_welcome_email": 0}
		).insert().add_roles("Accounts User")
		frappe.set_user(STAFF)
		for call in (
			lambda: get_screen_fields(SCREEN),
			lambda: get_company_records(SCREEN, COMPANY),
			lambda: self.save(self.values()),
		):
			self.assertRaises(frappe.PermissionError, call)

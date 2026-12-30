import frappe
from frappe import _

from hms_tz.hms_tz.setup_screens.permitted_records import PermittedRecords

# SMTP server and STARTTLS port of each service; only the desk form fills these, not the server.
SERVICE_SERVERS = {
	"GMail": ("smtp.gmail.com", "587"),
	"Outlook.com": ("smtp-mail.outlook.com", "587"),
	"Sendgrid": ("smtp.sendgrid.net", "587"),
	"SparkPost": ("smtp.sparkpostmail.com", "587"),
	"Yahoo Mail": ("smtp.mail.yahoo.com", "587"),
	"Yandex.Mail": ("smtp.yandex.com", "587"),
}


class EmailAccount(PermittedRecords):
	"""Setup screen of the Email Accounts that send mail; the controller checks the SMTP login on save.

	The password is write-only: never listed, returned or exported, and a blank one keeps the stored one.
	"""

	doctype = "Email Account"
	label = "email account"
	plural_label = "email accounts"
	title_field = "email_id"
	# Passwords are typed, never kept in a template file.
	has_import = False
	# Only an account with outgoing enabled completes the step, so the Setup Status ticks it.
	has_setup_step = False
	extra_fields = {
		"email_id": {},
		"email_account_name": {"set_only_once": 1},
		"password": {"depends_on": None},
		# Frappe Mail needs API keys and OAuth, which the desk form sets up.
		"service": {"options": "\n".join(["", *SERVICE_SERVERS]), "depends_on": None},
		"smtp_server": {},
		"smtp_port": {},
		"use_tls": {},
		"use_ssl_for_outgoing": {},
		"enable_outgoing": {"default": "1"},
		"default_outgoing": {"default": "1"},
	}

	def query_records(self, **query):
		query["fields"] = [field for field in query["fields"] if field != "password"]
		return super().query_records(**query)

	def save_record(self, values, name=None):
		if name and not values.get("password"):
			values = {field: value for field, value in values.items() if field != "password"}
		return super().save_record(values, name)

	def validate(self, doc):
		if doc.service in SERVICE_SERVERS and not doc.smtp_server:
			doc.smtp_server, doc.smtp_port = SERVICE_SERVERS[doc.service]
			doc.use_tls = 1
		self.validate_password_given(doc)

	def validate_password_given(self, doc):
		"""The controller would ask to select Awaiting Password, a field this screen does not have."""
		is_password_needed = doc.enable_incoming or (doc.enable_outgoing and not doc.no_smtp_authentication)
		is_exempt = doc.awaiting_password or doc.auth_method == "OAuth" or doc.service == "Frappe Mail"
		if is_password_needed and not (doc.password or is_exempt):
			frappe.throw(_("Enter the password of the email account {0}.").format(doc.email_id))

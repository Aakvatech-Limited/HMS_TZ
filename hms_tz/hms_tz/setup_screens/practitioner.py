from functools import cached_property

import frappe
from frappe import _, throw
from frappe.utils import cstr, flt

from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords
from hms_tz.hms_tz.setup_screens.user_account import UserAccount

LOGIN_ROLE = "Physician"


class Practitioner(CompanyRecords):
	"""Setup screen of the company's doctors, with the consultation fee and NHIF registration number.

	The schedule and consultation room are linked when the doctor is created, by the practitioner hook.
	A caller who may manage users can give the practitioner a login, or link the staff user with that email.
	"""

	doctype = "Healthcare Practitioner"
	company_field = "hms_tz_company"
	label = "practitioner"
	plural_label = "practitioners"
	extra_fields = {
		"middle_name": {},
		"last_name": {},
		"tz_mct_code": {"reqd": 1},
		"nhif_physician_qualification": {},
		"bypass_vitals": {},
		"department": {},
		"mobile_phone": {},
		"op_consulting_charge_item": {
			"reqd": 1,
			"link_filters": [["Item", "is_stock_item", "=", 0], ["Item", "disabled", "=", 0]],
		},
		"op_consulting_charge": {"reqd": 1},
	}
	fixed_values = {"practitioner_role": "Doctor"}
	match_field = "tz_mct_code"

	@cached_property
	def fields(self):
		if not self.can_manage_users:
			return super().fields
		user_id = frappe.get_meta(self.doctype).get_field("user_id")
		unlinked = {"depends_on": "eval:!doc.user_id", "form_only": 1}
		login_fields = [
			self.get_screen_field(
				user_id, {"label": _("Login User"), "read_only": 1, "depends_on": "user_id"}
			),
			self.get_screen_field(
				{"fieldname": "login_email", "fieldtype": "Data", "label": _("Login Email")}, unlinked
			),
		]
		if not UserAccount(self.company).has_outgoing_email:
			password = {"fieldname": "login_password", "fieldtype": "Password", "label": _("Login Password")}
			rules = {**unlinked, "mandatory_depends_on": "eval:!doc.user_id && doc.login_email"}
			login_fields.append(self.get_screen_field(password, rules))
		return super().fields + login_fields

	@cached_property
	def fieldnames(self):
		"""The login fields are not saved as given: save_record makes the user and sets user_id."""
		return [
			field for field in super().fieldnames if field not in ("user_id", "login_email", "login_password")
		]

	@property
	def can_manage_users(self):
		return all(frappe.has_permission("User", permission) for permission in ("create", "write"))

	def query_records(self, **query):
		if self.can_manage_users:
			query["fields"] = [*query["fields"], "user_id"]
		return super().query_records(**query)

	def save_record(self, values, name=None):
		email = cstr(values.get("login_email")).strip().lower()
		password = values.get("login_password")
		if password and not email:
			throw(_("Enter the Login Email for the password."))
		# Refuses a caller who may not manage users, before anything is saved.
		account = UserAccount(self.company) if email else None
		name = super().save_record(values, name)
		if account:
			self.link_login(name, account, email, password)
		return name

	def link_login(self, name, account, email, password):
		"""Set the practitioner's user, adding it when missing; a linked practitioner is left as it is."""
		doc = frappe.get_doc(self.doctype, name)
		if doc.user_id:
			return
		if frappe.db.exists("User", email):
			user = frappe.get_doc("User", email)
			user.check_permission("write")
			account.validate_staff_user(user)
		else:
			account.save(
				{
					"email": email,
					"first_name": doc.first_name,
					"last_name": doc.last_name,
					"mobile_no": doc.mobile_phone,
					"enabled": 1,
					"new_password": password,
					"role_names": LOGIN_ROLE,
				}
			)
		doc.user_id = email
		doc.save()

	def validate(self, doc):
		"""Bookings bill the consultation fee, so a doctor needs one above zero."""
		if flt(doc.op_consulting_charge) <= 0:
			throw(_("Set an Out Patient Consulting Charge above 0 for {0}.").format(doc.first_name))

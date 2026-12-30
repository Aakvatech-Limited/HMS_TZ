from functools import cached_property

import frappe
from frappe import _
from frappe.utils import cint

from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords

SEARCH_METHOD = "hms_tz.hms_tz.setup_screens.pos_profile.search_modes_of_payment"
# Screen fields for the rows of the applicable users table.
USER_FIELDS = {"applicable_users": "Applicable Users", "default_users": "Default For Users"}
# Screen fields that are not columns of the POS Profile.
VIRTUAL_FIELDS = ("name", "mode_of_payment", *USER_FIELDS)
# Required by the DocType, but never asked: the payments table and the values defaulted here or by Frappe.
NOT_ASKED = ("payments", "currency", "write_off_limit")
# Asked, but taken from the Company when left blank.
COMPANY_DEFAULTS = {"write_off_account": "write_off_account", "write_off_cost_center": "cost_center"}


def of_company(doctype, *extra_filters):
	return [[doctype, "company", "=", "eval:doc.company"], [doctype, "is_group", "=", 0], *extra_filters]


class PosProfile(CompanyRecords):
	"""Setup screen of the company's POS Profiles, each with its default Mode of Payment and users.

	Other payment modes, and rows of users the caller cannot pick, are kept.
	"""

	doctype = "POS Profile"
	label = "POS profile"
	plural_label = "POS profiles"
	extra_fields = {
		"disabled": {},
		"warehouse": {"link_filters": of_company("Warehouse", ["Warehouse", "disabled", "=", 0])},
		"write_off_account": {
			"reqd": 0,
			"link_filters": of_company("Account", ["Account", "report_type", "=", "Profit and Loss"]),
		},
		"write_off_cost_center": {
			"reqd": 0,
			"link_filters": of_company("Cost Center", ["Cost Center", "disabled", "=", 0]),
		},
	}
	match_field = "name"
	import_tables = {"payments": ["mode_of_payment", "default"]}

	@cached_property
	def fields(self):
		name = {"fieldname": "name", "fieldtype": "Data", "label": _("Name"), "set_only_once": 1}
		mode = {
			"fieldname": "mode_of_payment",
			"fieldtype": "Link",
			"label": _("Default Mode of Payment"),
			"options": "Mode of Payment",
			"search_method": SEARCH_METHOD,
		}
		own = [{**field, "reqd": 1, "doctype": self.doctype} for field in (name, mode)]
		asked = [field for field in super().fields if field["fieldname"] not in NOT_ASKED]
		return own + asked + self.user_fields

	@property
	def user_fields(self):
		if not self.user_options:
			return []
		field = {"fieldtype": "MultiCheck", "options": self.user_options, "doctype": self.doctype}
		return [
			{**field, "fieldname": fieldname, "label": _(label)} for fieldname, label in USER_FIELDS.items()
		]

	@cached_property
	def user_options(self):
		"""The enabled staff users the caller may see; none without permission to read users."""
		if not frappe.has_permission("User"):
			return []
		return frappe.get_list(
			"User",
			filters={"enabled": 1, "user_type": "System User", "name": ["not in", frappe.STANDARD_USERS]},
			pluck="name",
			order_by="name asc",
			limit_page_length=0,
		)

	@cached_property
	def fieldnames(self):
		return [field["fieldname"] for field in self.fields if field["fieldname"] not in VIRTUAL_FIELDS]

	@property
	def export_fieldnames(self):
		"""The template also needs the ID column, as the user names a profile."""
		return ["name", *self.fieldnames]

	def query_records(self, **query):
		return frappe.get_list(self.doctype, **query)

	def get_records(self, list_filters=None):
		"""The company's profiles the user may see, with their default Mode of Payment and users."""
		result = super().get_records(list_filters)
		parents = {
			"parenttype": self.doctype,
			"parent": ["in", [record.name for record in result["records"]] or [""]],
		}
		modes = dict(
			frappe.get_all(
				"POS Payment Method",
				filters={**parents, "default": 1},
				fields=["parent", "mode_of_payment"],
				as_list=True,
			)
		)
		users = frappe.get_all(
			"POS Profile User",
			filters={**parents, "user": ["in", self.user_options or [""]]},
			fields=["parent", "user", "default"],
			order_by="idx asc",
		)
		for record in result["records"]:
			record.mode_of_payment = modes.get(record.name)
			rows = [row for row in users if row.parent == record.name]
			record.applicable_users = ", ".join(row.user for row in rows)
			record.default_users = ", ".join(row.user for row in rows if row.default)
		return result

	def set_company_row(self, doc, values):
		"""Set the new name, default payment row and user rows, which are not POS Profile columns."""
		if doc.is_new():
			doc.name = values.get("name")
			if doc.name and frappe.db.exists(self.doctype, doc.name):
				frappe.throw(_("The POS Profile {0} already exists.").format(doc.name))
		self.set_users(doc, values)
		return {
			"name": doc.name,
			"mode_of_payment": self.set_default_mode(doc, values.get("mode_of_payment")),
		}

	def set_default_mode(self, doc, mode):
		"""Make the mode the only default row, adding it when missing; without one, keep or pick a default."""
		rows = doc.get("payments")
		if mode:
			if mode not in [row.mode_of_payment for row in rows]:
				doc.append("payments", {"mode_of_payment": mode})
			for row in doc.get("payments"):
				row.default = int(row.mode_of_payment == mode)
		elif rows and not any(cint(row.default) for row in rows):
			rows[0].default = 1
		return next((row.mode_of_payment for row in doc.get("payments") if cint(row.default)), None)

	def set_users(self, doc, values):
		"""Apply the ticked users; a field left out, as in a template import, keeps its rows."""
		if not set(values) & set(USER_FIELDS):
			return
		visible = set(self.user_options)
		rows = {row.user: row for row in doc.get("applicable_for_users")}
		shown = {
			"applicable_users": set(rows) & visible,
			"default_users": {user for user, row in rows.items() if row.default} & visible,
		}
		picked, defaults = (
			{user for user in values[field].split(", ") if user} if field in values else shown[field]
			for field in USER_FIELDS
		)
		self.validate_users(picked, defaults, visible | set(rows))
		for user in visible & set(rows) - picked:
			doc.remove(rows[user])
		for user in sorted(picked - set(rows)):
			rows[user] = doc.append("applicable_for_users", {"user": user})
		for user in picked & visible:
			rows[user].default = int(user in defaults)

	def validate_users(self, picked, defaults, allowed):
		unknown = (picked | defaults) - allowed
		if unknown:
			frappe.throw(_("These users cannot be added: {0}").format(", ".join(sorted(unknown))))
		unticked = defaults - picked
		if unticked:
			frappe.throw(
				_("Tick {0} under Applicable Users to make this their default profile.").format(
					", ".join(sorted(unticked))
				)
			)

	def validate(self, doc):
		company = frappe.get_cached_doc("Company", self.company)
		if doc.is_new():
			# new_doc fills the site's default currency, which may not be the company's.
			doc.currency = company.default_currency
		for fieldname, company_fieldname in COMPANY_DEFAULTS.items():
			if not doc.get(fieldname):
				doc.set(fieldname, company.get(company_fieldname))
			if not doc.get(fieldname):
				frappe.throw(
					_("Fill in {0}, as {1} has no default for it.").format(
						_(doc.meta.get_label(fieldname)), self.company
					)
				)


@frappe.whitelist(methods=["GET", "POST"])
def search_modes_of_payment(txt: str = "", filters: str | dict | None = None):
	"""Picker rows of the enabled Modes of Payment that have an account in the company."""
	company = (frappe.parse_json(filters) or {}).get("company")
	modes = frappe.get_list(
		"Mode of Payment",
		filters=[
			["Mode of Payment", "enabled", "=", 1],
			["Mode of Payment", "name", "like", f"%{txt}%"],
			["Mode of Payment Account", "company", "=", company],
			["Mode of Payment Account", "default_account", "is", "set"],
		],
		pluck="name",
		order_by="name asc",
		limit_page_length=20,
	)
	return [{"value": mode} for mode in modes]

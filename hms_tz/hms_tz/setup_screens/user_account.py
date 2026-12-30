from functools import cached_property

import frappe
from frappe import _
from frappe.core.doctype.user.user import get_all_roles

from hms_tz.hms_tz.setup_screens.permitted_records import PermittedRecords

# Screen fields for the roles, which the User DocType holds in the child tables below.
ROLE_FIELDS = ("role_profile", "role_names")


class UserAccount(PermittedRecords):
	"""Setup screen of staff logins: every user except website users, Administrator and Guest.

	Access is given by one role profile, or by roles. Frappe keeps both at a higher permission level, so
	only users with that level see or change them.
	"""

	doctype = "User"
	label = "user"
	plural_label = "users"
	extra_fields = {
		"enabled": {},
		"last_name": {},
		"mobile_no": {},
		"email": {"set_only_once": 1},
		# The desk hides it once saved by a form rule the screen cannot read.
		"send_welcome_email": {"set_only_once": 1, "depends_on": None},
		"new_password": {},
	}
	match_field = "email"
	import_tables = {"role_profiles": ["role_profile"], "roles": ["role"]}

	@cached_property
	def fields(self):
		permitted = frappe.new_doc(self.doctype)
		if not permitted.has_permlevel_access_to("roles"):
			return super().fields
		read_only = int(not permitted.has_permlevel_access_to("roles", permission_type="write"))
		role_fields = [
			{
				"fieldname": "role_profile",
				"fieldtype": "Link",
				"label": _("Role Profile"),
				"options": "Role Profile",
			},
			{
				"fieldname": "role_names",
				"fieldtype": "MultiCheck",
				"label": _("Roles"),
				"options": get_all_roles(),
			},
		]
		return super().fields + [
			self.get_screen_field(field, {"read_only": read_only}) for field in role_fields
		]

	@property
	def export_fieldnames(self):
		"""A password is never kept in a spreadsheet; roles are exported as their child tables."""
		return [field for field in self.fieldnames if field not in ("new_password", *ROLE_FIELDS)]

	def get_filters(self, list_filters=None):
		return {
			**super().get_filters(list_filters),
			"user_type": ["!=", "Website User"],
			"name": ["not in", frappe.STANDARD_USERS],
		}

	def query_records(self, **query):
		query["fields"] = [field for field in query["fields"] if field not in ("new_password", *ROLE_FIELDS)]
		records = super().query_records(**query)
		if set(ROLE_FIELDS) <= set(self.fieldnames):
			self.add_roles(records)
		return records

	def add_roles(self, records):
		parents = [record.name for record in records] or [""]
		profiles = get_child_values("User Role Profile", "role_profiles", "role_profile", parents)
		roles = get_child_values("Has Role", "roles", "role", parents)
		for record in records:
			record.role_profile = next(iter(profiles.get(record.name, [])), None)
			record.role_names = ", ".join(sorted(roles.get(record.name, [])))

	def validate(self, doc):
		if doc.name in frappe.STANDARD_USERS or (not doc.is_new() and doc.user_type == "Website User"):
			frappe.throw(_("{0} is not a staff user.").format(doc.name))
		is_access_changed = self.set_access(doc)
		if doc.is_new() and not (doc.new_password or doc.send_welcome_email):
			frappe.throw(_("Set a password or send the welcome email, so the user can log in."))
		if doc.is_new() or is_access_changed:
			self.validate_desk_access(doc)

	def set_access(self, doc):
		"""Apply a changed role profile or role list to the user; return whether either changed."""
		shown_profile = doc.role_profiles[0].role_profile if doc.role_profiles else ""
		shown_roles = {row.role for row in doc.roles}
		profile = shown_profile if doc.get("role_profile") is None else doc.get("role_profile")
		names = doc.get("role_names")
		roles = shown_roles if names is None else {name.strip() for name in names.split(",") if name.strip()}
		if profile == shown_profile and roles == shown_roles:
			return False
		# Without this, saving would silently drop the change.
		if not doc.has_permlevel_access_to("roles", permission_type="write"):
			frappe.throw(_("You are not allowed to change roles."), frappe.PermissionError)
		if profile and roles != shown_roles:
			frappe.throw(_("Pick a role profile or roles, not both; clear the role profile to pick roles."))
		if profile != shown_profile:
			doc.set("role_profiles", [{"role_profile": profile}] if profile else [])
		if roles != shown_roles:
			self.set_roles(doc, roles, shown_roles)
		return True

	def set_roles(self, doc, roles, shown_roles):
		unknown = roles - shown_roles - set(get_all_roles())
		if unknown:
			frappe.throw(_("These roles cannot be given: {0}").format(", ".join(sorted(unknown))))
		doc.set("role_profiles", [])
		doc.set("roles", [{"role": role} for role in sorted(roles)])

	def validate_desk_access(self, doc):
		"""Without a desk role Frappe makes a website user, who cannot use the desk or this screen."""
		roles = [row.role for row in doc.roles]
		if doc.role_profiles:
			profiles = [row.role_profile for row in doc.role_profiles]
			roles = get_child_values("Has Role", "roles", "role", profiles, "Role Profile")
			roles = [role for values in roles.values() for role in values]
		if not frappe.db.exists("Role", {"name": ["in", roles or [""]], "desk_access": 1, "disabled": 0}):
			frappe.throw(_("Give the user a role profile or a role with desk access."))

	def get_import_values(self, doc):
		"""Turn the template's role tables into the screen's role fields."""
		values = dict(doc)
		profiles = values.pop("role_profiles", None)
		roles = values.pop("roles", None)
		if profiles:
			values["role_profile"] = profiles[0].get("role_profile")
		if roles:
			values["role_names"] = ", ".join(row.get("role") for row in roles if row.get("role"))
		return values


def get_child_values(child_doctype, parentfield, fieldname, parents, parenttype="User"):
	"""One field of the child rows of the parents, as {parent: [value]}; the caller checks permission."""
	rows = frappe.get_all(
		child_doctype,
		filters={"parenttype": parenttype, "parentfield": parentfield, "parent": ["in", parents]},
		fields=["parent", fieldname],
		order_by="idx asc",
	)
	values = {}
	for row in rows:
		values.setdefault(row.parent, []).append(row[fieldname])
	return values

import frappe
from frappe import _
from frappe.permissions import rights, setup_custom_perms

from hms_tz.hms_tz.setup_records.standard_records import load_records

PERMISSIONS_STEP = {
	"key": "role_permissions",
	"label": "Role permissions",
	"method": "hms_tz.hms_tz.setup_records.permissions.create_role_permissions",
}
PERMISSIONS_FILE = "permissions.json"


def create_role_permissions(setting, progress):
	"""Setup runner step: add the role permissions the site misses. Existing rules stay as they are."""
	rules = get_rules(load_records(PERMISSIONS_FILE))
	progress.set_total(len(rules))
	created = 0
	for rule in rules:
		added = can_add(rule) and not has_rule(rule)
		if added:
			add_rule(rule)
			created += 1
		progress.advance(added=int(added))
	return _("{0} permissions added, {1} skipped").format(created, len(rules) - created)


def get_rules(data):
	rules = [
		{"role": role, "doctype": doctype, "permlevel": 0, "if_owner": 0, "rights": granted}
		for role, doctypes in data["roles"].items()
		for doctype, granted in doctypes.items()
	]
	return rules + data["special_rules"]


def can_add(rule):
	"""The role or the DocType of another app may be missing on this site."""
	return bool(frappe.db.exists("Role", rule["role"]) and frappe.db.exists("DocType", rule["doctype"]))


def has_rule(rule):
	"""Custom rules of a DocType replace its standard ones, so only one of the two is in force."""
	table = "Custom DocPerm" if frappe.db.exists("Custom DocPerm", {"parent": rule["doctype"]}) else "DocPerm"
	filters = {"parent": rule["doctype"], "role": rule["role"], "permlevel": rule["permlevel"]}
	return bool(frappe.db.exists(table, filters))


def add_rule(rule):
	# Copies the standard rules first, so the other roles keep their access.
	setup_custom_perms(rule["doctype"])
	granted = rule["rights"].split()
	frappe.get_doc(
		{
			"doctype": "Custom DocPerm",
			"parent": rule["doctype"],
			"parenttype": "DocType",
			"parentfield": "permissions",
			"role": rule["role"],
			"permlevel": rule["permlevel"],
			"if_owner": rule["if_owner"],
			**{
				right: int(right in granted)
				for right in rights
				if frappe.get_meta("Custom DocPerm").has_field(right)
			},
		}
	).insert(ignore_permissions=True)

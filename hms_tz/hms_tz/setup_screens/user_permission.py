import frappe
from frappe import _
from frappe.core.doctype.user_permission.user_permission import get_applicable_for_doctype_list
from frappe.utils import cint

from hms_tz.hms_tz.setup_screens.permitted_records import PermittedRecords

# The desk offers only DocTypes that have records of their own to allow.
ALLOW_FILTERS = [["DocType", "issingle", "=", 0], ["DocType", "istable", "=", 0]]
SEARCH_METHOD = "hms_tz.hms_tz.setup_screens.user_permission.search_applicable_doctypes"


class UserPermission(PermittedRecords):
	"""Setup screen of User Permissions, which limit a user to records linked to the allowed values."""

	doctype = "User Permission"
	label = "user permission"
	plural_label = "user permissions"
	title_field = "user"
	extra_fields = {
		"allow": {"link_filters": ALLOW_FILTERS},
		"is_default": {},
		"apply_to_all_doctypes": {},
		"applicable_for": {"reqd": 1, "search_method": SEARCH_METHOD, "linked_by": "allow"},
	}

	def validate(self, doc):
		if doc.apply_to_all_doctypes:
			doc.applicable_for = None
		elif doc.applicable_for not in get_applicable_doctypes(doc.allow):
			# Frappe saves it, but the permission would then restrict nothing.
			frappe.throw(_("{0} is not linked to {1}.").format(doc.applicable_for, doc.allow))

	def get_existing_name(self, values):
		"""A row naming an existing permission changes it, as Frappe refuses a duplicate."""
		apply_to_all = cint(values.get("apply_to_all_doctypes", 1))
		applicable_for = None if apply_to_all else values.get("applicable_for")
		return frappe.db.get_value(
			self.doctype,
			{
				"user": values.get("user"),
				"allow": values.get("allow"),
				"for_value": values.get("for_value"),
				"apply_to_all_doctypes": apply_to_all,
				"applicable_for": applicable_for or ["is", "not set"],
			},
		)


def get_applicable_doctypes(allow, txt=""):
	"""The DocTypes the desk offers in Applicable For: those linked to the allowed one, and itself."""
	rows = get_applicable_for_doctype_list("DocType", txt, "name", 0, 1000, {"doctype": allow})
	return [row[0] for row in rows]


@frappe.whitelist(methods=["GET", "POST"])
def search_applicable_doctypes(txt: str = "", filters: str | dict | None = None):
	"""Picker rows of Applicable For; filters hold the allowed DocType."""
	frappe.has_permission("User Permission", "write", throw=True)
	allow = (frappe.parse_json(filters) or {}).get("allow")
	return [{"value": doctype} for doctype in get_applicable_doctypes(allow, txt)[:20]] if allow else []

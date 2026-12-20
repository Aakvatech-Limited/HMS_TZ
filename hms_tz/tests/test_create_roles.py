import frappe
from frappe.tests import IntegrationTestCase

from hms_tz.install import ROLES, create_roles


class TestCreateRoles(IntegrationTestCase):
	def test_creates_missing_roles_with_desk_access(self):
		for role in ROLES:
			frappe.delete_doc("Role", role, force=True, ignore_permissions=True)

		create_roles()

		for role in ROLES:
			self.assertEqual(frappe.db.get_value("Role", role, "desk_access"), 1)

	def test_keeps_an_existing_role_unchanged(self):
		create_roles()
		frappe.db.set_value("Role", ROLES[0], "desk_access", 0)

		create_roles()

		self.assertEqual(frappe.db.get_value("Role", ROLES[0], "desk_access"), 0)

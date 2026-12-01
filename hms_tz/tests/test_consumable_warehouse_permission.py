import frappe
from frappe.tests.utils import FrappeTestCase

USER = "consumable-nurse@example.com"


class TestConsumableWarehousePermission(FrappeTestCase):
	def setUp(self):
		warehouses = frappe.get_all("Warehouse", filters={"is_group": 0}, pluck="name", limit=2)
		if len(warehouses) < 2:
			self.skipTest("Needs two warehouses")
		self.allowed_warehouse, self.other_warehouse = warehouses

		if not frappe.db.exists("User", USER):
			frappe.get_doc({"doctype": "User", "email": USER, "first_name": "Consumable Nurse"}).insert(
				ignore_permissions=True
			)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.cache.hdel("user_permissions", USER)

	def give_warehouse_permission(self):
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": USER,
				"allow": "Warehouse",
				"for_value": self.allowed_warehouse,
			}
		).insert(ignore_permissions=True)

	def make_record(self, warehouse):
		record = frappe.new_doc("Consumable Record")
		record.append("items", {"item_code": "_Test Item", "warehouse": warehouse, "qty_requested": 1})
		return record

	def test_rejects_warehouse_outside_user_permissions(self):
		self.give_warehouse_permission()
		frappe.set_user(USER)

		self.make_record(self.allowed_warehouse).validate_warehouse_permissions()
		with self.assertRaises(frappe.PermissionError):
			self.make_record(self.other_warehouse).validate_warehouse_permissions()

	def test_allows_any_warehouse_without_user_permissions(self):
		frappe.set_user(USER)

		self.make_record(self.other_warehouse).validate_warehouse_permissions()

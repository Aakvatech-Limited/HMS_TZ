import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.setup_status.setup_runner import SETUP_RUNNER_STEPS
from hms_tz.hms_tz.setup_records.permissions import PERMISSIONS_FILE, create_role_permissions, get_rules
from hms_tz.hms_tz.setup_records.standard_records import load_records
from hms_tz.install import create_roles


class FakeProgress:
	added = 0

	def set_total(self, total):
		self.total = total

	def advance(self, count=1, added=0):
		self.added += added


def get_custom_rules(doctype, **filters):
	return frappe.get_all("Custom DocPerm", filters={"parent": doctype, **filters}, fields=["*"])


class TestSetupPermissions(FrappeTestCase):
	def setUp(self):
		create_roles()
		self.rules = get_rules(load_records(PERMISSIONS_FILE))
		frappe.db.delete("Custom DocPerm", {"parent": ["in", [rule["doctype"] for rule in self.rules]]})

	def run_step(self):
		progress = FakeProgress()
		create_role_permissions(None, progress)
		return progress

	def test_step_runs_last_in_the_runner(self):
		self.assertEqual(SETUP_RUNNER_STEPS[-1]["key"], "role_permissions")

	def test_adds_rules_and_keeps_the_standard_ones(self):
		standard_roles = set(frappe.get_all("DocPerm", {"parent": "Stock Entry"}, pluck="role"))
		self.assertTrue(self.run_step().added)
		roles = {row.role for row in get_custom_rules("Stock Entry")}
		self.assertLessEqual(standard_roles | {"Healthcare Head Pharmacist"}, roles)

	def test_pharmacist_cannot_change_stock_or_purchases(self):
		self.run_step()
		[stock_entry] = get_custom_rules("Stock Entry", role="Healthcare Pharmacist")
		self.assertEqual((stock_entry.read, stock_entry.write, stock_entry.create), (1, 0, 0))
		for doctype in ("Purchase Order", "Purchase Receipt"):
			self.assertFalse(get_custom_rules(doctype, role="Healthcare Pharmacist"))

	def test_owner_only_rule_stays_owner_only(self):
		self.run_step()
		[payment_entry] = get_custom_rules("Payment Entry", role="Healthcare Receptionist")
		self.assertEqual(payment_entry.if_owner, 1)

	def test_second_run_adds_nothing_and_keeps_site_changes(self):
		self.run_step()
		filters = {"parent": "Stock Entry", "role": "Healthcare Pharmacist"}
		frappe.db.set_value("Custom DocPerm", filters, "write", 1)
		self.assertEqual(self.run_step().added, 0)
		self.assertEqual(frappe.db.get_value("Custom DocPerm", filters, "write"), 1)

	def test_missing_role_is_skipped(self):
		frappe.db.delete("Role", {"name": "LRPMT Returns"})
		self.run_step()
		self.assertFalse(get_custom_rules("LRPMT Returns", role="LRPMT Returns"))

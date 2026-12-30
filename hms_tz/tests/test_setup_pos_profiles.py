import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.setup_screens.pos_profile import PosProfile, search_modes_of_payment
from hms_tz.tests.setup_template_helpers import (
	COMPANY,
	OTHER_COMPANY,
	column,
	prepare_company,
	upload_csv,
)

PROFILE = "_Test Setup POS"
BANK_MODE = "_Test Setup POS Bank"
WAREHOUSE = "_Test Warehouse - _TC"


class TestSetupPosProfiles(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		for doctype in ("POS Payment Method", "POS Profile User"):
			frappe.db.delete(doctype, {"parent": ["like", f"{PROFILE}%"]})
		frappe.db.delete("POS Profile", {"name": ["like", f"{PROFILE}%"]})
		prepare_company()
		self.add_mode(BANK_MODE, COMPANY)
		self.screen = PosProfile(COMPANY)

	def tearDown(self):
		frappe.set_user("Administrator")

	def add_mode(self, name, company):
		if frappe.db.exists("Mode of Payment", name):
			return
		account = frappe.db.get_value("Company", company, "default_cash_account") or frappe.db.get_value(
			"Account", {"company": company, "account_type": "Cash", "is_group": 0}
		)
		frappe.get_doc(
			{
				"doctype": "Mode of Payment",
				"mode_of_payment": name,
				"type": "Bank",
				"accounts": [{"company": company, "default_account": account}],
			}
		).insert()

	def values(self, **values):
		return {"name": PROFILE, "mode_of_payment": "Cash", "warehouse": WAREHOUSE, **values}

	def get_modes(self):
		return {row.mode_of_payment: row.default for row in frappe.get_doc("POS Profile", PROFILE).payments}

	def test_adds_profile_with_company_defaults_and_ticks_step(self):
		self.screen.save(self.values())
		doc = frappe.get_doc("POS Profile", PROFILE)
		company = frappe.get_doc("Company", COMPANY)
		self.assertEqual(
			(doc.company, doc.currency, doc.write_off_account, doc.write_off_cost_center),
			(COMPANY, company.default_currency, company.write_off_account, company.cost_center),
		)
		self.assertEqual(self.get_modes(), {"Cash": 1})
		setting = frappe.db.get_value("HMS TZ Setting", {"company": COMPANY})
		self.assertTrue(get_setup_status(setting).get_step("POS Profile").completed)
		[record] = [row for row in self.screen.get_records()["records"] if row.name == PROFILE]
		self.assertEqual(record.mode_of_payment, "Cash")

	def test_changing_default_mode_keeps_other_modes(self):
		self.screen.save(self.values())
		self.screen.save(self.values(mode_of_payment=BANK_MODE, name="ignored"), PROFILE)
		self.assertEqual(self.get_modes(), {"Cash": 0, BANK_MODE: 1})

	def test_needs_name_and_mode_of_payment_and_a_new_name(self):
		for field, label in (("name", "Name"), ("mode_of_payment", "Default Mode of Payment")):
			with self.assertRaisesRegex(frappe.ValidationError, label):
				self.screen.save(self.values(**{field: ""}))
		self.screen.save(self.values())
		with self.assertRaisesRegex(frappe.ValidationError, "already exists"):
			self.screen.save(self.values())

	def test_refuses_other_company_records(self):
		with self.assertRaisesRegex(frappe.ValidationError, "does not belong"):
			self.screen.save(self.values(warehouse="_Test Warehouse 2 - _TC1"))
		self.screen.save(self.values())
		with self.assertRaisesRegex(frappe.ValidationError, "is not one of"):
			PosProfile.save_record(PosProfile(OTHER_COMPANY), self.values(), PROFILE)

	def test_mode_search_lists_only_modes_with_a_company_account(self):
		self.add_mode("_Test Setup POS Other", OTHER_COMPANY)
		found = search_modes_of_payment("_Test Setup POS", {"company": COMPANY})
		self.assertEqual([row["value"] for row in found], [BANK_MODE])

	def test_user_without_role_sees_and_saves_nothing(self):
		self.screen.save(self.values())
		frappe.set_user("test@example.com")
		frappe.get_doc("User", "test@example.com").remove_roles("Accounts Manager", "Accounts User")
		with self.assertRaises(frappe.PermissionError):
			self.screen.get_records()
		with self.assertRaises(frappe.PermissionError):
			self.screen.save_record(self.values(name=f"{PROFILE} 2"))

	def add_user(self, name, *roles, enabled=1):
		email = f"_test_pos_{name}@example.com"
		if not frappe.db.exists("User", email):
			user = frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": name, "send_welcome_email": 0}
			)
			user.insert().add_roles(*(roles or ["Accounts User"]))
		frappe.db.set_value("User", email, "enabled", enabled)
		return email

	def get_users(self):
		return {row.user: row.default for row in frappe.get_doc("POS Profile", PROFILE).applicable_for_users}

	def test_picked_users_and_defaults_are_saved_and_listed(self):
		first, second = self.add_user("first"), self.add_user("second")
		self.screen.save(self.values(applicable_users=f"{first}, {second}", default_users=first))
		self.assertEqual(self.get_users(), {first: 1, second: 0})
		[record] = [row for row in self.screen.get_records()["records"] if row.name == PROFILE]
		self.assertEqual((record.applicable_users, record.default_users), (f"{first}, {second}", first))

	def test_changing_users_keeps_rows_that_cannot_be_picked(self):
		first, second = self.add_user("first"), self.add_user("second")
		gone = self.add_user("gone")
		self.screen.save(self.values(applicable_users=f"{first}, {gone}", default_users=gone))
		self.add_user("gone", enabled=0)
		screen = PosProfile(COMPANY)
		screen.save(self.values(applicable_users=second, default_users=""), PROFILE)
		self.assertEqual(self.get_users(), {gone: 1, second: 0})
		screen.save(self.values(), PROFILE)
		self.assertEqual(self.get_users(), {gone: 1, second: 0})

	def test_refuses_disabled_users_and_defaults_not_applicable(self):
		first, gone = self.add_user("first"), self.add_user("gone", enabled=0)
		with self.assertRaisesRegex(frappe.ValidationError, "cannot be added"):
			self.screen.save(self.values(applicable_users=gone))
		with self.assertRaisesRegex(frappe.ValidationError, "under Applicable Users"):
			self.screen.save(self.values(applicable_users="", default_users=first))

	def test_accounts_manager_picks_users_without_being_system_manager(self):
		manager, first = self.add_user("manager", "Accounts Manager"), self.add_user("first")
		frappe.set_user(manager)
		PosProfile(COMPANY).save(self.values(applicable_users=first, default_users=first))
		self.assertEqual(self.get_users(), {first: 1})

	def test_template_adds_and_changes_profiles(self):
		self.screen.save(self.values())
		rows = self.screen.get_exporter("all", "CSV").get_csv_array_for_export()
		header = rows[0]
		row = next(row for row in rows[1:] if PROFILE in row)
		new_row = [f"{PROFILE} 2" if value == PROFILE else value for value in row]
		row[column(header, "Disabled")] = 1
		result = self.screen.import_file(upload_csv([header, row, new_row], "pos_profiles.csv"))
		self.assertEqual((result["added"], result["changed"], result["errors"]), (1, 1, []))
		self.assertEqual(frappe.db.get_value("POS Profile", PROFILE, "disabled"), 1)
		self.assertTrue(frappe.db.exists("POS Profile", f"{PROFILE} 2"))

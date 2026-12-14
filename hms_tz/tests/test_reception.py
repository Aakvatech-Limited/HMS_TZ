import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, today

from hms_tz.api import reception
from hms_tz.tests.utils import insert

COMPANY = "_Test Reception Clinic"
NO_DEPOSIT_USER = "_test_reception_no_deposit@example.com"


class TestReception(FrappeTestCase):
	def setUp(self):
		insert("Company", COMPANY, company_name=COMPANY, abbr="_TRC", default_currency="TZS")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_summary_has_currency_cash_and_permissions(self):
		summary = reception.get_reception_summary(COMPANY)

		self.assertEqual(summary["currency"], "TZS")
		self.assertEqual(summary["cash_collected"], 0)
		self.assertEqual(summary["claims_to_review"], 0)
		self.assertTrue(summary["can_collect_deposit"])

	def test_cash_collected_counts_only_todays_deposits_of_the_user(self):
		deposit = {"company": COMPANY, "docstatus": 1, "payment_type": "Receive", "posting_date": today()}
		insert("Payment Entry", "_Test Reception PE", paid_amount=5000, **deposit)
		insert("Payment Entry", "_Test Reception PE Other", paid_amount=7000, **deposit)
		frappe.db.set_value("Payment Entry", "_Test Reception PE Other", "owner", "someone@example.com")

		self.assertEqual(flt(reception.get_cash_collected(COMPANY)), 5000)

	def test_my_invoices_refuses_an_unknown_status(self):
		self.assertRaises(
			frappe.ValidationError, reception.get_my_invoices, COMPANY, today(), today(), "Paid"
		)

	def test_deposit_needs_payment_entry_create(self):
		if not frappe.db.exists("User", NO_DEPOSIT_USER):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": NO_DEPOSIT_USER,
					"first_name": "No Deposit",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		frappe.set_user(NO_DEPOSIT_USER)

		self.assertRaises(
			frappe.PermissionError, reception.collect_deposit, "_Test Patient", COMPANY, 100, "Cash"
		)

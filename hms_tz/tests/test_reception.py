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
		self.assertTrue(summary["can_make_deposit"])

	def test_summary_needs_no_company_read_but_keeps_company_user_permissions(self):
		frappe.get_doc(
			{"doctype": "User", "email": NO_DEPOSIT_USER, "first_name": "No Deposit", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
		insert(
			"User Permission", "_test_up_reception", user=NO_DEPOSIT_USER, allow="Company", for_value=COMPANY
		)
		frappe.clear_cache(user=NO_DEPOSIT_USER)
		frappe.set_user(NO_DEPOSIT_USER)

		self.assertEqual(reception.get_reception_summary(COMPANY)["currency"], "TZS")
		self.assertRaises(frappe.PermissionError, reception.get_reception_summary, "_Test Other Company")

	def test_summary_without_company_user_permission_needs_company_read(self):
		frappe.get_doc(
			{"doctype": "User", "email": NO_DEPOSIT_USER, "first_name": "No Deposit", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
		frappe.clear_cache(user=NO_DEPOSIT_USER)
		frappe.set_user(NO_DEPOSIT_USER)

		self.assertRaises(frappe.PermissionError, reception.get_reception_summary, COMPANY)

	def test_cash_collected_counts_only_todays_deposits_of_the_user(self):
		deposit = {"company": COMPANY, "docstatus": 1, "payment_type": "Receive", "posting_date": today()}
		insert("Payment Entry", "_Test Reception PE", base_received_amount=5000, **deposit)
		insert("Payment Entry", "_Test Reception PE Other", base_received_amount=7000, **deposit)
		frappe.db.set_value("Payment Entry", "_Test Reception PE Other", "owner", "someone@example.com")

		self.assertEqual(flt(reception.get_cash_collected(COMPANY)), 5000)

	def test_cash_collected_takes_change_off_pos_invoices_in_company_currency(self):
		invoice = {"company": COMPANY, "docstatus": 1, "is_pos": 1, "posting_date": today()}
		# Paid 50,000 for a 45,000 invoice: 5,000 went back as change.
		insert(
			"Sales Invoice",
			"_Test Reception SI",
			paid_amount=50000,
			base_paid_amount=50000,
			change_amount=5000,
			base_change_amount=5000,
			**invoice,
		)
		# 10 USD at 2,500: the company currency amount counts, not 10.
		insert("Sales Invoice", "_Test Reception SI USD", paid_amount=10, base_paid_amount=25000, **invoice)

		self.assertEqual(flt(reception.get_cash_collected(COMPANY)), 70000)

	def test_patient_advances_are_unallocated_deposits(self):
		insert("Patient", "_Test Reception Patient", customer="_Test Reception Customer")
		advance = {"company": COMPANY, "docstatus": 1, "payment_type": "Receive", "party_type": "Customer"}
		insert(
			"Payment Entry",
			"_Test Reception Adv",
			party="_Test Reception Customer",
			unallocated_amount=8000,
			**advance,
		)
		insert(
			"Payment Entry",
			"_Test Reception Adv Used",
			party="_Test Reception Customer",
			unallocated_amount=0,
			**advance,
		)

		self.assertEqual(reception.get_patient_advances("_Test Reception Patient", COMPANY), 8000)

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
			frappe.PermissionError, reception.make_deposit, "_Test Patient", COMPANY, 100, "Cash"
		)

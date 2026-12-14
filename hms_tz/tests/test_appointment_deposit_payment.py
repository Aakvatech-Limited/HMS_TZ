import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import nowdate

from hms_tz.nhif.api.patient_appointment import (
	get_deposit_balance,
	invoice_appointment,
	validate_deposit_covers,
)
from hms_tz.tests.utils import insert

CUSTOMER = "_Test Deposit Customer"


class TestAppointmentDepositPayment(FrappeTestCase):
	def setUp(self):
		self.company = frappe.db.get_value("Company", {}, "name")
		# A deposit is a credit on the customer's receivable account.
		insert(
			"GL Entry",
			"_Test Deposit GL",
			company=self.company,
			party_type="Customer",
			party=CUSTOMER,
			credit=10000,
			credit_in_account_currency=10000,
			posting_date=nowdate(),
			is_cancelled=0,
		)

	def tearDown(self):
		frappe.db.rollback()

	def test_deposit_balance_is_the_customer_credit(self):
		self.assertEqual(get_deposit_balance(CUSTOMER, self.company), 10000)

	def test_deposit_must_cover_the_whole_amount(self):
		validate_deposit_covers(CUSTOMER, self.company, 10000)

		self.assertRaisesRegex(
			frappe.ValidationError,
			"less than the amount",
			validate_deposit_covers,
			CUSTOMER,
			self.company,
			10001,
		)

	def test_deposit_and_modes_of_payment_are_not_mixed(self):
		self.assertRaisesRegex(
			frappe.ValidationError,
			"not both",
			invoice_appointment,
			"_Test Appointment",
			[{"mode_of_payment": "Cash", "amount": 100}],
			True,
		)

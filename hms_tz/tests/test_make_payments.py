import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api import make_payments
from hms_tz.tests.utils import insert

INVOICE = "_Test Make Payments SINV"


class TestMakePayments(FrappeTestCase):
	def setUp(self):
		insert("Sales Invoice", INVOICE, docstatus=0, company=frappe.db.get_value("Company", {}, "name"))

	def tearDown(self):
		frappe.db.rollback()

	def add_discount_request(self, docstatus, discounted):
		insert(
			"Patient Discount Request",
			f"_Test PDR {docstatus} {discounted}",
			sales_invoice=INVOICE,
			docstatus=docstatus,
			total_discounted_amount=discounted,
		)

	def test_invoice_without_request_has_no_discount_state(self):
		self.assertIsNone(make_payments.get_discount_state(INVOICE))

	def test_draft_request_is_pending(self):
		self.add_discount_request(0, 0)
		self.assertEqual(make_payments.get_discount_state(INVOICE), "Pending")

	def test_submitted_request_without_discount_is_rejected(self):
		self.add_discount_request(1, 0)
		self.assertEqual(make_payments.get_discount_state(INVOICE), "Rejected")

	def test_submitted_request_with_discount_is_approved(self):
		self.add_discount_request(1, 500)
		self.assertEqual(make_payments.get_discount_state(INVOICE), "Approved")

	def test_discount_needs_either_percentage_or_amount(self):
		for percent, amount in ((0, 0), (10, 100)):
			self.assertRaisesRegex(
				frappe.ValidationError,
				"either a discount percentage or a discount amount",
				make_payments.request_discount,
				"Grand Total",
				"reason",
				percent,
				amount,
				invoice=INVOICE,
			)

	def test_discount_refuses_an_unknown_target(self):
		self.assertRaisesRegex(
			frappe.ValidationError,
			"must be one of",
			make_payments.request_discount,
			"Tax",
			"reason",
			10,
			invoice=INVOICE,
		)

	def test_pending_discount_blocks_payment(self):
		self.add_discount_request(0, 0)
		self.assertRaisesRegex(
			frappe.ValidationError, "still pending", make_payments.pay_invoice, INVOICE, None, True
		)

	def test_payment_is_deposit_or_modes_never_both(self):
		mops = [{"mode_of_payment": "Cash", "amount": 100}]
		self.assertRaisesRegex(
			frappe.ValidationError, "not both", make_payments.pay_invoice, INVOICE, mops, True
		)
		self.assertRaisesRegex(
			frappe.ValidationError, "not both", make_payments.pay_invoice, INVOICE, [], False
		)

	def test_payment_needs_an_invoice_or_services(self):
		self.assertRaisesRegex(
			frappe.ValidationError,
			"Choose an invoice or the services",
			make_payments.pay_invoice,
			None,
			None,
			True,
		)

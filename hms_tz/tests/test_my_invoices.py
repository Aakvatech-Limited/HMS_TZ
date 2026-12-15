from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from hms_tz.api import my_invoices
from hms_tz.tests.utils import insert

COMPANY = "_Test My Invoices Clinic"
STORE = "_Test My Invoices Store"
INVOICE = "_Test My Invoices Draft"


def insert_invoice(name, items=1, **values):
	invoice = {
		"company": COMPANY,
		"customer": "_Test My Invoices Customer",
		"patient_name": "Walk-in Buyer",
		"posting_date": today(),
		"docstatus": 0,
		"grand_total": 3000,
		"owner": "Administrator",
		**values,
	}
	insert("Sales Invoice", name, **invoice)
	for index in range(items):
		insert(
			"Sales Invoice Item",
			f"{name} item {index}",
			parent=name,
			parenttype="Sales Invoice",
			parentfield="items",
			item_code="_Test My Invoices Drug",
			warehouse=STORE,
			qty=1,
		)


class TestMyInvoices(FrappeTestCase):
	def setUp(self):
		insert("Company", COMPANY, company_name=COMPANY, abbr="_TMI", default_currency="TZS")
		insert_invoice(INVOICE, items=2)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def list_invoices(self, **filters):
		return my_invoices.get_my_invoices(COMPANY, today(), today(), **filters)["invoices"]

	def save(self, invoice, items):
		return my_invoices.save_invoice(invoice, "_Test My Invoices Cash", items)

	def row(self, invoice, index=0, **values):
		return {
			"name": f"{invoice} item {index}",
			"item_code": "_Test My Invoices Drug",
			"qty": 1,
			"warehouse": STORE,
			**values,
		}

	def test_no_status_lists_drafts_and_submitted_with_items_count(self):
		insert_invoice("_Test My Invoices Submitted", docstatus=1)
		insert_invoice("_Test My Invoices Cancelled", docstatus=2)
		insert_invoice("_Test My Invoices Old", posting_date=add_days(today(), -3))

		invoices = self.list_invoices()

		self.assertEqual({invoice.name for invoice in invoices}, {INVOICE, "_Test My Invoices Submitted"})
		self.assertEqual(next(i for i in invoices if i.name == INVOICE)["items_count"], 2)

	def test_status_picks_drafts_or_submitted(self):
		insert_invoice("_Test My Invoices Submitted", docstatus=1)

		self.assertEqual([i.name for i in self.list_invoices(status="Draft")], [INVOICE])
		self.assertEqual(
			[i.name for i in self.list_invoices(status="Submitted")], ["_Test My Invoices Submitted"]
		)

	def test_unknown_status_is_refused(self):
		self.assertRaises(frappe.ValidationError, self.list_invoices, status="Paid")

	def test_filters_by_patient_and_customer(self):
		insert_invoice(
			"_Test My Invoices Other", patient="_Test Other Patient", customer="_Test Other Customer"
		)

		self.assertEqual(
			[i.name for i in self.list_invoices(patient="_Test Other Patient")], ["_Test My Invoices Other"]
		)
		self.assertEqual(len(self.list_invoices(customer="_Test My Invoices Customer")), 1)

	def test_filters_by_vfd_status_when_a_vfd_app_adds_it(self):
		if not my_invoices.get_vfd_statuses():
			self.skipTest("No VFD Status field on Sales Invoice")
		insert_invoice("_Test My Invoices Sent", docstatus=1, vfd_status="Success")

		self.assertEqual(
			[i.name for i in self.list_invoices(vfd_status="Success")], ["_Test My Invoices Sent"]
		)

	def test_walk_in_draft_is_editable_and_payable(self):
		invoice = my_invoices.get_invoice(INVOICE)

		self.assertEqual(len(invoice["items"]), 2)
		self.assertTrue(invoice["can_edit_items"])
		self.assertTrue(invoice["can_pay"])

	def test_service_rows_cannot_change_here(self):
		frappe.db.set_value("Sales Invoice Item", f"{INVOICE} item 0", "reference_dn", "_Test Lab")

		self.assertFalse(my_invoices.get_invoice(INVOICE)["can_edit_items"])
		with self.assertRaisesRegex(frappe.ValidationError, "cannot change here"):
			self.save(INVOICE, [self.row(INVOICE, 0, qty=3), self.row(INVOICE, 1)])

	def test_submitted_invoice_cannot_change(self):
		insert_invoice("_Test My Invoices Submitted", docstatus=1)

		self.assertFalse(my_invoices.get_invoice("_Test My Invoices Submitted")["can_pay"])
		with self.assertRaisesRegex(frappe.ValidationError, "is not a draft"):
			self.save("_Test My Invoices Submitted", [self.row("_Test My Invoices Submitted")])

	def test_pending_discount_blocks_edits_and_payment(self):
		insert(
			"Patient Discount Request",
			"_Test My Invoices PDR",
			sales_invoice=INVOICE,
			docstatus=0,
		)

		invoice = my_invoices.get_invoice(INVOICE)

		self.assertFalse(invoice["can_edit"])
		self.assertFalse(invoice["can_pay"])
		with self.assertRaisesRegex(frappe.ValidationError, "still pending"):
			self.save(INVOICE, [self.row(INVOICE)])

	def test_invoice_needs_an_item(self):
		with self.assertRaisesRegex(frappe.ValidationError, "at least one item"):
			self.save(INVOICE, [])

	def test_only_submitted_invoices_not_accepted_by_tra_need_vfd(self):
		invoice = frappe._dict(docstatus=1, is_not_vfd_invoice=0, vfd_status="Failed")

		self.assertTrue(my_invoices.needs_vfd(invoice))
		self.assertFalse(my_invoices.needs_vfd({**invoice, "docstatus": 0}))
		self.assertFalse(my_invoices.needs_vfd({**invoice, "vfd_status": "Success"}))
		self.assertFalse(my_invoices.needs_vfd({**invoice, "is_not_vfd_invoice": 1}))

	def test_draft_is_not_sent_to_tra(self):
		with self.assertRaisesRegex(frappe.ValidationError, "VFD"):
			my_invoices.generate_vfd(INVOICE)

	def test_vfd_sender_needs_its_module(self):
		senders = {"frappe": ("frappe.utils.now", {}), "csf_tz": ("csf_tz.no_such_package.utils.send", {})}
		with patch.dict(my_invoices.VFD_SENDERS, senders, clear=True):
			self.assertTrue(my_invoices.has_sender("frappe"))
			self.assertFalse(my_invoices.has_sender("csf_tz"))
			self.assertEqual(my_invoices.get_vfd_app(), "frappe")

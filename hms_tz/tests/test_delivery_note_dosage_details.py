import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.nhif.api.delivery_note import update_dosage_details
from hms_tz.tests.utils import insert

SALES_INVOICE = "_Test DND Invoice"
DRUG_INVOICE_ITEM = "_Test DND Drug Item"
CONSUMABLE_INVOICE_ITEM = "_Test DND Consumable Item"
DRUG_PRESCRIPTION = "_Test DND Drug Prescription"
CONSUMABLE_ITEM = "_Test DND Consumable"


class TestDeliveryNoteDosageDetails(FrappeTestCase):
	def setUp(self):
		invoice_item = {"parent": SALES_INVOICE, "parenttype": "Sales Invoice", "parentfield": "items"}
		insert(
			"Sales Invoice Item",
			DRUG_INVOICE_ITEM,
			reference_dt="Drug Prescription",
			reference_dn=DRUG_PRESCRIPTION,
			**invoice_item,
		)
		insert(
			"Sales Invoice Item",
			CONSUMABLE_INVOICE_ITEM,
			reference_dt="Consumable Item",
			reference_dn=CONSUMABLE_ITEM,
			**invoice_item,
		)
		insert(
			"Drug Prescription",
			DRUG_PRESCRIPTION,
			parent="_Test DND Encounter",
			parenttype="Patient Encounter",
			parentfield="drug_prescription",
			dosage="Once a day",
		)

	def tearDown(self):
		frappe.db.rollback()

	def make_delivery_note(self, *si_details):
		delivery_note = frappe.new_doc("Delivery Note")
		delivery_note.update({"form_sales_invoice": SALES_INVOICE, "patient": "_Test DND Patient"})
		for si_detail in si_details:
			delivery_note.append("items", {"si_detail": si_detail})
		return delivery_note

	def test_drug_row_gets_prescription_dosage(self):
		delivery_note = self.make_delivery_note(DRUG_INVOICE_ITEM)

		update_dosage_details(delivery_note)

		self.assertEqual(delivery_note.items[0].reference_doctype, "Drug Prescription")
		self.assertIn("Once a day", delivery_note.items[0].description)

	def test_consumable_row_is_not_read_as_a_prescription(self):
		delivery_note = self.make_delivery_note(CONSUMABLE_INVOICE_ITEM, DRUG_INVOICE_ITEM)

		update_dosage_details(delivery_note)

		self.assertFalse(delivery_note.items[0].reference_doctype)
		self.assertEqual(delivery_note.items[1].reference_name, DRUG_PRESCRIPTION)

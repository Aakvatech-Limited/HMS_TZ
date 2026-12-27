import frappe

from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION, CatalogueEntries
from hms_tz.hms_tz.setup_screens.jubilee_items import JubileeItems


def add_jubilee_codes(company, service_type, created):
	"""Put the company's Jubilee code on the Item of each new service; return how many got one.

	created holds (record, starter name, NHIF code). Only an item with exactly the service's name is taken.
	"""
	customer = frappe.db.get_value("HMS TZ Setting", {"company": company}, "jubilee_customer_name")
	if not customer or not created:
		return 0
	items = JubileeItems(company)
	catalogue = CatalogueEntries()
	added = 0
	for record, starter_name, nhif_code in created:
		item = record if service_type == CONSULTATION else frappe.db.get_value(service_type, record, "item")
		filters = {"parenttype": "Item", "parent": item, "customer_name": customer}
		if not item or frappe.db.exists("Item Customer Detail", filters):
			continue
		entry = catalogue.find(service_type, starter_name, nhif_code) or {}
		code = items.get_exact_code(entry.get("jubilee_item_name") or record, service_type)
		if code:
			added += add_code(item, customer, code)
	return added


def add_code(item, customer, code):
	"""The service is already created, so a code that cannot be saved is only logged."""
	frappe.db.savepoint("jubilee_code")
	try:
		doc = frappe.get_doc("Item", item)
		doc.append("customer_items", {"customer_name": customer, "ref_code": code})
		doc.save(ignore_permissions=True)
	except frappe.ValidationError:
		frappe.db.rollback(save_point="jubilee_code")
		frappe.log_error(title="Jubilee code not added", reference_doctype="Item", reference_name=item)
		frappe.clear_messages()
		return 0
	return 1

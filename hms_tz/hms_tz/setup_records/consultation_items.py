import frappe

from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_knowledge import CONSULTATION as NHIF_CONSULTATION
from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION, CatalogueEntries
from hms_tz.hms_tz.setup_records.standard_records import get_coded_items, get_nhif_customer

# Tag of the consultation items users add or import, whose name and code need not say what they are.
CONSULTATION_TAG = "Consultation Item"


def get_consultation_items(company):
	"""Names of the consultation Items, which have no template to tell them apart."""
	return sorted(set(get_catalogue_items(company)) | set(get_marked_items()))


def get_catalogue_items(company):
	"""Items named as a consultation row or holding its NHIF code."""
	rows = CatalogueEntries().get_rows(CONSULTATION).values()
	codes = {row["nhif_code"] for row in rows}
	coded = get_coded_items(get_nhif_customer(company))
	names = [row["item_name"] for row in rows]
	names += [item for item, code in coded.items() if code in codes]
	return frappe.get_all("Item", filters={"name": ["in", names or [""]]}, pluck="name")


def get_marked_items():
	"""Items tagged as consultations or made from NHIF consultations."""
	mappings = frappe.get_all(
		"NHIF Template Mapping", filters={"proposed_doctype": NHIF_CONSULTATION}, pluck="name"
	)
	created = frappe.get_all(
		"NHIF Template Mapping Record",
		filters={"parent": ["in", mappings or [""]], "reference_doctype": "Item"},
		pluck="reference_name",
	)
	items = frappe.get_all("Item", filters={"name": ["in", created or [""]]}, pluck="name")
	tagged = frappe.get_all("Item", filters={"_user_tags": ["like", f"%{CONSULTATION_TAG}%"]}, pluck="name")
	return [*items, *tagged]

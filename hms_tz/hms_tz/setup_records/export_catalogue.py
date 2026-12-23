"""Writes the starter catalogue files from a reference site; needs only frappe, so any bench can run it.

python export_catalogue.py <site> <sites folder>
"""

import html
import json
import os
import re
import sys

import frappe
from frappe.model import table_fields

# Not imported from standard_records, which needs hms_tz installed on the reference site.
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "setup_data")

# The field that names each record; names differ only by case on a case-insensitive database.
TEMPLATE_NAME_FIELDS = {
	"Lab Test Template": "lab_test_code",
	"Radiology Examination Template": "procedure_name",
	"Clinical Procedure Template": "template",
	"Medication": "medication_name",
	"Therapy Type": "therapy_type",
}
DATA_FILES = {
	"Lab Test Template": "lab.json",
	"Radiology Examination Template": "radiology.json",
	"Clinical Procedure Template": "procedure.json",
	"Medication": "medication.json",
	"Therapy Type": "therapy.json",
}
# Names that belong to one facility or one programme, or that carry a price, not to a starter catalogue.
FACILITY_NAMES = re.compile(
	r"\b(ALAF|Ayush\w*|NHIF|NIMR|NACP)\b|\d[\d,.]*\s*(TSH|TZS)|\b\d+\s?k\b", re.IGNORECASE
)
# Each facility sets its own prices, rooms, Items and insurer codes.
SKIPPED_FIELDS = {
	"item",
	"company_options",
	"points_of_care",
	"healthcare_service_unit",
	"staff_role",
	"is_billable",
	"disabled",
	"change_in_item",
	"allowed_price_lists",
	"medical_code",
	"medical_code_standard",
	"healthcare_notes_template",
	"clinical_procedure_check_list_template",
	"items",
	"nursing_tasks",
}
KEPT_LINKS = {
	"Item Group",
	"Medical Department",
	"Modality Type",
	"Lab Test UOM",
	"Lab Test Sample",
	"Lab Test Template",
	"UOM",
	"Dosage Form",
	"Medication Class",
	"Body Part",
	"Medication Category",
}
PLAIN_TEXT_TYPES = ("Data", "Small Text", "Long Text")
NO_VALUE = (None, "", 0, 0.0)
LAYOUT_TYPES = ("Section Break", "Column Break", "Tab Break", "Button", "HTML", "Heading", "Image")


def is_kept(docfield):
	if docfield.fieldname in SKIPPED_FIELDS or docfield.fieldtype in LAYOUT_TYPES:
		return False
	if "rate" in docfield.fieldname.split("_"):
		return False
	return docfield.fieldtype != "Link" or docfield.options in KEPT_LINKS


def get_values(doc):
	values = {}
	for docfield in doc.meta.fields:
		value = doc.get(docfield.fieldname)
		if not is_kept(docfield) or value in NO_VALUE or value == []:
			continue
		if isinstance(value, str):
			value = value.strip()
			if docfield.fieldtype in PLAIN_TEXT_TYPES:
				value = html.unescape(value)
		if docfield.fieldtype in table_fields:
			rows = [get_values(row) for row in value]
			value = [row for row in rows if row]
		values[docfield.fieldname] = value
	return values


def export_doctype(doctype, directory):
	name_field = TEMPLATE_NAME_FIELDS[doctype]
	names = frappe.get_all(doctype, filters={"disabled": 0}, pluck="name", order_by="creation asc")
	rows = []
	seen = set()
	for name in names:
		doc = frappe.get_doc(doctype, name)
		key = doc.get(name_field).strip().lower()
		titles = f"{key} {doc.get(doc.meta.title_field or name_field)}"
		if FACILITY_NAMES.search(titles) or key in seen:
			continue
		seen.add(key)
		rows.append(get_values(doc))
	file_name = os.path.join(directory, DATA_FILES[doctype])
	with open(file_name, "w") as file:
		json.dump(rows, file, indent=1, ensure_ascii=False, sort_keys=True)
		file.write("\n")
	print(f"{doctype}: {len(rows)} of {len(names)}")


if __name__ == "__main__":
	site, sites_path = sys.argv[1:3]
	frappe.init(site=site, sites_path=sites_path)
	frappe.connect()
	for doctype in TEMPLATE_NAME_FIELDS:
		export_doctype(doctype, DATA_DIR)

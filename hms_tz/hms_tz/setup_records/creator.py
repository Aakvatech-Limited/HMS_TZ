import os

import frappe
from frappe import _
from frappe.model import table_fields

from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import NHIFTemplateCreator
from hms_tz.hms_tz.setup_records.standard_records import (
	DATA_DIR,
	create_template_masters,
	get_nhif_customer,
)

# Service groups in creation order: (DocType, name field, Setup Status check of the facility offering it).
SERVICE_GROUPS = (
	("Lab Test Template", "lab_test_code", "offers_lab_tests"),
	("Radiology Examination Template", "procedure_name", "offers_radiology"),
	("Clinical Procedure Template", "template", "offers_procedures"),
	("Therapy Type", "therapy_type", "offers_therapies"),
	("Medication", "medication_name", "offers_medications"),
)
DATA_FILES = {
	"Lab Test Template": "lab.json",
	"Radiology Examination Template": "radiology.json",
	"Clinical Procedure Template": "procedure.json",
	"Medication": "medication.json",
	"Therapy Type": "therapy.json",
}
# Simple masters the templates link to; a missing one is created from its name.
NAME_ONLY_MASTERS = (
	"Medical Department",
	"Lab Test UOM",
	"Lab Test Sample",
	"Body Part",
	"Medication Category",
	"Healthcare Points of Care",
)
STARTER_STEP = {
	"key": "starter_catalogue",
	"label": "Starter catalogue",
	"method": "hms_tz.hms_tz.setup_records.creator.create_starter_catalogue",
}


def load_templates(doctype):
	return frappe.get_file_json(os.path.join(DATA_DIR, DATA_FILES[doctype]))


def create_starter_catalogue(setting, progress):
	"""Setup runner step: add the missing starter templates of the service groups, unless NHIF is on."""
	if frappe.db.get_value("HMS TZ Setting", setting, "enable_nhif_api"):
		return _("Skipped: NHIF is on, so templates are built from NHIF items")
	return StarterCatalogue(setting, progress).create()


def has_uncoded_starter_templates(nhif):
	"""Whether a service of the starter files exists without an NHIF code."""
	coded = nhif.coded_items
	for doctype, name_field, _flag in SERVICE_GROUPS:
		names = [values[name_field] for values in load_templates(doctype)]
		items = frappe.get_all(doctype, filters={"name": ["in", names or [""]]}, pluck="item")
		if any(item and item not in coded for item in items):
			return True
	return False


class StarterCatalogue:
	"""Creates starter templates with their NHIF code, and no price or company options; the facility adds those.

	A template that exists is never changed, so edits made before a run again are kept. A service whose NHIF
	code an Item held before the run is not created.
	"""

	def __init__(self, setting, progress):
		self.setting = setting
		self.progress = progress
		self.status = frappe.get_doc("Setup Status", setting)
		self.masters = set()
		self.nhif = None
		self.held_codes = set()

	def create(self):
		company = frappe.db.get_value("HMS TZ Setting", self.setting, "company")
		create_template_masters(company)
		if get_nhif_customer(company):
			self.nhif = NHIFTemplateCreator(company)
			self.held_codes = set(self.nhif.coded_items.values())
		groups = [group for group in SERVICE_GROUPS if self.status.get(group[2])]
		records = {doctype: load_templates(doctype) for doctype, _name_field, _flag in groups}
		self.progress.set_total(sum(len(rows) for rows in records.values()))
		for doctype, name_field, _flag in groups:
			for values in sorted(records[doctype], key=self.is_grouped_test):
				self.progress.advance(added=int(self.insert(doctype, name_field, values)))
		total = sum(len(rows) for rows in records.values())
		return _("{0} starter templates in {1} service groups").format(total, len(groups))

	def is_grouped_test(self, values):
		"""Grouped lab tests link to the single tests, so they come last."""
		return values.get("lab_test_template_type") == "Grouped"

	def insert(self, doctype, name_field, values):
		code = values.get("nhif_code")
		if frappe.db.exists(doctype, values[name_field]) or code in self.held_codes:
			return False
		point_of_care = frappe.get_meta(doctype).get_field("points_of_care")
		if point_of_care and point_of_care.default:
			self.has_record(point_of_care.options, point_of_care.default)
		doc = frappe.get_doc({"doctype": doctype, "is_billable": 0, **self.get_values(doctype, values)})
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)
		self.add_nhif_code(doctype, doc.name, code)
		return True

	def add_nhif_code(self, doctype, name, code):
		"""Put the code on the template's Item, unless it took an existing Item that holds a code."""
		item = frappe.db.get_value(doctype, name, "item") if self.nhif and code else None
		if item and not self.nhif.get_codes(item):
			self.nhif.add_code(item, code)

	def get_values(self, doctype, values):
		"""The values that the DocType still has, with links to records that exist or that this step creates."""
		meta = frappe.get_meta(doctype)
		clean = {}
		for fieldname, value in values.items():
			docfield = meta.get_field(fieldname)
			if not docfield:
				continue
			if docfield.fieldtype in table_fields:
				rows = [self.get_values(docfield.options, row) for row in value]
				clean[fieldname] = [row for row in rows if self.has_required_links(docfield.options, row)]
			elif docfield.fieldtype != "Link" or self.has_record(docfield.options, value):
				clean[fieldname] = value
		return clean

	def has_required_links(self, doctype, values):
		"""Whether a child row still holds its required links, which it loses when their record is not in the catalogue."""
		return all(
			values.get(docfield.fieldname)
			for docfield in frappe.get_meta(doctype).fields
			if docfield.reqd and docfield.fieldtype == "Link"
		)

	def has_record(self, doctype, name):
		if doctype in NAME_ONLY_MASTERS and (doctype, name) not in self.masters:
			self.insert_master(doctype, name)
		return frappe.db.exists(doctype, name)

	def insert_master(self, doctype, name):
		self.masters.add((doctype, name))
		if frappe.db.exists(doctype, name):
			return
		autoname = frappe.get_meta(doctype).autoname or ""
		values = {autoname.removeprefix("field:"): name} if autoname.startswith("field:") else {}
		doc = frappe.get_doc({"doctype": doctype, **values})
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True, set_name=name)

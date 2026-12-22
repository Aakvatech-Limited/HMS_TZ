import os

import frappe
from frappe import _
from frappe.model import table_fields

from hms_tz.hms_tz.doctype.setup_status.catalogue import STARTER_SOURCE, get_skip_text, lock_catalogue_source
from hms_tz.hms_tz.doctype.setup_status.setup_status import complete_setup_step
from hms_tz.hms_tz.standard_records.standard_records import create_template_masters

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
	"method": "hms_tz.hms_tz.starter_catalogue.creator.create_starter_catalogue",
}


def load_templates(doctype):
	return frappe.get_file_json(os.path.join(os.path.dirname(__file__), DATA_FILES[doctype]))


def create_starter_catalogue(setting, progress):
	"""Setup runner step: add the missing starter templates of the service groups the facility offers."""
	skipped = get_skip_text(setting, STARTER_SOURCE)
	if skipped:
		return skipped
	return StarterCatalogue(setting, progress).create()


class StarterCatalogue:
	"""Creates starter templates with no price, company options or insurer code; the facility adds those.

	A template that exists is never changed, so edits made before a run again are kept.
	"""

	def __init__(self, setting, progress):
		self.setting = setting
		self.progress = progress
		self.status = frappe.get_doc("Setup Status", setting)
		self.masters = set()

	def create(self):
		create_template_masters(frappe.db.get_value("HMS TZ Setting", self.setting, "company"))
		groups = [group for group in SERVICE_GROUPS if self.status.get(group[2])]
		records = {doctype: load_templates(doctype) for doctype, _name_field, _flag in groups}
		self.progress.set_total(sum(len(rows) for rows in records.values()))
		for doctype, name_field, _flag in groups:
			for values in sorted(records[doctype], key=self.is_grouped_test):
				self.progress.advance(added=int(self.insert(doctype, name_field, values)))
			complete_setup_step(self.setting, doctype)
		if self.progress.added:
			lock_catalogue_source(self.setting, STARTER_SOURCE)
		total = sum(len(rows) for rows in records.values())
		return _("{0} starter templates in {1} service groups").format(total, len(groups))

	def is_grouped_test(self, values):
		"""Grouped lab tests link to the single tests, so they come last."""
		return values.get("lab_test_template_type") == "Grouped"

	def insert(self, doctype, name_field, values):
		if frappe.db.exists(doctype, values[name_field]):
			return False
		point_of_care = frappe.get_meta(doctype).get_field("points_of_care")
		if point_of_care and point_of_care.default:
			self.has_record(point_of_care.options, point_of_care.default)
		doc = frappe.get_doc({"doctype": doctype, "is_billable": 0, **self.get_values(doctype, values)})
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)
		return True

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

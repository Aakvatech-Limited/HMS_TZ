import frappe
from frappe import _

from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_knowledge import get_knowledge
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import (
	NHIFTemplateCreator,
	create_service_item,
	fill_links,
)
from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION, SERVICE_GROUPS, load_templates
from hms_tz.hms_tz.setup_records.standard_records import create_template_masters, get_nhif_customer
from hms_tz.hms_tz.setup_records.template_details import RowValues

STARTER_STEP = {
	"key": "starter_catalogue",
	"label": "Starter catalogue",
	"method": "hms_tz.hms_tz.setup_records.creator.create_starter_catalogue",
}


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


class StarterCatalogue(RowValues):
	"""Creates starter templates with their NHIF code, and no price or company options; the facility adds those.

	A template that exists is never changed, so edits made before a run again are kept. A service whose NHIF
	code an Item held before the run is not created.
	"""

	def __init__(self, setting, progress):
		super().__init__()
		self.setting = setting
		self.progress = progress
		self.status = frappe.get_doc("Setup Status", setting)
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
		consultations = load_templates(CONSULTATION)
		total = sum(len(rows) for rows in records.values())
		self.progress.set_total(total + len(consultations))
		for doctype, name_field, _flag in groups:
			for values in sorted(records[doctype], key=self.is_grouped_test):
				self.progress.advance(added=int(self.insert(doctype, name_field, values)))
		for values in consultations:
			self.progress.advance(added=int(self.insert_consultation(values)))
		return _("{0} starter templates in {1} service groups, {2} consultation items").format(
			total, len(groups), len(consultations)
		)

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

	def insert_consultation(self, values):
		"""A consultation is only an Item; a new one fills the visit type field its name belongs to."""
		name, code = values["item_name"], values["nhif_code"]
		if frappe.db.exists("Item", name) or code in self.held_codes:
			return False
		knowledge = get_knowledge()
		create_service_item(name, knowledge.get_item_group("Item"))
		if self.nhif:
			self.nhif.add_code(name, code)
		fill_links(name, filter(None, [knowledge.get_consultation_link(name)]))
		return True

	def add_nhif_code(self, doctype, name, code):
		"""Put the code on the template's Item, unless it took an existing Item that holds a code."""
		item = frappe.db.get_value(doctype, name, "item") if self.nhif and code else None
		if item and not self.nhif.get_codes(item):
			self.nhif.add_code(item, code)

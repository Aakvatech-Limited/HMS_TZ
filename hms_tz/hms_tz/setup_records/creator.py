from collections import Counter
from functools import cached_property

import frappe
from frappe import _

from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_knowledge import get_knowledge
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import (
	NAME_FIELDS as TEMPLATE_NAME_FIELDS,
)
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import (
	NHIFTemplateCreator,
	clean_error,
	create_service_item,
	fill_links,
	get_edited_fields,
)
from hms_tz.hms_tz.setup_records.catalogue_entries import (
	CONSULTATION,
	NAME_FIELDS,
	SERVICE_GROUPS,
	load_templates,
)
from hms_tz.hms_tz.setup_records.consultation_items import CONSULTATION_TAG, get_consultation_items
from hms_tz.hms_tz.setup_records.jubilee_codes import add_jubilee_codes
from hms_tz.hms_tz.setup_records.renamed_rows import get_renamed, mark_renamed
from hms_tz.hms_tz.setup_records.service_units import set_template_unit
from hms_tz.hms_tz.setup_records.standard_records import (
	create_template_masters,
	get_coded_items,
	get_nhif_customer,
)
from hms_tz.hms_tz.setup_records.template_details import RowValues

# The template fields its Item is coded and named from.
ITEM_NAME_FIELDS = ("item_code", "item_name", "lab_test_code")


def has_uncoded_starter_templates(coded):
	"""Whether a service of the starter files exists without an NHIF code; coded holds the Items that have one."""
	for doctype, name_field in SERVICE_GROUPS:
		names = [values[name_field] for values in load_templates(doctype)]
		items = frappe.get_all(doctype, filters={"name": ["in", names or [""]]}, pluck="item")
		if any(item and item not in coded for item in items):
			return True
	return False


class StarterCatalogue(RowValues):
	"""Creates the chosen starter services with their NHIF code, and no price or company options.

	A service that exists is never changed. A service whose own NHIF code another service of its type holds
	is not created; a code that several starter rows share does not block the others. A grouped lab test
	brings the tests it is made of.
	"""

	def __init__(self, company):
		super().__init__()
		self.company = company
		self.customer = get_nhif_customer(company)
		self.jubilee_count = 0

	@cached_property
	def nhif(self):
		"""Puts codes on Items. It adds missing masters, so only creation asks for it."""
		return NHIFTemplateCreator(self.company) if self.customer else None

	def get_taken(self, doctype):
		"""Names of the starter services of the DocType that must not be created again."""
		name_field = NAME_FIELDS[doctype]
		rows = load_templates(doctype)
		names = [row[name_field] for row in rows]
		record_doctype = "Item" if doctype == CONSULTATION else doctype
		existing = frappe.get_all(record_doctype, filters={"name": ["in", names or [""]]}, pluck="name")
		existing = {name.lower() for name in existing}
		renamed = get_renamed(doctype)
		held = self.get_held_codes(doctype)
		shared = {code for code, count in Counter(row.get("nhif_code") for row in rows).items() if count > 1}
		held -= shared
		return {
			row[name_field]
			for row in rows
			if row[name_field].lower() in existing
			or row[name_field] in renamed
			or row.get("nhif_code") in held
		}

	def get_held_codes(self, doctype):
		"""The NHIF codes on the Items of the existing services of the type."""
		if doctype == CONSULTATION:
			items = get_consultation_items(self.company)
		else:
			items = frappe.get_all(doctype, pluck="item")
		coded = get_coded_items(self.customer) if self.customer else {}
		return {coded[item] for item in items if item in coded}

	def get_components(self, doctype):
		"""{name: (components to create with it, components nothing can create)} of the grouped rows."""
		name_field = NAME_FIELDS[doctype]
		rows = {row[name_field]: row for row in load_templates(doctype)}
		grouped = {name: get_linked_tests(row) for name, row in rows.items() if get_linked_tests(row)}
		if not grouped:
			return {}
		links = {link for linked in grouped.values() for link in linked}
		existing = frappe.get_all(doctype, filters={"name": ["in", list(links)]}, pluck="name")
		existing = {name.lower() for name in [*existing, *get_renamed(doctype)]}
		taken = self.get_taken(doctype)
		components = {}
		for name in grouped:
			needs, missing, pending, seen = [], [], list(grouped[name]), {name}
			while pending:
				link = pending.pop(0)
				if link in seen or link.lower() in existing:
					continue
				seen.add(link)
				if link in rows and link not in taken:
					needs.append(link)
					pending.extend(grouped.get(link, []))
				else:
					missing.append(link)
			components[name] = (needs, missing)
		return components

	def create(self, doctype, names, edits=None):
		"""Create the named starter services that are not taken; return how many were created and {name: error}.

		edits holds what the user changed on a row: {starter name: {column: value}}.
		"""
		create_template_masters(self.company)
		name_field = NAME_FIELDS[doctype]
		components = self.get_components(doctype)
		edits = dict(edits or {})
		chosen = set(names)
		for name in names:
			needs = components.get(name, ([], []))[0]
			chosen.update(needs)
			# A test brought in by a grouped test is done where that test is, unless given its own unit.
			unit = edits.get(name, {}).get("service_unit")
			for need in needs if unit else []:
				edits[need] = {"service_unit": unit, **edits.get(need, {})}
		chosen -= self.get_taken(doctype)
		rows = [row for row in load_templates(doctype) if row[name_field] in chosen]
		created, errors = [], {}
		for values in sorted(rows, key=self.is_grouped_test):
			frappe.db.savepoint("starter_catalogue")
			try:
				record = self.insert(doctype, values, edits.get(values[name_field]))
				created.append((record, values[name_field], values.get("nhif_code")))
			except Exception as error:
				frappe.db.rollback(save_point="starter_catalogue")
				frappe.log_error(
					title=f"Starter {doctype} not created: {values[name_field]}"[:140],
					reference_doctype="HMS TZ Setting",
					reference_name=frappe.db.get_value("HMS TZ Setting", {"company": self.company}),
				)
				errors[values[name_field]] = clean_error(str(error))
			finally:
				frappe.clear_messages()
		self.jubilee_count = add_jubilee_codes(self.company, doctype, created)
		return len(created), errors

	def is_grouped_test(self, values):
		"""Grouped lab tests link to the single tests, so they come last."""
		return values.get("lab_test_template_type") == "Grouped"

	def insert(self, doctype, values, edit=None):
		edit = edit or {}
		if doctype == CONSULTATION:
			return self.insert_consultation(values, edit)
		key = values[NAME_FIELDS[doctype]]
		values = {**link_renamed_tests(doctype, values), **get_edited_fields(doctype, edit)}
		if edit.get("name"):
			values = rename_row(doctype, values, edit["name"])
		missing = [test for test in get_linked_tests(values) if not frappe.db.exists(doctype, test)]
		if missing:
			frappe.throw(_("It is made of tests that do not exist: {0}").format(", ".join(missing)))
		point_of_care = frappe.get_meta(doctype).get_field("points_of_care")
		if point_of_care and point_of_care.default:
			self.has_record(point_of_care.options, point_of_care.default)
		doc = frappe.get_doc({"doctype": doctype, "is_billable": 0, **self.get_values(doctype, values)})
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)
		self.add_nhif_code(doctype, doc.name, values.get("nhif_code"))
		set_template_unit(doctype, doc.name, self.company, edit.get("service_unit"))
		if edit.get("name"):
			mark_renamed(doctype, doc.name, key)
		return doc.name

	def insert_consultation(self, values, edit):
		"""A consultation is only an Item; a new one fills the visit type field its starter name belongs to."""
		new_name = edit.get("name")
		name = new_name or values["item_name"]
		knowledge = get_knowledge()
		create_service_item(name, edit.get("item_group") or knowledge.get_item_group("Item"))
		if self.nhif:
			self.nhif.add_code(name, values["nhif_code"])
		fill_links(name, filter(None, [knowledge.get_consultation_link(values["item_name"])]))
		if new_name:
			mark_renamed(CONSULTATION, name, values["item_name"])
			frappe.get_doc("Item", name).add_tag(CONSULTATION_TAG)
		return name

	def add_nhif_code(self, doctype, name, code):
		"""Put the code on the template's Item, unless it took an existing Item that holds a code."""
		item = frappe.db.get_value(doctype, name, "item") if self.nhif and code else None
		if item and not self.nhif.get_codes(item):
			self.nhif.add_code(item, code)


def get_linked_tests(values):
	"""The lab tests a starter row is made of."""
	rows = values.get("lab_test_groups") or []
	return [row["lab_test_template"] for row in rows if row.get("lab_test_template")]


def rename_row(doctype, values, new_name):
	"""The starter row under the user's name, which its Item takes too; its details and NHIF code stay."""
	name_field = NAME_FIELDS[doctype]
	old = {values[name_field], values.get("lab_test_name")}
	renamed = {
		field: new_name
		for field in TEMPLATE_NAME_FIELDS[doctype]
		if values.get(field) in old or field in ITEM_NAME_FIELDS
	}
	if "lab_test_name" in TEMPLATE_NAME_FIELDS[doctype]:
		renamed["lab_test_name"] = new_name
	return {**values, **renamed, name_field: new_name}


def link_renamed_tests(doctype, values):
	"""The grouped test linked to its tests under the names they were created with."""
	if not get_linked_tests(values):
		return values
	renamed = get_renamed(doctype)
	rows = [
		{**row, "lab_test_template": renamed.get(row.get("lab_test_template"), row.get("lab_test_template"))}
		for row in values["lab_test_groups"]
	]
	return {**values, "lab_test_groups": rows}

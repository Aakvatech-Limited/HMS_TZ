# Copyright (c) 2026, Aakvatech and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder import DocType
from frappe.utils import now_datetime

from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_classifier import NHIFClassifier
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_knowledge import (
	CONSULTATION,
	IGNORE,
	TEMPLATE_DOCTYPES,
	get_entry,
	get_knowledge,
)
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import NHIFTemplateCreator
from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION as CONSULTATION_SERVICE
from hms_tz.hms_tz.setup_records.jubilee_codes import add_jubilee_codes
from hms_tz.hms_tz.setup_records.standard_records import create_template_masters

NHIF_ITEM_FIELDS = ("itemcode", "itemname", "itemtypeid", "servicetypeid", "strength", "dosage")


class NHIFTemplateMapping(Document):
	"""What one NHIF code becomes on the site: the proposal, the user's decision and the records it made."""

	def confirm(self):
		"""Accept the proposal; Ignore needs no records, anything else waits to be created."""
		self.status = "Ignored" if self.proposed_doctype == IGNORE else "Confirmed"
		self.confirmed_by = frappe.session.user
		self.confirmed_on = now_datetime()

	def set_created(self, records):
		self.status = "Created"
		self.error = None
		self.set("created_records", records)
		self.save(ignore_permissions=True)

	def set_failed(self, error):
		self.status = "Failed"
		self.error = error
		self.save(ignore_permissions=True)


def classify_new_nhif_items(company):
	"""Add a mapping for each active NHIF item of the company's price package that has none yet."""
	create_template_masters(company)
	classifier = NHIFClassifier(extra_entries=get_confirmed_entries())
	items = get_new_nhif_items(company)
	for item in items:
		frappe.get_doc(
			{
				"doctype": "NHIF Template Mapping",
				"nhif_code": item.itemcode,
				"nhif_item_name": item.itemname,
				"item_type_id": item.itemtypeid,
				"service_type_id": item.servicetypeid,
				"strength": item.strength,
				"dosage": item.dosage,
				**classifier.classify(item),
			}
		).insert(ignore_permissions=True)
	return len(items)


def get_new_nhif_items(company):
	"""Active NHIF items priced for the company that have no mapping, one per code."""
	nhif_item = DocType("NHIF Item")
	package = DocType("NHIF Price Package")
	mapping = DocType("NHIF Template Mapping")
	rows = (
		frappe.qb.from_(nhif_item)
		.select(*[nhif_item[field] for field in NHIF_ITEM_FIELDS])
		.where(nhif_item.isactive == 1)
		.where(
			nhif_item.itemcode.isin(
				frappe.qb.from_(package).select(package.itemcode).where(package.company == company)
			)
		)
		.where(nhif_item.itemcode.notin(frappe.qb.from_(mapping).select(mapping.nhif_code)))
		.orderby(nhif_item.itemcode)
	).run(as_dict=True)
	return list({row.itemcode: row for row in rows}.values())


def get_confirmed_entries():
	"""Name match entries of the templates users confirmed on this site, so later downloads need less review."""
	knowledge = get_knowledge()
	rows = frappe.get_all(
		"NHIF Template Mapping",
		filters={"confirmed_by": ["is", "set"], "proposed_doctype": ["in", TEMPLATE_DOCTYPES]},
		fields=["nhif_item_name", "proposed_doctype", "medication_class"],
	)
	return [
		get_entry(row.proposed_doctype, row.nhif_item_name, row.medication_class, knowledge) for row in rows
	]


def create_mappings(company, names, edits=None):
	"""Create the records of the mappings; a failed mapping keeps its error and the others go on."""
	creator = NHIFTemplateCreator(company, edits)
	return [create_mapping(creator, name) for name in names]


def create_mapping(creator, name):
	mapping = frappe.get_doc("NHIF Template Mapping", name)
	frappe.db.savepoint("nhif_template_mapping")
	try:
		mapping.set_created(creator.create(mapping))
	except Exception as error:
		frappe.db.rollback(save_point="nhif_template_mapping")
		frappe.log_error(
			title=_("NHIF template creation failed for {0}").format(name),
			reference_doctype="NHIF Template Mapping",
			reference_name=name,
		)
		mapping.reload()
		mapping.set_failed(str(error))
	finally:
		frappe.clear_messages()
	return mapping.status


def confirm_and_create(company, filters, edits=None):
	"""Confirm the mappings that match the filters, then create their records."""
	names = frappe.get_all("NHIF Template Mapping", filters=filters, pluck="name", order_by="nhif_code asc")
	to_create = []
	for name in names:
		mapping = frappe.get_doc("NHIF Template Mapping", name)
		mapping.confirm()
		mapping.save(ignore_permissions=True)
		if mapping.status == "Confirmed":
			to_create.append(name)
	return create_mappings(company, to_create, edits)


def accept_proposals(company, proposed_doctype):
	"""Screen action: accept every proposed or review mapping of one proposed doctype and create its records."""
	confirm_and_create_with_jubilee_codes(
		company, {"status": ["in", ["Proposed", "Review"]], "proposed_doctype": proposed_doctype}
	)


def retry_failed(company):
	"""Screen action: confirm and create again every failed mapping."""
	confirm_and_create_with_jubilee_codes(company, {"status": "Failed"})


def confirm_and_create_with_jubilee_codes(company, filters):
	"""For the screen actions; Review and create adds the Jubilee codes itself."""
	names = frappe.get_all("NHIF Template Mapping", filters=filters, pluck="name")
	confirm_and_create(company, filters)
	for service_type, created in get_new_services(names).items():
		add_jubilee_codes(company, service_type, created)


def get_new_services(names):
	"""{service type: [(record, name, NHIF code)]} of the services the mappings made."""
	consultations = set(
		frappe.get_all(
			"NHIF Template Mapping",
			filters={"name": ["in", names or [""]], "proposed_doctype": CONSULTATION},
			pluck="name",
		)
	)
	rows = frappe.get_all(
		"NHIF Template Mapping Record",
		filters={"parent": ["in", names or [""]], "action": "Created"},
		fields=["parent", "reference_doctype", "reference_name"],
	)
	services = {}
	for row in rows:
		service_type = row.reference_doctype
		if service_type == "Item" and row.parent in consultations:
			service_type = CONSULTATION_SERVICE
		elif service_type not in TEMPLATE_DOCTYPES:
			continue
		services.setdefault(service_type, []).append((row.reference_name, row.reference_name, row.parent))
	return services

# Copyright (c) 2026, Aakvatech and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION
from hms_tz.hms_tz.setup_records.consultation_items import get_consultation_items
from hms_tz.hms_tz.setup_screens.template_coverage import get_templates_without_service_unit

# Setup DocType -> (DocType holding its company link, company field). None counts any record.
SETUP_STEPS = {
	"HMS TZ Setting": ("HMS TZ Setting", "company"),
	"Healthcare Insurance Company": ("Healthcare Insurance Company", "company"),
	"Healthcare Insurance Coverage Plan": ("Healthcare Insurance Coverage Plan", "company"),
	"Healthcare Practitioner": ("Healthcare Practitioner", "hms_tz_company"),
	"Healthcare Service Unit": ("Healthcare Service Unit", "company"),
	"Healthcare Service Unit Type": None,
	"Medical Department": None,
	"Healthcare Service Insurance Coverage": ("Healthcare Service Insurance Coverage", "company"),
	"Price List": None,
	"Item Price": None,
	"Mode of Payment": ("Mode of Payment Account", "company"),
	"Appointment Type": None,
	"Healthcare Card Verifier": None,
	"Lab Test Template": ("Healthcare Company Option", "company"),
	"Radiology Examination Template": ("Healthcare Company Option", "company"),
	"Clinical Procedure Template": ("Healthcare Company Option", "company"),
	"Medication": ("Healthcare Company Option", "company"),
	"Therapy Type": ("Healthcare Company Option", "company"),
	"Accounting Dimension": None,
	"Item Customer Detail": None,
	"POS Profile": ("POS Profile", "company"),
	"User": None,
	"User Permission": None,
	"Email Account": None,
}

# Steps ticked by their screen once its work is done, not by the first record of the DocType.
SCREEN_STEPS = ("Item Customer Detail", "User", "User Permission")

# Steps done only while every enabled template has a service unit of the company, so they can be unticked.
TEMPLATE_STEPS = tuple(
	document_type
	for document_type, link in SETUP_STEPS.items()
	if link == ("Healthcare Company Option", "company")
)

# Steps checked on every load, so they can be unticked.
RECHECKED_STEPS = (*TEMPLATE_STEPS, "Email Account")

# Checks ticked once a first record of the service exists; the setup screen of the service shows from then.
CREATED_CHECKS = {
	"Lab Test Template": "lab_templates_done",
	"Radiology Examination Template": "radiology_templates_done",
	"Clinical Procedure Template": "procedure_templates_done",
	"Therapy Type": "therapy_types_done",
	"Medication": "medications_done",
	CONSULTATION: "consultation_items_done",
}

# Each company gets a root group automatically, so only rooms count. Only the default outgoing account
# sends the welcome email.
STEP_FILTERS = {
	"Healthcare Service Unit": [["is_group", "=", 0]],
	"Email Account": [["enable_outgoing", "=", 1], ["default_outgoing", "=", 1]],
}


class SetupStatus(Document):
	"""Setup steps completed for one HMS TZ Setting."""

	def before_insert(self):
		self.add_missing_steps()

	def add_missing_steps(self):
		"""Add an unticked row for each setup DocType not listed yet."""
		listed = {row.document_type for row in self.steps}
		for document_type in SETUP_STEPS:
			if document_type not in listed:
				self.append("steps", {"document_type": document_type})

	def insert_missing_steps(self):
		"""Store the missing step rows without saving the document.

		The setup page and its sidebar load together, and saving the document would fail for one of them. The
		row name is fixed, so the request that comes second adds nothing.
		"""
		listed = len(self.steps)
		self.add_missing_steps()
		for row in self.steps[listed:]:
			row.name = f"{self.name}-{row.document_type}"
			row.db_insert(ignore_if_duplicate=True)
			# A later save of this document updates the row instead of inserting it again.
			row.__dict__.pop("__islocal", None)

	def get_step(self, document_type):
		for row in self.steps:
			if row.document_type == document_type:
				return row
		frappe.throw(_("{0} is not a setup step").format(document_type))

	def set_settings_complete(self, is_complete):
		if self.settings_complete != int(is_complete):
			self.settings_complete = int(is_complete)
			self.save(ignore_permissions=True)

	def validate_settings_complete(self):
		"""Gate for every setup stage after the settings page."""
		if not self.settings_complete:
			frappe.throw(
				_("Complete the settings page of {0} before the next setup stage.").format(
					self.hms_tz_setting
				),
				title=_("Settings Page Incomplete"),
			)

	@property
	def created(self):
		"""{DocType or Consultation: whether its check is ticked}."""
		return {service: bool(self.get(check)) for service, check in CREATED_CHECKS.items()}

	def mark_created_checks(self):
		"""Tick each open check whose service has a record, however it was made."""
		company = frappe.db.get_value("HMS TZ Setting", self.hms_tz_setting, "company")
		for service, check in CREATED_CHECKS.items():
			if not self.get(check) and has_created(service, company):
				self.set(check, 1)
				# The page may save this document next, so its timestamp stays.
				frappe.db.set_value(self.doctype, self.name, check, 1, update_modified=False)

	def mark_steps_with_records(self):
		"""Tick each open step whose DocType already has a record for the setting's company.

		A template step is checked every time, as new templates have no service unit yet, and so is the email
		step, as outgoing can be disabled again. Rows are written one
		by one: the setup page and its sidebar load together, and saving the document would fail for one of them.
		"""
		company = frappe.db.get_value("HMS TZ Setting", self.hms_tz_setting, "company")
		for row in self.steps:
			if row.document_type in SCREEN_STEPS or (
				row.completed and row.document_type not in RECHECKED_STEPS
			):
				continue
			completed = int(is_step_done(row.document_type, company))
			if completed != row.completed:
				row.completed = completed
				frappe.db.set_value(row.doctype, row.name, "completed", completed)


def has_created(service, company):
	if service == CONSULTATION:
		return bool(get_consultation_items(company))
	return bool(frappe.get_all(service, limit=1, pluck="name"))


def is_step_done(document_type, company):
	if document_type not in TEMPLATE_STEPS:
		return has_company_records(document_type, company)
	return bool(frappe.get_all(document_type, limit=1, pluck="name")) and not (
		get_templates_without_service_unit(document_type, company)
	)


def has_company_records(document_type, company):
	company_link = SETUP_STEPS[document_type]
	filters = [[*company_link, "=", company]] if company_link else []
	filters += STEP_FILTERS.get(document_type, [])
	return bool(frappe.get_all(document_type, filters=filters, limit=1, pluck="name"))


def get_setup_status(hms_tz_setting):
	"""The Setup Status of a setting, created with every step when it is missing."""
	if frappe.db.exists("Setup Status", hms_tz_setting):
		status = frappe.get_doc("Setup Status", hms_tz_setting)
		status.insert_missing_steps()
		return status
	return frappe.get_doc({"doctype": "Setup Status", "hms_tz_setting": hms_tz_setting}).insert(
		ignore_permissions=True
	)


def mark_company_status(company, fieldname):
	"""Tick one check of the company's Setup Status, such as nhif_prices_processed.

	Background jobs of one company run side by side, so the check is set with one update of the current row
	rather than a save of a document a parallel job may have changed since it was read.
	"""
	setting = frappe.db.get_value("HMS TZ Setting", {"company": company})
	if not setting:
		return
	get_setup_status(setting)
	frappe.db.set_value("Setup Status", setting, fieldname, 1)


def complete_setup_step(hms_tz_setting, document_type):
	"""Tick one setup step of a setting."""
	status = get_setup_status(hms_tz_setting)
	step = status.get_step(document_type)
	if not step.completed:
		step.completed = 1
		status.save(ignore_permissions=True)

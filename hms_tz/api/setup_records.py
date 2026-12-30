import frappe
from frappe import _
from frappe.utils import cint

from hms_tz.api.setup import SETTING_DOCTYPE, get_company_setup
from hms_tz.hms_tz.setup_screens.appointment_type import AppointmentType
from hms_tz.hms_tz.setup_screens.clinical_procedure_template import ClinicalProcedureTemplate
from hms_tz.hms_tz.setup_screens.consultation_item import ConsultationItem
from hms_tz.hms_tz.setup_screens.coverage import Coverage
from hms_tz.hms_tz.setup_screens.coverage_plan import CoveragePlan
from hms_tz.hms_tz.setup_screens.email_account import EmailAccount
from hms_tz.hms_tz.setup_screens.insurance_company import InsuranceCompany
from hms_tz.hms_tz.setup_screens.insurer_codes import InsurerCodes
from hms_tz.hms_tz.setup_screens.jubilee_update import JubileeUpdate
from hms_tz.hms_tz.setup_screens.lab_test_template import LabTestTemplate
from hms_tz.hms_tz.setup_screens.medical_department import MedicalDepartment
from hms_tz.hms_tz.setup_screens.medication import Medication
from hms_tz.hms_tz.setup_screens.mode_of_payment import ModeOfPayment
from hms_tz.hms_tz.setup_screens.nhif_item import NHIFItem
from hms_tz.hms_tz.setup_screens.nhif_scheme import NHIFScheme
from hms_tz.hms_tz.setup_screens.nhif_template_mapping import NHIFTemplateMapping
from hms_tz.hms_tz.setup_screens.nhif_update import NHIFUpdate
from hms_tz.hms_tz.setup_screens.pos_profile import PosProfile
from hms_tz.hms_tz.setup_screens.practitioner import Practitioner
from hms_tz.hms_tz.setup_screens.price_list import PriceList
from hms_tz.hms_tz.setup_screens.radiology_examination_template import RadiologyExaminationTemplate
from hms_tz.hms_tz.setup_screens.therapy_type import TherapyType
from hms_tz.hms_tz.setup_screens.user_account import UserAccount
from hms_tz.hms_tz.setup_screens.user_permission import UserPermission

# Setup screens of company records, by the key the page route passes.
SCREENS = {
	"doctors": Practitioner,
	"insurance_companies": InsuranceCompany,
	"coverage_plans": CoveragePlan,
	"visit_types": AppointmentType,
	"coverages": Coverage,
	"nhif_schemes": NHIFScheme,
	"nhif_updates": NHIFUpdate,
	"jubilee_updates": JubileeUpdate,
	"nhif_items": NHIFItem,
	"lab_templates": LabTestTemplate,
	"radiology_templates": RadiologyExaminationTemplate,
	"procedure_templates": ClinicalProcedureTemplate,
	"therapy_types": TherapyType,
	"medications": Medication,
	"consultation_items": ConsultationItem,
	"nhif_templates": NHIFTemplateMapping,
	"insurer_codes": InsurerCodes,
	"price_lists": PriceList,
	"modes_of_payment": ModeOfPayment,
	"pos_profiles": PosProfile,
	"medical_departments": MedicalDepartment,
	"users": UserAccount,
	"user_permissions": UserPermission,
	"email_accounts": EmailAccount,
}


def get_code_screen(company, permission="read"):
	"""The insurer codes screen of a company the user may see; its items and codes are that company's only."""
	screen = get_screen("insurer_codes", company)
	frappe.has_permission(screen.doctype, permission, throw=True)
	setting = frappe.db.get_value(SETTING_DOCTYPE, {"company": company})
	frappe.has_permission(SETTING_DOCTYPE, "read", doc=setting, throw=True)
	return screen


def get_screen(screen, company=None):
	if screen not in SCREENS:
		frappe.throw(_("{0} is not a setup screen").format(screen))
	return SCREENS[screen](company)


@frappe.whitelist()
def get_screen_fields(screen):
	"""The screen's labels, its fields in form order and the fields its list can be filtered by."""
	records = get_screen(screen)
	frappe.has_permission(records.doctype, "read", throw=True)
	return {
		"doctype": records.doctype,
		"label": records.label,
		"plural_label": records.plural_label,
		"title_field": records.title_field,
		"has_add_actions": records.has_add_actions,
		"has_import": records.has_import,
		"is_read_only": records.is_read_only,
		"has_child_rows": bool(records.child_table),
		"assigns_service_unit": records.assigns_service_unit,
		"proposes_codes": records.proposes_codes,
		"fields": records.fields,
		"list_filters": records.list_filter_fields,
	}


@frappe.whitelist()
def get_company_records(screen, company, list_filters=None):
	"""The company's records of the screen matching the list filters, and whether its settings are complete."""
	records = get_screen(screen, company)
	frappe.has_permission(records.doctype, "read", throw=True)
	setup = get_company_setup(company)
	return {
		"setting": setup["setting"],
		"settings_complete": setup["settings_complete"],
		**records.get_records(frappe.parse_json(list_filters)),
		"action_groups": records.action_groups,
		"action_runs": records.action_runs,
	}


@frappe.whitelist(methods=["POST"])
def save_company_record(screen, company, values, name=None):
	"""Add a record, or change one of the company's records."""
	# The Error Log keeps the request and redacts top level keys only, not a password inside values.
	frappe.form_dict.pop("values", None)
	return get_screen(screen, company).save(frappe.parse_json(values), name)


@frappe.whitelist(methods=["POST"])
def assign_service_unit(screen, company, service_unit, is_not_available=0, list_filters=None):
	"""Give one service unit to every listed template of the company that has none; return how many."""
	records = get_screen(screen, company)
	if not records.assigns_service_unit:
		frappe.throw(_("The {0} screen has no service units.").format(records.plural_label))
	frappe.has_permission(records.doctype, "write", throw=True)
	return records.assign_service_unit(service_unit, is_not_available, frappe.parse_json(list_filters))


@frappe.whitelist()
def download_records_template(screen, company, samples="0", file_type="Excel"):
	"""Import template of the screen with "all" or that many of the company's records as samples."""
	records = get_screen(screen, company)
	frappe.has_permission(records.doctype, "read", throw=True)
	records.download_template(samples, file_type)


@frappe.whitelist(methods=["POST"])
def import_company_records(screen, company, file_url):
	"""Add or change the company's records from a filled template."""
	return get_screen(screen, company).import_file(file_url)


@frappe.whitelist(methods=["POST"])
def run_screen_action(screen, company, action):
	"""Queue one action of the screen's action dropdowns for the company as a background job."""
	records = get_screen(screen, company)
	frappe.has_permission(records.doctype, "write", throw=True)
	return records.run_action(action)


@frappe.whitelist()
def get_record_child_rows(screen, company, name, start=0):
	"""One page of the child table rows of one of the company's records, read only."""
	records = get_screen(screen, company)
	frappe.has_permission(records.doctype, "read", doc=name, throw=True)
	return records.get_child_rows(name, start)


@frappe.whitelist(methods=["GET", "POST"])
def search_jubilee_items(txt: str = "", filters: str | dict | None = None, page_length: str | int = 20):
	"""Picker rows of Jubilee items; filters hold the company, the service and its service_type."""
	filters = frappe.parse_json(filters) or {}
	screen = get_code_screen(filters.get("company"))
	return screen.jubilee_items.search(
		txt, filters.get("service"), filters.get("service_type"), cint(page_length)
	)


@frappe.whitelist(methods=["GET", "POST"])
def search_nhif_items(txt: str = "", filters: str | dict | None = None, page_length: str | int = 20):
	"""Picker rows of NHIF items; filters hold the company and the service."""
	filters = frappe.parse_json(filters) or {}
	screen = get_code_screen(filters.get("company"))
	return screen.nhif_items.search(txt, filters.get("service"), cint(page_length))

import frappe
from frappe import _
from frappe.utils import now_datetime
from frappe.utils.caching import request_cache

from hms_tz.hms_tz.setup_screens.clinical_procedure_template import ClinicalProcedureTemplate
from hms_tz.hms_tz.setup_screens.lab_test_template import LabTestTemplate
from hms_tz.hms_tz.setup_screens.medication import Medication
from hms_tz.hms_tz.setup_screens.radiology_examination_template import RadiologyExaminationTemplate
from hms_tz.hms_tz.setup_screens.therapy_type import TherapyType

# The templates a company gives in a service unit, held on its row of their company options.
SCREENS = {
	screen.doctype: screen
	for screen in (
		LabTestTemplate,
		RadiologyExaminationTemplate,
		ClinicalProcedureTemplate,
		TherapyType,
		Medication,
	)
}


@request_cache
def get_service_units(company):
	"""The service units a template of the company can be given in."""
	return frappe.get_all(
		"Healthcare Service Unit",
		filters={"company": company, "is_group": 0},
		pluck="name",
		order_by="name",
	)


def get_unit_error(company, service_unit):
	"""Why the company cannot give a service in the unit, or None."""
	if not service_unit:
		return _("Choose the service unit.")
	if service_unit not in get_service_units(company):
		return _("Service unit {0} is not one of the service units of {1}.").format(service_unit, company)
	return None


def get_template_units(doctype, company, names):
	"""{template: the service unit on the company's row} of the named templates."""
	rows = frappe.get_all(
		"Healthcare Company Option",
		filters={"parenttype": doctype, "company": company, "parent": ["in", names or [""]]},
		fields=["parent", "service_unit"],
	)
	return {row.parent: row.service_unit for row in rows}


def set_template_unit(doctype, name, company, service_unit):
	"""Save the unit on the company's row of the template; rows of other companies stay as they are."""
	if doctype not in SCREENS or not service_unit:
		return
	error = get_unit_error(company, service_unit)
	if error:
		frappe.throw(error)
	screen = SCREENS[doctype](company)
	rows = screen.get_company_option_rows([name]).get(name, [])
	screen.set_template_row(name, rows, {"service_unit": service_unit})
	# A desk form opened before this must reload, or saving it would drop the new row.
	frappe.db.set_value(doctype, name, "modified", now_datetime())
	frappe.clear_document_cache(doctype, name)

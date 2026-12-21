import frappe
from frappe import _
from frappe.core.doctype.data_import.exporter import Exporter
from frappe.core.doctype.data_import.importer import ImportFile
from frappe.utils import cint, strip_html

from hms_tz.api.setup import FIELD_KEYS, get_company_setup, is_missing
from hms_tz.hms_tz.doctype.setup_status.setup_status import complete_setup_step, get_setup_status

SERVICE_UNIT_DOCTYPE = "Healthcare Service Unit"

# Fields asked on the service_units screen besides the DocType's required ones, with their screen rules.
SERVICE_UNIT_EXTRA_FIELDS = {
	"service_unit_type": {
		"reqd": 1,
		"link_filters": [["Healthcare Service Unit Type", "disabled", "=", 0]],
	},
	"warehouse": {
		"link_filters": [
			["Warehouse", "company", "=", "eval: doc.company"],
			["Warehouse", "is_group", "=", 0],
		],
	},
	"disabled": {},
	# Required when the Service Unit Type allows overlapping appointments.
	"total_service_unit_capacity": {},
}


@frappe.whitelist()
def get_service_unit_fields():
	"""Service unit screen fields in form order: the required Healthcare Service Unit fields and SERVICE_UNIT_EXTRA_FIELDS."""
	frappe.has_permission(SERVICE_UNIT_DOCTYPE, "read", throw=True)
	meta = frappe.get_meta(SERVICE_UNIT_DOCTYPE)
	fields = []
	for docfield in meta.fields:
		if docfield.fieldname == "company" or not (
			docfield.reqd or docfield.fieldname in SERVICE_UNIT_EXTRA_FIELDS
		):
			continue
		field = {key: docfield.get(key) for key in FIELD_KEYS}
		field.update(SERVICE_UNIT_EXTRA_FIELDS.get(docfield.fieldname, {}))
		field.update(doctype=SERVICE_UNIT_DOCTYPE, is_title=docfield.fieldname == meta.title_field)
		if isinstance(field["link_filters"], list):
			field["link_filters"] = frappe.as_json(field["link_filters"], indent=None)
		fields.append(field)
	return fields


@frappe.whitelist()
def get_company_service_units(company):
	"""The company's service_units and whether its settings are complete, which unlocks adding service_units."""
	frappe.has_permission(SERVICE_UNIT_DOCTYPE, "read", throw=True)
	setup = get_company_setup(company)
	service_units = frappe.get_all(
		SERVICE_UNIT_DOCTYPE,
		filters={"company": company, "is_group": 0},
		fields=["name", *[field["fieldname"] for field in get_service_unit_fields()]],
		order_by="healthcare_service_unit_name asc",
	)
	return {
		"setting": setup["setting"],
		"settings_complete": setup["settings_complete"],
		"service_units": service_units,
	}


@frappe.whitelist(methods=["POST"])
def save_service_unit(company, values, name=None):
	"""Add a service_unit under the company's root group, or change one; the settings must be complete first."""
	setting = get_unlocked_setting(company)
	name = save_company_service_unit(company, frappe.parse_json(values), name)
	complete_setup_step(setting, SERVICE_UNIT_DOCTYPE)
	return name


@frappe.whitelist()
def download_service_unit_template(company, sample_service_units="0", file_type="Excel"):
	"""Frappe's import template with the service_unit fields and, as samples, "all" or that many of the company's service_units."""
	frappe.has_permission(SERVICE_UNIT_DOCTYPE, "read", throw=True)
	exporter = Exporter(
		SERVICE_UNIT_DOCTYPE,
		export_fields={SERVICE_UNIT_DOCTYPE: [field["fieldname"] for field in get_service_unit_fields()]},
		export_data=sample_service_units == "all" or cint(sample_service_units) > 0,
		export_filters={"company": company, "is_group": 0},
		export_page_length=None if sample_service_units == "all" else cint(sample_service_units),
		file_type=file_type,
	)
	exporter.build_response()


@frappe.whitelist(methods=["POST"])
def import_service_units(company, file_url):
	"""Add or change service_units from a filled template, matched by service_unit name; a failed row is reported and skipped."""
	setting = get_unlocked_setting(company)
	import_file = ImportFile(SERVICE_UNIT_DOCTYPE, file_url, import_type="Insert or Update Records")
	result = {"added": 0, "changed": 0, "errors": []}
	for payload in import_file.get_payloads_for_import():
		import_service_unit_row(company, payload, result)
	if result["added"] or result["changed"]:
		complete_setup_step(setting, SERVICE_UNIT_DOCTYPE)
	return result


def import_service_unit_row(company, payload, result):
	frappe.db.savepoint("service_unit_import_row")
	try:
		name = get_service_unit_name(company, payload.doc)
		save_company_service_unit(company, payload.doc, name)
		result["changed" if name else "added"] += 1
	except frappe.ValidationError as error:
		frappe.db.rollback(save_point="service_unit_import_row")
		result["errors"].append({"row": payload.rows[0].row_number, "message": strip_html(str(error))})
	finally:
		frappe.clear_messages()


def get_service_unit_name(company, values):
	"""The existing service_unit with this service_unit name, so a re-import changes it instead of adding a duplicate."""
	title_field = frappe.get_meta(SERVICE_UNIT_DOCTYPE).title_field
	if not values.get(title_field):
		return None
	service_unit = frappe.new_doc(SERVICE_UNIT_DOCTYPE, company=company, **{title_field: values[title_field]})
	service_unit.autoname()
	return service_unit.name if frappe.db.exists(SERVICE_UNIT_DOCTYPE, service_unit.name) else None


def get_unlocked_setting(company):
	"""The company's HMS TZ Setting once its settings page is complete; service_units stay locked before that."""
	setting = frappe.db.get_value("HMS TZ Setting", {"company": company})
	if not setting:
		frappe.throw(_("Create the HMS TZ Setting of {0} before adding service units.").format(company))
	get_setup_status(setting).validate_settings_complete()
	return setting


def save_company_service_unit(company, values, name=None):
	fields = get_service_unit_fields()
	service_unit = frappe.get_doc(SERVICE_UNIT_DOCTYPE, name) if name else new_service_unit(company)
	if service_unit.company != company or service_unit.is_group:
		frappe.throw(_("{0} is not a service unit of {1}.").format(name, company))
	# The title field sets the document name, so it is fixed once the service_unit exists.
	title_field = frappe.get_meta(SERVICE_UNIT_DOCTYPE).title_field
	editable = [field["fieldname"] for field in fields if not (name and field["fieldname"] == title_field)]
	service_unit.update({fieldname: values.get(fieldname) for fieldname in editable})
	validate_required(fields, service_unit)
	validate_warehouse(service_unit)
	service_unit.save()
	return service_unit.name


def new_service_unit(company):
	root = frappe.db.get_value(
		SERVICE_UNIT_DOCTYPE,
		{"company": company, "is_group": 1, "parent_healthcare_service_unit": ("is", "not set")},
	)
	return frappe.get_doc(
		{"doctype": SERVICE_UNIT_DOCTYPE, "company": company, "parent_healthcare_service_unit": root}
	)


def validate_required(fields, service_unit):
	missing = [field["label"] for field in fields if is_missing(field, service_unit.as_dict())]
	if missing:
		frappe.throw(_("Fill in {0} before saving the service unit.").format(", ".join(missing)))


def validate_warehouse(service_unit):
	"""The stock location must belong to the service_unit's company; the screen filters it, an import does not."""
	warehouse_company = service_unit.warehouse and frappe.db.get_value(
		"Warehouse", service_unit.warehouse, "company"
	)
	if warehouse_company and warehouse_company != service_unit.company:
		frappe.throw(
			_("Warehouse {0} belongs to {1}, not {2}.").format(
				service_unit.warehouse, warehouse_company, service_unit.company
			)
		)

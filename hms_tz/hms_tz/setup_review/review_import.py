import frappe
from frappe import _
from frappe.core.doctype.data_import.exporter import Exporter
from frappe.core.doctype.data_import.importer import ImportFile
from frappe.utils import cstr
from frappe.utils.csvutils import build_csv_response
from frappe.utils.xlsxutils import build_xlsx_response

from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_knowledge import get_knowledge
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import (
	NHIFTemplateCreator,
	clean_error,
)
from hms_tz.hms_tz.doctype.setup_action_run.setup_action_run import queue_action_run
from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION, load_templates
from hms_tz.hms_tz.setup_records.consultation_items import CONSULTATION_TAG
from hms_tz.hms_tz.setup_records.jubilee_codes import add_jubilee_codes
from hms_tz.hms_tz.setup_records.service_units import get_unit_error, set_template_unit
from hms_tz.hms_tz.setup_review.review import (
	SERVICE_UNIT,
	add_jubilee_count,
	get_group_node_error,
	get_review,
)
from hms_tz.hms_tz.setup_screens.clinical_procedure_template import ClinicalProcedureTemplate
from hms_tz.hms_tz.setup_screens.lab_test_template import LabTestTemplate
from hms_tz.hms_tz.setup_screens.medication import Medication
from hms_tz.hms_tz.setup_screens.radiology_examination_template import RadiologyExaminationTemplate
from hms_tz.hms_tz.setup_screens.therapy_type import TherapyType

CODE_HEADER = "NHIF Code"
UNIT_HEADER = "Service Unit"
IMPORT_METHOD = "hms_tz.hms_tz.setup_review.review_import.import_selected"
# Prices are kept as Item Prices, one per coverage plan, so a new service has none and is not billable.
PRICE_FIELDS = {"rate", "lab_test_rate", "is_billable"}
SAMPLE_COUNT = 5
# The template screen of each service gives the columns of its import file.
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


class ReviewImport:
	"""Frappe's import template of a service with an NHIF code column, for services named as the facility names them.

	A row creates a new record; details its columns leave empty come from the starter row of its code or name.
	"""

	def __init__(self, company, service):
		self.review = get_review(company, service)
		self.company = company
		self.service = service
		self.name_field = self.review.name_field
		# (record, name, NHIF code) of the services the file created.
		self.created = []
		self.jubilee_count = 0

	@property
	def fieldnames(self):
		if self.service == CONSULTATION:
			return [self.name_field, *self.review.record_columns.values()]
		fieldnames = [*SCREENS[self.service](self.company).fieldnames, *self.review.record_columns.values()]
		return [field for field in dict.fromkeys([self.name_field, *fieldnames]) if field not in PRICE_FIELDS]

	@property
	def extra_headers(self):
		"""Columns that are not fields of the record."""
		return [UNIT_HEADER, CODE_HEADER] if SERVICE_UNIT in self.review.columns else [CODE_HEADER]

	def get_exporter(self):
		doctype = self.review.record_doctype
		return Exporter(doctype, export_fields={doctype: self.fieldnames}, file_type="CSV")

	def get_rows(self, with_samples):
		"""The header row, and with samples the first rows of the review."""
		exporter = self.get_exporter()
		rows = [[*exporter.csv_array[0], *self.extra_headers]]
		if not with_samples:
			return rows
		samples = [row for row in self.review.get_rows() if self.review.is_sample(row)][:SAMPLE_COUNT]
		for sample in samples:
			values = {self.name_field: sample["name"], "lab_test_name": sample["name"]}
			values.update({field: sample.get(column) for column, field in self.review.record_columns.items()})
			cells = [values.get(field.fieldname) or "" for field in exporter.fields]
			extras = {UNIT_HEADER: "", CODE_HEADER: sample["nhif_code"]}
			rows.append([*cells, *(extras[header] for header in self.extra_headers)])
		return rows

	def download(self, with_samples, file_type="Excel"):
		build = build_csv_response if file_type == "CSV" else build_xlsx_response
		build(self.get_rows(with_samples), _("{0} import template").format(self.service))

	def queue_import(self, file_url):
		"""Import in a background job; a large file takes longer than a web request may."""
		self.review.validate_can_create()
		validate_file(file_url)
		queue_action_run(
			self.company,
			{
				"key": self.review.import_key,
				"label": _("Import {0}").format(self.service),
				"method": IMPORT_METHOD,
				"kwargs": {"service": self.service, "file_url": file_url},
				"doctype": self.review.record_doctype,
				"returns_result": True,
			},
		)

	def import_file(self, file_url):
		"""Create a record for each filled row; a failed row is reported and skipped."""
		self.review.validate_can_create()
		validate_file(file_url)
		creator = NHIFTemplateCreator(self.company)
		import_file = ImportFile(self.review.record_doctype, file_url, import_type="Insert New Records")
		titles = [column.header_title for column in import_file.header.columns]
		indexes = {title: index for index, title in enumerate(titles)}
		result = {"added": 0, "errors": []}
		for payload in import_file.get_payloads_for_import():
			row = payload.rows[0]
			extras = {
				header: cstr(row.data[indexes[header]]).strip() if header in indexes else ""
				for header in (UNIT_HEADER, CODE_HEADER)
			}
			# Empty cells are left out, so that they take the details of the starter row.
			filled = {
				column.df.fieldname
				for column in import_file.header.columns
				if column.df and cstr(row.data[column.index]).strip()
			}
			values = {field: payload.doc.get(field) for field in self.fieldnames if field in filled}
			self.import_row(creator, values, extras, row.row_number, result)
		if result["added"]:
			self.review.mark_done()
		self.jubilee_count = add_jubilee_codes(self.company, self.service, self.created)
		return result

	def import_row(self, creator, values, extras, row_number, result):
		frappe.db.savepoint("review_import_row")
		try:
			self.create_record(creator, values, extras)
			result["added"] += 1
		except Exception as error:
			frappe.db.rollback(save_point="review_import_row")
			frappe.log_error(
				title=f"{self.service} import row {row_number} not created"[:140],
				reference_doctype="HMS TZ Setting",
				reference_name=frappe.db.get_value("HMS TZ Setting", {"company": self.company}),
			)
			result["errors"].append({"row": row_number, "message": clean_error(str(error))})
		finally:
			frappe.clear_messages()

	def create_record(self, creator, values, extras):
		code = extras[CODE_HEADER].removesuffix(".0")
		name = cstr(values.get(self.name_field) or values.get("lab_test_name")).strip()
		if not name:
			frappe.throw(_("Fill in the name."))
		# Every service gets an Item of its name, so the name must be free of both.
		for doctype in dict.fromkeys([self.review.record_doctype, "Item"]):
			if frappe.db.exists(doctype, name):
				frappe.throw(_("{0} {1} already exists.").format(doctype, name))
		self.validate_code(creator, code)
		# Only a group the file names is checked; a blank cell takes the default.
		error = get_group_node_error(values.get(self.review.columns.get("item_group")))
		if error:
			frappe.throw(error)
		if self.service == CONSULTATION:
			link = get_knowledge().get_consultation_link(name)
			creator.add_item(name, code, list(filter(None, [link])), values.get("item_group"))
			frappe.get_doc("Item", name).add_tag(CONSULTATION_TAG)
			self.review.record_import(name, name, code)
			self.created.append((name, name, code))
			return
		unit = extras[UNIT_HEADER]
		if SERVICE_UNIT in self.review.columns:
			error = get_unit_error(self.company, unit)
			if error:
				frappe.throw(error)
		template = creator.add_template(self.service, name, {**values, self.name_field: name}, code)
		self.validate_columns(template["reference_name"])
		set_template_unit(self.service, template["reference_name"], self.company, unit)
		self.review.record_import(name, template["reference_name"], code)
		if template["action"] == "Created":
			self.created.append((template["reference_name"], name, code))

	def validate_columns(self, name):
		"""Refuse a row that leaves a template without a value it needs, such as a modality type."""
		columns = self.review.record_columns
		values = frappe.db.get_value(self.service, name, list(columns.values()), as_dict=True)
		error = self.review.get_record_error({column: values.get(field) for column, field in columns.items()})
		if error:
			frappe.throw(error)

	def validate_code(self, creator, code):
		"""Refuse a code another Item holds, unless several services of the starter file share it."""
		item = creator.find_item(code) if code else None
		if not item:
			return
		shared = sum(row.get("nhif_code") == code for row in load_templates(self.service)) > 1
		if not shared:
			frappe.throw(_("The NHIF code {0} is already on Item {1}.").format(code, item))


def validate_file(file_url):
	"""Refuse anything but an uploaded file that the user may read."""
	names = frappe.get_all("File", filters={"file_url": file_url}, pluck="name")
	if not any(frappe.has_permission("File", "read", doc=name) for name in names):
		frappe.throw(
			_("Upload the file again; you cannot read {0}.").format(file_url), frappe.PermissionError
		)


def import_selected(company, service, file_url):
	"""Screen action: import the file and report each row that was refused."""
	importer = ReviewImport(company, service)
	result = importer.import_file(file_url)
	message = _("{0} added, {1} failed").format(result["added"], len(result["errors"]))
	message = add_jubilee_count(message, importer.jubilee_count)
	row_errors = {str(error["row"]): error["message"] for error in result["errors"]}
	return frappe.as_json({"message": message, "row_errors": row_errors})

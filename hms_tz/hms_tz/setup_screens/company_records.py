from functools import cached_property

import frappe
from frappe import _
from frappe.core.doctype.data_import.exporter import Exporter
from frappe.core.doctype.data_import.importer import ImportFile
from frappe.utils import cint, strip_html

from hms_tz.api.setup import FIELD_KEYS, is_missing
from hms_tz.hms_tz.doctype.setup_action_run.setup_action_run import queue_action_run
from hms_tz.hms_tz.doctype.setup_status.setup_status import complete_setup_step, get_setup_status


class CompanyExporter(Exporter):
	"""The import template exporter, leaving out the company table rows of other companies."""

	def __init__(self, doctype, company_table, company, **kwargs):
		self.company_table = company_table
		self.company = company
		super().__init__(doctype, **kwargs)

	def get_data_as_docs(self):
		for doc in super().get_data_as_docs():
			if rows := doc.get(self.company_table):
				doc[self.company_table] = [row for row in rows if row.company == self.company]
			yield doc


class CompanyRecords:
	"""A setup screen of one company's records of one DocType: list, add, change, template and import.

	A screen subclass sets the DocType and its rules; the fields come from the DocType meta in form order.
	"""

	doctype = None
	# None for a DocType shared by all companies; the company then only unlocks the screen.
	company_field = "company"
	label = None
	plural_label = None
	# Fields asked besides the DocType's required ones, each with its screen rules, such as reqd, link_filters
	# or set_only_once for a field that names the record and stays fixed once it exists.
	extra_fields = {}
	# Values every record of the screen holds; they filter the list and are set on new records.
	fixed_values = {}
	# Field that finds an existing record when a template row is imported again.
	match_field = None
	# Fields the list can be filtered by, shown above it; a screen with many records sets them and page_length.
	list_filters = ()
	# Most records the list shows at once; None shows all.
	page_length = None
	# Whether saving ticks the Setup Status step named after the DocType; False for a DocType with no step.
	has_setup_step = True
	# Whether one service unit can be given to many records at once.
	assigns_service_unit = False
	# Whether the screen proposes insurer codes for the user to accept together.
	proposes_codes = False
	# Whether users add records here, by hand or by template; False when records only come from an API.
	has_add_actions = True
	# Whether those records can also come from a filled template.
	has_import = True
	# Whether records are only viewed here, never added or changed; such a screen also sets has_add_actions False.
	is_read_only = False
	# List order; None sorts by the title field.
	order_by = None
	# Child table shown, read only, when a record is viewed, with the child fields it shows.
	child_table = None
	child_fields = ()
	child_page_length = 500
	# Child table of a DocType shared by all companies, holding one row per company, such as company_options.
	# The screen shows its company_table_fields as fields and saves them as the screen company's row.
	company_table = None
	company_table_fields = {}
	# Child tables, with their fields, that the import template holds; an imported row replaces their rows.
	import_tables = {}

	def __init__(self, company):
		self.company = company

	@cached_property
	def fields(self):
		hidden = {self.company_field, self.company_table, *self.fixed_values}
		fields = [
			self.get_screen_field(docfield, self.extra_fields.get(docfield.fieldname, {}))
			for docfield in frappe.get_meta(self.doctype).fields
			if docfield.fieldname not in hidden and (docfield.reqd or docfield.fieldname in self.extra_fields)
		]
		if self.company_table:
			child_meta = frappe.get_meta(self.company_table_doctype)
			fields += [
				self.get_screen_field(child_meta.get_field(fieldname), rules)
				for fieldname, rules in self.company_table_fields.items()
			]
		return fields

	def get_screen_field(self, docfield, rules):
		field = {key: docfield.get(key) for key in FIELD_KEYS}
		field.update(rules, doctype=self.doctype)
		if isinstance(field["link_filters"], list):
			field["link_filters"] = frappe.as_json(field["link_filters"], indent=None)
		return field

	@cached_property
	def fieldnames(self):
		"""The screen fields stored on the DocType itself, without the company table fields."""
		return [
			field["fieldname"] for field in self.fields if field["fieldname"] not in self.company_table_fields
		]

	@property
	def export_fieldnames(self):
		"""The DocType columns of the import template."""
		return self.fieldnames

	@cached_property
	def company_table_doctype(self):
		return frappe.get_meta(self.doctype).get_field(self.company_table).options

	@property
	def filters(self):
		if not self.company_field:
			return dict(self.fixed_values)
		return {self.company_field: self.company, **self.fixed_values}

	@property
	def title_field(self):
		return frappe.get_meta(self.doctype).title_field or "name"

	@property
	def list_filter_fields(self):
		return [{**field, "reqd": 0} for field in self.fields if field["fieldname"] in self.list_filters]

	def get_records(self, list_filters=None):
		"""The company's records matching the list filters, at most page_length, and whether more match."""
		records = self.query_records(
			filters=self.get_filters(list_filters),
			fields=list(dict.fromkeys(["name", self.title_field, *self.fieldnames])),
			order_by=self.order_by or f"{self.title_field} asc",
			limit_page_length=(self.page_length + 1) if self.page_length else 0,
		)
		has_more = bool(self.page_length) and len(records) > self.page_length
		records = records[: self.page_length] if has_more else records
		if self.company_table:
			self.add_company_rows(records)
		return {"records": records, "has_more": has_more}

	def query_records(self, **query):
		"""The list query; a screen that must apply the user's permissions overrides it."""
		return frappe.get_all(self.doctype, **query)

	def get_filters(self, list_filters=None):
		"""The screen's own filters with the conditions of the filled list filters."""
		values = {field: value for field, value in (list_filters or {}).items() if value}
		unknown = set(values) - set(self.list_filters)
		if unknown:
			frappe.throw(
				_("{0} cannot filter the {1}.").format(", ".join(sorted(unknown)), self.plural_label)
			)
		conditions = {field: self.get_filter_condition(field, value) for field, value in values.items()}
		return {**conditions, **self.filters}

	def add_company_rows(self, records):
		"""Set each record's company table fields from the screen company's row; empty when it has none."""
		rows = frappe.get_all(
			self.company_table_doctype,
			filters={
				"parenttype": self.doctype,
				"parentfield": self.company_table,
				"company": self.company,
				"parent": ["in", [record.name for record in records] or [""]],
			},
			fields=["parent", *self.company_table_fields],
		)
		rows_by_parent = {row.parent: row for row in rows}
		for record in records:
			row = rows_by_parent.get(record.name, {})
			record.update({fieldname: row.get(fieldname) for fieldname in self.company_table_fields})

	def get_filter_condition(self, fieldname, value):
		"""A text filter matches any part of the field, so a name or code can be searched; others match exactly."""
		if frappe.get_meta(self.doctype).get_field(fieldname).fieldtype == "Data":
			return ["like", f"%{value}%"]
		return value

	@property
	def unlocked_setting(self):
		"""The company's HMS TZ Setting once its settings page is complete; records stay locked before that."""
		setting = frappe.db.get_value("HMS TZ Setting", {"company": self.company})
		if not setting:
			frappe.throw(_("Create the HMS TZ Setting of {0} first.").format(self.company))
		get_setup_status(setting).validate_settings_complete()
		return setting

	def save(self, values, name=None):
		"""Add a record, or change one of the company's records, and tick the DocType's setup step."""
		if self.is_read_only:
			frappe.throw(_("{0} are not changed on this screen.").format(self.plural_label))
		setting = self.unlocked_setting
		if not name:
			self.validate_add_actions()
		name = self.save_record(values, name)
		if self.has_setup_step:
			complete_setup_step(setting, self.doctype)
		return name

	def save_record(self, values, name=None):
		doc = frappe.get_doc(self.doctype, name) if name else frappe.new_doc(self.doctype)
		if name and any(doc.get(field) != value for field, value in self.filters.items()):
			frappe.throw(_("{0} is not one of the {1} of {2}.").format(name, self.plural_label, self.company))
		# A template may leave out optional columns; those keep their current or default values.
		fixed = {field["fieldname"] for field in self.fields if name and field.get("set_only_once")}
		doc.update(
			{field: values[field] for field in self.fieldnames if field in values and field not in fixed}
		)
		doc.update(self.filters)
		doc.update({table: values[table] for table in self.import_tables if table in values})
		self.validate_missing(doc, self.set_company_row(doc, values))
		self.validate(doc)
		doc.save()
		return doc.name

	def set_company_row(self, doc, values):
		"""Set the screen company's company table row from the values, adding the row when it is missing."""
		if not self.company_table:
			return {}
		row = next((row for row in doc.get(self.company_table) if row.company == self.company), None)
		if not row:
			row = doc.append(self.company_table, {"company": self.company})
		row.update({field: values[field] for field in self.company_table_fields if field in values})
		return {field: row.get(field) for field in self.company_table_fields}

	def validate_missing(self, doc, company_row):
		# as_dict turns a blank number into 0, so the screen fields are read as they were given.
		screen_values = {fieldname: doc.get(fieldname) for fieldname in self.fieldnames}
		values = {**doc.as_dict(), **screen_values, **company_row}
		missing = [field["label"] for field in self.fields if is_missing(field, values)]
		if missing:
			frappe.throw(_("Fill in {0} before saving the {1}.").format(", ".join(missing), self.label))

	@property
	def action_groups(self):
		"""Dropdowns of actions the screen offers for the company, as [{"label", "actions": [{"key", "label"}]}]."""
		return []

	@property
	def action_runs(self):
		"""The latest background run of each action of the screen, keyed by action."""
		return {}

	def get_action(self, key):
		"""One action of action_groups with its method, kwargs and doctype; a screen with actions overrides it."""
		frappe.throw(_("The {0} screen has no action {1}.").format(self.plural_label, key))

	def run_action(self, key):
		"""Queue one action as a background job; its run is kept on the company's Setup Status."""
		queue_action_run(self.company, self.get_action(key))

	def validate(self, doc):
		"""Screen rules beyond the required fields; a subclass overrides it."""

	def get_child_rows(self, name, start=0):
		"""One page of a record's child table rows, read only, with their fields and the total row count."""
		if not self.child_table:
			frappe.throw(_("{0} have no rows to view.").format(self.plural_label))
		if not frappe.db.exists(self.doctype, {**self.filters, "name": name}):
			frappe.throw(_("{0} is not one of the {1} of {2}.").format(name, self.plural_label, self.company))
		child_doctype = frappe.get_meta(self.doctype).get_field(self.child_table).options
		child_meta = frappe.get_meta(child_doctype)
		filters = {"parenttype": self.doctype, "parentfield": self.child_table, "parent": name}
		return {
			"fields": [
				{
					"fieldname": field,
					"label": child_meta.get_label(field),
					"fieldtype": child_meta.get_field(field).fieldtype,
				}
				for field in self.child_fields
			],
			"rows": frappe.get_all(
				child_doctype,
				filters=filters,
				fields=list(self.child_fields),
				order_by="idx asc",
				limit_start=cint(start),
				limit_page_length=self.child_page_length,
			),
			"total": frappe.db.count(child_doctype, filters),
		}

	def validate_add_actions(self):
		if not self.has_add_actions:
			frappe.throw(_("{0} are not added on this screen.").format(self.plural_label))

	def validate_import(self):
		self.validate_add_actions()
		if not self.has_import:
			frappe.throw(_("{0} are not imported from a template.").format(self.plural_label))

	def download_template(self, samples="0", file_type="Excel"):
		"""Frappe's import template with the screen fields and, as samples, "all" or that many records."""
		self.validate_import()
		self.get_exporter(samples, file_type).build_response()

	def get_exporter(self, samples="0", file_type="Excel"):
		"""The template exporter: screen fields, company table and import tables, with the sample records."""
		export_fields = {self.doctype: self.export_fieldnames, **self.import_tables}
		if self.company_table:
			export_fields[self.company_table] = ["company", *self.company_table_fields]
		return CompanyExporter(
			self.doctype,
			self.company_table,
			self.company,
			export_fields=export_fields,
			export_data=samples == "all" or cint(samples) > 0,
			export_filters=self.get_filters(),
			export_page_length=None if samples == "all" else cint(samples),
			file_type=file_type,
		)

	def import_file(self, file_url):
		"""Add or change records from a filled template; a failed row is reported and skipped."""
		self.validate_import()
		setting = self.unlocked_setting
		import_file = ImportFile(self.doctype, file_url, import_type="Insert or Update Records")
		result = {"added": 0, "changed": 0, "errors": []}
		for payload in import_file.get_payloads_for_import():
			self.import_row(payload, result)
		if self.has_setup_step and (result["added"] or result["changed"]):
			complete_setup_step(setting, self.doctype)
		return result

	def import_row(self, payload, result):
		frappe.db.savepoint("setup_import_row")
		try:
			name = self.get_existing_name(payload.doc)
			self.save_record(self.get_import_values(payload.doc), name)
			result["changed" if name else "added"] += 1
		except frappe.ValidationError as error:
			frappe.db.rollback(save_point="setup_import_row")
			result["errors"].append({"row": payload.rows[0].row_number, "message": strip_html(str(error))})
		finally:
			frappe.clear_messages()

	def get_import_values(self, doc):
		"""A template row's values, with the screen company's company table row as screen fields.

		The import fills a blank company with the default company, so a single company table row stands for
		the screen company. Company table rows of other companies are left as they are.
		"""
		if not self.company_table:
			return doc
		rows = doc.get(self.company_table) or []
		matches = [row for row in rows if row.get("company") == self.company] or (
			rows if len(rows) == 1 else []
		)
		row = matches[0] if matches else {}
		return {**doc, **{field: row[field] for field in self.company_table_fields if field in row}}

	def get_existing_name(self, values):
		"""The company's record with the row's match field value, so a re-import changes it."""
		value = self.match_field and values.get(self.match_field)
		if not value:
			return None
		return frappe.db.get_value(self.doctype, {**self.filters, self.match_field: value})

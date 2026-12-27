from collections import Counter

import frappe
from frappe import _
from frappe.utils import cstr

from hms_tz.api.setup import get_company_setup
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_knowledge import get_knowledge
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import get_column_fields
from hms_tz.hms_tz.doctype.setup_action_run.setup_action_run import get_action_runs, queue_action_run
from hms_tz.hms_tz.doctype.setup_status.setup_status import CREATED_CHECKS, get_setup_status
from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION, NAME_FIELDS
from hms_tz.hms_tz.setup_records.service_units import (
	SCREENS,
	get_service_units,
	get_template_units,
	get_unit_error,
)
from hms_tz.hms_tz.setup_records.standard_records import get_nhif_customer

CREATE_METHOD = "hms_tz.hms_tz.setup_review.review.create_selected"
# The "Already created" filter: rows that exist or not; anything else lists all.
CREATED_FILTERS = {"Yes": True, "No": False}
MAX_NAME_LENGTH = 140
# The doctype each editable column of a row links to.
COLUMN_LINKS = {"item_group": "Item Group", "modality_type": "Modality Type"}
# Kept on the company's row of the template, not on the template itself.
SERVICE_UNIT = "service_unit"


class CreationReview:
	"""What one service type would create for a company, for the user to choose from before it is created.

	A subclass gives the rows of its source and creates the chosen ones.
	"""

	source = None
	# How many of the services just created got a Jubilee code.
	jubilee_count = 0

	def __init__(self, company, service):
		if service not in CREATED_CHECKS:
			frappe.throw(_("{0} is not a service to create.").format(service))
		self.company = company
		self.service = service
		self.record_doctype = "Item" if service == CONSULTATION else service
		self.name_field = NAME_FIELDS[service]

	@property
	def columns(self):
		"""{column of the rows: field of the record}; a consultation is only an Item."""
		if self.service == CONSULTATION:
			return {"item_group": "item_group"}
		fields = get_column_fields(self.service)
		if self.service in SCREENS:
			fields[SERVICE_UNIT] = SERVICE_UNIT
		return fields

	@property
	def record_columns(self):
		"""The columns that are fields of the record."""
		return {column: field for column, field in self.columns.items() if column != SERVICE_UNIT}

	def get_options(self):
		options = {
			column: frappe.get_all(
				COLUMN_LINKS[column],
				filters={"is_group": 0} if column == "item_group" else {},
				pluck="name",
				order_by="name",
			)
			for column in self.record_columns
		}
		if SERVICE_UNIT in self.columns:
			options[SERVICE_UNIT] = get_service_units(self.company)
		return options

	@property
	def import_key(self):
		return f"import:{self.service}"

	@property
	def action(self):
		return {
			"key": f"create:{self.service}",
			"label": _("Create {0}").format(self.service),
			"method": CREATE_METHOD,
			"kwargs": {"service": self.service},
			"doctype": self.record_doctype,
			"returns_result": True,
		}

	def get_review(self, created=None):
		setup = get_company_setup(self.company)
		key = self.action["key"]
		rows = self.get_rows()
		total_count = len(rows)
		existing_count = sum(1 for row in rows if row["exists"])
		if created in CREATED_FILTERS:
			rows = [row for row in rows if row["exists"] == CREATED_FILTERS[created]]
		options = self.get_options()
		no_service_units = None
		if options.get(SERVICE_UNIT) == []:
			no_service_units = _(
				"{0} has no service units. Add them on the Service Units screen first."
			).format(self.company)
		return {
			"source": self.source,
			"settings_complete": setup["settings_complete"],
			"blocked": self.get_blocker(),
			"run": get_action_runs(self.company, [key]).get(key),
			"import_run": get_action_runs(self.company, [self.import_key]).get(self.import_key),
			"rows": rows,
			"existing_count": existing_count,
			"total_count": total_count,
			"options": options,
			"no_service_units": no_service_units,
			**self.get_notes(),
		}

	def get_blocker(self):
		"""Why creating now would lose NHIF codes or visit type links, or None."""
		visit_type = get_knowledge().rules["consultations"]["appointment_type"]
		if get_nhif_customer(self.company) and frappe.db.exists("Appointment Type", visit_type):
			return None
		return _(
			"Run setup first: {0} needs its standard records and NHIF customer, or NHIF codes and visit type links are lost."
		).format(self.company)

	def get_held_values(self, names):
		"""{row key: column fields of its first created record}; names is {row key: record names}."""
		if not self.columns:
			return {}
		fields = list(self.record_columns.values())
		records = frappe.get_all(
			self.record_doctype,
			filters={"name": ["in", [records[0] for records in names.values()] or [""]]},
			fields=["name", *fields],
		)
		by_name = {record.name.lower(): record for record in records}
		if SERVICE_UNIT in self.columns:
			units = get_template_units(self.service, self.company, [record.name for record in records])
			for record in records:
				record[SERVICE_UNIT] = units.get(record.name)
		return {key: by_name.get(records[0].lower()) for key, records in names.items()}

	def get_rows(self):
		"""[{key, name, nhif_code, exists}].

		A row may also name what it creates with it (needs) or why it cannot be created (missing).
		"""
		raise NotImplementedError

	def get_notes(self):
		return {}

	def queue_creation(self, keys, edits=None):
		"""Create the chosen rows in a background job; return {key: problem} and queue nothing when a row has one."""
		self.validate_can_create()
		if not keys:
			frappe.throw(_("Select what to create first."))
		rows = {row["key"]: row for row in self.get_rows()}
		chosen = {key: rows[key] for key in keys if key in rows and not rows[key]["exists"]}
		edits = self.clean_edits(chosen, edits or {})
		errors = self.get_row_errors(chosen, edits, rows)
		if not errors:
			action = self.action
			kwargs = {**action["kwargs"], "keys": keys, "edits": edits}
			queue_action_run(self.company, {**action, "kwargs": kwargs})
		return errors

	def clean_edits(self, chosen, edits):
		"""The edits of the chosen rows that change something: {key: {column: value}}."""
		cleaned = {}
		for key, row in chosen.items():
			edit = edits.get(key) or {}
			changed = {column: edit[column] for column in self.columns if edit.get(column)}
			if "name" in edit and row.get("editable", True):
				name = " ".join(cstr(edit["name"]).split())
				if name != row["name"]:
					changed["name"] = name
			if changed:
				cleaned[key] = changed
		return cleaned

	def get_row_errors(self, chosen, edits, rows):
		"""{key: why the chosen row cannot be created as it stands}."""
		names = Counter(edits.get(key, {}).get("name", row["name"]).lower() for key, row in chosen.items())
		errors = {}
		for key, row in chosen.items():
			edit = edits.get(key, {})
			error = self.get_name_error(key, edit["name"], rows, names) if "name" in edit else None
			error = error or self.get_value_error({**row, **edit})
			if error:
				errors[key] = error
		return errors

	def get_value_error(self, values):
		error = self.get_record_error(values) or get_group_node_error(values.get("item_group"))
		if error or SERVICE_UNIT not in self.columns:
			return error
		return get_unit_error(self.company, values.get(SERVICE_UNIT))

	def get_record_error(self, values):
		for column in self.record_columns:
			doctype = COLUMN_LINKS[column]
			if not values.get(column):
				return _("Choose the {0}.").format(_(doctype).lower())
			if not frappe.db.exists(doctype, values[column]):
				return _("{0} {1} does not exist.").format(_(doctype), values[column])
		return None

	def get_name_error(self, key, name, rows, names):
		if not name:
			return _("Fill in the name.")
		if len(name) > MAX_NAME_LENGTH or "<" in name or ">" in name:
			return _("A name has at most {0} characters and no < or >.").format(MAX_NAME_LENGTH)
		if names[name.lower()] > 1:
			return _("Two chosen rows have this name.")
		for doctype in dict.fromkeys([self.record_doctype, "Item"]):
			if frappe.db.exists(doctype, name):
				return _("{0} {1} already exists.").format(doctype, name)
		others = [row for row_key, row in rows.items() if row_key != key]
		if any(name.lower() in (row["key"].lower(), row["name"].lower()) for row in others):
			return _("Another row has this name.")
		return None

	def validate_can_create(self):
		setting = frappe.db.get_value("HMS TZ Setting", {"company": self.company})
		if not setting:
			frappe.throw(_("Create the HMS TZ Setting of {0} first.").format(self.company))
		frappe.has_permission("HMS TZ Setting", "write", doc=setting, throw=True)
		frappe.has_permission(self.record_doctype, "create", throw=True)
		get_setup_status(setting).validate_settings_complete()
		blocker = self.get_blocker()
		if blocker:
			frappe.throw(blocker)

	def create(self, keys, edits=None):
		"""Create the chosen rows now; return how many were created and {key: why it failed}."""
		raise NotImplementedError

	def is_sample(self, row):
		"""Whether an import row can stand for the row: one service of its own, not made of other tests."""
		return not row["exists"] and row.get("editable", True) and not row.get("grouped")

	def record_import(self, name, record, code):
		"""Note that an imported record stands for a row of the source."""

	def mark_done(self):
		setting = frappe.db.get_value("HMS TZ Setting", {"company": self.company})
		get_setup_status(setting).mark_created_checks()


def add_jubilee_count(message, count):
	return _("{0}, {1} with a Jubilee code").format(message, count) if count else message


def get_group_node_error(item_group):
	"""An Item cannot sit on a group that only holds other groups."""
	if item_group and frappe.db.get_value("Item Group", item_group, "is_group"):
		return _("Item Group {0} holds other groups; choose one of those.").format(item_group)
	return None


def get_review(company, service):
	"""The review of the service from NHIF items when NHIF is on, else from the starter catalogue."""
	from hms_tz.hms_tz.setup_review.catalogue_review import CatalogueReview
	from hms_tz.hms_tz.setup_review.nhif_review import NHIFReview

	nhif_enabled = frappe.db.get_value("HMS TZ Setting", {"company": company}, "enable_nhif_api")
	return (NHIFReview if nhif_enabled else CatalogueReview)(company, service)


def create_selected(company, service, keys, edits=None):
	"""Screen action: create the rows the user chose and tick the service's check."""
	review = get_review(company, service)
	created, row_errors = review.create([cstr(key) for key in keys], edits)
	review.mark_done()
	message = _("{0} created, {1} failed").format(created, len(row_errors))
	message = add_jubilee_count(message, review.jubilee_count)
	return frappe.as_json({"message": message, "row_errors": row_errors})

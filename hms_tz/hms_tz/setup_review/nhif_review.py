import frappe
from frappe import _

from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_knowledge import CONSULTATION as NHIF_CONSULTATION
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_knowledge import MEDICATION, get_knowledge
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import (
	clean_error,
	get_no_template_error,
	get_record,
)
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_mapping import (
	confirm_and_create,
	get_new_nhif_items,
)
from hms_tz.hms_tz.doctype.setup_action_run.setup_action_run import get_action_runs
from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION
from hms_tz.hms_tz.setup_records.consultation_items import get_consultation_items
from hms_tz.hms_tz.setup_records.creator import has_uncoded_starter_templates
from hms_tz.hms_tz.setup_records.jubilee_codes import add_jubilee_codes
from hms_tz.hms_tz.setup_records.standard_records import get_coded_items, get_nhif_customer
from hms_tz.hms_tz.setup_review.review import SERVICE_UNIT, CreationReview

OPEN_STATUSES = ["Proposed", "Review", "Failed"]
CLASSIFY_ACTION = "classify_nhif_codes"


class NHIFReview(CreationReview):
	"""The NHIF codes of the company's price package proposed for a service, keyed by code."""

	source = "NHIF"

	@property
	def proposed_doctype(self):
		return NHIF_CONSULTATION if self.service == CONSULTATION else self.service

	def get_rows(self):
		mappings = frappe.get_all(
			"NHIF Template Mapping",
			filters={
				"proposed_doctype": self.proposed_doctype,
				"status": ["in", [*OPEN_STATUSES, "Created"]],
			},
			fields=["name", "nhif_item_name", "strength", "status", "modality_type"],
			order_by="nhif_item_name asc",
		)
		created = self.get_created_names(mappings)
		existing = {mapping.name for mapping in mappings if mapping.status == "Created"}
		on_items = self.get_records_of_codes([row.name for row in mappings if row.name not in existing])
		created.update(on_items)
		held = self.get_held_values(created)
		existing.update(code for code in on_items if self.is_complete(held.get(code)))
		return [
			{
				"key": mapping.name,
				"name": ", ".join(created.get(mapping.name, [])) or self.get_record_name(mapping),
				"nhif_code": mapping.name,
				"exists": mapping.name in existing,
				"grouped": self.is_grouped(mapping),
				# A code that creates several services has several names, so none can be given here.
				"editable": len(self.get_shipped_names(mapping)) <= 1,
				**self.get_column_values(mapping, held.get(mapping.name)),
			}
			for mapping in mappings
		]

	def get_records_of_codes(self, codes):
		"""{code: [record of the service on the Item that holds the code]}."""
		codes = {code for code in codes if not get_knowledge().is_shared_code(code)}
		coded = get_coded_items(get_nhif_customer(self.company))
		items = {item: code for item, code in coded.items() if code in codes}
		if self.service == CONSULTATION:
			consultations = set(get_consultation_items(self.company))
			return {code: [item] for item, code in items.items() if item in consultations}
		records = frappe.get_all(
			self.service, filters={"item": ["in", list(items) or [""]]}, fields=["name", "item"]
		)
		return {items[record.item]: [record.name] for record in records}

	def is_complete(self, held):
		"""A template without the company's service unit can still be given one from its row."""
		return bool(held) and (SERVICE_UNIT not in self.columns or bool(held.get(SERVICE_UNIT)))

	def is_grouped(self, mapping):
		return any(
			row["values"].get("lab_test_template_type") == "Grouped"
			for row in get_knowledge().rows_by_code.get(mapping.name, [])
			if row["doctype"] == self.service
		)

	def record_import(self, name, record, code):
		"""Mark the code's mapping created with the imported record and its Item."""
		if not code or not frappe.db.exists("NHIF Template Mapping", code):
			return
		# The other services of a shared code are still to be created.
		if get_knowledge().is_shared_code(code):
			return
		mapping = frappe.get_doc("NHIF Template Mapping", code)
		records = [row.as_dict(no_default_fields=True) for row in mapping.created_records]
		records.append(get_record(self.record_doctype, record, "Created"))
		if self.service != CONSULTATION:
			item = frappe.db.get_value(self.service, record, "item")
			records.append(get_record("Item", item, "Created"))
		mapping.proposed_doctype = self.proposed_doctype
		mapping.set_created(records)

	def get_new_records(self, codes):
		"""(record, name, NHIF code) of the records the codes' mappings made, not those they were mapped to."""
		rows = frappe.get_all(
			"NHIF Template Mapping Record",
			filters={
				"parent": ["in", codes or [""]],
				"reference_doctype": self.record_doctype,
				"action": "Created",
			},
			fields=["parent", "reference_name"],
		)
		return [(row.reference_name, row.reference_name, row.parent) for row in rows]

	def get_created_names(self, mappings):
		"""{code: names of the records it created or was mapped to}."""
		codes = [mapping.name for mapping in mappings if mapping.status == "Created"]
		rows = frappe.get_all(
			"NHIF Template Mapping Record",
			filters={"parent": ["in", codes or [""]], "reference_doctype": self.record_doctype},
			fields=["parent", "reference_name"],
			order_by="idx asc",
		)
		created = {}
		for row in rows:
			created.setdefault(row.parent, []).append(row.reference_name)
		return created

	def get_column_values(self, mapping, held):
		if held:
			return {column: held.get(field) for column, field in self.columns.items()}
		rows = [
			row
			for row in get_knowledge().rows_by_code.get(mapping.name, [])
			if row["doctype"] == self.service
		]
		shipped = rows[0]["values"] if rows else {}
		# A mapping holds a modality type; an item group comes only from a shipped row.
		return {column: mapping.get(column) or shipped.get(field) for column, field in self.columns.items()}

	def get_shipped_names(self, mapping):
		rows = get_knowledge().rows_by_code.get(mapping.name, [])
		return [row["name"] for row in rows if row["doctype"] == self.service and row.get("name")]

	def get_record_name(self, mapping):
		"""The names the code creates: those of its shipped rows where they have one, else the NHIF name."""
		names = self.get_shipped_names(mapping)
		if names:
			return ", ".join(names)
		name = mapping.nhif_item_name or mapping.name
		strength = mapping.strength or ""
		if self.service == MEDICATION and strength.lower() not in name.lower():
			return f"{name} {strength}"
		return name

	def get_row_errors(self, chosen, edits, rows):
		"""A code an Item holds is not renamed, and needs a template there to hold the service unit."""
		errors = super().get_row_errors(chosen, edits, rows)
		items = {code: item for item, code in get_coded_items(get_nhif_customer(self.company)).items()}
		for key in chosen:
			item = items.get(key)
			if key in errors or not item or get_knowledge().is_shared_code(key):
				continue
			if "name" in edits.get(key, {}):
				errors[key] = _(
					"The NHIF code {0} is already on Item {1}, so it cannot be renamed here."
				).format(key, item)
			elif SERVICE_UNIT in self.columns and not frappe.db.exists(self.service, {"item": item}):
				errors[key] = get_no_template_error(self.service, item, key)
		return errors

	def get_notes(self):
		customer = get_nhif_customer(self.company)
		warning = None
		if customer and has_uncoded_starter_templates(get_coded_items(customer)):
			warning = _(
				"Some starter catalogue services have no NHIF code, so a row here may repeat one of them."
			)
		no_items = None
		if not frappe.db.exists("NHIF Price Package", {"company": self.company}):
			no_items = _("{0} has no NHIF items yet. Get them on the Insurers screen first.").format(
				self.company
			)
		return {
			"unclassified": len(get_new_nhif_items(self.company)),
			"classify_run": get_action_runs(self.company, [CLASSIFY_ACTION]).get(CLASSIFY_ACTION),
			"no_items": no_items,
			"warning": warning,
		}

	def create(self, keys, edits=None):
		filters = {
			"name": ["in", keys or [""]],
			"proposed_doctype": self.proposed_doctype,
			"status": ["in", OPEN_STATUSES],
		}
		opened = frappe.get_all("NHIF Template Mapping", filters=filters, pluck="name")
		statuses = confirm_and_create(self.company, filters, edits)
		self.jubilee_count = add_jubilee_codes(self.company, self.service, self.get_new_records(opened))
		failed = frappe.get_all(
			"NHIF Template Mapping",
			filters={"name": ["in", keys or [""]], "status": "Failed"},
			fields=["name", "error"],
		)
		return statuses.count("Created"), {row.name: clean_error(row.error or "") for row in failed}

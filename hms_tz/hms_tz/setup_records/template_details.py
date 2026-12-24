import frappe
from frappe import _
from frappe.model import table_fields

from hms_tz.hms_tz.setup_records.catalogue_entries import CatalogueEntries
from hms_tz.hms_tz.setup_records.standard_records import (
	create_template_masters,
	get_coded_items,
	get_nhif_customer,
)

# Simple masters the templates link to; a missing one is created from its name.
NAME_ONLY_MASTERS = (
	"Medical Department",
	"Lab Test UOM",
	"Lab Test Sample",
	"Body Part",
	"Medication Category",
	"Healthcare Points of Care",
)
RESULT_TABLES = ("normal_test_templates", "descriptive_test_templates")
LAB_LIMITS = (
	"lab_test_uom",
	"lab_test_normal_range",
	*(f"{sex}_{end}_range" for sex in "mfci" for end in ("min", "max")),
)
# The details of a starter row, never its name or Item. A group is copied only into a template that holds
# none of its fields, so ranges are never put beside another unit.
DETAIL_GROUPS = {
	"Lab Test Template": (
		LAB_LIMITS,
		RESULT_TABLES,
		("sample", "sample_uom", "sample_qty"),
		("sample_details",),
		("sensitivity",),
		("department",),
	),
	"Radiology Examination Template": (
		("radiology_report_details",),
		("modality_type",),
		("body_part",),
		("medical_department",),
	),
	"Clinical Procedure Template": (("medical_department",),),
	"Therapy Type": (("exercises",), ("therapy_for",), ("default_duration",), ("medical_department",)),
	"Medication": (
		("strength", "strength_uom", "strength_text"),
		("default_dosage_form",),
		("default_interval", "default_interval_uom"),
		("generic_name",),
		("medication_class",),
		("medication_category",),
		("default_comments",),
	),
}


def fill_template_details(company, doctype):
	"""Screen action: fill the empty details of the DocType's templates from their starter rows."""
	create_template_masters(company)
	codes = get_coded_items(get_nhif_customer(company))
	details = TemplateDetails()
	filled, failed = 0, 0
	for name, item in frappe.get_all(doctype, filters={"disabled": 0}, fields=["name", "item"], as_list=True):
		frappe.db.savepoint("fill_template_details")
		try:
			filled += details.fill(doctype, name, codes.get(item))
		except Exception:
			frappe.db.rollback(save_point="fill_template_details")
			frappe.log_error(
				title=_("Template details not filled"), reference_doctype=doctype, reference_name=name
			)
			failed += 1
		finally:
			frappe.clear_messages()
	return _("{0} templates filled, {1} failed").format(filled, failed)


class RowValues:
	"""Turns a starter row into values of its DocType, creating the simple masters it links to."""

	def __init__(self):
		self.masters = set()

	def get_values(self, doctype, values):
		"""The values that the DocType still has, with links to records that exist or that this step creates."""
		meta = frappe.get_meta(doctype)
		clean = {}
		for fieldname, value in values.items():
			docfield = meta.get_field(fieldname)
			if not docfield:
				continue
			if docfield.fieldtype in table_fields:
				rows = [self.get_values(docfield.options, row) for row in value]
				clean[fieldname] = [row for row in rows if self.has_required_links(docfield.options, row)]
			elif docfield.fieldtype != "Link" or self.has_record(docfield.options, value):
				clean[fieldname] = value
		return clean

	def has_required_links(self, doctype, values):
		"""Whether a child row still holds its required links, which it loses when their record is not in the catalogue."""
		return all(
			values.get(docfield.fieldname)
			for docfield in frappe.get_meta(doctype).fields
			if docfield.reqd and docfield.fieldtype == "Link"
		)

	def has_record(self, doctype, name):
		if doctype in NAME_ONLY_MASTERS and (doctype, name) not in self.masters:
			self.insert_master(doctype, name)
		return frappe.db.exists(doctype, name)

	def insert_master(self, doctype, name):
		self.masters.add((doctype, name))
		if frappe.db.exists(doctype, name):
			return
		autoname = frappe.get_meta(doctype).autoname or ""
		values = {autoname.removeprefix("field:"): name} if autoname.startswith("field:") else {}
		doc = frappe.get_doc({"doctype": doctype, **values})
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True, set_name=name)


class TemplateDetails(RowValues):
	"""The details that the starter rows give templates built from NHIF items."""

	def __init__(self):
		super().__init__()
		self.entries = CatalogueEntries()

	def get_missing(self, doctype, name, nhif_code, current):
		"""The details of the service's row that the current values do not hold yet."""
		row = self.entries.find(doctype, name, nhif_code)
		# A grouped test is made of other tests by their starter names, so it has nothing to copy.
		if not row or row.get("lab_test_template_type") == "Grouped":
			return {}
		missing = {}
		for group in DETAIL_GROUPS[doctype]:
			if not any(current.get(field) for field in group):
				missing.update({field: row[field] for field in group if row.get(field)})
		# Result tables change the result format, which would hide the ranges or grouped tests of the template.
		if any(current.get(field) for field in (*LAB_LIMITS, "lab_test_groups")):
			for table in RESULT_TABLES:
				missing.pop(table, None)
		# A sample is refused without its quantity.
		if "sample" in missing and not missing.get("sample_qty"):
			del missing["sample"]
		if any(table in missing for table in RESULT_TABLES):
			missing["lab_test_template_type"] = row["lab_test_template_type"]
		return self.get_values(doctype, missing)

	def fill(self, doctype, name, nhif_code=None):
		"""Save the missing details on the template; whether there were any."""
		template = frappe.get_doc(doctype, name)
		missing = self.get_missing(doctype, name, nhif_code, template)
		if not missing:
			return False
		template.update(missing)
		template.flags.ignore_mandatory = True
		# The screen action checked write permission on the DocType before it queued this job.
		template.save(ignore_permissions=True)
		return True

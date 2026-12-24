import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from hms_tz.hms_tz.doctype.setup_action_run.setup_action_run import get_action_runs
from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords
from hms_tz.hms_tz.setup_screens.template_coverage import get_templates_without_service_unit

ITEM_GROUP_FILTERS = [["Item Group", "is_group", "=", 0]]
FILL_DETAILS = "hms_tz.hms_tz.setup_records.template_details.fill_template_details"


class HealthcareTemplate(CompanyRecords):
	"""Setup screen of a healthcare template that all companies share, such as Lab Test Template.

	A template holds one company options row per company: the service unit where the company gives the
	service, and whether the company offers it. The screen shows and saves the screen company's row, and the
	list shows every template, so templates that have no row for the company yet can be completed here, one
	by one or by giving one service unit to all that the list filters match. The setup step is ticked only
	when no template is left without one.
	"""

	company_field = None
	company_table = "company_options"
	company_table_fields = {
		"service_unit": {
			"link_filters": [
				["Healthcare Service Unit", "company", "=", "eval: doc.company"],
				["Healthcare Service Unit", "is_group", "=", 0],
			]
		},
		"is_not_available": {},
	}
	page_length = 500
	has_setup_step = False
	assigns_service_unit = True

	@property
	def fill_action(self):
		return {
			"key": f"fill_template_details:{self.doctype}",
			"label": _("Fill template details"),
			"method": FILL_DETAILS,
			"kwargs": {"doctype": self.doctype},
			"doctype": self.doctype,
			"returns_result": True,
		}

	@property
	def action_groups(self):
		action = {key: self.fill_action[key] for key in ("key", "label")}
		return [{"label": _("Details"), "actions": [action]}]

	@property
	def action_runs(self):
		return get_action_runs(self.company, [self.fill_action["key"]])

	def get_action(self, key):
		if key != self.fill_action["key"]:
			return super().get_action(key)
		return self.fill_action

	@property
	def list_filter_fields(self):
		without_service_unit = {
			"fieldname": "without_service_unit",
			"fieldtype": "Check",
			"label": _("Without service unit"),
			"doctype": self.doctype,
		}
		return [*super().list_filter_fields, without_service_unit]

	def get_filters(self, list_filters=None):
		values = dict(list_filters or {})
		if not values.pop("without_service_unit", None):
			return super().get_filters(values)
		filters = super().get_filters(values)
		names = get_templates_without_service_unit(self.doctype, self.company, filters)
		return {**filters, "name": ["in", names or [""]]}

	def get_records(self, list_filters=None):
		missing = get_templates_without_service_unit(self.doctype, self.company)
		return {**super().get_records(list_filters), "missing_count": len(missing)}

	def assign_service_unit(self, service_unit, is_not_available=0, list_filters=None):
		"""Give the service unit to every listed template that has none; return how many got it."""
		# The rows are written directly, so check here that the user may work on this company.
		frappe.has_permission("HMS TZ Setting", doc=self.unlocked_setting, throw=True)
		self.validate_service_unit(service_unit)
		filters = self.get_filters(list_filters)
		names = get_templates_without_service_unit(self.doctype, self.company, filters)
		if not names:
			return 0
		values = {"service_unit": service_unit, "is_not_available": cint(is_not_available)}
		rows = self.get_company_option_rows(names)
		for name in names:
			self.set_template_row(name, rows.get(name, []), values)
		# A desk form opened before this must reload, or saving it would drop the new row.
		frappe.db.set_value(self.doctype, {"name": ["in", names]}, "modified", now_datetime())
		for name in names:
			frappe.clear_document_cache(self.doctype, name)
		return len(names)

	def get_company_option_rows(self, names):
		"""Company options rows of all companies, grouped by template."""
		rows = {}
		for row in frappe.get_all(
			self.company_table_doctype,
			filters={"parenttype": self.doctype, "parent": ["in", names]},
			fields=["name", "parent", "company", "idx"],
		):
			rows.setdefault(row.parent, []).append(row)
		return rows

	def set_template_row(self, template, rows, values):
		"""Write the company's row directly; saving thousands of templates would run all their hooks."""
		row = next((row for row in rows if row.company == self.company), None)
		if row:
			frappe.db.set_value(self.company_table_doctype, row.name, values)
			return
		frappe.get_doc(
			{
				"doctype": self.company_table_doctype,
				"parenttype": self.doctype,
				"parentfield": self.company_table,
				"parent": template,
				"idx": max((row.idx for row in rows), default=0) + 1,
				"company": self.company,
				**values,
			}
		).db_insert()

	def validate(self, doc):
		"""The company's row names one of the company's service units; the list filter only guides the picker."""
		row = next(row for row in doc.company_options if row.company == self.company)
		self.validate_service_unit(row.service_unit)

	def validate_service_unit(self, service_unit):
		unit = frappe.db.get_value(
			"Healthcare Service Unit", service_unit, ["company", "is_group"], as_dict=True
		)
		if not unit or unit.company != self.company or unit.is_group:
			frappe.throw(
				_("Service unit {0} is not one of the service units of {1}.").format(
					service_unit, self.company
				)
			)

import frappe
from frappe import _

from hms_tz.hms_tz.setup_records.consultation_items import CONSULTATION_TAG, get_consultation_items
from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords
from hms_tz.hms_tz.setup_screens.healthcare_template import ITEM_GROUP_FILTERS


class ConsultationItem(CompanyRecords):
	"""Setup screen of the consultation Items, which have no template.

	The item code names the Item, so it is fixed once the Item exists.
	"""

	doctype = "Item"
	company_field = None
	label = "consultation item"
	plural_label = "consultation items"
	has_setup_step = False
	extra_fields = {
		"item_code": {"set_only_once": 1},
		"item_name": {},
		"item_group": {"link_filters": ITEM_GROUP_FILTERS},
		"disabled": {},
	}
	match_field = "item_code"

	@property
	def filters(self):
		return {"name": ["in", get_consultation_items(self.company) or [""]]}

	def save_record(self, values, name=None):
		if name and name not in get_consultation_items(self.company):
			frappe.throw(_("{0} is not one of the {1} of {2}.").format(name, self.plural_label, self.company))
		doc = frappe.get_doc(self.doctype, name) if name else frappe.new_doc(self.doctype)
		fixed = {field["fieldname"] for field in self.fields if name and field.get("set_only_once")}
		doc.update(
			{field: values[field] for field in self.fieldnames if field in values and field not in fixed}
		)
		if not name:
			doc.update({"is_stock_item": 0, "include_item_in_manufacturing": 0})
		self.validate_missing(doc, {})
		doc.save()
		if not name:
			doc.add_tag(CONSULTATION_TAG)
		return doc.name

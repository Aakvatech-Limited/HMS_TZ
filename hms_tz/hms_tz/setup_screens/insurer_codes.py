from functools import cached_property

import frappe
from frappe import _

from hms_tz.api.setup import FIELD_KEYS
from hms_tz.hms_tz.doctype.setup_status.setup_status import complete_setup_step
from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords

STEP = "Item Customer Detail"
# Template DocTypes whose services insurers pay for; each holds the sale Item of the service in item.
SERVICE_DOCTYPES = (
	"Lab Test Template",
	"Radiology Examination Template",
	"Clinical Procedure Template",
	"Therapy Type",
	"Medication",
)
# Insurer key -> HMS TZ Setting field of the insurer's customer, DocType of its downloaded items, label.
INSURERS = {
	"nhif_code": ("nhif_customer_name", "NHIF Price Package", "NHIF"),
	"jubilee_code": ("jubilee_customer_name", "Jubilee Price Package", "Jubilee"),
}
LINK_STATUSES = ("Unlinked", "No NHIF code", "No Jubilee code")
FIELD_DEFAULTS = dict.fromkeys(FIELD_KEYS, None) | {"reqd": 0}


class InsurerCodes(CompanyRecords):
	"""Setup screen that links each service the company offers to its NHIF and Jubilee item code.

	A service is an Item of an offered template. An insurer code is a row of the Item's customer items for the
	insurer's customer, so insurers can pay for the service. Codes are checked against the item list the
	Insurance page downloaded for the company.
	"""

	doctype = "Item"
	company_field = None
	label = "service"
	plural_label = "services"
	title_field = "service"
	has_setup_step = False
	has_add_actions = False
	page_length = 500

	@cached_property
	def fields(self):
		fields = [
			self.get_field("service", "Service", "Data", read_only=1),
			self.get_field("service_type", "Service type", "Data", read_only=1),
		]
		fields += [self.get_field(key, f"{label} code", "Data") for key, (_c, _p, label) in INSURERS.items()]
		return fields

	def get_field(self, fieldname, label, fieldtype, **rules):
		return {
			**FIELD_DEFAULTS,
			"fieldname": fieldname,
			"label": label,
			"fieldtype": fieldtype,
			"doctype": self.doctype,
			**rules,
		}

	@cached_property
	def fieldnames(self):
		return [field["fieldname"] for field in self.fields]

	@cached_property
	def list_filter_fields(self):
		options = "\n".join(("", *(_(status) for status in LINK_STATUSES)))
		return [
			self.get_field("service", "Service", "Data"),
			self.get_field(
				"service_type", "Service type", "Select", options="\n".join(("", *SERVICE_DOCTYPES))
			),
			self.get_field("link_status", "Link status", "Select", options=options),
		]

	@cached_property
	def insurers(self):
		"""The insurers whose customer the company's HMS TZ Setting names, as insurer key -> (customer, items DocType, label)."""
		setting = frappe.get_cached_doc("HMS TZ Setting", self.company)
		insurers = {
			key: (setting.get(field), items_doctype, label)
			for key, (field, items_doctype, label) in INSURERS.items()
			if setting.get(field)
		}
		if not insurers:
			frappe.throw(
				_("Set the NHIF or Jubilee customer of {0} in its HMS TZ Setting first.").format(self.company)
			)
		return insurers

	def get_offered_services(self):
		"""The company's offered services as {item: {"service", "service_type"}}; a template without an Item is left out."""
		services = {}
		for doctype in SERVICE_DOCTYPES:
			offered = frappe.get_all(
				"Healthcare Company Option",
				filters={"parenttype": doctype, "company": self.company, "is_not_available": 0},
				pluck="parent",
			)
			for template in frappe.get_all(
				doctype, filters={"name": ["in", offered or [""]], "disabled": 0}, fields=["name", "item"]
			):
				if template.item:
					services[template.item] = {"service": template.name, "service_type": doctype}
		return services

	def get_codes(self, items):
		"""{item: {insurer key: code}} of the items that have a code."""
		customers = {customer: key for key, (customer, _p, _l) in self.insurers.items()}
		rows = frappe.get_all(
			"Item Customer Detail",
			filters={
				"parenttype": "Item",
				"parent": ["in", items or [""]],
				"customer_name": ["in", list(customers)],
			},
			fields=["parent", "customer_name", "ref_code"],
		)
		codes = {}
		for row in rows:
			if row.ref_code:
				codes.setdefault(row.parent, {})[customers[row.customer_name]] = row.ref_code
		return codes

	def get_all_records(self):
		services = self.get_offered_services()
		codes = self.get_codes(list(services))
		return [
			{"name": item, **service, **{key: codes.get(item, {}).get(key) for key in self.insurers}}
			for item, service in sorted(services.items(), key=lambda row: row[1]["service"].lower())
		]

	def get_records(self, list_filters=None):
		"""The offered services matching the filters, with their codes, and how many of all of them lack a code."""
		records = self.get_all_records()
		filters = {field: value for field, value in (list_filters or {}).items() if value}
		unknown = set(filters) - {field["fieldname"] for field in self.list_filter_fields}
		if unknown:
			frappe.throw(_("{0} cannot filter the services.").format(", ".join(sorted(unknown))))
		shown = [record for record in records if self.matches(record, filters)]
		has_more = len(shown) > self.page_length
		return {
			"records": shown[: self.page_length],
			"has_more": has_more,
			"unlinked_count": sum(self.is_unlinked(record) for record in records),
		}

	def matches(self, record, filters):
		if "service" in filters and filters["service"].lower() not in record["service"].lower():
			return False
		if "service_type" in filters and filters["service_type"] != record["service_type"]:
			return False
		status = filters.get("link_status")
		if status == _("Unlinked"):
			return self.is_unlinked(record)
		if status == _("No NHIF code"):
			return "nhif_code" in self.insurers and not record.get("nhif_code")
		if status == _("No Jubilee code"):
			return "jubilee_code" in self.insurers and not record.get("jubilee_code")
		return True

	def is_unlinked(self, record):
		return any(not record.get(key) for key in self.insurers)

	def save_record(self, values, name=None):
		"""Set or clear the insurer codes of one offered service's Item."""
		if name not in self.get_offered_services():
			frappe.throw(_("{0} is not a service of {1}.").format(name, self.company))
		for key, (_field, _items, label) in INSURERS.items():
			if values.get(key) and key not in self.insurers:
				frappe.throw(
					_("Set the {0} customer of {1} in its HMS TZ Setting first.").format(label, self.company)
				)
		item = frappe.get_doc("Item", name)
		for key, (customer, items_doctype, label) in self.insurers.items():
			if key in values:
				self.set_code(item, customer, items_doctype, label, (values[key] or "").strip())
		item.save()
		if not self.get_all_records() or not any(
			self.is_unlinked(record) for record in self.get_all_records()
		):
			complete_setup_step(self.unlocked_setting, STEP)
		return name

	def set_code(self, item, customer, items_doctype, label, code):
		"""Replace the Item's row for the insurer's customer with the code; a blank code removes the row."""
		if code and not frappe.db.exists(items_doctype, {"company": self.company, "itemcode": code}):
			frappe.throw(
				_("{0} is not an item code in the {1} items downloaded for {2}.").format(
					code, label, self.company
				)
			)
		item.set("customer_items", [row for row in item.customer_items if row.customer_name != customer])
		if code:
			item.append("customer_items", {"customer_name": customer, "ref_code": code})

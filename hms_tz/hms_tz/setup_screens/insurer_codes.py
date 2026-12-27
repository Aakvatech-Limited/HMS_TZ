from functools import cached_property

import frappe
from frappe import _
from frappe.utils import strip_html

from hms_tz.api.setup import FIELD_KEYS
from hms_tz.hms_tz.doctype.setup_status.setup_status import complete_setup_step
from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION, CatalogueEntries
from hms_tz.hms_tz.setup_records.consultation_items import get_consultation_items
from hms_tz.hms_tz.setup_records.standard_records import get_nhif_customer
from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords
from hms_tz.hms_tz.setup_screens.jubilee_items import JubileeItems
from hms_tz.hms_tz.setup_screens.nhif_items import NHIFItems

STEP = "Item Customer Detail"
# Template DocTypes whose services insurers pay for; each holds the sale Item of the service in item.
SERVICE_DOCTYPES = (
	"Lab Test Template",
	"Radiology Examination Template",
	"Clinical Procedure Template",
	"Therapy Type",
	"Medication",
)
SERVICE_TYPES = (*SERVICE_DOCTYPES, CONSULTATION)
# Insurer key -> HMS TZ Setting field of the insurer's customer, DocType of its downloaded items, label.
INSURERS = {
	"nhif_code": ("nhif_customer_name", "NHIF Price Package", "NHIF"),
	"jubilee_code": ("jubilee_customer_name", "Jubilee Price Package", "Jubilee"),
}
UNLISTED_STATUS = "Jubilee code not listed"
LINK_STATUSES = ("Unlinked", "No NHIF code", "No Jubilee code", UNLISTED_STATUS)
FIELD_DEFAULTS = dict.fromkeys(FIELD_KEYS, None) | {"reqd": 0}
SEARCH_METHOD = "hms_tz.api.setup_records.search_jubilee_items"
NHIF_SEARCH_METHOD = "hms_tz.api.setup_records.search_nhif_items"


class InsurerCodes(CompanyRecords):
	"""Setup screen that links each service the company offers to its NHIF and Jubilee item code.

	A service is an Item of an offered template, or a consultation Item. An insurer code is a row of the Item's customer items for the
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
	proposes_codes = True

	@cached_property
	def fields(self):
		fields = [
			self.get_field("service_type", "Service type", "Data", read_only=1),
			self.get_field("service", "Service", "Data", read_only=1),
		]
		fields += [self.get_field(key, f"{label} code", "Data") for key, (_c, _p, label) in INSURERS.items()]
		# Picked from the downloaded items; the Jubilee item's name is shown beside the code to identify it.
		fields[-2].update(search_method=NHIF_SEARCH_METHOD)
		fields[-1].update(search_method=SEARCH_METHOD, detail="jubilee_item")
		fields.append(self.get_field("jubilee_item", "Jubilee item", "Data", read_only=1))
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
			self.get_field("service_type", "Service type", "Select", options="\n".join(("", *SERVICE_TYPES))),
			self.get_field("link_status", "Link status", "Select", options=options),
		]

	@cached_property
	def insurers(self):
		"""The insurers with a customer for the company, as insurer key -> (customer, items DocType, label)."""
		setting = frappe.get_cached_doc("HMS TZ Setting", self.company)
		customers = {key: setting.get(field) for key, (field, _items, _label) in INSURERS.items()}
		customers["nhif_code"] = get_nhif_customer(self.company)
		insurers = {
			key: (customers[key], items_doctype, label)
			for key, (_field, items_doctype, label) in INSURERS.items()
			if customers[key]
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
		for item in self.get_enabled_consultation_items():
			services.setdefault(item, {"service": item, "service_type": CONSULTATION})
		return services

	def get_enabled_consultation_items(self):
		names = get_consultation_items(self.company)
		return frappe.get_all("Item", filters={"name": ["in", names or [""]], "disabled": 0}, pluck="name")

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

	@cached_property
	def jubilee_items(self):
		return JubileeItems(self.company)

	@cached_property
	def nhif_items(self):
		return NHIFItems(self.company)

	@property
	def notice(self):
		"""What still stops Jubilee codes from being set, else None."""
		if not frappe.db.get_value("HMS TZ Setting", {"company": self.company}, "jubilee_customer_name"):
			return _("Set the Jubilee customer of {0} in its HMS TZ Setting to set Jubilee codes.").format(
				self.company
			)
		if not self.jubilee_items.items:
			return _("Download the Jubilee price package of {0} to set Jubilee codes.").format(self.company)
		return None

	def get_all_records(self):
		services = self.get_offered_services()
		codes = self.get_codes(list(services))
		records = [
			{"name": item, **service, **{key: codes.get(item, {}).get(key) for key in self.insurers}}
			for item, service in sorted(services.items(), key=lambda row: row[1]["service"].lower())
		]
		if "jubilee_code" in self.insurers:
			for record in records:
				self.describe_jubilee_code(record)
		return records

	def describe_jubilee_code(self, record):
		code = record["jubilee_code"]
		record["is_unlisted"] = self.jubilee_items.is_unlisted(code)
		record["jubilee_item"] = self.jubilee_items.get_label(code)
		if record["is_unlisted"]:
			record["jubilee_item"] = _("Not listed in the Jubilee items")

	@cached_property
	def catalogue(self):
		return CatalogueEntries()

	def get_match(self, record):
		"""The item named as the service's starter file row says, else as the service is named.

		Only a service without a listed code gets one: a listed code may have been picked by hand.
		"""
		if record["jubilee_code"] in self.jubilee_items.items:
			return None
		service, service_type = record["service"], record["service_type"]
		entry = self.catalogue.find(service_type, service, record.get("nhif_code")) or {}
		name = entry.get("jubilee_item_name") or service
		code = self.jubilee_items.get_exact_code(name, service_type)
		is_exact = bool(code)
		code = code or self.jubilee_items.get_close_code(name, service_type)
		if not code:
			return None
		return {
			"jubilee_code": code,
			"jubilee_item": self.jubilee_items.get_label(code),
			"is_exact": is_exact,
		}

	def save_rows(self, rows):
		"""Set the codes of each {item: {insurer key: code}}; a refused service is reported and skipped."""
		self.unlocked_setting  # noqa: B018 - refuses before anything is changed
		services = self.get_offered_services()
		result = {"saved": [], "errors": {}}
		for item, values in rows.items():
			error = self.try_set_codes(services, item, values)
			if error:
				result["errors"][item] = error
			else:
				result["saved"].append(item)
		self.tick_step()
		return result

	def try_set_codes(self, services, item, values):
		"""Set the codes of one service; return why it was refused, leaving the others to be saved."""
		frappe.db.savepoint("set_insurer_codes")
		try:
			self.set_codes(services, item, values)
		except (frappe.ValidationError, frappe.PermissionError) as error:
			frappe.db.rollback(save_point="set_insurer_codes")
			return strip_html(str(error))
		finally:
			frappe.clear_messages()
		return None

	def get_records(self, list_filters=None):
		"""The offered services matching the filters, with their codes and suggested Jubilee codes, and how many of all of them lack a code."""
		records = self.get_all_records()
		filters = {field: value for field, value in (list_filters or {}).items() if value}
		unknown = set(filters) - {field["fieldname"] for field in self.list_filter_fields}
		if unknown:
			frappe.throw(_("{0} cannot filter the services.").format(", ".join(sorted(unknown))))
		shown = [record for record in records if self.matches(record, filters)]
		has_more = len(shown) > self.page_length
		shown = shown[: self.page_length]
		if "jubilee_code" in self.insurers:
			for record in shown:
				record["suggestion"] = self.get_match(record)
		return {
			"records": shown,
			"has_more": has_more,
			"notice": self.notice,
			# Without them the NHIF code is typed, as there is nothing to pick.
			"has_nhif_items": bool(frappe.db.exists("NHIF Price Package", {"company": self.company})),
			"unlinked_count": sum(self.is_unlinked(record) for record in records),
			"unlisted_count": sum(record.get("is_unlisted", False) for record in records),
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
			return not record.get("nhif_code")
		if status == _("No Jubilee code"):
			return not record.get("jubilee_code")
		if status == _(UNLISTED_STATUS):
			return record.get("is_unlisted", False)
		return True

	def is_unlinked(self, record):
		return any(not record.get(key) for key in self.insurers)

	def save_record(self, values, name=None):
		"""Set or clear the insurer codes of one offered service's Item."""
		self.set_codes(self.get_offered_services(), name, values)
		self.tick_step()
		return name

	def set_codes(self, services, name, values):
		if name not in services:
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

	def tick_step(self):
		if not any(self.is_unlinked(record) for record in self.get_all_records()):
			complete_setup_step(self.unlocked_setting, STEP)

	def set_code(self, item, customer, items_doctype, label, code):
		"""Replace the Item's row for the insurer's customer with the code; a blank code removes the row.

		An unchanged code is left as it is, so one that is no longer listed does not block the other.
		"""
		if code in [row.ref_code for row in item.customer_items if row.customer_name == customer]:
			return
		if code and not frappe.db.exists(items_doctype, {"company": self.company, "itemcode": code}):
			frappe.throw(
				_("{0} is not an item code in the {1} items downloaded for {2}.").format(
					code, label, self.company
				)
			)
		item.set("customer_items", [row for row in item.customer_items if row.customer_name != customer])
		if code:
			item.append("customer_items", {"customer_name": customer, "ref_code": code})

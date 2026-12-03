# Copyright (c) 2026, Aakvatech and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.model.document import Document
from frappe.permissions import get_allowed_docs_for_doctype
from frappe.utils import flt, nowdate, nowtime

from hms_tz.hms_tz.doctype.consumable_item.consumable_item import get_billable_qty
from hms_tz.hms_tz.doctype.consumable_record.consumable_api import get_uom_conversion_factor
from hms_tz.hms_tz.doctype.hms_tz_setting.hms_tz_setting import is_cash_inpatient_deposit_allowed
from hms_tz.nhif.api.patient_encounter import validate_patient_balance_vs_patient_costs


class ConsumableRecord(Document):
	def validate(self):
		self.validate_warehouse_permissions()

	def before_save(self):
		self.set_inpatient_record()
		self.set_stock_item_flags()
		self.set_conversion_factors()
		self.validate_stock_available()
		self.calculate_totals()

	def before_submit(self):
		self.validate_items()
		self.validate_cash_patient_deposit()

	def on_submit(self):
		self.try_create_stock_document()

	def set_inpatient_record(self):
		"""Auto-set inpatient_record if patient has an active admission."""
		if not self.inpatient_record and self.patient:
			inpatient_record = frappe.db.get_value("Patient", self.patient, "inpatient_record")
			if inpatient_record:
				self.inpatient_record = inpatient_record

	def set_stock_item_flags(self):
		"""Set is_stock_item on each item row from Item master."""
		for item in self.items:
			if item.item_code:
				is_stock = frappe.get_cached_value("Item", item.item_code, "is_stock_item")
				item.is_stock_item = 1 if is_stock else 0

	def set_conversion_factors(self):
		for item in self.items:
			if not item.item_code:
				continue
			item.uom = item.uom or frappe.get_cached_value("Item", item.item_code, "stock_uom")
			item.conversion_factor = get_uom_conversion_factor(item.item_code, item.uom)

	def validate_stock_available(self):
		"""Stop a draft whose stock items need more than the warehouse holds."""
		stock_items = [item for item in self.items if item.is_stock_item and item.warehouse]
		if self.docstatus != 0 or not stock_items:
			return

		bins = frappe.get_all(
			"Bin",
			filters={
				"item_code": ["in", {item.item_code for item in stock_items}],
				"warehouse": ["in", {item.warehouse for item in stock_items}],
			},
			fields=["item_code", "warehouse", "actual_qty"],
		)
		actual_qty = {(bin.item_code, bin.warehouse): flt(bin.actual_qty) for bin in bins}
		needed_qty = {}
		for item in stock_items:
			key = (item.item_code, item.warehouse)
			# rows of the same item share one stock, so compare their running total
			needed_qty[key] = needed_qty.get(key, 0) + flt(item.qty_requested) * flt(
				item.conversion_factor or 1
			)
			available_qty = actual_qty.get(key, 0)
			if needed_qty[key] > available_qty:
				frappe.throw(
					_(
						"Row {0}: Item {1} needs {2} {3} but Warehouse {4} has {5}. Request stock from the main store first."
					).format(
						item.idx,
						frappe.bold(item.item_code),
						needed_qty[key],
						frappe.get_cached_value("Item", item.item_code, "stock_uom"),
						frappe.bold(item.warehouse),
						available_qty,
					),
					title=_("Not Enough Stock"),
				)

	def calculate_totals(self):
		"""Calculate amount per item and total amount."""
		total = 0
		for item in self.items:
			item.amount = flt(get_billable_qty(item) * flt(item.rate))
			total += flt(item.amount)

		self.total_amount = total

	def validate_items(self):
		"""Validate that items exist and have required fields."""
		if not self.items or len(self.items) == 0:
			frappe.throw(_("Please add at least one consumable item"))

		for item in self.items:
			if not item.item_code:
				frappe.throw(_(f"Row {item.idx}: Item Code is required"))
			if not item.warehouse:
				frappe.throw(_(f"Row {item.idx}: Warehouse is required"))
			if flt(item.qty_requested) <= 0:
				frappe.throw(_(f"Row {item.idx}: Qty Requested must be greater than 0"))

	def validate_warehouse_permissions(self):
		"""Records are inserted with ignore_permissions, so apply Warehouse User Permissions here."""
		allowed_warehouses = get_allowed_docs_for_doctype(
			get_user_permissions().get("Warehouse", []), self.doctype
		)
		if not allowed_warehouses:
			return

		for item in self.items:
			if item.warehouse and item.warehouse not in allowed_warehouses:
				frappe.throw(
					_("Row {0}: You are not allowed to issue consumables from Warehouse {1}").format(
						item.idx, frappe.bold(item.warehouse)
					),
					frappe.PermissionError,
				)

	def validate_cash_patient_deposit(self):
		"""For cash patients, validate deposit balance including all patient costs."""
		if self.payment_type != "Cash":
			return

		if not self.inpatient_record:
			return

		validate_patient_balance_vs_patient_costs(
			patient=self.patient,
			patient_name=self.patient_name,
			appointment=self.appointment,
			inpatient_record=self.inpatient_record,
			company=self.company,
			caller="Consumable Record",
			exclude_consumable=self.name if not self.is_new() else None,
		)

	def try_create_stock_document(self):
		"""Issue the stock if all payment conditions are met.

		- Cash inpatient on deposit: deposit already validated by
		  validate_cash_patient_deposit, so issue the stock at once.
		- Insurance patient, or cash inpatient without deposit:
		  if any billable cash items are uninvoiced,
		  hold the stock until a Sales Invoice is created and paid.
		"""
		# the Sales Invoice calls this again for items already issued on submit
		if self.has_stock_document:
			return

		is_inpatient_without_deposit = self.inpatient_record and not is_cash_inpatient_deposit_allowed(
			self.company
		)
		if self.payment_type == "Insurance" or is_inpatient_without_deposit:
			has_uninvoiced_cash = any(
				item.payment_type == "Cash" and item.is_billable and not item.invoiced for item in self.items
			)

			if has_uninvoiced_cash:
				self.db_set("status", "Pending Payment")
				self.db_set("has_pending_payment", 1)
				frappe.msgprint(
					_(
						"Consumable Record submitted. Some items require cash payment."
						" Stock will be issued after a Sales Invoice is done."
					),
					alert=True,
				)
				return

		# Full cash patient (deposit validated) or insurance with all items covered
		self.db_set("has_pending_payment", 0)
		self.create_stock_document()

	@property
	def has_stock_document(self):
		for doctype, name in (("Delivery Note", self.delivery_note), ("Stock Entry", self.stock_entry)):
			if name and frappe.db.exists(doctype, {"name": name, "docstatus": ["!=", 2]}):
				return True
		return False

	def create_stock_document(self):
		"""Issue stock items by Delivery Note or Stock Entry, as set in HMS TZ Setting."""
		stock_items = [item for item in self.items if item.is_stock_item]
		if not stock_items:
			self.db_set("status", "Submitted")
			return

		for item in stock_items:
			if not item.warehouse:
				frappe.throw(
					_("Row {0}: Warehouse is required for stock item {1}").format(item.idx, item.item_code)
				)

		settings = (
			frappe.db.get_value(
				"HMS TZ Setting",
				{"company": self.company},
				["consumable_stock_document", "auto_submit_consumable_stock_document"],
				as_dict=True,
			)
			or frappe._dict()
		)

		if settings.consumable_stock_document == "Stock Entry":
			fieldname, stock_docs = "stock_entry", [self.get_stock_entry(stock_items)]
		else:
			fieldname, stock_docs = "delivery_note", self.get_delivery_notes(stock_items)

		for stock_doc in stock_docs:
			# nurses issue stock without Stock User or Sales User roles
			stock_doc.flags.ignore_permissions = True
			stock_doc.insert()
			if settings.auto_submit_consumable_stock_document:
				stock_doc.submit()
			self.db_set(fieldname, stock_doc.name)
			frappe.msgprint(
				_("{0} {1} created ({2}).").format(
					_(stock_doc.doctype),
					stock_doc.name,
					_("Submitted") if stock_doc.docstatus == 1 else _("Draft"),
				)
			)
		self.db_set("status", "Submitted")

	def get_stock_entry(self, stock_items):
		return frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Issue",
				"purpose": "Material Issue",
				"company": self.company,
				"posting_date": nowdate(),
				"posting_time": nowtime(),
				"remarks": _("Consumables for {0} ({1}), Consumable Record {2}").format(
					self.patient_name, self.patient, self.name
				),
				"items": [
					{
						"item_code": row.item_code,
						"s_warehouse": row.warehouse,
						"qty": get_billable_qty(row),
						"uom": row.uom,
						"conversion_factor": row.conversion_factor,
					}
					for row in stock_items
				],
			}
		)

	def get_delivery_notes(self, stock_items):
		"""One Delivery Note per warehouse."""
		customer = self.get_customer()
		company_currency = frappe.get_cached_value("Company", self.company, "default_currency")
		items_by_warehouse = {}
		for row in stock_items:
			items_by_warehouse.setdefault(row.warehouse, []).append(row)

		delivery_notes = []
		for warehouse, rows in items_by_warehouse.items():
			delivery_note = frappe.get_doc(
				{
					"doctype": "Delivery Note",
					"posting_date": nowdate(),
					"posting_time": nowtime(),
					"set_warehouse": warehouse,
					"company": self.company,
					"customer": customer,
					"currency": company_currency,
					"items": [self.get_delivery_note_item(row) for row in rows],
					"patient": self.patient,
					"patient_name": self.patient_name,
					"coverage_plan_name": self.insurance_coverage_plan,
					"reference_doctype": self.doctype,
					"reference_name": self.name,
				}
			)
			delivery_note.set_missing_values()
			delivery_notes.append(delivery_note)
		return delivery_notes

	def get_delivery_note_item(self, row):
		return {
			"item_code": row.item_code,
			"item_name": frappe.get_cached_value("Item", row.item_code, "item_name"),
			"warehouse": row.warehouse,
			"uom": row.uom,
			"conversion_factor": row.conversion_factor,
			"qty": get_billable_qty(row),
			"rate": flt(row.rate),
			"price_list_rate": flt(row.rate),
			"reference_doctype": row.doctype,
			"reference_name": row.name,
			"healthcare_practitioner": self.prescribed_by,
		}

	def get_customer(self):
		customer = ""
		if self.insurance_company:
			customer = frappe.get_cached_value(
				"Healthcare Insurance Company", self.insurance_company, "customer"
			)
		customer = customer or frappe.get_cached_value("Patient", self.patient, "customer")
		if not customer:
			frappe.throw(_("Customer not found for patient {0}").format(self.patient))
		return customer

	@frappe.whitelist()
	def update_status(self, status: str):
		self.db_set("status", status)

	def validate_quantities(self):
		"""Ensure qty_returned does not exceed qty_dispensed."""
		for item in self.items:
			if flt(item.qty_returned) > flt(item.qty_dispensed):
				frappe.throw(
					_(
						f"Row {item.idx}: Qty Returned ({item.qty_returned}) cannot exceed Qty Dispensed ({item.qty_dispensed})"
					)
				)
			if flt(item.qty_used) > flt(item.qty_dispensed):
				frappe.throw(
					_(
						f"Row {item.idx}: Qty Used ({item.qty_used}) cannot exceed Qty Dispensed ({item.qty_dispensed})"
					)
				)

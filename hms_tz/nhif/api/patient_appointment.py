# Copyright (c) 2020, Aakvatech and contributors
# For license information, please see license.txt


import json

import frappe
from erpnext.accounts.utils import get_balance_on
from frappe import _
from frappe.model.mapper import get_mapped_doc
from frappe.query_builder import DocType
from frappe.realtime import get_doctype_room
from frappe.utils import cint, date_diff, flt, getdate, nowdate, nowtime
from healthcare.healthcare.doctype.healthcare_settings.healthcare_settings import get_receivable_account

from hms_tz.api.item_tax import (
	add_item_taxes,
	apply_item_tax_template,
	get_required_exempt_item_tax_template,
)
from hms_tz.hms_tz.doctype.patient.patient import get_patient_customer
from hms_tz.hms_tz.doctype.patient_appointment.patient_appointment import get_appointment_item
from hms_tz.nhif.api.healthcare_utils import get_discount_percent, get_item_rate, get_mop_amount


def before_insert(doc, method):
	validate_patient_can_book(doc.patient)
	get_patient_customer(doc.patient)
	set_service_unit(doc)


def set_service_unit(doc):
	"""The Desk sets the unit from the picked slot; the appointments page and server inserts send none."""
	if doc.practitioner and not doc.service_unit:
		doc.service_unit = get_practitioner_service_unit(doc.practitioner, doc.appointment_date, doc.company)


def validate_patient_can_book(patient):
	"""A disabled or admitted patient gets no appointment.

	The appointments page also checks this before it asks NHIF or Jubilee for an authorization, which is used up
	even if the appointment is then refused.
	"""
	patient_name, inpatient_record = frappe.db.get_value(
		"Patient", patient, ["patient_name", "inpatient_record"]
	) or (None, None)
	validate_disabled_patient(patient, patient_name)
	if inpatient_record:
		frappe.throw(
			_(
				"You cannot create an appointment for a patient already admitted.<br>First <b>discharge the patient</b> and then create the appointment."
			)
		)


def publish_grid_update(doc, method):
	"""Tell open appointment grids which company and date changed, once the save commits."""
	frappe.publish_realtime(
		"patient_appointment_update",
		{"company": doc.company, "appointment_date": str(doc.appointment_date)},
		room=get_doctype_room(doc.doctype),
		after_commit=True,
	)


def onload(doc, method):
	doc.set_onload("is_cancellable", is_cancellable(doc))
	if doc.status == "Cancelled":
		doc.set_onload("cancelled_appointment_message", get_cancelled_appointment_message(doc.name))


def is_cancellable(appointment) -> bool:
	"""Open or Scheduled, or Closed while its Initial Patient Encounter is still a draft."""
	if appointment.status in ("Open", "Scheduled"):
		return True

	if appointment.status != "Closed":
		return False

	encounter_docstatuses = frappe.get_all(
		"Patient Encounter",
		filters={"appointment": appointment.name, "encounter_type": "Initial", "docstatus": ("<", 2)},
		pluck="docstatus",
	)
	return 0 in encounter_docstatuses and 1 not in encounter_docstatuses


def validate_cancellable(appointment):
	if not is_cancellable(appointment):
		frappe.throw(
			_(
				"Patient Appointment {0} with status {1} cannot be cancelled. A Closed appointment can be cancelled only while its Patient Encounter is a draft."
			).format(frappe.bold(appointment.name), frappe.bold(appointment.status)),
			title=_("Cannot Cancel Appointment"),
		)


def get_cancelled_appointment_message(appointment_id) -> str | None:
	if frappe.db.get_value("Patient Appointment", appointment_id, "status") == "Cancelled":
		return _(
			"Patient Appointment {0} is cancelled. You cannot proceed with it. Please contact reception for assistance."
		).format(frappe.bold(appointment_id))


def validate_appointment_not_cancelled(appointment_id):
	if message := get_cancelled_appointment_message(appointment_id):
		frappe.throw(message, title=_("Appointment Cancelled"))


def add_cancel_comment(appointment_id) -> None:
	"""Comment on the appointment and on each of its draft Patient Encounters."""
	comment = _("Patient Appointment {0} is cancelled.").format(appointment_id)
	frappe.get_doc("Patient Appointment", appointment_id).add_comment("Comment", comment)

	encounters = frappe.get_all(
		"Patient Encounter", filters={"appointment": appointment_id, "docstatus": 0}, pluck="name"
	)
	for encounter in encounters:
		frappe.get_doc("Patient Encounter", encounter).add_comment("Comment", comment)


def validate_disabled_patient(patient, patient_name):
	if frappe.get_cached_value("Patient", patient, "status") == "Disabled":
		frappe.throw(_(f"The patient <b>{patient}-{patient_name}</b> is disabled. Cannot proceed further."))


@frappe.whitelist()
def get_insurance_amount(
	insurance_subscription,
	billing_item,
	company,
	insurance_company,
	has_no_consultation_charges=False,
):
	# SHM Rock: 202
	if cint(has_no_consultation_charges) == 1:
		return 0, 0

	item_price = get_item_rate(billing_item, company, insurance_subscription, insurance_company)

	discount_percent = 0
	if insurance_company and "NHIF" not in insurance_company:
		discount_percent = get_discount_percent(insurance_company)

		amount = item_price - (item_price * (discount_percent / 100))

		return amount, discount_percent

	return item_price, discount_percent


@frappe.whitelist()
def get_cash_amount(
	billing_item,
	mop=None,
	company=None,
	patient=None,
	has_no_consultation_charges=False,
):
	if cint(has_no_consultation_charges) == 1:
		return 0

	return get_mop_amount(billing_item, mop, company, patient)


@frappe.whitelist(methods=["POST"])
def invoice_appointment(name: str, mops: list | None = None, pay_from_deposit: bool = False):
	"""create sales invoice for appointment

	args:
	    name (str): The name of the appointment.
	    mops (list): List of mode of payments.
	    pay_from_deposit (bool): Settle the invoice from the patient deposit instead of mops.
	"""

	if mops is None:
		mops = []
	if pay_from_deposit and any(flt(mop.get("amount")) > 0 for mop in mops):
		frappe.throw(_("Pay either from the deposit or with modes of payment, not both"))
	appointment_doc = frappe.get_cached_doc("Patient Appointment", name)
	if appointment_doc.billing_item:
		if appointment_doc.mode_of_payment:
			appointment_doc.paid_amount = get_cash_amount(
				appointment_doc.billing_item,
				appointment_doc.mode_of_payment,
				appointment_doc.company,
				appointment_doc.patient,
				appointment_doc.has_no_consultation_charges,
			)
		else:
			# TODO to be removed since on creating sales invoice we don't need
			# insurance amount
			appointment_doc.paid_amount, discount_percent = get_insurance_amount(
				appointment_doc.insurance_subscription,
				appointment_doc.billing_item,
				appointment_doc.company,
				appointment_doc.insurance_company,
				appointment_doc.has_no_consultation_charges,
			)
			if discount_percent > 0:
				appointment_doc.hms_tz_is_discount_applied = 1

		appointment_doc.save()
		appointment_doc.reload()
		appointment_doc.clear_cache()

	set_follow_up(appointment_doc, "invoice_appointment")
	automate_invoicing = frappe.db.get_single_value("Healthcare Settings", "automate_appointment_invoicing")

	if (
		not automate_invoicing
		and not appointment_doc.insurance_subscription
		and appointment_doc.mode_of_payment
		and not appointment_doc.invoiced
		and not appointment_doc.ref_sales_invoice
		and not appointment_doc.follow_up
	):
		exempt_template = get_required_exempt_item_tax_template(appointment_doc.company)
		sales_invoice = frappe.new_doc("Sales Invoice")
		sales_invoice.patient = appointment_doc.patient
		sales_invoice.customer = get_patient_customer(appointment_doc.patient)
		sales_invoice.appointment = appointment_doc.name
		sales_invoice.set_posting_time = 1
		sales_invoice.posting_date = appointment_doc.appointment_date
		sales_invoice.due_date = appointment_doc.appointment_date
		sales_invoice.company = appointment_doc.company
		sales_invoice.debit_to = get_receivable_account(appointment_doc.company)
		sales_invoice.healthcare_service_unit = appointment_doc.service_unit
		sales_invoice.healthcare_practitioner = appointment_doc.practitioner

		item = sales_invoice.append("items", {})
		item = get_appointment_item(appointment_doc, item)
		item.rate = appointment_doc.paid_amount
		item.amount = appointment_doc.paid_amount
		apply_item_tax_template(sales_invoice, exempt_template)

		# Add payments if payment details are supplied else proceed to create
		# invoice as Unpaid
		if pay_from_deposit:
			validate_deposit_covers(
				sales_invoice.customer, sales_invoice.company, appointment_doc.paid_amount
			)
			sales_invoice.is_pos = 0
			sales_invoice.allocate_advances_automatically = 1
		elif appointment_doc.mode_of_payment and appointment_doc.paid_amount:
			sales_invoice.is_pos = 1

			if len(mops) > 0:
				for mop in mops:
					if mop.get("amount", 0) > 0:
						new_row = {"mode_of_payment": mop.get("mode_of_payment"), "amount": mop.get("amount")}

						if mop.get("payment_reference"):
							new_row["payment_reference"] = mop.get("payment_reference")

						sales_invoice.append("payments", new_row)

			else:
				payment = sales_invoice.append("payments", {})
				payment.mode_of_payment = appointment_doc.mode_of_payment
				payment.amount = appointment_doc.paid_amount

		sales_invoice.set_taxes()
		sales_invoice.set_missing_values(for_validate=True)
		add_item_taxes(sales_invoice)
		sales_invoice.flags.ignore_mandatory = True
		sales_invoice.save(ignore_permissions=True)
		sales_invoice.calculate_taxes_and_totals()
		if pay_from_deposit and flt(sales_invoice.outstanding_amount) > 0:
			frappe.throw(
				_("The deposit covers only part of this invoice; {0} is still outstanding").format(
					frappe.format(sales_invoice.outstanding_amount, {"fieldtype": "Currency"})
				)
			)
		sales_invoice.submit()
		frappe.msgprint(_(f"Sales Invoice {sales_invoice.name} created"))

		appointment_doc.ref_sales_invoice = sales_invoice.name
		appointment_doc.invoiced = 1

		if len(mops) > 0 and appointment_doc.mode_of_payment != mops[0].get("mode_of_payment"):
			appointment_doc.mode_of_payment = mops[0].get("mode_of_payment")

		appointment_doc.db_update()

		appointment_doc.reload()
		appointment_doc.clear_cache()
		make_next_doc(appointment_doc, "validate", from_hook=False)

		# If there are multiple modes of payment, return the appointment details
		if len(mops) > 0:
			return appointment_doc.as_dict()

		return "true"


def get_deposit_balance(customer, company):
	"""Money the customer has paid in advance and not yet used: the credit balance of the party."""
	return flt(-get_balance_on(party_type="Customer", party=customer, company=company))


def validate_deposit_covers(customer, company, amount):
	balance = get_deposit_balance(customer, company)
	if balance < flt(amount):
		frappe.throw(
			_("The deposit balance {0} is less than the amount to pay {1}").format(
				frappe.format(balance, {"fieldtype": "Currency"}),
				frappe.format(amount, {"fieldtype": "Currency"}),
			)
		)


# NHIF follow-up and fast-track items of an Appointment Type per level; "Super Specialist" comes before
# "Specialist" because the level is found by the text in the consulting charge item.
LEVEL_VISIT_TYPE_ITEM_FIELDS = {
	"Assistant Medical Officer": ("assistant_md_followup_item", "assistant_md_fasttrack_item"),
	"General Practitioner": ("gp_followup_item", "gp_fasttrack_item"),
	"Super Specialist": ("super_specialist_followup_item", "super_specialist_fasttrack_item"),
	"Specialist": ("specialist_followup_item", "specialist_fasttrack_item"),
}
VISIT_TYPE_LEVEL_ITEM_FIELDS = [field for fields in LEVEL_VISIT_TYPE_ITEM_FIELDS.values() for field in fields]


def get_level_visit_type_items(visit_type, consulting_item):
	"""The visit type's follow-up and fast-track items for the level of a consulting charge item."""
	level = next((name for name in LEVEL_VISIT_TYPE_ITEM_FIELDS if name in (consulting_item or "")), None)
	if not level:
		return None, None
	follow_up_field, fasttrack_field = LEVEL_VISIT_TYPE_ITEM_FIELDS[level]
	return visit_type.get(follow_up_field), visit_type.get(fasttrack_field)


def is_booking_by_department(company):
	"""Whether the Appointments page of the company books by medical department instead of practitioner."""
	return bool(
		company and cint(frappe.db.get_value("HMS TZ Setting", company, "book_appointment_by_department"))
	)


def get_practitioner_level_items(practitioner, appointment_type=None):
	"""Billing items that a practitioner's level covers: the OP consulting item and its visit type items."""
	consulting_item = frappe.db.get_value(
		"Healthcare Practitioner", practitioner, "op_consulting_charge_item"
	)
	items = {consulting_item}
	if appointment_type:
		items.update(get_level_visit_type_items(get_visit_type_details(appointment_type), consulting_item))
	items.discard(None)
	return items


def validate_practitioner_for_appointment(practitioner, appointment):
	"""Refuse a practitioner outside the appointment's department or level."""
	department = frappe.db.get_value("Healthcare Practitioner", practitioner, "department")
	if appointment.department and department != appointment.department:
		frappe.throw(
			_("This encounter is for department {0}. Practitioner {1} is not in this department.").format(
				frappe.bold(appointment.department), frappe.bold(practitioner)
			),
			title=_("Wrong Department"),
		)
	billing_item = appointment.billing_item
	if billing_item and billing_item not in get_practitioner_level_items(
		practitioner, appointment.appointment_type
	):
		frappe.throw(
			_("This encounter is for practitioner level {0}. Practitioner {1} is not of this level.").format(
				frappe.bold(billing_item), frappe.bold(practitioner)
			),
			title=_("Wrong Practitioner Level"),
		)


def validate_practitioner_or_department(doc, method):
	"""A practitioner is required, except on an appointment booked by department, which needs the department."""
	if doc.practitioner:
		return
	if not is_booking_by_department(doc.company):
		frappe.throw(_("Healthcare Practitioner is required"), title=_("Missing Practitioner"))
	if not doc.department:
		frappe.throw(_("Medical Department is required"), title=_("Missing Department"))


@frappe.whitelist()
def get_consulting_charge_item(
	appointment_type,
	practitioner,
	inpatient_record=None,
	insurance_company=None,
	insurance_subscription=None,
	apply_fasttrack_charge=False,
):
	charge_item = ""
	app_type_details = get_visit_type_details(appointment_type)

	field_name = "inpatient_visit_charge_item" if inpatient_record else "op_consulting_charge_item"
	cons_item = frappe.get_cached_value("Healthcare Practitioner", practitioner, field_name)

	charge_item = cons_item
	follow_up_item, fasttrack_item = get_level_visit_type_items(app_type_details, cons_item)

	if insurance_company and "NHIF" in insurance_company:
		if validate_schemes_for_fasttrack_and_followups(
			insurance_subscription,
			appointment_type,
		):
			charge_item = follow_up_item or charge_item

		elif validate_schemes_for_fasttrack_and_followups(
			insurance_subscription,
			appointment_type,
			apply_fasttrack_charge=apply_fasttrack_charge,
		):
			charge_item = fasttrack_item or charge_item

	return charge_item


@frappe.whitelist()
def create_vital(appointment):
	appointment_doc = frappe.get_cached_doc("Patient Appointment", appointment)
	make_vital(appointment_doc, "patient_appointment")
	appointment_doc.save()
	appointment_doc.reload()


def make_vital(appointment_doc, method):
	if appointment_doc.insurance_subscription and not appointment_doc.authorization_number:
		frappe.msgprint(
			_(
				"Authorization number not set to proceed to create vitals for this appointment. Please get the authorization number first and then try again."
			),
			alert=True,
		)
		return
	if appointment_doc.insurance_subscription and appointment_doc.billing_item:
		appointment_doc.paid_amount, discount_percent = get_insurance_amount(
			appointment_doc.insurance_subscription,
			appointment_doc.billing_item,
			appointment_doc.company,
			appointment_doc.insurance_company,
			appointment_doc.has_no_consultation_charges,
		)
		if discount_percent > 0:
			appointment_doc.hms_tz_is_discount_applied = 1
			frappe.msgprint(
				f"Discount of {frappe.bold(discount_percent)} is applied to this Patient: {frappe.bold(appointment_doc.patient)}",
				alert=True,
			)

	validate_has_no_consultation(appointment_doc, method)

	if (not appointment_doc.ref_vital_signs) and (
		appointment_doc.invoiced
		or (appointment_doc.insurance_subscription and appointment_doc.authorization_number)
		or method == "patient_appointment"
	):
		vital_doc = frappe.get_doc(
			dict(
				doctype="Vital Signs",
				patient=appointment_doc.patient,
				appointment=appointment_doc.name,
				company=appointment_doc.company,
			)
		)
		vital_doc.flags.ignore_permissions = True
		vital_doc.flags.ignore_mandatory = True
		vital_doc.flags.appointment = appointment_doc
		vital_doc.save()
		appointment_doc.ref_vital_signs = vital_doc.name
		appointment_doc.db_update()
		frappe.msgprint(_(f"Vital Signs {vital_doc.name} created"))


def make_encounter(doc, method):
	if doc.is_new():
		return

	_date = ""
	if doc.doctype == "Vital Signs":
		if not doc.appointment or doc.inpatient_record:
			return
		validate_appointment_not_cancelled(doc.appointment)
		source_name = doc.appointment
		_date = doc.signs_date

		# ignore if called from nurse record and clinical procedure's vital sign creation
		if doc.flags.get("ignore_create_encounter"):
			return

	elif doc.doctype == "Patient Appointment":
		if (
			(not doc.authorization_number and not doc.mode_of_payment)
			or doc.ref_patient_encounter
			or doc.status == "Cancelled"
		):
			return

		if doc.insurance_subscription and doc.billing_item and doc.paid_amount <= 0:
			doc.paid_amount, discount_percent = get_insurance_amount(
				doc.insurance_subscription,
				doc.billing_item,
				doc.company,
				doc.insurance_company,
				doc.has_no_consultation_charges,
			)
			if discount_percent > 0:
				doc.hms_tz_is_discount_applied = 1

		source_name = doc.name
		_date = doc.appointment_date

	target_doc = None
	encounter_doc = get_mapped_doc(
		"Patient Appointment",
		source_name,
		{
			"Patient Appointment": {
				"doctype": "Patient Encounter",
				"field_map": [
					["appointment", "name"],
					["patient", "patient"],
					["practitioner", "practitioner"],
					["medical_department", "department"],
					["patient_sex", "patient_sex"],
					["invoiced", "invoiced"],
					["company", "company"],
					["appointment_type", "appointment_type"],
				],
			}
		},
		target_doc,
		ignore_permissions=True,
	)
	encounter_doc.encounter_date = _date
	encounter_doc.encounter_time = nowtime()
	encounter_doc.encounter_category = "Appointment"
	encounter_doc.poc_reference_no = ""
	# Appointments booked without a unit; otherwise the unit is fetched from the appointment on save
	if encounter_doc.practitioner and not frappe.db.get_value(
		"Patient Appointment", source_name, "service_unit"
	):
		encounter_doc.healthcare_service_unit = get_practitioner_service_unit(
			encounter_doc.practitioner, _date, encounter_doc.company
		)

	encounter_doc.save(ignore_permissions=True)
	frappe.msgprint(_(f"Patient Encounter {encounter_doc.name} created"))

	if doc.doctype == "Patient Appointment":
		doc.ref_patient_encounter = encounter_doc.name
		doc.db_update()

		if doc.healthcare_package_order:
			return encounter_doc.name


def update_insurance_subscription(insurance_subscription, data):
	subscription_doc = frappe.get_cached_doc("Healthcare Insurance Subscription", insurance_subscription)

	if subscription_doc.hms_tz_scheme_id == data["schemeID"]:
		return data

	filters = {
		"nhif_scheme_id": data["schemeID"],
		"is_active": 1,
	}

	if subscription_doc.company:
		filters["company"] = subscription_doc.company

	plan_list = frappe.db.get_list(
		"Healthcare Insurance Coverage Plan",
		filters=filters,
		fields=["name", "insurance_company", "coverage_plan_name"],
	)

	plan = plan_list[0] if len(plan_list) == 1 else None

	if plan:
		data["coveragePlanName"] = plan.name
		subscription_doc.insurance_company = plan.insurance_company
		subscription_doc.healthcare_insurance_coverage_plan = plan.name
		subscription_doc.coverage_plan_name = plan.coverage_plan_name

	subscription_doc.hms_tz_scheme_id = data.get("schemeID")
	subscription_doc.hms_tz_scheme_name = data.get("schemeName")

	subscription_doc.save(ignore_permissions=True)

	return data


@frappe.whitelist()
def send_vfd(invoice_name):
	if "vfd_tz" not in frappe.get_installed_apps():
		frappe.msgprint(_("VFD App Not installed"), alert=True)
		msg = {"enqueue": False}
		return msg
	else:
		from vfd_tz.vfd_tz.api.sales_invoice import enqueue_posting_vfd_invoice

		enqueue_posting_vfd_invoice(invoice_name)
		pos_profile_name = frappe.get_cached_value("Sales Invoice", invoice_name, "pos_profile")
		pos_profile = frappe.get_cached_doc("POS Profile", pos_profile_name)
		msg = {"enqueue": True, "pos_rofile": pos_profile}
		return msg


@frappe.whitelist()
def get_previous_appointment(patient, filters=None):
	the_filters = {"patient": patient, "follow_up": 0, "healthcare_package_order": ""}
	if filters:
		# when the function is called from frontend
		if isinstance(filters, str):
			filters = json.loads(filters)
		the_filters.update(filters)
	appointments = frappe.get_all(
		"Patient Appointment",
		filters=the_filters,
		fields=["appointment_date", "practitioner_name", "name"],
		order_by="appointment_date desc",
	)
	if len(appointments):
		return appointments[0]


def set_follow_up(appointment_doc, method):
	if appointment_doc.healthcare_package_order:
		return

	filters = {
		"name": ["!=", appointment_doc.name],
		"department": appointment_doc.department,
		"status": ["in", ["Open", "Closed"]],
	}
	if appointment_doc.insurance_subscription:
		filters["insurance_subscription"] = appointment_doc.insurance_subscription
	else:
		filters["mode_of_payment"] = ["!=", ""]
		filters["invoiced"] = 1

	appointment = get_previous_appointment(appointment_doc.patient, filters)
	if appointment and appointment_doc.appointment_date:
		diff = date_diff(appointment_doc.appointment_date, appointment.appointment_date)
		if appointment_doc.mode_of_payment:
			valid_days = cint(
				frappe.get_cached_value("Healthcare Settings", "Healthcare Settings", "valid_days")
			)
		else:
			valid_days = cint(
				frappe.get_cached_value(
					"Healthcare Insurance Coverage Plan",
					{"coverage_plan_name": appointment_doc.coverage_plan_name},
					"no_of_days_for_follow_up",
				)
			)
			if valid_days == 0:
				valid_days = cint(
					frappe.get_cached_value(
						"Healthcare Insurance Company",
						appointment_doc.insurance_company,
						"no_of_days_for_follow_up",
					)
				)
		if diff <= valid_days:
			appointment_doc.follow_up = 1
			if (
				appointment_doc.follow_up
				and appointment_doc.insurance_subscription
				and not appointment_doc.authorization_number
			):
				return
			appointment_doc.invoiced = 1
			appointment_doc.paid_amount = 0
			frappe.msgprint(
				_(
					"Previous appointment found valid for free follow-up.<br>Skipping invoice for this appointment!"
				),
				alert=True,
			)
		else:
			appointment_doc.follow_up = 0
			# frappe.msgprint(_("This appointment requires to be paid for!"), alert=True)


def change_visit_type(appointment, appointment_type):
	"""Sets a new visit type before the appointment is authorized or invoiced.

	The billing item follows the visit type (NHIF follow-up and fast track items), and so does a cash amount.
	Visit type is set only once on save, so the values are written to the database; `modified` is kept, so a
	save of the same document later in the request still passes the timestamp and set-only-once checks.
	"""
	if not appointment_type or appointment_type == appointment.appointment_type:
		return
	if appointment.authorization_number or appointment.invoiced:
		frappe.throw(
			_("The visit type of appointment {0} cannot change after it is authorized or invoiced").format(
				appointment.name
			)
		)
	values = {
		"appointment_type": appointment_type,
		"billing_item": get_consulting_charge_item(
			appointment_type,
			appointment.practitioner,
			appointment.inpatient_record,
			appointment.insurance_company,
			appointment.insurance_subscription,
			appointment.apply_fasttrack_charge,
		),
	}
	if appointment.mode_of_payment:
		values["paid_amount"] = get_cash_amount(
			values["billing_item"], appointment.mode_of_payment, appointment.company, appointment.patient
		)
	frappe.db.set_value("Patient Appointment", appointment.name, values, update_modified=False)
	# The database write skips on_update and the version log, so the change is told and recorded here.
	appointment.add_comment(
		"Info", _("Visit type changed from {0} to {1}").format(appointment.appointment_type, appointment_type)
	)
	appointment.update(values)
	publish_grid_update(appointment, "on_update")


def validate_cash_billing(appointment):
	"""Refuses a charged cash appointment that cannot be billed.

	Free follow-ups and visit types without cash charges are marked invoiced, so they need no item or price.
	"""
	if appointment.invoiced:
		return
	if not appointment.billing_item:
		frappe.throw(
			_(
				"Practitioner {0} has no OPD consulting charge item, so a cash appointment cannot be billed. Set the item on the practitioner first."
			).format(appointment.practitioner)
		)
	if not appointment.paid_amount:
		frappe.throw(
			_(
				"Consulting charge item {0} has no price for mode of payment {1}, so a cash appointment cannot be billed. Add an Item Price first."
			).format(appointment.billing_item, appointment.mode_of_payment)
		)


def make_next_doc(doc, method, from_hook=True):
	validate_disabled_patient(doc.patient, doc.patient_name)
	validate_insurance_subscription(doc)
	check_multiple_appointments(doc)
	if doc.is_new():
		validate_has_no_consultation(doc, method)
		if doc.flags.validate_cash_billing:
			validate_cash_billing(doc)
		return

	if doc.insurance_subscription:
		is_active, his_patient, coverage_plan = frappe.get_cached_value(
			"Healthcare Insurance Subscription",
			doc.insurance_subscription,
			["is_active", "patient", "healthcare_insurance_coverage_plan"],
		)
		if not is_active:
			frappe.throw(
				_(
					"The Insurance Subscription is NOT ACTIVE. Please select the correct Insurance Subscription."
				)
			)

		if doc.patient != his_patient:
			frappe.throw(
				_(
					"Insurance Subscription belongs to another patient. Please select the correct Insurance Subscription."
				)
			)
		if "NHIF" not in doc.insurance_company and not doc.daily_limit:
			doc.daily_limit = frappe.get_cached_value(
				"Healthcare Insurance Coverage Plan",
				coverage_plan,
				"daily_limit",
			)

	if not doc.billing_item and doc.authorization_number:
		doc.billing_item = get_consulting_charge_item(
			doc.appointment_type,
			doc.practitioner,
			inpatient_record=doc.inpatient_record,
			insurance_company=doc.insurance_company,
			insurance_subscription=doc.insurance_subscription,
			apply_fasttrack_charge=doc.apply_fasttrack_charge,
		)
		if not doc.billing_item:
			frappe.throw(
				_(
					f"Billing item was not set from {doc.practitioner} for appointment type {doc.appointment_type}."
				)
			)
		else:
			frappe.msgprint(
				_(
					f"Billing item was set from {doc.practitioner} for appointment type {doc.appointment_type}."
				)
			)
	if from_hook:
		validate_has_no_consultation(doc, method)

	if not doc.patient_age:
		doc.patient_age = calculate_patient_age(doc.patient)
	# fix: followup appointments still require authorization number
	if doc.follow_up and doc.insurance_subscription and not doc.authorization_number:
		return
	# do not create vital sign or encounter if appointment is already cancelled
	if doc.status == "Cancelled":
		return

	# do not create vital sign or encounter if appointment is already invoiced
	if doc.mode_of_payment and not doc.invoiced:
		return

	if frappe.get_cached_value("Healthcare Practitioner", doc.practitioner, "bypass_vitals"):
		make_encounter(doc, method)
	else:
		make_vital(doc, method)


@frappe.whitelist()
def validate_insurance_company(insurance_company: str) -> str:
	if frappe.get_cached_value("Healthcare Insurance Company", insurance_company, "disabled"):
		frappe.msgprint(
			_(
				f"<b>Insurance Company: <strong>{insurance_company}</strong> is disabled, Please choose different insurance subscription</b>"
			)
		)
		return True
	return False


@frappe.whitelist()
def validate_insurance_subscription(doc):
	if not doc.insurance_subscription:
		return

	if (
		frappe.get_cached_value(
			"Healthcare Insurance Subscription",
			doc.insurance_subscription,
			"docstatus",
		)
		== 0
	):
		url = frappe.utils.get_link_to_form("Healthcare Insurance Subscription", doc.insurance_subscription)
		frappe.throw(
			_(
				f"Insurance Subscription: <strong>{doc.insurance_subscription}</strong> is on Draft<br>\
                Click here: <strong>{url}</strong> to submit Insurance Subscription"
			)
		)


def calculate_patient_age(patient, warn_if_no_dob=True):
	dob = frappe.get_cached_value("Patient", patient, "dob")
	if not dob:
		if warn_if_no_dob:
			frappe.msgprint(
				"<h4 style='background-color: LightCoral'>{}</h4>".format(
					_("Please update date of birth for this patient")
				)
			)
		return None
	diff = date_diff(nowdate(), dob)
	years = diff // 365
	months = (diff - (years * 365)) // 30
	return f"{years} Year(s) {months} Month(s)"


def check_multiple_appointments(doc):
	if doc.healthcare_package_order:
		return

	if (
		doc.coverage_plan_card_number
		and "NHIF" in doc.insurance_company
		and doc.appointment_type in ["Outpatient Visit", "Normal Visit"]
		and doc.department not in ["Eye", "Optometrist", "Physiotherapy"]
	):
		appointments = frappe.get_list(
			"Patient Appointment",
			filters={
				"patient": doc.patient,
				"coverage_plan_card_number": doc.coverage_plan_card_number,
				"appointment_date": frappe.utils.nowdate(),
				"status": ["!=", "Cancelled"],
				"name": ["!=", doc.name],
			},
			fields=["name", "department", "practitioner"],
		)

		if len(appointments) > 0:
			msg = f"Patient already has an appointment: <b>{appointments[0].name}</b> for Practitioner: <b>{appointments[0].practitioner}</b>. \
                <br>It is adviced to have only one appointment per day."
			frappe.msgprint(msg)
			frappe.msgprint(
				f"Patient already has an appointment for <b>{appointments[0].practitioner}</b>",
				alert=True,
			)


def validate_has_no_consultation(doc, method):
	set_follow_up(doc, method)

	# SHM Rock: 202
	if doc.appointment_type:
		# Helpdesk: https://support.aakvatech.com/helpdesk/tickets/239
		# NHIF introduce follow up item and its price, therefore not need to set has not consultation charges for NHIF patient
		# 2024-07-19

		if not (
			doc.insurance_company
			and "NHIF" in doc.insurance_company
			and "follow" in doc.appointment_type.lower()
			and validate_schemes_for_fasttrack_and_followups(doc.insurance_subscription, doc.appointment_type)
		):
			if doc.mode_of_payment:
				doc.has_no_consultation_charges = frappe.get_cached_value(
					"Appointment Type",
					doc.appointment_type,
					"has_no_consultation_charges_for_cash",
				)
			elif doc.insurance_subscription:
				doc.has_no_consultation_charges = frappe.get_cached_value(
					"Appointment Type",
					doc.appointment_type,
					"has_no_consultation_charges_for_insurance",
				)
			if doc.has_no_consultation_charges:
				if doc.paid_amount and doc.paid_amount > 0:
					doc.paid_amount = 0

				if not doc.invoiced:
					doc.invoiced = 1

				frappe.msgprint(
					_(f"This appointment type: <b>{doc.appointment_type}</b> has no consultation charges."),
					alert=True,
				)


@frappe.whitelist()
def validate_schemes_for_fasttrack_and_followups(
	insurance_subscription,
	appointment_type,
	apply_fasttrack_charge=False,
):
	plan_name = frappe.get_cached_value(
		"Healthcare Insurance Subscription",
		insurance_subscription,
		["healthcare_insurance_coverage_plan"],
	)

	type_info = get_visit_type_details(appointment_type)

	plan_info = frappe.get_cached_value(
		"Healthcare Insurance Coverage Plan",
		plan_name,
		["nhif_scheme_id", "has_followup_charges", "has_fasttrack_charges"],
		as_dict=True,
	)

	if not plan_info.nhif_scheme_id:
		return False

	if (
		"follow" in appointment_type.lower()
		and plan_info.has_followup_charges
		and type_info.get("has_followup_charges")
		and not apply_fasttrack_charge
	):
		return True

	elif (
		apply_fasttrack_charge and plan_info.has_fasttrack_charges and type_info.get("has_fasttrack_charges")
	):
		return True

	else:
		return False


@frappe.whitelist()
def get_visit_type_details(appointment_type):
	type_doc = frappe.get_cached_doc("Appointment Type", appointment_type)

	return type_doc.as_dict()


def enqueue_department_appointment_sync(doc, method):
	"""On submit of the first encounter of an appointment booked by department, write its practitioner back."""
	if not doc.appointment:
		return
	appointment = frappe.db.get_value(
		"Patient Appointment", doc.appointment, ["practitioner", "company"], as_dict=True
	)
	if appointment and not appointment.practitioner and is_booking_by_department(appointment.company):
		frappe.enqueue(
			"hms_tz.nhif.api.patient_appointment.sync_department_appointment",
			encounter=doc.name,
			enqueue_after_commit=True,
		)


def sync_department_appointment(encounter):
	"""Write the encounter's practitioner, department and service unit to its appointment, the appointment's
	Vital Signs, Hospital Revenue Entries and its submitted Sales Invoice; saving the invoice reposts its ledger.

	Runs as Administrator, because the repost needs rights that practitioners do not have. A failure never
	reaches the practitioner: it is logged and noted on the appointment.
	"""
	frappe.set_user("Administrator")
	encounter_doc = frappe.get_doc("Patient Encounter", encounter)
	appointment = encounter_doc.appointment
	frappe.db.savepoint("department_appointment_sync")
	try:
		values = {
			"practitioner": encounter_doc.practitioner,
			"practitioner_name": encounter_doc.practitioner_name,
			"department": encounter_doc.medical_department,
			"service_unit": get_practitioner_service_unit(
				encounter_doc.practitioner, encounter_doc.encounter_date, encounter_doc.company
			),
		}
		# department and service_unit are set only once on the form, so they are written directly.
		frappe.db.set_value("Patient Appointment", appointment, values)
		update_appointment_vital_signs(appointment, values)
		update_appointment_revenue_entries(appointment, values, encounter_doc)
		update_appointment_invoice(appointment, values)
	except Exception:
		frappe.db.rollback(save_point="department_appointment_sync")
		frappe.log_error(
			title=f"Practitioner of appointment {appointment} not updated from encounter {encounter}",
			message=frappe.get_traceback(),
			reference_doctype="Patient Appointment",
			reference_name=appointment,
		)
		frappe.get_doc("Patient Appointment", appointment).add_comment(
			"Comment",
			_(
				"Practitioner {0} from encounter {1} was not written to this appointment, its vital signs, revenue entries and invoice. See the Error Log."
			).format(encounter_doc.practitioner, encounter),
		)


def get_practitioner_service_unit(practitioner, date, company):
	"""The service unit of the practitioner on the date in the company, from the sources the appointment uses:
	a present Practitioner Availability event, else the practitioner's schedule row for the weekday."""
	from hms_tz.hms_tz.doctype.patient_appointment.patient_appointment import (
		get_present_event,
		remove_events_by_repeat_on,
	)

	def is_of_company(service_unit):
		return frappe.get_cached_value("Healthcare Service Unit", service_unit, "company") == company

	date = getdate(date)
	events = get_present_event(practitioner, date) or []
	# A repeating event counts only on the days it repeats on, as for the Desk slots
	repeating, repeating_today = remove_events_by_repeat_on(events, date)
	for event in [event for event in events if event not in repeating] + repeating_today:
		if event.service_unit and is_of_company(event.service_unit):
			return event.service_unit
	weekday = date.strftime("%A")
	for row in frappe.get_cached_doc("Healthcare Practitioner", practitioner).practitioner_schedules:
		if row.service_unit and row.schedule and is_of_company(row.service_unit):
			time_slots = frappe.get_cached_doc("Practitioner Schedule", row.schedule).time_slots
			if any(slot.day == weekday for slot in time_slots):
				return row.service_unit
	return None


def update_appointment_vital_signs(appointment, values):
	"""Set the practitioner name and department on the appointment's Vital Signs, submitted ones included."""
	vital_signs = DocType("Vital Signs")
	(
		frappe.qb.update(vital_signs)
		.set(vital_signs.healthcare_practitioner, values["practitioner_name"])
		.set(vital_signs.medical_department, values["department"])
		.where((vital_signs.appointment == appointment) & (vital_signs.docstatus < 2))
	).run()


def update_appointment_revenue_entries(appointment, values, encounter_doc):
	hre = DocType("Hospital Revenue Entry")
	(
		frappe.qb.update(hre)
		.set(hre.healthcare_practitioner, values["practitioner"])
		.set(hre.healthcare_service_unit, values["service_unit"])
		.set(hre.department, values["department"])
		.set(hre.updated_from_doctype, encounter_doc.doctype)
		.set(hre.updated_from_docname, encounter_doc.name)
		.set(hre.updated_by, encounter_doc.modified_by)
		.where((hre.appointment == appointment) & (hre.source_doctype == "Patient Appointment"))
	).run()


def update_appointment_invoice(appointment, values):
	"""Set the practitioner dimensions on the appointment's submitted invoice; ERPNext reposts the ledger."""
	from healthcare.healthcare.doctype.healthcare_settings.healthcare_settings import get_income_account

	invoice = frappe.db.get_value("Patient Appointment", appointment, "ref_sales_invoice")
	if not invoice or frappe.db.get_value("Sales Invoice", invoice, "docstatus") != 1:
		return
	invoice_doc = frappe.get_doc("Sales Invoice", invoice)
	invoice_doc.healthcare_practitioner = values["practitioner"]
	invoice_doc.healthcare_service_unit = values["service_unit"]
	for item in invoice_doc.items:
		if item.reference_dt == "Patient Appointment" and item.reference_dn == appointment:
			item.healthcare_practitioner = values["practitioner"]
			item.healthcare_service_unit = values["service_unit"]
			item.income_account = get_income_account(values["practitioner"], invoice_doc.company)
	invoice_doc.flags.ignore_permissions = True
	invoice_doc.save()

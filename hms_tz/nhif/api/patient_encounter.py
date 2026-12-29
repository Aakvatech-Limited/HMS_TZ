# Copyright (c) 2020, Aakvatech and contributors
# For license information, please see license.txt


import html
import json

import frappe
from erpnext.accounts.utils import get_balance_on
from frappe import _
from frappe.model import child_table_fields, default_fields
from frappe.query_builder import DocType
from frappe.query_builder.functions import Date
from frappe.utils import cint, cstr, date_diff, flt, fmt_money, getdate, nowdate, nowtime, strip_html
from healthcare.healthcare.doctype.healthcare_settings.healthcare_settings import (
	get_income_account,
	get_receivable_account,
)

from hms_tz.hms_tz.doctype.healthcare_service_request.healthcare_service_request import (
	create_healthcare_docs,
	create_service_request,
	get_childs_map,
	get_discount_percent,
	get_drug_quantity,
	get_item_price,
	get_item_rate,
	get_mop_amount,
	inpatient_billing,
	is_cash_inpatient_on_deposit,
	msgPrint,
	msgThrow,
	validate_nhif_patient_claim_status,
	validate_stock_item,
)
from hms_tz.hms_tz.doctype.hospital_revenue_entry.hospital_revenue_entry import create_revenue_entry
from hms_tz.nhif.api.patient_appointment import (
	calculate_patient_age,
	get_cancelled_appointment_message,
	get_practitioner_service_unit,
	is_booking_by_department,
	validate_appointment_not_cancelled,
	validate_practitioner_for_appointment,
)
from hms_tz.nhif.doctype.nhif_stg.nhif_stg import validate_moh_stg
from hms_tz.nhif.nhif_api.pre_approval import get_service_rows
from hms_tz.nhif.utils import validate_main_diagnosis_code, validate_point_of_care

# Current table → previous table, which shows the rows of earlier encounters in the duplicate chain
PREVIOUS_TABLES = {
	"drug_prescription": "previous_drug_prescription",
	"lab_test_prescription": "previous_lab_prescription",
	"procedure_prescription": "previous_procedure_prescription",
	"radiology_procedure_prescription": "previous_radiology_procedure_prescription",
	"therapies": "previous_therapy_plan_detail",
}
IDENTITY_FIELDS = {*default_fields, *child_table_fields}


def onload(doc, method):
	if doc.appointment:
		doc.set_onload("cancelled_appointment_message", get_cancelled_appointment_message(doc.appointment))

	set_previous_details(doc)


def before_print(doc, method, print_settings=None):
	set_previous_details(doc)


def set_previous_details(doc):
	"""Show what earlier encounters in the duplicate chain prescribed and noted.

	Derived on every load instead of being copied into each duplicate.
	"""
	encounters = get_previous_encounters(doc)
	if not encounters:
		return

	doc.hms_tz_previous_examination_detail = "".join(
		f"\n{cstr(encounter.examination_detail)}" for encounter in encounters
	)

	position = {encounter.name: i for i, encounter in enumerate(encounters)}
	for table, previous_table in PREVIOUS_TABLES.items():
		previous_fields = [
			field
			for field in frappe.get_meta(doc.meta.get_options(previous_table)).get_valid_columns()
			if field not in IDENTITY_FIELDS
		]
		rows = frappe.get_all(
			doc.meta.get_options(table),
			filters={"parenttype": doc.doctype, "parentfield": table, "parent": ["in", list(position)]},
			fields=["*"],
			order_by="idx",
		)
		rows.sort(key=lambda row: position[row.parent])  # stable: keeps idx order within an encounter
		doc.set(
			previous_table,
			[{field: row.get(field) for field in previous_fields} for row in rows],
		)


def get_previous_encounters(doc):
	"""Encounters this one was duplicated from, oldest first."""
	if not doc.from_encounter:
		return []

	fields = ["name", "from_encounter", "examination_detail"]
	chain = frappe.get_all(
		"Patient Encounter",
		filters={"reference_encounter": doc.reference_encounter or doc.from_encounter},
		fields=fields,
	)
	by_name = {encounter.name: encounter for encounter in chain}

	encounters, seen = [], {doc.name}
	name = doc.from_encounter
	while name and name not in seen:
		seen.add(name)
		encounter = by_name.get(name) or frappe.db.get_value("Patient Encounter", name, fields, as_dict=True)
		if not encounter:
			break
		encounters.append(encounter)
		name = encounter.from_encounter

	return encounters[::-1]


def clear_stale_preapprovals_on_drug_change(doc, method):
	"""
	Safety check: if a Drug Prescription row's drug_code is changed and the
	old row had a preapproval_no, clear all preapproval-related fields so the
	new drug must go through a fresh NHIF/Jubilee pre-approval request.
	This prevents stale approval numbers from bypassing submit-time validation.
	"""
	previous = doc.get_doc_before_save()
	if not previous or not doc.drug_prescription:
		return
	old_rows = {r.name: r for r in (previous.drug_prescription or [])}
	for row in doc.drug_prescription:
		old = old_rows.get(row.name)
		if old and old.drug_code != row.drug_code and old.preapproval_no:
			row.preapproval_no = ""
			row.preapproval_status = ""
			row.rejection_reason_code = ""
			row.rejection_details = ""
			row.preapproval_cancel_remarks = ""


def keep_saved_previous_details(doc, method):
	"""Previous details are only shown, never saved: keep what is stored."""
	saved = doc.get_doc_before_save()
	for previous_table in PREVIOUS_TABLES.values():
		doc.set(previous_table, saved.get(previous_table) if saved else [])

	doc.hms_tz_previous_examination_detail = saved.hms_tz_previous_examination_detail if saved else ""

	clear_stale_preapprovals_on_drug_change(doc, method)


def on_trash(doc, method):
	pmr_list = frappe.get_all(
		"Patient Medical Record",
		fields={"name"},
		filters={
			"reference_doctype": "Patient Encounter",
			"reference_name": doc.name,
		},
	)
	for pmr_doc in pmr_list:
		frappe.delete_doc("Patient Medical Record", pmr_doc.name, ignore_permissions=True)


def before_insert(doc, method):
	doc.encounter_date = nowdate()
	doc.encounter_time = nowtime()

	if doc.insurance_company and "NHIF" in doc.insurance_company:
		validate_nhif_patient_claim_status(
			"Patient Encounter",
			doc.company,
			doc.appointment,
			doc.insurance_company,
		)
	set_admission_service_type(doc)


def set_patient_age(doc, method):
	"""Fetched from the appointment on every save, computed when that leaves it blank."""
	if doc.patient_age:
		return

	doc.patient_age = calculate_patient_age(doc.patient, warn_if_no_dob=doc.is_new())


def set_department_practitioner(doc, method):
	"""An encounter needs a practitioner, except the first one of an appointment booked by department while in
	draft: the logged-in practitioner picks it up, with their service unit for the day."""
	appointment = get_department_appointment(doc)
	# Created for the queue when the appointment is paid or authorized: no practitioner until one saves it.
	doc.flags.is_department_queue_entry = bool(appointment and doc.is_new())
	if doc.flags.is_department_queue_entry:
		doc.practitioner = None
		return
	if appointment and not doc.practitioner and doc.docstatus == 0:
		# The same practitioner that set_practitioner_name sets on save.
		doc.practitioner = frappe.db.get_value(
			"Healthcare Practitioner", {"user_id": frappe.session.user, "hms_tz_company": doc.company}
		)
	if not doc.practitioner and not (appointment and doc.docstatus == 0):
		frappe.throw(_("Healthcare Practitioner is required"), title=_("Missing Practitioner"))
	if appointment and doc.practitioner:
		validate_department_practitioner(doc, method)
		doc.medical_department = frappe.get_cached_value(
			"Healthcare Practitioner", doc.practitioner, "department"
		)
		if not doc.healthcare_service_unit:
			doc.healthcare_service_unit = get_practitioner_service_unit(
				doc.practitioner, doc.encounter_date, doc.company
			)


def validate_department_practitioner(doc, method):
	"""Refuse a practitioner of another department or level on the first encounter of an appointment booked by
	department; runs again on save after set_practitioner_name puts in the logged-in practitioner."""
	appointment = get_department_appointment(doc)
	if appointment and doc.practitioner and not doc.flags.is_department_queue_entry:
		validate_practitioner_for_appointment(doc.practitioner, appointment)


def get_department_appointment(doc):
	"""The appointment booked by department whose practitioner this Initial encounter sets: no practitioner yet
	and no other encounter."""
	if not doc.appointment or doc.encounter_type != "Initial":
		return None
	appointment = frappe.db.get_value(
		"Patient Appointment",
		doc.appointment,
		[
			"practitioner",
			"company",
			"department",
			"billing_item",
			"appointment_type",
			"ref_patient_encounter",
		],
		as_dict=True,
	)
	if (
		not appointment
		or appointment.practitioner
		or appointment.ref_patient_encounter not in (None, "", doc.name)
		or not is_booking_by_department(appointment.company)
	):
		return None
	return appointment


def set_new_encounter_values(doc, method):
	"""Defaults of a new encounter, set before its first save so it isn't saved twice."""
	if not doc.is_new():
		return

	set_price_list(doc)

	if doc.encounter_type == "Initial":
		doc.poc_reference_no = ""


def set_auto_pharmacy(doc, method):
	"""Pharmacy from HMS TZ Setting (cash) or the coverage plan (insurance) when auto set is on.

	Runs on every save, as the practitioner fetch replaces the pharmacy before `before_save`.
	"""
	if doc.company and doc.mode_of_payment:
		set_pharmacy_from(doc, "HMS TZ Setting", doc.company, "opd_cash_pharmacy", "ipd_cash_pharmacy")

	if doc.insurance_coverage_plan:
		set_pharmacy_from(
			doc,
			"Healthcare Insurance Coverage Plan",
			doc.insurance_coverage_plan,
			"opd_insurance_pharmacy",
			"ipd_insurance_pharmacy",
		)


def set_pharmacy_from(doc, doctype, name, opd_field, ipd_field):
	pharmacy_field = ipd_field if doc.inpatient_record else opd_field
	details = frappe.get_cached_value(
		doctype, name, ["auto_set_pharmacy_on_patient_encounter", pharmacy_field], as_dict=True
	)
	if not details or not details.auto_set_pharmacy_on_patient_encounter:
		return

	if not details[pharmacy_field]:
		frappe.throw(
			_("Please set {0} in {1}: {2} to allow auto set of pharmacy").format(
				frappe.bold(_(frappe.get_meta(doctype).get_label(pharmacy_field))),
				_(doctype),
				frappe.bold(name),
			)
		)

	doc.default_healthcare_service_unit = details[pharmacy_field]


def after_insert(doc, method):
	if doc.appointment and doc.encounter_type == "Initial":
		appointment_doc = frappe.get_cached_doc("Patient Appointment", doc.appointment)
		create_revenue_entry(appointment_doc)


def set_price_list(doc):
	price_list = None
	if doc.insurance_subscription:
		hic_plan = frappe.get_cached_value(
			"Healthcare Insurance Subscription",
			doc.insurance_subscription,
			"healthcare_insurance_coverage_plan",
		)
		price_list = frappe.get_cached_value("Healthcare Insurance Coverage Plan", hic_plan, "price_list")
	elif doc.mode_of_payment:
		price_list = frappe.get_cached_value("Mode of Payment", doc.mode_of_payment, "price_list")
	if price_list:
		doc.price_list = price_list


def on_submit_validation(doc, method):
	if doc.appointment:
		validate_appointment_not_cancelled(doc.appointment)

	child_tables = {
		"lab_test_prescription": "lab_test_code",
		"radiology_procedure_prescription": "radiology_examination_template",
		"procedure_prescription": "procedure",
		"drug_prescription": "drug_code",
		"therapies": "therapy_type",
	}

	if not doc.reference_encounter and doc.encounter_type == "Initial":
		doc.reference_encounter = doc.name

	if not doc.healthcare_package_order:
		show_last_prescribed(doc, method)
		show_last_prescribed_for_lrpt(doc, method)

	checkـforـduplicate(doc, method)
	add_LRPMT_template_attributes(doc, method)
	validate_prescribed_items(doc, method, child_tables)
	validate_medical_code(doc, method)

	# shm rock: 151
	if not doc.flags.is_department_queue_entry:
		set_practitioner_name(doc, method)

	if (
		not doc.healthcare_service_unit
		and not doc.healthcare_package_order
		# A draft of an appointment booked by department has no practitioner until one picks it up.
		and doc.practitioner
		and "Direct Cash" not in doc.practitioner
	):
		frappe.throw(_("Healthcare Service Unit not set"))

	set_item_coverage(doc, method, child_tables)

	validate_totals(doc, method)


def add_LRPMT_template_attributes(doc, method):
	childs_map = get_childs_map()

	for child in childs_map:
		for row in doc.get(child.get("table")):
			template_doc = frappe.get_cached_doc(child.get("doctype"), row.get(child.get("item")))
			if template_doc.disabled:
				msgThrow(
					_(
						f"{child.get('doctype')}: <b>{row.get(child.get('item'))}</b> selected at Row#: {row.idx} is <b>disabled</b>. Please select an enabled item."
					),
					method,
				)
			company_option = None
			for option in template_doc.company_options:
				if doc.company == option.company:
					company_option = option.company

					if child.get("doctype") != "Medication" and row.doctype != "Drug Prescription":
						row.department_hsu = option.service_unit

			if not company_option:
				msgThrow(
					_(
						f"No company option found for template: {frappe.bold(row.get(child.get('item')))} and company: {frappe.bold(doc.company)}"
					),
					method,
				)

			if (
				child.get("doctype") == "Clinical Procedure Template"
				and row.doctype == "Procedure Prescription"
			):
				if template_doc.is_inpatient and not doc.inpatient_record:
					msgThrow(
						_(
							f"<h4>This Procedure: <strong>{frappe.bold(row.get(child.get('item')))}</strong> is allowed for Admitted Patient only</h4>"
						),
						method,
					)
			if child.get("doctype") == "Medication" and row.doctype == "Drug Prescription":
				if doc.insurance_subscription and template_doc.medication_category == "Category S Medication":
					frappe.msgprint(
						f"Item: {row.get(child.get('item'))} is Category S Medication",
						alert=True,
					)

				# auto calculating quantity
				if not row.quantity:
					row.quantity = get_drug_quantity(row)


def validate_prescribed_items(doc, method, child_tables):
	if doc.healthcare_package_order:
		return

	prescribed_list = ""
	for key, value in child_tables.items():
		table = doc.get(key)
		for row in table:
			quantity = 0
			row_item = row.get("drug_code") or row.get("therapy_type")
			if row_item:
				quantity += cint(row.get("quantity")) or cint(row.get("no_of_sessions"))

				if not quantity:
					frappe.throw(
						_(
							f"Quantity for Item: {frappe.bold(row_item)}, Row: {frappe.bold(row.idx)} can not be zero"
						)
					)

			if (not doc.insurance_subscription) or row.prescribe or row.is_not_available_inhouse:
				row.prescribe = 1
				prescribed_list += "-  <b>" + row.get(value) + "</b><BR>"

				if row.is_not_available_inhouse:
					prescribed_list += " - THIS ITEM IS NOT AVAILABLE INHOUSE "
				prescribed_list += "<BR>"

			elif not row.prescribe:
				if row.get("no_of_sessions") and doc.insurance_subscription:
					if row.no_of_sessions != 1:
						row.no_of_sessions = 1
						frappe.msgprint(
							_(
								f"No of sessions have been set to 1 for {row.get(value)} as per insurance rules."
							),
							alert=True,
						)

			if not row.is_not_available_inhouse and row.get("doctype") == "Drug Prescription":
				validate_stock_item(
					row.get(value),
					quantity,
					doc.company,
					row.get("prescribe"),
					healthcare_service_unit=row.get("healthcare_service_unit"),
					method=method,
				)

	if prescribed_list:
		msgPrint(
			_(
				f"{prescribed_list}<BR>The above been prescribed. <b>Request the patient to visit the"
				" cashier for billing/cash payment</b> or prescription printout."
			),
			method,
		)


def set_item_coverage(doc, method, child_tables):
	if not doc.insurance_subscription:
		return

	if not doc.insurance_coverage_plan:
		frappe.throw(_("Healthcare Insurance Coverage Plan is Not defiend"))

	service_templates = {}
	for key, value in child_tables.items():
		for row in doc.get(key):
			if row.get("override_subscription") == 1 or row.prescribe == 1:
				row.is_restricted = 0
				row.has_copayment = 0
				continue

			# service_templates is like
			# {
			#   "CBC": [cbc1_lab_prescription_line_object, # cbc2_lab_prescription_line_object],
			#   "XRay Abdomen": [radiology_prescription_line_object],
			#   "Panadol": [drug_prescription_line_object]
			# }
			rows_affected = service_templates.setdefault(row.get(value), [])
			rows_affected.append(row)

	# hsic => Healthcare Service Insurance Coverage
	hsic_list = frappe.get_all(
		"Healthcare Service Insurance Coverage",
		fields={
			"healthcare_service_template",
			"maximum_quantity",
			"has_copayment",
			"approval_mandatory_for_claim",
		},
		filters={
			"is_active": 1,
			"healthcare_insurance_coverage_plan": doc.insurance_coverage_plan,
			"start_date": ("<=", nowdate()),
			"end_date": (">=", nowdate()),
			"healthcare_service_template": ("in", service_templates.keys()),
		},
		order_by="modified desc",
	)
	# hsic_map is like {"CBC": HSIC_object_for_CBC, "XRay Abdomen":
	# HSIC_object_for_xray_abdomen, "Panadol": HSIC_object_for_panadol}
	hsic_map = {hsic.healthcare_service_template: hsic for hsic in hsic_list}
	is_exclusions = frappe.get_cached_value(
		"Healthcare Insurance Coverage Plan",
		doc.insurance_coverage_plan,
		"is_exclusions",
	)

	validate_item_coverage(
		method,
		doc.company,
		hsic_map,
		is_exclusions,
		service_templates,
		doc.insurance_coverage_plan,
	)


def validate_item_coverage(
	method,
	company,
	hsic_map,
	is_exclusions,
	service_templates,
	insurance_coverage_plan,
):
	for template in service_templates:
		"""
        If the value of "is_exclusions" is 1, it means the template should not be listed in the "hsic_map". This is because when "is_exclusions" is 1, it indicates that the template which is in "hsic_map" is not covered.

        However, there's an exception to this rule. If the "approval_mandatory_for_claim" for that template is also 1, it means the template is covered but needs extra authorization for approval.

        This apply for NHIF and Non NHIF Insurance
        """

		if is_exclusions:
			if template in hsic_map.keys() and hsic_map[template].approval_mandatory_for_claim == 0:
				mark_item_not_covered(
					method,
					company,
					template,
					service_templates,
					insurance_coverage_plan,
				)

			elif template in hsic_map.keys() and hsic_map[template].approval_mandatory_for_claim == 1:
				set_copayment_and_restricted(template, service_templates, hsic_map)

		else:
			"""
            If the value of "is_exclusions" is 0, it means the template must be listed in the "hsic_map" for it to be covered.
            This is because when "is_exclusions" is 0, it indicates that the template which is in "hsic_map" is covered.

            No need to check for "approval_mandatory_for_claim" on this part because if the template is not listed in the "hsic_map" means the template is completely not covered.

            This apply for NHIF and Non NHIF Insurance.
            """
			if template not in hsic_map.keys():
				mark_item_not_covered(
					method,
					company,
					template,
					service_templates,
					insurance_coverage_plan,
				)

			elif template in hsic_map.keys():
				set_copayment_and_restricted(template, service_templates, hsic_map)


def mark_item_not_covered(
	method,
	company,
	template,
	service_templates,
	insurance_coverage_plan,
):
	for row_item in service_templates[template]:
		if (
			company
			and frappe.get_cached_value(
				"HMS TZ Setting",
				company,
				"auto_prescribe_items_on_patient_encounter",
			)
			== 1
		):
			row_item.prescribe = 1

		row_item.is_restricted = 0
		row_item.has_copayment = 0

	msg = _(
		f"{template} <h4 style='background-color:LightCoral'>NOT COVERED</h4> \
            in Healthcare Insurance Coverage Plan {str(insurance_coverage_plan)} plan.<br>Patient should pay cash for this service"
	)
	msgThrow(
		msg,
		method,
	)


def set_copayment_and_restricted(template, service_templates, hsic_map):
	"""
	This function is used to set the "has_copayment" and "is_restricted" fields for each row in the "service_templates" dictionary.
	"""

	coverage_info = hsic_map[template]
	for row in service_templates[template]:
		row.has_copayment = coverage_info.has_copayment
		row.is_restricted = coverage_info.approval_mandatory_for_claim
		if row.is_restricted == 1:
			frappe.msgprint(
				_(f"{row.doctype} with template {template} requires additional authorization"),
				alert=True,
			)


def checkـforـduplicate(doc, method):
	items = []
	for item in doc.drug_prescription:
		if item.drug_code not in items:
			items.append(item.drug_code)
		else:
			msgThrow(
				_(f"Drug '{item.drug_code}' is duplicated in line '{item.idx}' in Drug Prescription"),
				method,
			)


@frappe.whitelist()
def duplicate_encounter(encounter):
	doc = frappe.get_cached_doc("Patient Encounter", encounter)
	doc.check_permission("read")
	if not frappe.has_permission("Patient Encounter", "create"):
		frappe.throw(
			_(
				"You need Create permission on Patient Encounter to duplicate encounter {0}. Ask your System Manager to give your role this permission."
			).format(frappe.bold(encounter)),
			frappe.PermissionError,
			title=_("Create Permission Missing"),
		)
	if doc.healthcare_package_order:
		frappe.throw(
			_(
				"Cannot duplicate an encounter of healthcare package order, Please let the patient to create appointment again"
			)
		)
	if doc.insurance_company and "NHIF" in doc.insurance_company:
		validate_nhif_patient_claim_status(
			"Patient Encounter",
			doc.company,
			doc.appointment,
			doc.insurance_company,
		)

	if not doc.docstatus == 1 or doc.encounter_type == "Final" or doc.duplicated == 1:
		frappe.msgprint(
			_("This encounter cannot be duplicated. Check if it is already duplicated using Menu/Links."),
			alert=True,
		)
		return
	encounter_doc = frappe.copy_doc(doc)
	encounter_dict = encounter_doc.as_dict()
	# earlier prescriptions and notes are derived from the chain on load (set_previous_details)
	for table, previous_table in PREVIOUS_TABLES.items():
		encounter_dict[table] = []
		encounter_dict[previous_table] = []
	encounter_dict["duplicated"] = 0
	encounter_dict["examination_detail"] = ""
	encounter_dict["hms_tz_previous_examination_detail"] = ""

	encounter_dict["encounter_type"] = "Ongoing"
	if not encounter_dict.get("reference_encounter"):
		encounter_dict["reference_encounter"] = doc.name

	encounter_dict["from_encounter"] = doc.name
	encounter_dict["previous_total"] = doc.previous_total + doc.current_total
	encounter_dict["current_total"] = 0
	encounter_dict["encounter_date"] = nowdate()
	encounter_dict["encounter_time"] = nowtime()
	encounter_doc = frappe.get_doc(encounter_dict)
	encounter_doc.save(ignore_permissions=True)
	frappe.db.set_value(doc.doctype, doc.name, "duplicated", 1)
	frappe.msgprint(_(f"Patient Encounter {encounter_doc.name} created"))
	return encounter_doc.name


def on_submit(doc, method):
	if is_cash_inpatient_on_deposit(doc):
		if doc.mode_of_payment:
			validate_patient_balance_vs_patient_costs(
				doc.patient,
				doc.patient_name,
				doc.appointment,
				doc.inpatient_record,
				doc.company,
			)
		inpatient_billing(doc, method)
	else:
		# insurance patient, or cash patient who pays through Sales Invoice
		on_submit_validation(doc, method)
		create_service_request(doc_obj=doc)

	if doc.healthcare_package_order and not doc.inpatient_record:
		# package patient
		encounter_list = [doc.name]
		create_healthcare_docs(doc.reference_encounter, encounter_list, method="on_submit")

	if doc.inpatient_record:
		update_inpatient_record_consultancy(doc)


@frappe.whitelist()
def get_chronic_diagnosis(patient):
	data = frappe.db.get_all(
		"Codification Table",
		filters={
			"parent": patient,
			"parenttype": "Patient",
			"parentfield": "codification_table",
		},
		fields=["code_value", "code", "definition"],
	)
	return data


@frappe.whitelist()
def add_chronic_diagnosis(patient, encounter):
	patient_doc = frappe.get_cached_doc("Patient", patient)
	encounter_doc = frappe.get_cached_doc("Patient Encounter", encounter)

	prev_diagnos = len(patient_doc.codification_table)
	medical_codes = []
	if len(patient_doc.codification_table) == 0:
		for row in encounter_doc.patient_encounter_preliminary_diagnosis:
			patient_doc.append("codification_table", row)
		patient_doc.save(ignore_permissions=True)

	else:
		for d in patient_doc.codification_table:
			medical_codes.append(d.code_value)
			for row in encounter_doc.patient_encounter_preliminary_diagnosis:
				if row.code_value not in medical_codes:
					patient_doc.append("codification_table", row)
		patient_doc.save(ignore_permissions=True)

	if len(patient_doc.codification_table) > prev_diagnos:
		frappe.msgprint("Chronic diagnosis added successfully")
	else:
		if prev_diagnos == 0:
			frappe.msgprint("No chronic diagnosis added, <i>please save encounter and try again</i>")
		else:
			frappe.msgprint("Chronic diagnosis already exist")


@frappe.whitelist()
def get_chronic_medications(patient):
	data = frappe.get_all(
		"Chronic Medications",
		filters={
			"parent": patient,
			"parenttype": "Patient",
			"parentfield": "chronic_medications",
		},
		fields=["*"],
	)
	return data


@frappe.whitelist()
def add_chronic_medications(patient, encounter, items):
	def clear_fields(drug_row):
		for field in [
			"name",
			"owner",
			"creation",
			"modified",
			"modified_by",
			"docstatus",
			"parent",
			"parentfield",
			"parenttype",
			"doctype",
			"idx",
		]:
			if isinstance(drug_row, dict):
				row = frappe.parse_json(drug_row)
				if hasattr(row, field):
					del row[field]
				drug_row = frappe._dict(row)
			elif isinstance(drug_row, object):
				row = drug_row.as_dict()
				if hasattr(row, field):
					del row[field]
				drug_row = frappe._dict(row)
			else:
				raise ValueError("Unknown type for drug_row")

		return drug_row

	patient_doc = frappe.get_cached_doc("Patient", patient)
	encounter_doc = frappe.get_cached_doc("Patient Encounter", encounter)

	chronic_drug_items = []
	items = frappe.parse_json(items)
	if len(items) > 0:
		chronic_drug_items = items
	else:
		chronic_drug_items = encounter_doc.drug_prescription

	if len(chronic_drug_items) == 0:
		frappe.throw(_("No Chronic medications to add"))

	medications = []
	prev_chronic_medications = len(patient_doc.chronic_medications)
	if len(patient_doc.chronic_medications) == 0:
		for row in chronic_drug_items:
			new_row = clear_fields(row)
			patient_doc.append("chronic_medications", new_row)
		patient_doc.save(ignore_permissions=True)

	else:
		for d in patient_doc.chronic_medications:
			for row in chronic_drug_items:
				new_row = clear_fields(row)
				if d.drug_code == new_row.drug_code:
					d.update(new_row)
					medications.append(d.drug_code)
					continue

		for d_row in chronic_drug_items:
			d_new_row = clear_fields(d_row)
			if d_new_row.drug_code not in medications:
				patient_doc.append("chronic_medications", d_new_row)
		patient_doc.save(ignore_permissions=True)

	if len(patient_doc.chronic_medications) > prev_chronic_medications:
		frappe.msgprint("Chronic medication added successfully")
	else:
		frappe.msgprint("Chronic medication already exist")


def validate_totals(doc, method, show_alert=True):
	def get_current_total(doc, childs_map):
		doc.current_total = 0

		# apply discount if it is available on Heathcare Insurance Company
		discount_percent = 0
		if doc.insurance_company and "NHIF" not in doc.insurance_company:
			discount_percent = get_discount_percent(doc.insurance_company)

		for child in childs_map:
			for row in doc.get(child.get("table")):
				if (
					row.prescribe
					or row.is_not_available_inhouse
					or (row.is_cancelled and not row.hms_tz_is_limit_exceeded)
				):
					continue

				item_code = frappe.get_cached_value(child.get("doctype"), row.get(child.get("item")), "item")
				item_price_rate = get_item_rate(
					item_code,
					doc.company,
					doc.insurance_subscription,
					doc.insurance_company,
				)

				if hasattr(row, "quantity"):
					quantity = flt(row.quantity)
				else:
					quantity = 1

				item_rate = item_price_rate * quantity
				doc.current_total += item_rate - (item_rate * (discount_percent / 100))

	def mark_limit_exceeded(doc, childs_map):
		for child in childs_map:
			for row in doc.get(child.get("table")):
				if row.prescribe and row.hms_tz_is_limit_exceeded:
					row.hms_tz_is_limit_exceeded = 0
					row.is_cancelled = 0

				if (
					row.prescribe
					or row.is_not_available_inhouse
					or (row.is_cancelled and not row.hms_tz_is_limit_exceeded)
				):
					continue

				if not row.hms_tz_is_limit_exceeded:
					row.hms_tz_is_limit_exceeded = 1
					row.is_cancelled = 1

	def unmark_limit_exceeded(doc, childs_map):
		for child in childs_map:
			for row in doc.get(child.get("table")):
				if row.hms_tz_is_limit_exceeded == 1:
					row.hms_tz_is_limit_exceeded = 0
					row.is_cancelled = 0

	if (
		not doc.insurance_company
		or not doc.insurance_subscription
		or "NHIF" in doc.insurance_company
		or not doc.daily_limit
		or doc.daily_limit == 0
		or doc.inpatient_record
		or doc.healthcare_package_order
	):
		return

	# Check if full Jubilee API has enabled, If yes, then no need for manual validation of daily limit
	if (
		"Jubilee" in doc.insurance_company
		and cint(frappe.get_cached_value("HMS TZ Setting", doc.company, "enable_jubilee_api")) == 1
	):
		return

	childs_map = get_childs_map()
	if doc.encounter_type == "Initial":
		appointment_amount = frappe.get_cached_value("Patient Appointment", doc.appointment, "paid_amount")
		doc.previous_total = appointment_amount

	get_current_total(doc, childs_map)

	diff = doc.daily_limit - doc.current_total - doc.previous_total
	if diff < 0:
		diff = abs(diff)
		allow_submit_of_encounter_on_limit_exceed = frappe.get_cached_value(
			"Healthcare Insurance Coverage Plan",
			doc.insurance_coverage_plan,
			"hms_tz_submit_encounter_on_limit_exceed",
		)
		if allow_submit_of_encounter_on_limit_exceed == 0 and show_alert:
			msgThrow(
				_(
					f"The total daily limit of <b>{doc.daily_limit}</b> for the Insurance Subscription <b>{doc.insurance_subscription}</b> has \
                    been exceeded by <b>{diff}</b>. <br> Please contact the reception to increase \
                    limit or prescribe the items"
				),
				method=method,
			)
		else:
			mark_limit_exceeded(doc, childs_map)
			if show_alert:
				msgPrint(
					_(
						f"The total daily limit of <b>{doc.daily_limit}</b> for the Insurance Subscription <b>{doc.insurance_subscription}</b> has \
                            been exceeded by <b>{diff}</b>. <br> Please contact the reception to increase limit"
					),
					method=method,
				)
	else:
		unmark_limit_exceeded(doc, childs_map)


@frappe.whitelist()
def create_sales_invoice(encounter, encounter_category, encounter_mode_of_payment):
	encounter_doc = frappe.get_cached_doc("Patient Encounter", encounter)
	encounter_category = frappe.get_cached_doc("Encounter Category", encounter_category)
	if not encounter_category.create_sales_invoice:
		return

	doc = frappe.new_doc("Sales Invoice")
	doc.patient = encounter_doc.patient
	doc.customer = frappe.get_cached_value("Patient", encounter_doc.patient, "customer")
	doc.due_date = getdate()
	doc.company = encounter_doc.company
	doc.debit_to = get_receivable_account(encounter_doc.company)
	doc.healthcare_service_unit = encounter_doc.healthcare_service_unit
	doc.healthcare_practitioner = encounter_doc.practitioner

	item = doc.append("items", {})
	item.item_code = encounter_category.encounter_fee_item
	item.description = _(f"Consulting Charges: {encounter_doc.practitioner}")
	item.income_account = get_income_account(encounter_doc.practitioner, encounter_doc.company)
	item.cost_center = frappe.get_cached_value("Company", encounter_doc.company, "cost_center")
	item.qty = 1
	item.rate = encounter_category.encounter_fee
	item.reference_dt = "Patient Encounter"
	item.reference_dn = encounter_doc.name
	item.amount = encounter_category.encounter_fee

	doc.is_pos = 1
	payment = doc.append("payments", {})
	payment.mode_of_payment = encounter_mode_of_payment
	payment.amount = encounter_category.encounter_fee

	doc.set_taxes()
	doc.flags.ignore_permissions = True
	doc.set_missing_values(for_validate=True)
	doc.flags.ignore_mandatory = True
	doc.save(ignore_permissions=True)
	doc.calculate_taxes_and_totals()
	doc.submit()
	frappe.msgprint(_(f"Sales Invoice {doc.name} created"))
	encounter_doc.sales_invoice = doc.name
	encounter_doc.db_update()

	return "true"


def update_inpatient_record_consultancy(doc):
	if doc.inpatient_record:
		item_code = frappe.get_cached_value(
			"Healthcare Practitioner",
			doc.practitioner,
			"inpatient_visit_charge_item",
		)
		rate = 0

		# apply discount if it is available on Heathcare Insurance Company
		discount_percent = 0
		if doc.insurance_company and "NHIF" not in doc.insurance_company:
			discount_percent = get_discount_percent(doc.insurance_company)

		if doc.insurance_subscription:
			item_rate = get_item_rate(
				item_code,
				doc.company,
				doc.insurance_subscription,
				doc.insurance_company,
			)
			rate = item_rate - (item_rate * (discount_percent / 100))

		elif doc.mode_of_payment:
			price_list = frappe.get_cached_value("Mode of Payment", doc.mode_of_payment, "price_list")
			rate = get_item_price(item_code, price_list, doc.company)

		record_doc = frappe.get_cached_doc("Inpatient Record", doc.inpatient_record)
		row = record_doc.append("inpatient_consultancy", {})
		row.date = nowdate()
		row.consultation_item = item_code
		row.rate = rate
		row.encounter = doc.name
		row.healthcare_practitioner = doc.practitioner
		if discount_percent > 0:
			row.hms_tz_is_discount_applied = 1

		record_doc.save(ignore_permissions=True)
		frappe.msgprint(
			_(f"Inpatient Consultancy record added for item {item_code}"),
			alert=True,
		)


def before_submit(doc, method):
	if doc.appointment:
		validate_appointment_not_cancelled(doc.appointment)

	validate_clinical_notes_length(doc)

	if doc.insurance_company and "NHIF" in doc.insurance_company:
		validate_main_diagnosis_code(doc)

		validate_nhif_patient_claim_status(
			"Patient Encounter",
			doc.company,
			doc.appointment,
			doc.insurance_company,
		)

	validate_preapproval_services(doc)
	validate_point_of_care(doc, "validate_poc_at_encounter")
	validate_moh_stg(doc)

	if not doc.healthcare_package_order:
		# before_save hooks don't run on submit, so the medical code check must be repeated here to block
		validate_medical_code(doc, method)
		set_amounts(doc)

	# shm rock: 151
	set_practitioner_name(doc, method)

	if doc.inpatient_record:
		set_admission_service_type(doc)


def validate_clinical_notes_length(doc):
	"""Block submit when clinical notes have fewer letters and digits than HMS TZ Setting requires."""
	# Direct: same exemption as the mandatory_depends_on of examination_detail
	if not doc.appointment or doc.healthcare_package_order or "Direct" in cstr(doc.practitioner):
		return

	minimum_length = cint(
		frappe.get_cached_value("HMS TZ Setting", doc.company, "minimum_clinical_notes_length")
	)
	if not minimum_length:
		return

	notes = html.unescape(strip_html(cstr(doc.examination_detail)))
	notes_length = sum(character.isalnum() for character in notes)
	if notes_length < minimum_length:
		msg = f"""<div style="border-left: 4px solid #ffc107; background-color: #fff3cd; padding: 15px; border-radius: 10px; box-shadow: 0 2px 6px rgba(0, 0, 0, 0.1); margin: 10px;">
                    <h4 style="font-weight: bold; color: #856404;"><i class="fa fa-exclamation-triangle" aria-hidden="true"></i> {_("Clinical Notes Too Short")}</h4>
                    <p style="font-size: 14px; font-style: italic; font-weight: bold;">{_("Clinical notes must have at least <strong>{0}</strong> letters. They have <strong>{1}</strong>.").format(minimum_length, notes_length)}</p>
                    <p style="font-size: 15px;">{_("Please write the clinical notes before you submit this encounter.")}</p>
                </div>"""

		frappe.throw(msg, title=_("Clinical Notes Too Short"))


@frappe.whitelist()
def finalized_encounter(cur_encounter, ref_encounter=None):
	# claims set this flag in server code; a request cannot set frappe.flags
	if not frappe.flags.finalize_from_claim:
		frappe.get_doc("Patient Encounter", cur_encounter).check_permission("submit")
	patient, cur_inpatient_record = frappe.get_cached_value(
		"Patient Encounter", cur_encounter, ["patient", "inpatient_record"]
	)
	inpatient_status, inpatient_record = frappe.get_cached_value(
		"Patient", patient, ["inpatient_status", "inpatient_record"]
	)
	if inpatient_status and cur_inpatient_record == inpatient_record:
		frappe.throw(
			_(
				f"The patient {patient} has inpatient status <strong>{inpatient_status}</strong>.\
                Please process the discharge before proceeding to finalize the encounter."
			)
		)

	frappe.db.set_value("Patient Encounter", cur_encounter, "encounter_type", "Final")
	if not ref_encounter:
		frappe.db.set_value("Patient Encounter", cur_encounter, "finalized", 1)
		return

	encounters_list = frappe.db.get_all(
		"Patient Encounter",
		filters={"docstatus": 1, "reference_encounter": ref_encounter},
	)
	for element in encounters_list:
		frappe.db.set_value("Patient Encounter", element.name, "finalized", 1)

	return True


@frappe.whitelist()
def undo_finalized_encounter(cur_encounter, ref_encounter=None):
	doc = frappe.get_doc("Patient Encounter", cur_encounter)
	doc.check_permission("write")
	frappe.db.set_value("Patient Encounter", cur_encounter, "encounter_type", "Ongoing")
	doc.add_comment("Info", _("Undid Set as Final: encounter type changed from Final to Ongoing."))
	if not ref_encounter:
		frappe.db.set_value("Patient Encounter", cur_encounter, "finalized", 0)
		return

	encounters_list = frappe.db.get_all(
		"Patient Encounter",
		filters={"docstatus": 1, "reference_encounter": ref_encounter},
	)
	for element in encounters_list:
		frappe.db.set_value("Patient Encounter", element.name, "finalized", 0)

	return True


def set_amounts(doc):
	childs_map = get_childs_map()

	# apply discount if it is available on Heathcare Insurance Company
	discount_percent = 0
	if doc.insurance_company and "NHIF" not in doc.insurance_company:
		discount_percent = get_discount_percent(doc.insurance_company)

	for child in childs_map:
		for row in doc.get(child.get("table")):
			if row.amount:
				continue

			item_rate = 0
			item_code = frappe.get_cached_value(child.get("doctype"), row.get(child.get("item")), "item")
			if not item_code:
				frappe.throw(
					_(
						f"Item code for {row.get(child.get('item'))} set in row {row.idx} was not found.<br>Please set the item code in {child.get('doctype')}."
					)
				)

			if row.prescribe and not doc.insurance_subscription:
				mode_of_payment = ""
				if doc.get("mode_of_payment"):
					mode_of_payment = doc.get("mode_of_payment")
				elif doc.get("encounter_mode_of_payment"):
					mode_of_payment = doc.get("encounter_mode_of_payment")
				item_rate = get_mop_amount(item_code, mode_of_payment, doc.company, doc.patient)
				if not item_rate or item_rate == 0:
					frappe.throw(_(f"Cannot get rate for item {item_code} in {mode_of_payment}"))

			elif row.prescribe and doc.insurance_subscription:
				price_list = frappe.get_cached_value("Company", doc.company, "default_price_list")
				if not price_list:
					frappe.throw(_(f"Please set default price list in company {doc.company}"))

				item_rate = get_item_price(item_code, price_list, doc.company)
				if not item_rate or item_rate == 0:
					frappe.throw(_(f"Cannot get mode of payment rate for item {item_code}"))

			elif not row.prescribe:
				item_price_rate = get_item_rate(
					item_code,
					doc.company,
					doc.insurance_subscription,
					doc.insurance_company,
				)
				item_rate = item_price_rate - (item_price_rate * (discount_percent / 100))

				if discount_percent > 0:
					row.hms_tz_is_discount_applied = 1
					if row.doctype == "Drug Prescription":
						row.hms_tz_is_discount_percent = discount_percent

			row.amount = item_rate


def show_last_prescribed(doc, method):
	if method != "before_save":
		return

	msg = None
	valid_days_msg = ""
	dn = DocType("Delivery Note")
	dni = DocType("Delivery Note Item")

	for row in doc.drug_prescription:
		if row.is_cancelled or row.is_not_available_inhouse:
			continue

		item_code = frappe.get_cached_value("Medication", row.drug_code, "item")

		medication_list = (
			frappe.qb.from_(dn)
			.inner_join(dni)
			.on(dni.parent == dn.name)
			.select(
				dn.posting_date,
				dni.item_code,
				dni.stock_qty,
				dni.uom,
			)
			.where((dn.docstatus == 1) & (dn.patient == doc.patient) & (dni.item_code == item_code))
			.orderby(dn.posting_date, order=frappe.qb.desc)
			.limit(1)
		).run(as_dict=True)

		if len(medication_list) > 0:
			msg = (
				(msg or "")
				+ _(
					"<strong>"
					+ row.drug_code
					+ "</strong>"
					+ " qty: <strong>"
					+ str(medication_list[0].get("stock_qty"))
					+ "</strong>, prescribed lastly on: <strong>"
					+ str(medication_list[0].get("posting_date"))
				)
				+ "</strong><br>"
			)

			val_msg = validate_prescribe_days(
				doc,
				"Medication",
				row.drug_code,
				medication_list[0].get("posting_date"),
			)
			if val_msg:
				valid_days_msg += val_msg

			# SHM Rock#: 169
			validate_medication_class(doc.company, doc.name, doc.patient, row.drug_code)

	if valid_days_msg:
		frappe.msgprint(
			_(
				"These Items should not be prescribed, because days are below minimum prescription days:<br>"
				+ valid_days_msg
			)
		)
	elif msg:
		frappe.msgprint(_("The below are the last related medication prescriptions:<br><br>" + msg))


def validate_patient_balance_vs_patient_costs(
	patient,
	patient_name,
	appointment,
	inpatient_record,
	company,
	inpatient_cost=0,
	cash_limit=0,
	caller="",
	encounters=None,
	exclude_consumable=None,
):
	if encounters is None:
		encounters = []

	def get_encounter_costs(encounters):
		encounter_cost = 0
		child_map = [
			{"child_table": "lab_test_prescription"},
			{"child_table": "radiology_procedure_prescription"},
			{"child_table": "procedure_prescription"},
			{"child_table": "drug_prescription"},
			{"child_table": "therapies"},
		]
		for enc in encounters:
			encounter_doc = frappe.get_cached_doc("Patient Encounter", enc)

			for row in child_map:
				for child in encounter_doc.get(row.get("child_table")):
					if (
						child.prescribe == 0
						or child.is_not_available_inhouse == 1
						or child.invoiced == 1
						or child.is_cancelled == 1
					):
						continue

					if child.doctype == "Drug Prescription":
						encounter_cost += (child.quantity - child.quantity_returned) * child.amount
					else:
						encounter_cost += child.amount
		return encounter_cost

	def get_inpatient_costs(inpatient_record):
		inpatient_cost = 0
		inpatient_record_doc = frappe.get_cached_doc("Inpatient Record", inpatient_record)
		cash_limit = inpatient_record_doc.cash_limit
		for record in inpatient_record_doc.inpatient_occupancies:
			if not record.is_confirmed:
				continue

			inpatient_cost += record.amount

		for record in inpatient_record_doc.inpatient_consultancy:
			if not record.is_confirmed:
				continue

			inpatient_cost += record.rate

		return inpatient_cost, cash_limit

	def get_consumable_costs(patient, appointment, exclude_consumable=None):
		"""Sum total_amount from cash Consumable Records (draft + submitted)."""
		filters = {
			"patient": patient,
			"payment_type": "Cash",
			"docstatus": ["in", [0, 1]],
		}
		if appointment:
			filters["appointment"] = appointment
		if exclude_consumable:
			filters["name"] = ["!=", exclude_consumable]

		consumable_total = frappe.db.get_all(
			"Consumable Record",
			filters=filters,
			fields=[{"SUM": "total_amount", "as": "total"}],
		)
		return flt(consumable_total[0].total) if consumable_total else 0

	cash_limit_details = frappe.get_cached_value(
		"HMS TZ Setting",
		{"company": company, "allow_cash_inpatient_deposit": 1, "hms_tz_has_cash_limit_alert": 1},
		[
			"hms_tz_minimum_cash_limit_percent",
			"hms_tz_limit_exceed_action",
			"hms_tz_limit_under_minimum_percent_action",
		],
		as_dict=1,
	)
	if not cash_limit_details:
		return

	total_amount_billed = 0
	if not encounters or len(encounters) == 0:
		encounters = get_patient_encounters(patient, appointment, inpatient_record)

	if encounters and len(encounters) > 0:
		total_amount_billed += get_encounter_costs(encounters)

	if inpatient_cost == 0 and cash_limit == 0:
		inpatient_cost, cash_limit = get_inpatient_costs(inpatient_record)

	total_amount_billed += flt(inpatient_cost)

	# Include consumable record costs for cash patients
	total_amount_billed += get_consumable_costs(patient, appointment, exclude_consumable)

	if total_amount_billed <= 0:
		return

	# get balance from payment entry after patient has deposit advances
	deposit_balance = get_balance_on(party_type="Customer", party=patient_name, company=company)

	patient_balance = (-1 * deposit_balance) + flt(cash_limit)
	cost_diff = fmt_money(total_amount_billed - patient_balance)

	if flt(patient_balance) <= 0:
		cash_limit_percent = -100
	else:
		cash_limit_percent = 100 - ((total_amount_billed / patient_balance) * 100)

	return make_cash_limit_alert(
		patient,
		patient_name,
		cash_limit_percent,
		cash_limit_details,
		cost_diff,
		caller,
	)


def make_cash_limit_alert(
	patient,
	patient_name,
	cash_limit_percent,
	cash_limit_details,
	cost_diff,
	caller,
):
	if cash_limit_percent > 0 and cash_limit_percent <= cash_limit_details.get(
		"hms_tz_minimum_cash_limit_percent"
	):
		msg_per = f"""<div style="border: 1px solid #ccc; background-color: #f9f9f9; padding: 10px; border-radius: 5px; box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1); margin: 10px;">
                <p style="font-weight: normal; font-size: 14px; justify-content: left;">The patient: <span style="font-weight: bold;">{patient}</span> - <span style="font-weight: bold;">{patient_name}</span>\
                    has reached <span style="font-weight: bold;">{100 - flt(cash_limit_percent, 2)}%</span> of his/her cash limit.</p>
                <p style="font-style: italic; font-weight: bold; font-size: 14px; justify-content: left;">please request patient to deposit advances or ask patient to request cash limit adjustment</p>
            </div>"""

		if cash_limit_details.get("hms_tz_limit_under_minimum_percent_action") == "Warn":
			frappe.msgprint(
				title="Cash Limit Exceeded",
				msg=msg_per,
			)

		elif cash_limit_details.get("hms_tz_limit_under_minimum_percent_action") == "Stop":
			if caller == "Inpatient Record":
				frappe.msgprint(
					title="Cash Limit Exceeded",
					msg=msg_per,
				)
				return True

			frappe.throw(
				title="Cash Limit Exceeded",
				msg=msg_per,
			)

	elif cash_limit_percent < 0:
		msg = f"""<div style="border: 1px solid #ccc; background-color: #f9f9f9; padding: 10px; border-radius: 5px; box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1); margin: 10px;">
                <p style="font-weight: normal; font-size: 14px; justify-content: left;">The deposit balance of this patient: <span style="font-weight: bold;">{patient}</span> - <span style="font-weight: bold;">{patient_name}</span>\
                    is not enough or Patient has reached the cash limit.</p>
                <p style="font-style: italic; font-weight: bold; font-size: 14px; justify-content: left;">please request patient to deposit advances or ask patient to request cash limit adjustment</p>
            </div>"""

		if cash_limit_details.get("hms_tz_limit_exceed_action") == "Warn":
			frappe.msgprint(
				title=f"Cash Limit Exceeded by: <b>{cost_diff}</b>",
				msg=msg,
			)

		if cash_limit_details.get("hms_tz_limit_exceed_action") == "Stop":
			if caller == "Inpatient Record":
				frappe.msgprint(
					title=f"Cash Limit Exceeded by: <b>{cost_diff}</b>",
					msg=msg,
				)
				return True

			frappe.throw(
				title=f"Cash Limit Exceeded by: <b>{cost_diff}</b>",
				msg=msg,
			)


def get_patient_encounters(patient, appointment, inpatient_record):
	patient_encounters = frappe.get_all(
		"Patient Encounter",
		filters={
			"patient": patient,
			"appointment": appointment,
			"inpatient_record": inpatient_record,
		},
		fields=["name"],
		pluck="name",
	)
	return patient_encounters


def show_last_prescribed_for_lrpt(doc, method):
	childs_map = [
		{
			"table": "lab_test_prescription",
			"doctype": "Lab Test Template",
			"item": "lab_test_code",
			"ref_doc": "Lab Test",
			"field_name": "template",
		},
		{
			"table": "radiology_procedure_prescription",
			"doctype": "Radiology Examination Template",
			"item": "radiology_examination_template",
			"ref_doc": "Radiology Examination",
			"field_name": "radiology_examination_template",
		},
		{
			"table": "procedure_prescription",
			"doctype": "Clinical Procedure Template",
			"item": "procedure",
			"ref_doc": "Clinical Procedure",
			"field_name": "procedure_template",
		},
		# {
		# "table": "therapies",
		# "doctype": "Therapy Type",
		# "item": "therapy_type",
		# "ref_doc": "Therapy Plan",
		# "field_name": "therapy_plan_template"
		# }
	]

	if method != "before_save":
		return

	msg = ""
	valid_days_msg = ""
	for child in childs_map:
		msg_print = ""
		for entry in doc.get(child.get("table")):
			conditions = {
				"patient": doc.patient,
				child.get("field_name"): entry.get(child.get("item")),
			}

			item_doc = frappe.db.get_all(
				child.get("ref_doc"),
				filters=conditions,
				fields=[child.get("field_name"), "creation"],
				order_by="creation DESC",
				limit=1,
			)

			if len(item_doc) > 0:
				date = item_doc[0]["creation"].strftime("%Y-%m-%d")

				msg_print += _(
					f"{frappe.bold(entry.get(child.get('item')))} prescribed last on: {frappe.bold(date)}"
					+ "<br>"
				)

				val_msg = validate_prescribe_days(
					doc,
					child.get("doctype"),
					entry.get(child.get("item")),
					date,
				)
				if val_msg:
					valid_days_msg += val_msg

		msg += msg_print

	tp = DocType("Therapy Plan")
	tpd = DocType("Therapy Plan Detail")
	for plan in doc.therapies:
		items = (
			frappe.qb.from_(tpd)
			.inner_join(tp)
			.on(tpd.parent == tp.name)
			.select(
				tpd.therapy_type,
				Date(tpd.creation).as_("date"),
			)
			.where((tp.patient == doc.patient) & (tpd.therapy_type == plan.therapy_type))
			.orderby(tpd.creation, order=frappe.qb.desc)
			.limit(1)
		).run(as_dict=True)

		if items:
			msg = _(
				msg
				+ f"{frappe.bold(items[0]['therapy_type'])} prescribed last on: {frappe.bold(items[0]['date'])} <br>"
			)
			val_msg = validate_prescribe_days(doc, "Therapy Type", items[0]["therapy_type"], items[0]["date"])
			if val_msg:
				valid_days_msg += val_msg

	if valid_days_msg:
		frappe.throw(
			_(
				"These Items should not be prescribed, since days are below minimum prescription days:<br>"
				+ valid_days_msg
			),
		)
	elif msg:
		frappe.msgprint(_("The below are the last related Item prescribed:<br><br>" + msg))


def validate_prescribe_days(doc, doctype, item_value, date):
	valid_min_presribe_days = None
	if doc.insurance_company:
		valid_min_presribe_days = frappe.get_cached_value(
			doctype,
			{
				"name": item_value,
				"hms_tz_validate_prescription_days_for_insurance": 1,
			},
			"hms_tz_insurance_min_no_of_days_for_prescription",
		)

	elif doc.mode_of_payment:
		valid_min_presribe_days = frappe.get_cached_value(
			doctype,
			{
				"name": item_value,
				"hms_tz_validate_prescription_days_for_cash": 1,
			},
			"hms_tz_cash_min_no_of_days_for_prescription",
		)

	if valid_min_presribe_days and (date_diff(nowdate(), date) < cint(valid_min_presribe_days)):
		item = item_value
		msg = _(
			f"<p style='background-color: #CCFB5D;'><b>{item}</b> was lastly prescribed on: <b>{date}</b> and it should be prescribed again after: <b>{valid_min_presribe_days} days</b></p><br>"
		)

		return msg


@frappe.whitelist()
def convert_opd_encounter_to_ipd_encounter(encounter):
	"""Convert an out-patient encounter into list of inpatient encounters.

	This can be used when items for opd encounters needs to be created with inpatient
	functionality of create pending healthcare services while the encounter
	does not have inpatient record

	:param of encounter: name of the encounter to be converted to inpatient encounter
	"""

	doc = frappe.get_cached_doc("Patient Encounter", encounter)
	if doc.inpatient_record:
		frappe.msgprint(
			f"<p class='text-center font-weight-bold h6' style='background-color: #DCDCDC; font-size: 12pt;'>\
                This encounter having inpatient record: {doc.inpatient_record} already"
			+ "</p>"
		)
		return

	inpatient_record, inpatient_status = frappe.get_cached_value(
		"Patient", doc.patient, ["inpatient_record", "inpatient_status"]
	)
	if not inpatient_record:
		inpatient_details_from_encounters = frappe.get_all(
			"Patient Encounter",
			filters={
				"appointment": doc.appointment,
				"inpatient_record": ["!=", ""],
			},
			fields=["inpatient_record", "inpatient_status"],
			page_length=1,
		)
		if inpatient_details_from_encounters:
			inpatient_record = inpatient_details_from_encounters[0].inpatient_record
			inpatient_status = inpatient_details_from_encounters[0].inpatient_status

		if not inpatient_record:
			frappe.throw(
				f"<p class='text-center font-weight-bold h6' style='background-color: #DCDCDC; font-size: 11pt;'>\
                    Scheduling admission was not done for this patient: {frappe.bold(doc.patient)} of appointment: \
                    {frappe.bold(doc.appointment)}. </p>"
			)

	doc.inpatient_record = inpatient_record
	doc.inpatient_status = inpatient_status
	doc.save(ignore_permissions=True)
	doc.reload()

	if doc.get("inpatient_record"):
		encounter_list = [doc.name]
		create_healthcare_docs(doc.reference_encounter, encounter_list, method="on_submit")

		frappe.msgprint(
			f"<p class='text-center font-weight-bold h6' style='background-color: #DCDCDC; font-size: 11pt;'>\
            This encounter is now having inpatient record: {frappe.bold(doc.get('inpatient_record'))} </p>"
		)
		return True


@frappe.whitelist()
def validate_admission_encounter(encounter):
	"""Validate encounter if it has duplicated = 1 and if it has healthcare package order"""

	duplicated_encounter = frappe.get_cached_value("Patient Encounter", {"from_encounter": encounter}, "name")
	if duplicated_encounter:
		url = frappe.utils.get_link_to_form("Patient Encounter", duplicated_encounter)
		frappe.msgprint(
			f"You can't schedule Admission on this encounter: {frappe.bold(encounter)},<br>\
            Please, Click Here: {frappe.bold(url)} to open the right encounter"
		)
		return True


@frappe.whitelist()
def get_previous_diagnosis_and_lrpmt_items_to_reuse(kwargs, caller):
	"""Get unique Diagnosis and LRPMT items from previous encounters that can be reused on current encounters"""

	kwargs = frappe.parse_json(kwargs)
	if not kwargs.get("patient"):
		return []

	appointments = frappe.get_all(
		"Patient Appointment",
		filters={
			"patient": kwargs.get("patient"),
			"name": ["!=", kwargs.get("appointment")],
			"status": "Closed",
		},
		fields=["name"],
		limit_page_length=kwargs.get("number_of_visit"),
		order_by="appointment_date desc",
		pluck="name",
	)
	if not appointments:
		return []

	enc_cond = {"appointment": ["in", appointments]}
	if not kwargs.get("include_ipd_encounters"):
		enc_cond["inpatient_record"] = ("=", "")

	encounters = frappe.get_all("Patient Encounter", filters=enc_cond, fields=["name"], pluck="name")
	if not encounters:
		return []

	data = []
	if caller == "Diagnosis":
		diagnosis = frappe.get_all(
			kwargs.doctype,
			fields=kwargs.get("fields"),
			filters={
				"parent": ["in", encounters],
				"parentfield": "patient_encounter_final_diagnosis",
			},
			order_by="creation desc",
		)

		unique_codes = []
		for diag in diagnosis:
			if diag.get("item") in unique_codes:
				continue

			unique_codes.append(diag.get("item"))

			diagnosis_info = frappe.get_cached_value(
				"Code Value", diag.get("item"), ["disabled", "is_non_specific"], as_dict=True
			)
			if diagnosis_info.get("disabled") or diagnosis_info.get("is_non_specific"):
				continue

			data.append(diag)

	else:
		items = frappe.get_all(
			kwargs.doctype,
			fields=kwargs.get("fields"),
			filters={
				"parent": ["in", encounters],
				"is_cancelled": 0,
				"is_not_available_inhouse": 0,
			},
			order_by="creation desc",
		)
		unique_items = []
		for item in items:
			if item.item not in unique_items:
				unique_items.append(item.item)
				data.append(item)

	return data


@frappe.whitelist()
def get_encounter_cost_estimate(encounter_doc):
	"""Get encounter cost estimate"""
	if not encounter_doc:
		return

	childs_map = [
		{
			"table": "lab_test_prescription",
			"lable": "Lab Test",
			"item": "lab_test_code",
		},
		{
			"table": "radiology_procedure_prescription",
			"lable": "Radiology Examination",
			"item": "radiology_examination_template",
		},
		{
			"table": "procedure_prescription",
			"lable": "Clinical Procedure",
			"item": "procedure",
		},
		{
			"table": "drug_prescription",
			"lable": "Medication",
			"item": "drug_code",
		},
		{
			"table": "therapies",
			"lable": "Therapy Type",
			"item": "therapy_type",
		},
	]

	encounter_doc = frappe.get_doc(json.loads(encounter_doc))
	if frappe.db.exists("Patient Encounter", encounter_doc.name):
		frappe.get_doc("Patient Encounter", encounter_doc.name).check_permission("read")
	else:
		encounter_doc.check_permission("create")
	# set encounter amounts
	set_amounts(encounter_doc)
	# get encounter cost estimate details
	cost_dict = {}
	for child_table_dict in childs_map:
		child_table = child_table_dict.get("table")
		if not encounter_doc.get(child_table):
			continue
		cost_dict.setdefault(child_table_dict["lable"], [])

		for row in encounter_doc.get(child_table):
			cost_row = {}
			quantity = 1
			if hasattr(row, "quantity"):
				quantity = row.quantity

			cost_row["item"] = row.get(child_table_dict.get("item"))
			cost_row["amount"] = row.amount * quantity

			cost_dict[child_table_dict["lable"]].append(cost_row)

	total_cost = 0
	# calculate total cost
	for _key, value in cost_dict.items():
		for row in value:
			total_cost += row.get("amount") or 0

	return {"total_cost": total_cost, "details": cost_dict}


@frappe.whitelist()
def validate_medication_class(company, encounter, patient, drug_item, caller="Backend"):
	"""Validate medication class based on company settings

	Args:
	    company (str): company name
	    encounter (str): patient encounter id
	    patient (str): patient id
	    drug_item (str): drug item name
	    caller (str, optional): excute location. Defaults to "Backend".
	"""

	validate_medication_class = frappe.get_cached_value(
		"HMS TZ Setting", company, "validate_medication_class"
	)
	if int(validate_medication_class) == 0:
		return

	medication_class = frappe.get_cached_value("Medication", drug_item, "medication_class")
	if not medication_class:
		return

	dp = DocType("Drug Prescription")
	m = DocType("Medication")
	mc = DocType("Medication Class")
	pe = DocType("Patient Encounter")
	medication_class_list = (
		frappe.qb.from_(dp)
		.inner_join(m)
		.on(m.name == dp.drug_code)
		.inner_join(mc)
		.on(mc.name == m.medication_class)
		.inner_join(pe)
		.on(pe.name == dp.parent)
		.select(dp.drug_code, pe.name, pe.encounter_date, mc.prescribed_after.as_("valid_days"))
		.where(
			(dp.is_cancelled == 0)
			& (dp.is_not_available_inhouse == 0)
			& (dp.dn_detail != "")
			& (dp.parent != (encounter or ""))
			& (mc.name == medication_class)
			& (pe.docstatus == 1)
			& (pe.patient == (patient or ""))
		)
		.orderby(pe.encounter_date, order=frappe.qb.desc)
	).run(as_dict=True)

	if len(medication_class_list) == 0:
		return

	prescribed_date = medication_class_list[0].encounter_date
	drug_code = medication_class_list[0].drug_code
	valid_days = medication_class_list[0].valid_days
	if not int(valid_days):
		return

	if int(date_diff(nowdate(), prescribed_date)) < int(valid_days):
		if caller == "Front End":
			return {
				"prescribed_date": prescribed_date,
				"drug_item": drug_code,
				"valid_days": valid_days,
				"medication_class": medication_class,
			}

		frappe.msgprint(
			_(
				f"Item: <strong>{drug_code}</strong> with same Medication Class: <strong>{medication_class}</strong> was lastly prescribed on: <strong>{prescribed_date}</strong><br>\
            Therefore item with same <b>medication class</b> were supposed to be prescribed after: <strong>{valid_days}</strong> days"
			)
		)


def set_practitioner_name(doc, method):
	practitioner_info = frappe.get_cached_value(
		"Healthcare Practitioner",
		{"user_id": frappe.session.user, "hms_tz_company": doc.company},
		["name", "practitioner_name", "date_loggedin_to_nhif"],
		as_dict=1,
	)

	if practitioner_info:
		doc.practitioner = practitioner_info.name
		doc.practitioner_name = practitioner_info.practitioner_name

		if (
			doc.insurance_company
			and "NHIF" in doc.insurance_company
			and (
				not practitioner_info.date_loggedin_to_nhif
				or getdate(practitioner_info.date_loggedin_to_nhif) != getdate(nowdate())
			)
		):
			setting = frappe.get_cached_value(
				"HMS TZ Setting",
				doc.company,
				["enable_nhif_api", "validate_nhif_practitioner_attendance"],
				as_dict=True,
			)
			is_attendance_checked = (
				setting and setting.enable_nhif_api and setting.validate_nhif_practitioner_attendance
			)
			if is_attendance_checked and method not in ("before_insert", "validate", "before_save"):
				frappe.throw("Please Login to NHIF, to proceed attending NHIF Patients..")

	elif (
		doc.encounter_category == "Appointment"
		and not doc.healthcare_package_order
		and doc.practitioner not in ["Direct Cash", "Direct Insurance"]
	):
		if method not in ("before_insert", "validate", "before_save"):
			frappe.throw(
				_(
					f"Please set user id: <b>{frappe.session.user}</b>\
                in Healthcare Practitioner<br>\
                so as to set the correct practitioner, who submitting this encounter"
				)
			)


def validate_medical_code(doc, method):
	"""
	Validate medical code on patient encounter based on the configuration

	for cash patients its configuration is on Healthcare Settings
	for insurance patients its configuration is on Healthcare Insurance Company
	"""

	# Run on_submit
	mtuha_missing = ""
	for final_diagnosis in doc.patient_encounter_final_diagnosis:
		if not final_diagnosis.mtuha:
			mtuha_missing += "-  <b>" + final_diagnosis.code_value + "</b><br>"

	if mtuha_missing:
		msgThrow(
			_(f"{mtuha_missing}<br>MTUHA Code not defined for the above diagnosis"),
			method,
		)

	validation_for_medical_code = None
	if doc.insurance_subscription:
		validation_for_medical_code = frappe.get_cached_value(
			"Healthcare Insurance Company",
			doc.insurance_company,
			"validate_medical_code_for_insurance_patients",
		)
	else:
		validation_for_medical_code = frappe.db.get_single_value(
			"Healthcare Settings", "validate_medical_code_for_cash_patients"
		)

	if validation_for_medical_code == 0:
		return

	def medical_code_mapping():
		return {
			"patient_encounter_preliminary_diagnosis": [
				"lab_test_prescription",
				"radiology_procedure_prescription",
			],
			"patient_encounter_final_diagnosis": [
				"procedure_prescription",
				"drug_prescription",
				"therapies",
			],
		}

	def get_diagnosis_list(doc, diagnosis_table):
		diagnosis_list = []
		if doc.get(diagnosis_table):
			for row in doc.get(diagnosis_table):
				if not row.code_value:
					continue

				d = str(row.code_value) + "\n " + str(row.definition)
				diagnosis_list.append(d)

		return diagnosis_list

	has_disease_code = False
	for from_table, fields in medical_code_mapping().items():
		diagnosis_list = get_diagnosis_list(doc, from_table)

		from_table_label = frappe.get_meta(doc.doctype).get_label(from_table)
		for fieldname in fields:
			if not doc.get(fieldname):
				continue

			fieldname_label = frappe.get_meta(doc.doctype).get_label(fieldname)
			for row in doc.get(fieldname):
				if row.medical_code not in diagnosis_list:
					msgThrow(
						_(
							f"The Medical Code in the <strong>{fieldname_label}</strong> table at line <strong>{row.idx}</strong> is empty\
                            or does not exist in the <strong>{from_table_label}</strong> table."
						),
						method,
					)

		if not has_disease_code and len(doc.get(from_table)) > 0:
			has_disease_code = True

	if not has_disease_code:
		msgThrow(
			_(
				"No Preliminary or Final diagnosis found on this encounter, Please set at least one disease code"
			),
			method,
		)


@frappe.whitelist()
def get_filterd_drug(doctype, txt, searchfield, start, page_len, filters):
	"""
	Get filtered drug based on the search criteria
	and retrun Mediction if it is not disabled and allowed price list is set
	"""
	md = DocType("Medication")
	apl = DocType("Allowed Price List")
	query = (
		frappe.qb.from_(md)
		.inner_join(apl)
		.on(md.name == apl.parent)
		.select(md.name, md.national_drug_code, md.generic_name, md.strength_text)
		.distinct()
		.where(md.disabled == 0)
		.orderby(md.name)
		.limit(cint(page_len))
		.offset(cint(start))
	)
	if txt:
		query = query.where(md.name.like(f"%{txt}%"))
	if filters.get("price_list"):
		query = query.where(apl.price_list == filters.get("price_list"))

	return query.run()


@frappe.whitelist()
def get_filtered_dosage(doctype, txt, searchfield, start, page_len, filters):
	doctype = "Prescription Dosage"
	if filters.get("dosage_form"):
		if frappe.get_cached_value("Dosage Form", filters.get("dosage_form"), "has_restricted_qty") == 1:
			return frappe.get_all(
				doctype,
				filters={"has_restricted_qty": 1},
				fields=[searchfield],
				as_list=1,
			)
		else:
			return frappe.get_all(
				"Prescription Dosage",
				fields=[searchfield],
				as_list=1,
			)
	else:
		return frappe.get_all(
			"Prescription Dosage",
			fields=[searchfield],
			as_list=1,
		)


def set_admission_service_type(doc):
	"""Set admission service type based on service unit type of inpatient record"""

	if doc.inpatient_record:
		admission_service_unit_type = frappe.get_cached_value(
			"Inpatient Record",
			doc.inpatient_record,
			"admission_service_unit_type",
		)
		if admission_service_unit_type and doc.admission_service_unit_type != admission_service_unit_type:
			doc.admission_service_unit_type = admission_service_unit_type


def validate_preapproval_services(doc):
	if doc.insurance_company and "NHIF" in doc.insurance_company:
		validate_nhif_pre_approval(doc)

	if doc.insurance_company and "Jubilee" in doc.insurance_company:
		validate_jubilee_pre_approval(doc)


def validate_nhif_pre_approval(doc):
	if not frappe.get_cached_value("HMS TZ Setting", doc.company, "enable_nhif_api"):
		return

	eligible_pre_approval_services = []
	for row, _template_doctype, template_name in get_service_rows(doc):
		if (
			row.get("prescribe")
			or row.get("is_not_available_inhouse")
			or row.get("is_cancelled")
			# or row.get("is_restricted")
			or row.get("preapproval_status") in ["Accepted", "REJECTED", "WAIT_APPROVAL"]
			or row.get("preapproval_no")
		):
			continue

		eligible_pre_approval_services.append(get_pre_approval_service_label(row, template_name))

	if eligible_pre_approval_services:
		services = "".join(f"<li>{service}</li>" for service in eligible_pre_approval_services)
		frappe.throw(
			f"Pre-Approval is required for the <b>{len(eligible_pre_approval_services)}</b> service(s)"
			f" before submitting this encounter:<ul>{services}</ul>Please request pre-approval"
		)


def get_pre_approval_service_label(row, template_name):
	if row.get("service_unit"):
		service_unit = frappe.bold(row.service_unit)
		if not template_name:
			return f"Bed {service_unit}: has no Service Unit Type, so no NHIF item code"
		return f"Bed {service_unit} ({template_name})"

	if not template_name:
		return f"Row {row.idx} of {row.parentfield}: no service selected"
	return f"Row {row.idx}: {frappe.bold(template_name)}"


def validate_jubilee_pre_approval(doc):
	# Jubilee API is only for OPD
	if doc.inpatient_record:
		return

	if not frappe.get_cached_value("HMS TZ Setting", doc.company, "enable_jubilee_api"):
		return

	if frappe.flags.hsr_requires_approval:
		return

	eligible_pre_approval_services = []
	for child in get_childs_map():
		for row in doc.get(child.get("table")):
			if (
				row.get("prescribe")
				or row.get("is_not_available_inhouse")
				or row.get("is_cancelled")
				# or row.get("is_restricted")
				or row.get("preapproval_status") in ["Accepted", "REJECTED", "OK"]
				or row.get("preapproval_no")
			):
				continue

			eligible_pre_approval_services.append(row.get(child.get("item")))

	if len(eligible_pre_approval_services) > 0:
		frappe.throw(
			f"Pre-Approval is required for the <b>{len(eligible_pre_approval_services)}</b> service(s)\
              before submitting this encounter <br>Please request pre-approval"
		)

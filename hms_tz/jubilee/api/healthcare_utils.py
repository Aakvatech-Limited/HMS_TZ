# Copyright (c) 2024, Aakvatech and contributors
# For license information, please see license.txt

import frappe
from frappe.query_builder import DocType
from frappe.utils import add_months, add_to_date, get_first_day, now_datetime

pa = DocType("Patient Appointment")
pe = DocType("Patient Encounter")
ip = DocType("Inpatient Record")


@frappe.whitelist(methods=["POST"])
def enqueue_auto_create_jubilee_patient_claims():
	frappe.enqueue(
		method=auto_create_jubilee_patient_claims,
		job_id="auto_create_jubilee_patient_claims",
		deduplicate=True,
		queue="default",
		timeout=100000,
		is_async=True,
	)


def auto_create_jubilee_patient_claims():
	"""Create Jubilee Patient Claims for each company with auto create of claims enabled; runs every 12 hours."""
	to_date = add_to_date(now_datetime(), hours=-12)
	# include the previous month so its last hours are claimed even after a missed run
	from_date = get_first_day(add_months(to_date, -1))
	companies = frappe.get_all(
		"HMS TZ Setting",
		filters={"enable_jubilee_api": 1, "enable_auto_create_of_jubilee_claims": 1},
		pluck="company",
	)
	for company in companies:
		closed_appointments = set(get_unclaimed_jubilee_appointments(company, from_date, to_date))
		ongoing_inpatients = set(get_ongoing_jubilee_inpatient_appointments(company, to_date))
		discharged_inpatients = set(
			get_discharged_jubilee_inpatient_appointments(company, from_date, to_date)
		)
		create_jubilee_patient_claims((closed_appointments - ongoing_inpatients) | discharged_inpatients)


def get_jubilee_unclaimed_condition():
	return (
		(pa.status == "Closed")
		& (pa.jubilee_patient_claim.isnull() | (pa.jubilee_patient_claim == ""))
		& (pe.docstatus == 1)
		& (pe.duplicated == 0)
	)


def get_jubilee_inpatient_condition(company):
	return (
		(ip.insurance_company.like("%Jubilee%"))
		& (ip.company == company)
		& (ip.patient_appointment.isnotnull())
	)


def get_unclaimed_jubilee_appointments(company, from_date, to_date):
	return (
		frappe.qb.from_(pa)
		.inner_join(pe)
		.on(pa.name == pe.appointment)
		.select(pa.name)
		.where(
			get_jubilee_unclaimed_condition()
			& (pa.insurance_company.like("%Jubilee%"))
			& (pa.company == company)
			& (pa.appointment_datetime.between(from_date, to_date))
		)
	).run(pluck=True)


def get_ongoing_jubilee_inpatient_appointments(company, to_date):
	"""Return appointments of inpatients not discharged by the to_date day."""
	return (
		frappe.qb.from_(ip)
		.select(ip.patient_appointment)
		.where(
			get_jubilee_inpatient_condition(company)
			& ((ip.status != "Discharged") | (ip.discharge_date > to_date.date()))
		)
	).run(pluck=True)


def get_discharged_jubilee_inpatient_appointments(company, from_date, to_date):
	return (
		frappe.qb.from_(ip)
		.inner_join(pa)
		.on(ip.patient_appointment == pa.name)
		.inner_join(pe)
		.on(ip.patient_appointment == pe.appointment)
		.select(ip.patient_appointment)
		.where(
			get_jubilee_inpatient_condition(company)
			& get_jubilee_unclaimed_condition()
			& (ip.status == "Discharged")
			& (ip.discharge_date.between(from_date, to_date.date()))
		)
	).run(pluck=True)


def create_jubilee_patient_claims(appointments):
	for appointment in appointments:
		try:
			doc = frappe.new_doc("Jubilee Patient Claim")
			doc.patient_appointment = appointment
			doc.save(ignore_permissions=True)
		except Exception:
			frappe.log_error(
				title=f"Error in creating Jubilee Patient Claim for appointment: {appointment}",
				reference_doctype="Patient Appointment",
				reference_name=appointment,
			)

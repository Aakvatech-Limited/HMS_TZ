import frappe
from frappe import _
from frappe.model.utils import get_fetch_values
from frappe.query_builder import DocType
from frappe.utils import add_months, add_to_date, cint, get_first_day, now_datetime, strip_html

from hms_tz.nhif.nhif_api.patient_claim import sign_folio
from hms_tz.signatures import validate_drawn_signature

# Each insurer's claim doctype, appointment link, company pattern and HMS TZ Setting switches
INSURERS = {
	"NHIF": {
		"doctype": "NHIF Patient Claim",
		"link_field": "nhif_patient_claim",
		"company": "NHIF%",
		"api_field": "enable_nhif_api",
		"auto_create_field": "enable_auto_create_of_nhif_claims",
	},
	"Jubilee": {
		"doctype": "Jubilee Patient Claim",
		"link_field": "jubilee_patient_claim",
		"company": "%Jubilee%",
		"api_field": "enable_jubilee_api",
		"auto_create_field": "enable_auto_create_of_jubilee_claims",
	},
}
PREVIEW_SAVEPOINT = "claim_preview"
# Links whose fetch_from fields the claim form fills, in the order the form fetches them
# What the receptionist reads to pick the right appointment
APPOINTMENT_FIELDS = [
	"name",
	"patient",
	"patient_name",
	"patient_sex",
	"appointment_date",
	"coverage_plan_card_number",
	"authorization_number",
	"company",
]
MAX_SEARCH_ROWS = 50
FETCHED_LINKS = ("patient_appointment", "patient", "visit_type")


def get_insurer(insurer):
	if insurer not in INSURERS:
		frappe.throw(_("Insurer must be NHIF or Jubilee"))
	return INSURERS[insurer]


def get_appointment_filters(insurer):
	config = get_insurer(insurer)
	return {
		config["link_field"]: ["in", ["", "None"]],
		"insurance_company": ["like", config["company"]],
		"insurance_subscription": ["not in", ["", "None"]],
	}


def get_claim_insurers():
	"""The insurers whose claims the user may create."""
	return [
		insurer for insurer, config in INSURERS.items() if frappe.has_permission(config["doctype"], "create")
	]


@frappe.whitelist(methods=["POST"])
def search_claim_appointments(filters: dict, txt: str = "", page_length: int = 20) -> list:
	"""Appointments the insurer's claim form accepts, matching txt on ID, patient, card or authorization no.

	The Link control sends the insurer in `filters`; the appointment filters themselves are set here.
	"""
	insurer = (filters or {}).get("insurer")
	frappe.has_permission(get_insurer(insurer)["doctype"], "create", throw=True)
	pattern = f"%{txt}%"
	return frappe.get_list(
		"Patient Appointment",
		fields=["name as value", *APPOINTMENT_FIELDS[1:]],
		filters=get_appointment_filters(insurer),
		or_filters=[
			[field, "like", pattern]
			for field in (
				"name",
				"patient",
				"patient_name",
				"coverage_plan_card_number",
				"authorization_number",
			)
		],
		order_by="appointment_date desc, creation desc",
		limit=min(cint(page_length) or 20, MAX_SEARCH_ROWS),
	)


def get_claim(insurer, appointment):
	"""A new claim of the insurer for an appointment its claim form accepts."""
	config = get_insurer(insurer)
	frappe.has_permission(config["doctype"], "create", throw=True)
	filters = {**get_appointment_filters(insurer), "name": appointment}
	if not frappe.get_list("Patient Appointment", filters=filters, limit_page_length=1):
		frappe.throw(_("Appointment {0} cannot be claimed from {1}").format(appointment, insurer))
	claim = frappe.get_doc({"doctype": config["doctype"], "patient_appointment": appointment})
	for link in FETCHED_LINKS:
		if claim.meta.has_field(link):
			claim.update(get_fetch_values(claim.doctype, link, claim.get(link)))
	# The claim builds its items and authorization no (permlevel 1) from the appointment, not from user input
	claim.flags.ignore_permissions = True
	return claim


def get_claim_items(claim):
	items = claim.get(frappe.scrub(claim.doctype) + "_item")
	return [
		{
			"item_code": item.item_code,
			"item_name": item.item_name,
			"ref_doctype": item.ref_doctype,
			"item_quantity": item.item_quantity,
			"unit_price": item.unit_price,
			"amount_claimed": item.amount_claimed,
		}
		for item in items
	]


def pop_messages():
	"""Plain text of what the claim code msgprinted (such as Release or Hold Patient Card), once each."""
	messages = []
	for entry in frappe.local.message_log:
		text = strip_html(entry.get("message", "") if isinstance(entry, dict) else str(entry)).strip()
		if text and text not in messages:
			messages.append(text)
	frappe.local.message_log = []
	return messages


@frappe.whitelist(methods=["POST"])
def get_claim_preview(insurer: str, appointment: str) -> dict:
	"""Items and total of the claim for the appointment, built as the claim form builds it, then rolled back."""
	claim = get_claim(insurer, appointment)
	frappe.db.savepoint(PREVIEW_SAVEPOINT)
	try:
		claim.insert()
		return {
			"notices": pop_messages(),
			"appointment": frappe.db.get_value(
				"Patient Appointment", appointment, APPOINTMENT_FIELDS, as_dict=True
			),
			"total_amount": claim.total_amount,
			"currency": frappe.get_cached_value("Company", claim.company, "default_currency"),
			"items": get_claim_items(claim),
		}
	finally:
		frappe.db.rollback(save_point=PREVIEW_SAVEPOINT)


@frappe.whitelist(methods=["POST"])
def create_claim(
	insurer: str,
	appointment: str,
	signature_method: str = "signature",
	signature: str | None = None,
	fingerprint: str | None = None,
	fpcode: str | None = None,
	signed_by: str = "PATIENT",
	signed_by_name: str | None = None,
) -> dict:
	"""Create the claim for the appointment once the patient signed: NHIF signs its folio, Jubilee keeps the drawing."""
	claim = get_claim(insurer, appointment)
	if insurer == "Jubilee" and (signature_method != "signature" or not signature):
		frappe.throw(_("Jubilee claims need the patient's drawn signature"))
	# A drawn signature stays on the claim whatever NHIF answers
	if signature_method == "signature":
		# Rejects a dot or a stroke too short to be a signature, before any claim is made
		validate_drawn_signature(signature)
		claim.patient_signature = signature
	claim.insert()
	if insurer == "Jubilee":
		return {"claim": claim.name, "doctype": claim.doctype, "signed": True}

	try:
		signed = sign_folio(
			claim.doctype,
			claim.name,
			signature_method=signature_method,
			signature=signature,
			fingerprint=fingerprint,
			fpcode=fpcode,
			signed_by=signed_by,
			signed_by_name=signed_by_name,
		)
	except Exception:
		# NHIF unreachable or refusing the token: the claim stays, unsigned, to sign from its form
		frappe.log_error(
			title="NHIF SignFolio failed from reception",
			reference_doctype=claim.doctype,
			reference_name=claim.name,
		)
		signed = False
	return {"claim": claim.name, "doctype": claim.doctype, "signed": signed is True}


def enqueue_auto_create_insurance_patient_claims():
	frappe.enqueue(
		method=auto_create_insurance_patient_claims,
		job_id="auto_create_insurance_patient_claims",
		deduplicate=True,
		queue="default",
		timeout=100000,
		is_async=True,
	)


def auto_create_insurance_patient_claims():
	"""Create the forgotten claims of every insurer that a company's HMS TZ Setting enables; runs every 12 hours."""
	to_date = add_to_date(now_datetime(), hours=-12)
	# include the previous month so its last hours are claimed even after a missed run
	from_date = get_first_day(add_months(to_date, -1))
	switches = [
		field for config in INSURERS.values() for field in (config["api_field"], config["auto_create_field"])
	]
	for setting in frappe.get_all("HMS TZ Setting", fields=["company", *switches]):
		for config in INSURERS.values():
			if setting[config["api_field"]] and setting[config["auto_create_field"]]:
				create_patient_claims(
					get_appointments_to_claim(config, setting.company, from_date, to_date), config["doctype"]
				)


def get_appointments_to_claim(config, company, from_date, to_date):
	"""Closed unclaimed appointments, less inpatients still admitted, plus inpatients discharged in the window."""
	unclaimed = set(get_unclaimed_appointments(config, company, from_date, to_date))
	ongoing = set(get_ongoing_inpatient_appointments(config, company, to_date))
	discharged = set(get_discharged_inpatient_appointments(config, company, from_date, to_date))
	return (unclaimed - ongoing) | discharged


def get_unclaimed_condition(config, pa, pe):
	return (
		(pa.status == "Closed")
		& (pa[config["link_field"]].isnull() | (pa[config["link_field"]] == ""))
		& (pe.docstatus == 1)
		& (pe.duplicated == 0)
	)


def get_inpatient_condition(config, ip, company):
	return (
		(ip.insurance_company.like(config["company"]))
		& (ip.company == company)
		& (ip.patient_appointment.isnotnull())
	)


def get_unclaimed_appointments(config, company, from_date, to_date):
	pa = DocType("Patient Appointment")
	pe = DocType("Patient Encounter")
	return (
		frappe.qb.from_(pa)
		.inner_join(pe)
		.on(pa.name == pe.appointment)
		.select(pa.name)
		.where(
			get_unclaimed_condition(config, pa, pe)
			& (pa.insurance_company.like(config["company"]))
			& (pa.company == company)
			& (pa.appointment_datetime.between(from_date, to_date))
		)
	).run(pluck=True)


def get_ongoing_inpatient_appointments(config, company, to_date):
	"""Return appointments of inpatients not discharged by the to_date day."""
	ip = DocType("Inpatient Record")
	return (
		frappe.qb.from_(ip)
		.select(ip.patient_appointment)
		.where(
			get_inpatient_condition(config, ip, company)
			& ((ip.status != "Discharged") | (ip.discharge_date > to_date.date()))
		)
	).run(pluck=True)


def get_discharged_inpatient_appointments(config, company, from_date, to_date):
	ip = DocType("Inpatient Record")
	pa = DocType("Patient Appointment")
	pe = DocType("Patient Encounter")
	return (
		frappe.qb.from_(ip)
		.inner_join(pa)
		.on(ip.patient_appointment == pa.name)
		.inner_join(pe)
		.on(ip.patient_appointment == pe.appointment)
		.select(ip.patient_appointment)
		.where(
			get_inpatient_condition(config, ip, company)
			& get_unclaimed_condition(config, pa, pe)
			& (ip.status == "Discharged")
			& (ip.discharge_date.between(from_date, to_date.date()))
		)
	).run(pluck=True)


def create_patient_claims(appointments, doctype):
	for appointment in appointments:
		try:
			doc = frappe.new_doc(doctype)
			doc.patient_appointment = appointment
			doc.save(ignore_permissions=True)
		except Exception:
			frappe.log_error(
				title=f"Error in creating {doctype} for appointment: {appointment}",
				reference_doctype="Patient Appointment",
				reference_name=appointment,
			)

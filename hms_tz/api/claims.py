import frappe
from frappe import _
from frappe.model.utils import get_fetch_values

from hms_tz.nhif.nhif_api.patient_claim import sign_folio

# The appointment filters of the claim forms' patient_appointment field
INSURERS = {
	"NHIF": {"doctype": "NHIF Patient Claim", "link_field": "nhif_patient_claim", "company": "NHIF%"},
	"Jubilee": {
		"doctype": "Jubilee Patient Claim",
		"link_field": "jubilee_patient_claim",
		"company": "%Jubilee%",
	},
}
PREVIEW_SAVEPOINT = "claim_preview"
# Links whose fetch_from fields the claim form fills, in the order the form fetches them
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


@frappe.whitelist(methods=["POST"])
def get_claim_preview(insurer: str, appointment: str) -> dict:
	"""Items and total of the claim for the appointment, built as the claim form builds it, then rolled back."""
	claim = get_claim(insurer, appointment)
	frappe.db.savepoint(PREVIEW_SAVEPOINT)
	try:
		claim.insert()
		return {
			"patient": claim.patient,
			"patient_name": claim.patient_name,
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
	if insurer == "Jubilee":
		if signature_method != "signature" or not signature:
			frappe.throw(_("Jubilee claims need the patient's drawn signature"))
		claim.patient_signature = signature
		claim.insert()
		return {"claim": claim.name, "doctype": claim.doctype, "signed": True}

	claim.insert()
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
	return {"claim": claim.name, "doctype": claim.doctype, "signed": signed is True}

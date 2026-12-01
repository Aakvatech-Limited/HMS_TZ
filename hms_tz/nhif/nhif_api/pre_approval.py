import json

import frappe
import requests
from frappe.core.utils import html2text
from frappe.utils import nowdate
from frappe.utils.caching import request_cache

from hms_tz.hms_tz.doctype.healthcare_service_request.healthcare_service_request import (
	get_childs_map,
	get_item_rate,
	get_item_refcode,
)
from hms_tz.nhif.api.patient_appointment import validate_appointment_not_cancelled
from hms_tz.nhif.doctype.nhif_response_log.nhif_response_log import add_log, get_nhif_message
from hms_tz.nhif.nhif_api.referral import get_disease_code


@frappe.whitelist(methods=["POST"])
def get_service_preapproval(
	ref_doctype,
	ref_docname,
	authorization_no=None,
	settings_doc=None,
):
	# source doc can be either Patient Encounter or Medication Change Request
	source_doc = frappe.get_doc(ref_doctype, ref_docname)
	if source_doc.get("appointment"):
		validate_appointment_not_cancelled(source_doc.appointment)

	insurance_company = source_doc.get("insurance_company") or ""
	if "NHIF" not in insurance_company:
		frappe.throw(
			f"Cannot request NHIF pre-approval: {ref_doctype} {ref_docname} "
			f"belongs to insurance company '{insurance_company}', not NHIF"
		)

	if not settings_doc:
		settings_doc = frappe.get_cached_doc("HMS TZ Setting", source_doc.company)

	services, requested_rows, diseases = get_services(source_doc)
	if len(services) == 0:
		frappe.msgprint("No service(s) to request an Pre-Approvals")
		return False

	first_name, last_name, dob, patient_sex = frappe.get_cached_value(
		"Patient", source_doc.patient, ["first_name", "last_name", "dob", "sex"]
	)

	practitioner = source_doc.get("practitioner") or source_doc.get("healthcare_practitioner")
	mct_code, mobile = frappe.get_cached_value(
		"Healthcare Practitioner",
		practitioner,
		["tz_mct_code", "mobile_phone"],
	)
	if not authorization_no:
		authorization_no = frappe.get_cached_value(
			"Patient Appointment",
			source_doc.appointment,
			"authorization_number",
		)

	notes = ""
	if source_doc.doctype == "Patient Encounter":
		notes = source_doc.get("examination_detail")
	else:
		notes = frappe.get_cached_value(
			"Patient Encounter",
			source_doc.get("patient_encounter"),
			"examination_detail",
		)

	clinical_notes = html2text(notes).lstrip("\n")

	payload = {
		"authorizationNo": authorization_no,
		"firstName": first_name,
		"lastName": last_name,
		"gender": patient_sex,
		"dateOfBirth": str(dob),
		"patientFileNo": source_doc.patient,
		"clinicalNotes": clinical_notes,
		"practitionerNo": mct_code,
		"practitionersRemarks": "",
		"telephoneNo": mobile,
		"facilityCode": settings_doc.facility_code,
		"diseases": diseases,
		"requestedServices": services,
	}
	payload = json.dumps(payload)

	url = f"{settings_doc.nhifservice_url}/api/PreApprovals/RequestServices"

	token = settings_doc.get_nhif_token()
	headers = {
		"Content-Type": "application/json",
		"Authorization": f"Bearer {token}",
	}

	r = requests.request("Post", url, data=payload, headers=headers, timeout=60)
	if r.status_code != 200:
		add_log(
			request_type="RequestServices",
			request_url=url,
			request_header=headers,
			request_body=payload,
			response_data=r.text,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=ref_doctype,
			ref_docname=ref_docname,
		)

		source_doc.add_comment(
			comment_type="Comment",
			text=f"Pre-approval request Failed..!<br><br>Status Code: {r.status_code}<br>NHIF Response: <b>{get_nhif_message(r)}<b>",
		)
		frappe.db.commit()

		frappe.throw(
			title="NHIF API Error",
			msg=f"Pre-approval failed<br><br>Status Code: {r.status_code}<br>NHIF Response: <b>{get_nhif_message(r)}<b>",
		)
	else:
		data = json.loads(r.text)
		add_log(
			request_type="RequestServices",
			request_url=url,
			request_header=headers,
			request_body=payload,
			response_data=data,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=ref_doctype,
			ref_docname=ref_docname,
		)

		rejected_count = 0
		msg = "Pre-Approval request were rejected for the following services:<hr>\
            <table class='table table-condensed table-bordered'><tr><th>Service Type</th><th>Service</th><th>Status</th><th>Reason</th></tr>"

		lines = {d.get("itemCode"): d for d in data.get("services") or []}
		for ref_code, rows in requested_rows.items():
			d = lines.get(ref_code) if ref_code else None
			if not d:
				continue

			for row, _template_name in rows:
				row.preapproval_status = d.get("status")
				row.preapproval_no = data.get("requestNo") if d.get("status") != "REJECTED" else ""
				row.rejection_reason_code = d.get("rejectionReasonCode")
				row.rejection_details = d.get("rejectionDetails")
				row.preapproval_cancel_remarks = ""
				row.db_update()

			if d.get("status") == "REJECTED":
				rejected_count += 1
				first_row, template_name = rows[0]
				msg += f"<tr>\
                    <td>{first_row.doctype.split(' ')[0]}</td>\
                    <td>{template_name} (x{len(rows)})</td>\
                    <td style='color: red'>{d.get('status')}</td>\
                    <td>{d.get('rejectionDetails')}</td>\
                </tr>"

		source_doc.db_update()
		source_doc.db_update_all()
		source_doc.reload()

		source_doc.add_comment(
			comment_type="Comment",
			text=f"Pre-approval request sent successful!<br>RequestID: <b>{data.get('requestID')}</b><br>",
		)
		if rejected_count > 0:
			msg += "</table>"
			frappe.msgprint(msg, title="Pre-Approval Status", indicator="red")
		else:
			frappe.msgprint(
				"<b>Pre-Approval request were successful for all services</b>",
				title="Pre-Approval Status",
				indicator="green",
			)

		return True


@frappe.whitelist(methods=["POST"])
def cancel_preapproval(
	ref_doctype,
	ref_docname,
	preapproval_no,
	remarks,
	settings_doc=None,
):
	source_doc = frappe.get_cached_doc(ref_doctype, ref_docname)

	insurance_company = source_doc.get("insurance_company") or ""
	if "NHIF" not in insurance_company:
		frappe.throw(
			f"Cannot cancel NHIF pre-approval: {ref_doctype} {ref_docname} "
			f"belongs to insurance company '{insurance_company}', not NHIF"
		)

	services, _requested_rows, _diseases = get_services(source_doc, preapproval_no)
	if len(services) == 0:
		frappe.msgprint("No servuce(s) to cancel an Pre-Approvals")
		return False

	if not settings_doc:
		settings_doc = frappe.get_cached_doc("HMS TZ Setting", source_doc.company)

	url = f"{settings_doc.nhifservice_url}/api/PreApprovals/CancelRequest?requestNo={preapproval_no}&remarks={remarks}"

	token = settings_doc.get_nhif_token()
	headers = {
		"Content-Type": "application/json",
		"Authorization": f"Bearer {token}",
	}

	r = requests.request("Post", url, headers=headers, timeout=60)
	if r.status_code != 200:
		add_log(
			request_type="CancelRequest",
			request_url=url,
			request_header=headers,
			request_body="",
			response_data=r.text,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=ref_doctype,
			ref_docname=ref_docname,
		)

		source_doc.add_comment(
			comment_type="Comment",
			text=f"Cancel Pre-approval request Failed..!<br><br>Status Code: {r.status_code}<br>NHIF Response: <b>{get_nhif_message(r)}<b>",
		)
		frappe.db.commit()

		frappe.msgprint(
			title="NHIF API Error",
			msg=f"Cancel Pre-approval failed<br><br>Status Code: {r.status_code}<br>NHIF Response: <b>{get_nhif_message(r)}<b>",
			indicator="red",
		)
		return False

	else:
		data = json.loads(r.text)
		add_log(
			request_type="CancelRequest",
			request_url=url,
			request_header=headers,
			request_body="",
			response_data=data,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=ref_doctype,
			ref_docname=ref_docname,
		)

		for row, _template_doctype, _template_name in get_service_rows(source_doc, preapproval_no):
			if row.preapproval_no == preapproval_no:
				row.preapproval_status = "Cancelled"
				row.preapproval_no = ""
				row.preapproval_cancel_remarks = remarks
				row.db_update()
				row.reload()

		source_doc.db_update()
		source_doc.db_update_all()
		source_doc.reload()

		request_ids = "<ul>"
		for row in data:
			request_ids += f"<li>{row.get('RequestedServiceID')} <br> {row.get('RequestID')}</li>"
		request_ids += "</ul>"

		source_doc.add_comment(
			comment_type="Comment",
			text=f"Pre-approval request canceled successfully!<br><br>Pre-Approval No: <b>{preapproval_no}</b><br><br>NHIF RequestID(s): {request_ids}",
		)

		return True


def get_service_rows(doc, preapproval_no=None):
	"""Yield (row, template doctype, template name) for encounter services and today's inpatient beds.

	NHIF rejects effective dates before today, so older beds are only loaded to cancel `preapproval_no`.
	"""
	for child in get_childs_map():
		for row in doc.get(child.get("table")) or []:
			yield row, child.get("doctype"), row.get(child.get("item"))

	if doc.doctype != "Patient Encounter" or not doc.get("inpatient_record"):
		return

	for row in get_bed_rows(doc.inpatient_record, preapproval_no):
		service_unit_type = frappe.get_cached_value(
			"Healthcare Service Unit", row.service_unit, "service_unit_type"
		)
		yield row, "Healthcare Service Unit Type", service_unit_type


def get_bed_rows(inpatient_record, preapproval_no=None):
	today = nowdate()
	or_filters = {"check_in": ["between", [today, today]]}
	if preapproval_no:
		or_filters["preapproval_no"] = preapproval_no

	rows = frappe.get_all(
		"Inpatient Occupancy",
		filters={"parent": inpatient_record, "parenttype": "Inpatient Record"},
		or_filters=or_filters,
		fields=["*"],
		order_by="idx",
	)
	return [frappe.get_doc({"doctype": "Inpatient Occupancy", **row}) for row in rows]


def is_preapproval_required(row):
	if row.doctype == "Inpatient Occupancy":
		return not row.preapproval_no

	return not (
		row.get("prescribe")
		or row.get("is_not_available_inhouse")
		or row.get("is_cancelled")
		or row.get("preapproval_status") in ["Accepted", "WAIT_APPROVAL"]
	)


def get_disease_row(row):
	medical_code = (row.get("medical_code") or "").replace("\n", " ")
	code = medical_code[6:].strip().split(" ")[0]
	preliminary_tables = ["lab_test_prescription", "radiology_procedure_prescription"]
	status = "Provisional" if row.parentfield in preliminary_tables else "Final"
	return {"diseaseCode": get_disease_code(code), "status": status}


@request_cache
def get_service_item(template_doctype, template_name, company, insurance_company):
	"""Return (NHIF item code, item); beds of one type share the lookup."""
	ref_code = get_item_refcode(template_doctype, template_name, company, insurance_company)
	return ref_code, frappe.get_cached_value(template_doctype, template_name, "item")


def get_service_rate(row, item, doc):
	"""Beds use their stored amount, filling it in when it is missing."""
	if row.doctype != "Inpatient Occupancy":
		return get_item_rate(item, doc.company, doc.insurance_subscription, doc.insurance_company)

	if not row.amount:
		amount = get_item_rate(item, doc.company, doc.insurance_subscription, doc.insurance_company)
		row.db_set("amount", amount, update_modified=False)

	return row.amount


def get_services(doc, preapproval_no=None):
	"""Return one NHIF service line per item code, the rows behind each line and the diseases.

	NHIF rejects a repeated item code as a pending duplicate, so repeated rows add to one quantity.
	"""
	diseases = []
	cancel_services = []
	services = {}
	requested_rows = {}

	for row, template_doctype, template_name in get_service_rows(doc, preapproval_no):
		if not template_name:
			continue

		if preapproval_no and row.preapproval_no == preapproval_no:
			cancel_services.append(template_name)
			continue

		if not is_preapproval_required(row):
			continue

		ref_code, item = get_service_item(template_doctype, template_name, doc.company, doc.insurance_company)
		quantity = row.get("quantity") or 1
		if ref_code in services:
			services[ref_code]["quantityRequested"] += quantity
		else:
			services[ref_code] = {
				"itemCode": ref_code,
				"usage": "",
				"effectiveDate": nowdate(),
				"endDate": nowdate(),
				"quantityRequested": quantity,
				"unitPrice": get_service_rate(row, item, doc),
				"remarks": "",
			}
		requested_rows.setdefault(ref_code, []).append((row, template_name))

		disease = get_disease_row(row) if row.doctype != "Inpatient Occupancy" else None
		if disease and disease not in diseases:
			diseases.append(disease)

	return [*cancel_services, *services.values()], requested_rows, diseases

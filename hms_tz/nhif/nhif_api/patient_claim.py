import json

import frappe
import requests
from frappe import _
from frappe.utils import add_to_date, escape_html, flt, get_datetime, get_fullname

from hms_tz.nhif.doctype.nhif_response_log.nhif_response_log import add_log, get_nhif_message
from hms_tz.signatures import get_value_to_save, resolve_signature, validate_drawn_signature

# (connect, read) seconds; the user waits on a frozen screen during SignFolio
SIGN_FOLIO_TIMEOUT = (10, 60)
# Values NHIF SignFolio accepts for SignedBy: who signed, relative to the patient
SIGNED_BY_OPTIONS = (
	"PATIENT",
	"CHILD",
	"SPOUSE",
	"PARENT",
	"SISTER",
	"BROTHER",
	"RELATIVE",
	"FRIEND",
	"OTHER",
)


@frappe.whitelist(methods=["POST"])
def sign_folio(
	ref_doctype,
	ref_docname,
	signature_method="signature",
	signature=None,
	fingerprint=None,
	fpcode=None,
	signed_by="PATIENT",
	signed_by_name=None,
):
	"""
	Sign folio before submission to NHIF.
	`signed_by` is one of SIGNED_BY_OPTIONS, e.g. PARENT when a parent signs for a child.
	"""

	if ref_doctype != "NHIF Patient Claim":
		frappe.throw(f"Sign Folio is not supported for {ref_doctype}")

	doc = frappe.get_doc(ref_doctype, ref_docname)
	doc.check_permission("write")
	if doc.folio_signed:
		frappe.msgprint("Folio is already signed", alert=True)
		return True

	if signature_method == "signature" and not signature:
		frappe.throw("Patient signature is required before signing the folio.")

	if signature_method == "signature":
		validate_drawn_signature(signature)

	if signed_by not in SIGNED_BY_OPTIONS:
		frappe.throw(f"Signed By must be one of: {', '.join(SIGNED_BY_OPTIONS)}")

	if signature_method == "fingerprint":
		if not fingerprint:
			frappe.throw("Fingerprint is required for biometric signature.")

		if not fpcode:
			frappe.throw("FPCode is required for biometric signature.")

	signed_by_name = (signed_by_name or "").strip() or " ".join(filter(None, [doc.first_name, doc.last_name]))
	amount_claimed = sum(flt(item.amount_claimed) for item in doc.nhif_patient_claim_item)
	payload = {
		"CardNo": doc.cardno.strip(),
		"AuthorizationNo": doc.authorization_no,
		"AmountClaimed": amount_claimed,
		"SignedBy": signed_by,
		"SignedByName": signed_by_name,
	}

	if signature_method == "signature":
		payload["SignatureData"] = resolve_signature(signature).replace("data:image/png;base64,", "")
		payload["SignatureMethod"] = "SIGNATURE"
		# payload["FpCode"] = ""
	else:
		payload["SignatureData"] = fingerprint
		payload["SignatureMethod"] = "FINGERPRINT"
		payload["FpCode"] = fpcode

	payload = json.dumps(payload)

	settings_doc = frappe.get_cached_doc("HMS TZ Setting", doc.company)
	token = settings_doc.get_nhif_token()
	url = f"{settings_doc.nhif_claim_url}/api/Claims/SignFolio"
	headers = {
		"Content-Type": "application/json",
		"Authorization": f"Bearer {token}",
	}

	try:
		r = requests.request("Post", url, data=payload, headers=headers, timeout=SIGN_FOLIO_TIMEOUT)
	except requests.RequestException as e:
		frappe.log_error(
			title="NHIF SignFolio request failed",
			reference_doctype=doc.doctype,
			reference_name=doc.name,
		)
		frappe.msgprint(
			f"Could not reach NHIF to sign the folio, please proceed with manual signature.<br><br>{e}"
		)
		return "Error"

	if r.status_code != 200:
		add_log(
			request_type="SignFolio",
			request_url=url,
			request_header=headers,
			request_body=payload,
			response_data=r.text,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)
		doc.add_comment(
			comment_type="Comment",
			text=f"Failed to sign folio!<br><br><b>Message from NHIF:</b><br>{get_nhif_message(r)}",
		)
		frappe.db.commit()

		frappe.msgprint(
			f"NHIF responded with HTTP status code: {r.status_code}\
                <br><br><b>Message from NHIF:</b><br>{get_nhif_message(r)}"
		)
		return "Error"

	else:
		data = json.loads(r.text)
		add_log(
			request_type="SignFolio",
			request_url=url,
			request_header=headers,
			request_body=payload,
			response_data=data,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)

		values = {"folio_signed": 1, "signed_amount": amount_claimed}
		if signature_method == "signature":
			values["patient_signature"] = get_value_to_save(signature)
		doc.db_set(values)

		doc.add_comment(
			comment_type="Comment",
			text=f"Folio signed successfully by {escape_html(signed_by_name)} ({signed_by})!<br><br><b>Message from NHIF:</b><br>{data.get('Message')}",
		)

	frappe.msgprint("Folio signed successfully", alert=True)
	return True


def submit_folio(doc):
	"""
	Submit a patient claim to NHIF
	"""

	payload = get_payload(doc)

	settings_doc = frappe.get_cached_doc("HMS TZ Setting", doc.company)

	token = settings_doc.get_nhif_token()

	url = f"{settings_doc.nhif_claim_url}/api/Claims/SubmitFolio"
	headers = {
		"Accept": "*/*",
		"Content-Type": "application/json",
		"Authorization": f"Bearer {token}",
	}

	r = None
	try:
		r = requests.request("Post", url, data=payload, headers=headers, timeout=300)
		if r.status_code != 200:
			add_log(
				request_type="SubmitFolio",
				request_url=url,
				request_header=headers,
				request_body=payload,
				response_data=(r.text if str(r) else "NO RESPONSE r. Timeout???"),
				status_code=(r.status_code if str(r) else "NO STATUS CODE"),
				company=settings_doc.name,
				ref_doctype=doc.doctype,
				ref_docname=doc.name,
			)
			if str(r) and r.status_code == 500 and "A claim with Similar" in r.text:
				frappe.msgprint(
					f"This folio was NOT sent. However, since the folio is already existing at NHIF, it has been submitted!<br><b>Message from NHIF:</b><br><br>{get_nhif_message(r)}"
				)
			elif (
				str(r)
				and r.status_code == 406
				and f"Folio Number {doc.folio_no} has already been submited." in r.text
			):
				frappe.msgprint(
					f"This folio was NOT sent. However, since it is already existing at NHIF, it has been submitted!<br><b>Message from NHIF:</b><br><br>{get_nhif_message(r)}"
				)
			else:
				frappe.msgprint(
					f"NHIF responded with HTTP status code: {str(r.status_code if r.status_code else 'NO STATUS CODE')}"
				)
				frappe.throw(get_nhif_message(r) or str(r))

		else:
			data = json.loads(r.text)
			add_log(
				request_type="SubmitFolio",
				request_url=url,
				request_header=headers,
				request_body=payload,
				response_data=data,
				status_code=r.status_code,
				company=settings_doc.name,
				ref_doctype=doc.doctype,
				ref_docname=doc.name,
			)

			doc.submission_id = data.get("SubmissionID")
			doc.submission_no = data.get("SubmissionNo")
			doc.date_submitted = get_datetime(data.get("DateSubmitted"))
			doc.submission_channel = data.get("SubmissionChannel")
			doc.submission_remarks = data.get("Remarks")
			doc.hashcode = data.get("HashCode")

			frappe.msgprint(str(data.get("Remarks")))
			frappe.msgprint("The claim has been sent successfully", alert=True)

	except Exception:
		add_log(
			request_type="SubmitFolio",
			request_url=url,
			request_header=headers,
			request_body=payload,
			response_data=(r.text if str(r) else "NO RESPONSE r. Timeout???"),
			status_code=(r.status_code if str(r) else "NO STATUS CODE"),
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)
		doc.add_comment(
			comment_type="Comment",
			text=get_nhif_message(r) if str(r) else "NO RESPONSE",
		)
		frappe.db.commit()

		frappe.throw(
			"This folio was NOT submitted due to the error above!. Please retry after resolving the problem. "
		)


def get_payload(doc):
	items = []
	diseases = []

	date_modified = to_iso8601_utc(doc.modified)
	date_created = get_datetime(f"{doc.attendance_date} {doc.attendance_time}").isoformat(
		timespec="milliseconds"
	)

	for disease in doc.nhif_patient_claim_disease:
		# disease_date = to_iso8601_utc(disease.date_created)
		disease_date = get_datetime(disease.date_created).isoformat(timespec="milliseconds")
		disease_dict = {
			"DiseaseCode": disease.disease_code,
			"Status": disease.status,
			"Remarks": disease.description or "",
			"CreatedBy": disease.item_crt_by,
			"DateCreated": disease_date,
			"LastModified": disease_date,
			"LastModifiedBy": disease.item_crt_by,
		}
		diseases.append(disease_dict)

	for item in doc.nhif_patient_claim_item:
		item_date = get_datetime(item.date_created).isoformat(timespec="milliseconds")

		item_dict = {
			"ItemCode": item.item_code,
			"ItemName": item.item_name,
			"ItemTypeID": frappe.get_cached_value("NHIF Item", {"itemcode": item.item_code}, "itemtypeid"),
			"ItemQuantity": item.item_quantity,
			"UnitPrice": item.unit_price,
			"AmountClaimed": item.amount_claimed,
			"ApprovalRefNo": item.approval_ref_no or "",
			"CreatedBy": item.item_crt_by,
			"DateCreated": item_date,
			"LastModifiedBy": item.item_crt_by,
			"LastModified": item_date,
			"OtherDetails": "Treated",
		}
		items.append(item_dict)

	Signatures = []

	if not doc.folio_signed:
		Signatures.append(
			{
				"Signatory": "PATIENT",
				"SignatoryID": doc.cardno.strip(),
				"SignatureData": resolve_signature(doc.patient_signature),
				"DateCreated": date_created,
				"CreatedBy": doc.item_crt_by,
				"LastModified": date_modified,
				"LastModifiedBy": f"{doc.first_name} {doc.last_name}",
			}
		)

	for d in doc.practitioners:
		if d.mct_code:
			signature, practitioner_name = frappe.get_cached_value(
				"Healthcare Practitioner", d.practitioner, ["doctors_signature", "practitioner_name"]
			)
			Signatures.append(
				{
					"Signatory": "MCT",
					"SignatoryID": d.mct_code,
					"SignatureData": resolve_signature(signature),
					"DateCreated": date_created,
					"CreatedBy": doc.item_crt_by,
					"LastModified": date_modified,
					"LastModifiedBy": practitioner_name,
				}
			)

	payload = {
		"FacilityCode": doc.facility_code,
		"ClaimYear": doc.claim_year,
		"ClaimMonth": doc.claim_month,
		"FolioNo": doc.folio_no,
		"CardNo": doc.cardno.strip(),
		"FirstName": doc.first_name,
		"LastName": doc.last_name,
		"Gender": doc.gender,
		"DateOfBirth": str(doc.date_of_birth),
		"TelephoneNo": doc.telephone_no,
		"PatientFileNo": doc.patient,
		"BillNo": doc.name,
		"ClinicalNotes": doc.clinical_notes,
		"AuthorizationNo": doc.authorization_no,
		"AttendanceDate": date_created,
		"VisitTypeID": doc.visit_type_id,
		"PatientTypeCode": doc.patient_type_code,
		"AttendingPractitioners": [d.mct_code for d in doc.practitioners if d.mct_code],
		"LateSubmissionReason": doc.delayreason,
		"AmountClaimed": doc.total_amount,
		"MainDiagnosisCode": doc.main_diagnosis_code,
		"ConfirmationCode": doc.confirmation_code or "",
		"FolioDiseases": diseases,
		"FolioItems": items,
		"Signatures": Signatures,
		"DateCreated": date_created,
		"CreatedBy": doc.item_crt_by,
		"LastModified": date_modified,
		"LastModifiedBy": get_fullname(doc.modified_by),
	}
	if doc.patient_type_code == "IN":
		admission_datetime = get_datetime(f"{doc.date_admitted} {doc.admitted_time}")
		discharge_datetime = get_datetime(f"{doc.date_discharge} {doc.discharge_time}")

		payload["DateAdmitted"] = admission_datetime.isoformat(timespec="milliseconds")
		payload["DateDischarged"] = discharge_datetime.isoformat(timespec="milliseconds")

	payload = json.dumps(payload)

	return payload


def get_submitted_claims(doc):
	"""Get submitted claims from NHIF"""

	settings_doc = frappe.get_cached_doc("HMS TZ Setting", doc.company)

	token = settings_doc.get_nhif_token()

	url = f"{settings_doc.nhif_claim_url}/api/Claims/GetSubmittedClaims?facilityCode={settings_doc.facility_code}&claimYear={doc.claim_year}&claimMonth={doc.claim_month}"
	headers = {
		"Content-Type": "application/json",
		"Authorization": f"Bearer {token}",
	}

	r = requests.request("Get", url, headers=headers, timeout=120)
	if r.status_code != 200:
		add_log(
			request_type="GetSubmittedClaims",
			request_url=url,
			request_header=headers,
			request_body="",
			response_data=r.text,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)

		frappe.throw(
			f"NHIF responded with HTTP status code: {str(r.status_code if r.status_code else 'NO STATUS CODE')}\
                <br><br><b>Message from NHIF:</b><br>{get_nhif_message(r)}"
		)

	else:
		data = json.loads(r.text)
		add_log(
			request_type="GetSubmittedClaims",
			request_url=url,
			request_header=headers,
			request_body="",
			response_data=data,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)

		if len(data) == 0:
			frappe.throw(
				f"No record found for facility: {frappe.bold(doc.company)}, claim year: {frappe.bold(doc.claim_year)} and claim month: {frappe.bold(doc.claim_month)}"
			)

		return update_reconciliation_detail(doc, data)


def update_reconciliation_detail(doc, records):
	total_amount = 0
	doc.status = "Successful"
	doc.number_of_submitted_claims = len(records)

	doc.claim_details = []
	for record in records:
		total_amount += flt(record["AmountClaimed"])
		doc.append(
			"claim_details",
			{
				"foliono": record["FolioNo"],
				"billno": record["BillNo"],
				"datesubmitted": record["DateSubmitted"],
				"cardno": record["CardNo"],
				"authorizationno": record["AuthorizationNo"],
				"amountclaimed": flt(record["AmountClaimed"]),
				"submissionid": record["SubmissionID"],
				"submissionno": record["SubmissionNo"],
				"remarks": record["Remarks"],
			},
		)

	doc.total_amount_claimed = total_amount
	return True


def submit_monthly_claim(doc):
	"""
	Submit a monthly claim to NHIF
	"""

	settings_doc = frappe.get_cached_doc("HMS TZ Setting", doc.company)

	payload = {
		"FacilityCode": settings_doc.facility_code,
		"ClaimYear": doc.claim_year,
		"ClaimMonth": doc.claim_month,
		"FoliosSubmitted": doc.folio_submitted,
		"TotalAmountClaimed": doc.total_amount_claimed,
		"SubmissionRemarks": doc.get("submission_remarks") or "",
	}
	payload = json.dumps(payload)

	url = f"{settings_doc.nhif_claim_url}/api/Claims/SubmitMonthlyClaim"

	token = settings_doc.get_nhif_token()

	headers = {
		"Content-Type": "application/json",
		"Authorization": f"Bearer {token}",
	}

	r = requests.request("Post", url, data=payload, headers=headers, timeout=120)
	if r.status_code != 200:
		add_log(
			request_type="SubmitMonthlyClaim",
			request_url=url,
			request_header=headers,
			request_body=payload,
			response_data=r.text,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)

		frappe.throw(
			f"NHIF responded with HTTP status code: {str(r.status_code if r.status_code else 'NO STATUS CODE')}\
                <br><br><b>Message from NHIF:</b><br>{get_nhif_message(r)}"
		)

	else:
		data = json.loads(r.text)
		add_log(
			request_type="SubmitMonthlyClaim",
			request_url=url,
			request_header=headers,
			request_body=payload,
			response_data=data,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)

		doc.status = "Successful"
		doc.acknowledgement_no = data.get("AcknowledgementNo")
		doc.date_submitted = get_datetime(data.get("DateSubmitted"))

		return True


@frappe.whitelist()
def send_confirmation_code(ref_doctype, ref_docname):
	"""
	Send confirmation code to Patient
	"""

	doc = frappe.get_cached_doc(ref_doctype, ref_docname)

	attendance_datetime = get_datetime(f"{doc.attendance_date} {doc.attendance_time}")
	payload = {
		"FacilityCode": doc.facility_code,
		"CardNo": doc.cardno.strip(),
		"AuthorizationNo": doc.authorization_no,
		"AttendanceDate": attendance_datetime.isoformat(),
		"TotalAmount": doc.total_amount,
	}
	payload = json.dumps(payload)

	settings_doc = frappe.get_cached_doc("HMS TZ Setting", doc.company)

	token = settings_doc.get_nhif_token()

	url = f"{settings_doc.nhif_claim_url}/api/Claims/SendConfirmationCode"
	headers = {
		"Content-Type": "application/json",
		"Authorization": f"Bearer {token}",
	}
	r = requests.request("Post", url, data=payload, headers=headers, timeout=120)
	if r.status_code != 200:
		add_log(
			request_type="SendConfirmationCode",
			request_url=url,
			request_header=headers,
			request_body=payload,
			response_data=r.text,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)

		frappe.throw(
			f"NHIF responded with HTTP status code: {str(r.status_code if r.status_code else 'NO STATUS CODE')}\
                <br><br><b>Message from NHIF:</b><br>{get_nhif_message(r)}"
		)
	else:
		data = json.loads(r.text)
		add_log(
			request_type="SendConfirmationCode",
			request_url=url,
			request_header=headers,
			request_body=payload,
			response_data=data,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)

		frappe.db.set_value(doc.doctype, doc.name, "confirmation_code_sent", 1)
		doc.reload()

		doc.add_comment(
			comment_type="Comment",
			text=f"Confirmation code sent successfully!<br><br><b>Message from NHIF:</b><br>{data.get('Message')}",
		)
		return True


@frappe.whitelist(methods=["POST"])
def get_receipt(ref_doctype=None, ref_docname=None, doc=None, validate_only=False):
	"""
	Get receipt from NHIF. With validate_only, only check that the claim has reached NHIF.
	"""

	if not doc:
		doc = frappe.get_cached_doc(ref_doctype, ref_docname)

	settings_doc = frappe.get_cached_doc("HMS TZ Setting", doc.company)

	token = settings_doc.get_nhif_token()

	url = f"{settings_doc.nhif_claim_url}/api/Claims/GetReceipt?facilityCode={doc.facility_code}&claimYear={doc.claim_year}&claimMonth={doc.claim_month}&folioNo={doc.folio_no}"
	headers = {
		"Content-Type": "application/json",
		"Authorization": f"Bearer {token}",
	}
	r = requests.request("Get", url, headers=headers, timeout=120)
	if r.status_code != 200:
		add_log(
			request_type="GetReceipt",
			request_url=url,
			request_header=headers,
			request_body="",
			response_data=r.text,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)
		if not validate_only:
			doc.add_comment(
				comment_type="Comment",
				text=f"Failed to retrieve receipt!<br><br><b>Message from NHIF:</b><br>{get_nhif_message(r)}",
			)
			frappe.db.commit()

			frappe.throw(
				f"NHIF responded with HTTP status code: {str(r.status_code if r.status_code else 'NO STATUS CODE')}\
                <br><br><b>Message from NHIF:</b><br>{get_nhif_message(r)}"
			)
	else:
		data = json.loads(r.text)
		add_log(
			request_type="GetReceipt",
			request_url=url,
			request_header=headers,
			request_body="",
			response_data=data,
			status_code=r.status_code,
			company=settings_doc.name,
			ref_doctype=doc.doctype,
			ref_docname=doc.name,
		)

		if not validate_only:
			doc.receipt_no = data.get("ReceiptNo")
			doc.save(ignore_permissions=True)
			doc.reload()

			doc.add_comment(
				comment_type="Comment",
				text=f"Receipt retrieved successfully!<br><br><b>Receipt No:</b> {escape_html(data.get('ReceiptNo'))}",
			)
			return True

	if r.status_code != 200 or not data.get("ReceiptNo"):
		frappe.throw(
			_(
				"Do not bypass sending to NHIF. Claim {0} has not yet reached NHIF.<br><br><b>Message from NHIF:</b><br>{1}"
			).format(doc.name, escape_html(get_nhif_message(r))),
			title=_("Claim Not Received by NHIF"),
		)
	return True


def to_iso8601_utc(dt):
	"""Convert datetime to ISO 8601 format in UTC timezone"""
	actual_date = add_to_date(get_datetime(dt), hours=-3)
	dt = f"{actual_date.isoformat(timespec='milliseconds')}Z"
	return dt

# Copyright (c) 2020, Aakvatech and contributors
# For license information, please see license.txt


import json

import frappe
from frappe.model.document import Document


class NHIFResponseLog(Document):
	pass


def add_log(
	request_type,
	request_url,
	request_header=None,
	request_body=None,
	response_data=None,
	status_code=None,
	company=None,
	ref_doctype=None,
	ref_docname=None,
	card_no=None,
	authorization_no=None,
):
	doc = frappe.new_doc("NHIF Response Log")
	doc.request_type = str(request_type)
	doc.request_url = str(request_url)
	doc.request_header = str(request_header) or ""
	doc.request_body = str(request_body) or ""
	doc.response_data = str(response_data) or ""
	doc.user_id = frappe.session.user
	doc.status_code = status_code or ""
	doc.company = company or ""
	doc.ref_doctype = ref_doctype or ""
	doc.ref_docname = ref_docname or ""
	doc.card_no = card_no or ""
	doc.authorization_no = authorization_no or ""
	doc.save(ignore_permissions=True)
	frappe.db.commit()
	return doc.name


def get_nhif_message(response):
	"""Return the message (or reasonPhrase) of an NHIF error response, or the raw response text."""
	text = getattr(response, "text", response) or ""
	try:
		data = json.loads(text) if isinstance(text, str) else text
	except ValueError:
		return text
	if isinstance(data, dict):
		return data.get("message") or data.get("Message") or data.get("reasonPhrase") or text
	return text

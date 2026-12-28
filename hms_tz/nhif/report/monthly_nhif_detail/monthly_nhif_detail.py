import frappe
from frappe import _
from frappe.query_builder import DocType

hsr = DocType("Healthcare Service Request")
hsrp = DocType("Healthcare Service Request Payment")
pa = DocType("Patient Appointment")
io = DocType("Inpatient Occupancy")
ic = DocType("Inpatient Consultancy")


def execute(filters):
	columns = get_columns()
	data = get_data(filters)

	return columns, data


def get_columns():
	columns = [
		{
			"fieldname": "nhif_patient_claim",
			"label": _("NHIF Patient Claim"),
			"fieldtype": "Link",
			"options": "NHIF Patient Claim",
			"width": 130,
		},
		{
			"fieldname": "patient",
			"label": _("Patient"),
			"fieldtype": "Data",
			"width": 100,
		},
		{
			"fieldname": "patient_name",
			"label": _("Patient Name"),
			"fieldtype": "Data",
			"width": 150,
		},
		{
			"fieldname": "gender",
			"label": _("Gender"),
			"fieldtype": "Data",
			"width": 100,
		},
		{
			"fieldname": "patient_appointment",
			"label": _("Patient Appointment"),
			"fieldtype": "Link",
			"options": "Patient Appointment",
			"width": 150,
		},
		{
			"fieldname": "appointment_date",
			"label": _("Appointment Date"),
			"fieldtype": "Date",
			"width": 120,
		},
		{
			"fieldname": "practitioner",
			"label": _("Practitioner"),
			"fieldtype": "Data",
			"width": 150,
		},
		{
			"fieldname": "service_type",
			"label": _("Service Type"),
			"fieldtype": "Data",
			"width": 120,
		},
		{
			"fieldname": "service_name",
			"label": _("Service Name"),
			"fieldtype": "Data",
			"width": 150,
		},
		{
			"fieldname": "qty",
			"label": _("Qty"),
			"fieldtype": "Float",
			"width": 70,
		},
		{
			"fieldname": "unit_price",
			"label": _("Unit Price"),
			"fieldtype": "Currency",
			"width": 120,
		},
		{
			"fieldname": "amount_claimed",
			"label": _("Amount Claimed"),
			"fieldtype": "Currency",
			"width": 130,
		},
		{
			"fieldname": "admitted_date",
			"label": _("Admitted Date"),
			"fieldtype": "Date",
			"width": 120,
		},
		{
			"fieldname": "discharge_date",
			"label": _("Discharge Date"),
			"fieldtype": "Date",
			"width": 120,
		},
		{
			"fieldname": "folio_no",
			"label": _("Folio No"),
			"fieldtype": "Data",
			"width": 120,
		},
	]
	return columns


def add_practitioner_details(rows):
	"""Keep one row per claim item and enrich it with source metadata."""
	for row in rows:
		references = [
			name.strip() for name in (row.pop("ref_docname") or "").split(",") if name.strip()
		]
		details = get_practitioner_details(
			references,
			row["service_type"],
			row.pop("coverage_plan_name"),
			row.pop("item_code"),
		)
		practitioners = sorted({detail["practitioner"] for detail in details if detail.get("practitioner")})
		row["practitioner"] = ", ".join(practitioners)

		appointments = {detail["appointment"] for detail in details if detail.get("appointment")}
		if len(appointments) == 1:
			row["patient_appointment"] = appointments.pop()

	return rows


def get_practitioner_details(references, service_type, coverage_plan_name, item_code):
	if not references or service_type == "Inpatient Occupancy":
		return []

	if service_type == "Patient Appointment":
		query = (
			frappe.qb.from_(pa)
			.select(pa.practitioner, pa.name.as_("appointment"))
			.where(pa.name.isin(references))
		)
	elif service_type == "Inpatient Consultancy":
		query = (
			frappe.qb.from_(ic)
			.select(ic.healthcare_practitioner.as_("practitioner"))
			.where(ic.name.isin(references))
		)
	else:
		query = (
			frappe.qb.from_(hsrp)
			.inner_join(hsr)
			.on(hsrp.parent == hsr.name)
			.select(hsr.practitioner, hsr.appointment)
			.where(
				(hsrp.ref_docname.isin(references))
				& (hsrp.ref_doctype == service_type)
				& (hsrp.payor_plan == coverage_plan_name)
				& (hsrp.item_code == item_code)
				& (hsr.docstatus == 1)
			)
		)

	return query.run(as_dict=True)


def get_data(filters):
	npc = DocType("NHIF Patient Claim")
	npci = DocType("NHIF Patient Claim Item")

	data_query = (
		frappe.qb.from_(npc)
		.inner_join(npci)
		.on((npc.name == npci.parent) & (npci.parenttype == "NHIF Patient Claim"))
		.select(
			npc.name.as_("nhif_patient_claim"),
			npc.patient.as_("patient"),
			npc.patient_name.as_("patient_name"),
			npc.patient_appointment.as_("patient_appointment"),
			npci.ref_doctype.as_("service_type"),
			npci.item_name.as_("service_name"),
			npc.gender.as_("gender"),
			npci.item_quantity.as_("qty"),
			npci.unit_price.as_("unit_price"),
			npci.amount_claimed.as_("amount_claimed"),
			npc.attendance_date.as_("appointment_date"),
			npc.date_admitted.as_("admitted_date"),
			npc.date_discharge.as_("discharge_date"),
			npc.folio_no.as_("folio_no"),
			npci.ref_docname.as_("ref_docname"),
			npci.item_code.as_("item_code"),
			npc.coverage_plan_name.as_("coverage_plan_name"),
		)
		.where(
			(npc.company == filters.get("company"))
			& (npc.claim_month == filters.get("claim_month"))
			& (npc.claim_year == filters.get("claim_year"))
		)
	)

	if filters.get("drafts_unclaimable") == 1:
		data_query = data_query.where(npc.docstatus == 0)
	else:
		data_query = data_query.where(npc.docstatus == 1)

	return add_practitioner_details(data_query.run(as_dict=True))

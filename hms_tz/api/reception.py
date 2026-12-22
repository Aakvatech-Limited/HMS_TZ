import frappe
from frappe import _
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.query_builder.functions import Coalesce, Sum
from frappe.utils import flt, today

from hms_tz.api.claims import get_claim_insurers
from hms_tz.nhif.api.inpatient_record import create_deposit


@frappe.whitelist(methods=["GET"])
def get_reception_summary(company: str) -> dict:
	"""Today's cash taken by the user and the panel actions the user may run."""
	check_company_allowed(company)
	return {
		"currency": frappe.get_cached_value("Company", company, "default_currency"),
		"cash_collected": get_cash_collected(company),
		"can_make_deposit": bool(frappe.has_permission("Payment Entry", "create")),
		"can_make_payments": bool(frappe.has_permission("Sales Invoice", "create")),
		"claim_insurers": get_claim_insurers(),
		"can_view_sales_orders": bool(frappe.has_permission("Sales Order", "read")),
	}


def check_company_allowed(company):
	"""Company user permissions when the user has any; otherwise Company read, as a receptionist usually has none on Company."""
	permitted = [permission.get("doc") for permission in get_user_permissions().get("Company", [])]
	if not permitted:
		frappe.has_permission("Company", "read", company, throw=True)
	elif company not in permitted:
		frappe.throw(_("You are not permitted to use company {0}").format(company), frappe.PermissionError)


def get_cash_collected(company):
	"""Cash kept from POS invoices (paid less change) and deposits that the user submitted today."""
	user = frappe.session.user
	invoice = frappe.qb.DocType("Sales Invoice")
	invoiced = (
		frappe.qb.from_(invoice)
		.select(Coalesce(Sum(invoice.base_paid_amount - invoice.base_change_amount), 0))
		.where(
			(invoice.owner == user)
			& (invoice.company == company)
			& (invoice.docstatus == 1)
			& (invoice.is_pos == 1)
			& (invoice.posting_date == today())
		)
	).run()[0][0]
	payment = frappe.qb.DocType("Payment Entry")
	deposits = (
		frappe.qb.from_(payment)
		.select(Coalesce(Sum(payment.base_received_amount), 0))
		.where(
			(payment.owner == user)
			& (payment.company == company)
			& (payment.docstatus == 1)
			& (payment.payment_type == "Receive")
			& (payment.posting_date == today())
		)
	).run()[0][0]
	return flt(invoiced) + flt(deposits)


@frappe.whitelist(methods=["POST"])
def make_deposit(
	patient: str,
	company: str,
	amount: float,
	mode_of_payment: str,
	reference_number: str | None = None,
	reference_date: str | None = None,
) -> dict:
	"""Take a patient deposit at reception as an advance Payment Entry."""
	frappe.has_permission("Payment Entry", "create", throw=True)
	frappe.has_permission("Company", "read", company, throw=True)
	frappe.has_permission("Patient", "read", patient, throw=True)
	customer = frappe.db.get_value("Patient", patient, "customer")
	if not customer:
		frappe.throw(_("Patient {0} has no customer, so a deposit cannot be taken.").format(patient))

	# The user may create Payment Entry; the bypass covers the accounts it reads, not the create right.
	payment = create_deposit(
		customer,
		company,
		amount,
		mode_of_payment,
		reference_number,
		reference_date,
		ignore_permissions=True,
	)
	return {"name": payment.name, "amount": payment.paid_amount}


@frappe.whitelist(methods=["GET"])
def get_patient_advances(patient: str, company: str) -> float:
	"""Unallocated deposits of the patient: what an invoice can take as advance."""
	frappe.has_permission("Patient", "read", patient, throw=True)
	frappe.has_permission("Company", "read", company, throw=True)
	customer = frappe.db.get_value("Patient", patient, "customer")
	if not customer:
		return 0
	payment = frappe.qb.DocType("Payment Entry")
	advances = (
		frappe.qb.from_(payment)
		.select(Coalesce(Sum(payment.unallocated_amount), 0))
		.where(
			(payment.party_type == "Customer")
			& (payment.party == customer)
			& (payment.company == company)
			& (payment.payment_type == "Receive")
			& (payment.docstatus == 1)
		)
	).run()[0][0]
	return flt(advances)

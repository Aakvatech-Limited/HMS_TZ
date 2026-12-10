import frappe
from frappe import _


def before_insert(doc, method=None):
	validate_appointment(doc)


def validate_appointment(doc):
	"""Vital Signs need an appointment that is not cancelled. An insurance appointment also needs an
	authorization number, and a cash appointment must be invoiced."""
	if not doc.appointment:
		return

	# make_vital creates Vital Signs while the appointment is being saved: check its unsaved values
	appointment = doc.flags.appointment or frappe.db.get_value(
		"Patient Appointment",
		doc.appointment,
		[
			"status",
			"insurance_subscription",
			"authorization_number",
			"mode_of_payment",
			"invoiced",
			"ref_sales_invoice",
			"follow_up",
			"has_no_consultation_charges",
		],
		as_dict=True,
	)
	if not appointment:
		return

	if appointment.status == "Cancelled":
		frappe.throw(
			_("Patient Appointment {0} is cancelled. You cannot create Vital Signs for it.").format(
				frappe.bold(doc.appointment)
			),
			title=_("Appointment Cancelled"),
		)

	if appointment.insurance_subscription:
		if not appointment.authorization_number:
			frappe.throw(
				_(
					"Patient Appointment {0} has no Authorization Number. Get the authorization number before you create Vital Signs."
				).format(frappe.bold(doc.appointment)),
				title=_("Appointment Not Authorized"),
			)
	elif appointment.mode_of_payment and not is_invoiced(appointment):
		frappe.throw(
			_(
				"Patient Appointment {0} is not invoiced. Create and submit its Sales Invoice before you create Vital Signs."
			).format(frappe.bold(doc.appointment)),
			title=_("Appointment Not Paid"),
		)


def is_invoiced(appointment):
	"""A free follow-up or a visit without consultation charges is invoiced with no Sales Invoice."""
	is_free = appointment.follow_up or appointment.has_no_consultation_charges
	return bool(appointment.invoiced and (appointment.ref_sales_invoice or is_free))

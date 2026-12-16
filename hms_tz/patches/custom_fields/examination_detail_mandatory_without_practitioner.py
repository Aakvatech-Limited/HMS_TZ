import frappe


def execute():
	"""An encounter of an appointment booked by department has no practitioner until one picks it up."""
	frappe.db.set_value(
		"Custom Field",
		{"dt": "Patient Encounter", "fieldname": "examination_detail"},
		"mandatory_depends_on",
		"eval:!(doc.practitioner || '').includes('Direct')",
	)

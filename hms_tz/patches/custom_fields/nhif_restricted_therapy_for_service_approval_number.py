import frappe


def execute():
	"""Move the Therapy Plan coverage plan field of existing sites after start_date."""
	if frappe.db.exists("Custom Field", "Therapy Plan-hms_tz_insurance_coverage_plan"):
		frappe.db.set_value(
			"Custom Field",
			"Therapy Plan-hms_tz_insurance_coverage_plan",
			"insert_after",
			"start_date",
		)
		frappe.clear_cache(doctype="Therapy Plan")

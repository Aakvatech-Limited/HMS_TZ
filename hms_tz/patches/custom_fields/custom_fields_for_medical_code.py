import frappe


def execute():
	for doctype in [
		"Lab Prescription",
		"Radiology Procedure Prescription",
		"Procedure Prescription",
		"Drug Prescription",
		"Therapy Plan Detail",
		"Diet Recommendation",
	]:
		custom_field_name = frappe.get_cached_value("Custom Field", f"{doctype}-medical_code", "name")
		if custom_field_name:
			frappe.db.set_value("Custom Field", f"{doctype}-medical_code", "reqd", 0)

	# frappe.reload_doc("custom", "doctype", "custom_field")
	# frappe.reload_doc("hms_tz", "doctype", "patient_encounter")

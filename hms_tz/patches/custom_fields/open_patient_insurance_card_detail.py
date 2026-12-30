import frappe


def execute():
	"""Sites made before the field lost permlevel 2 keep it, and then patient search fails for most users."""
	frappe.db.set_value("Custom Field", "Patient-insurance_card_detail", "permlevel", 0)
	frappe.clear_cache(doctype="Patient")

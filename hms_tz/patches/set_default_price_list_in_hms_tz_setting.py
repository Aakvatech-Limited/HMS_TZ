import frappe


def execute():
	"""Copy the old Company custom field, where a site has it, to HMS TZ Setting."""
	if not frappe.db.has_column("Company", "default_price_list"):
		return

	for company in frappe.get_all("HMS TZ Setting", pluck="name"):
		price_list = frappe.db.get_value("Company", company, "default_price_list")
		if price_list:
			frappe.db.set_value("HMS TZ Setting", company, "default_price_list", price_list)

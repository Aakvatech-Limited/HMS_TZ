import frappe


def get_templates_without_service_unit(doctype, company, filters=None):
	"""Names of the templates matching the filters that the company has no service unit for.

	Disabled templates are left out unless the filters ask for them.
	"""
	assigned = frappe.get_all(
		"Healthcare Company Option",
		filters={"parenttype": doctype, "company": company, "service_unit": ["is", "set"]},
		pluck="parent",
	)
	names = frappe.get_all(doctype, filters={"disabled": 0, **(filters or {})}, pluck="name")
	return sorted(set(names) - set(assigned))

import frappe


def execute():
	"""Lock the NHIF catalogue source of each setting whose NHIF templates step already created records."""
	steps = frappe.get_all(
		"Setup Run Step",
		filters={"parenttype": "Setup Status", "step": "nhif_templates", "added": [">", 0]},
		pluck="parent",
	)
	for setting in steps:
		frappe.db.set_value(
			"Setup Status", setting, {"catalogue_source": "NHIF items", "catalogue_locked": 1}
		)

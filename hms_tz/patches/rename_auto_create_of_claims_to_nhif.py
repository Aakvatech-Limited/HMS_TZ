from frappe.model.utils.rename_field import rename_field


def execute():
	"""Keep each company's NHIF auto create choice after the field became enable_auto_create_of_nhif_claims."""
	rename_field("HMS TZ Setting", "enable_auto_create_of_claims", "enable_auto_create_of_nhif_claims")

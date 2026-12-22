from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	"""Create the Price List field on Mode of Payment that pricing reads."""
	fields = {
		"Mode of Payment": [
			{
				"fieldname": "price_list",
				"fieldtype": "Link",
				"options": "Price List",
				"label": "Price List",
				"insert_after": "type",
			}
		]
	}

	create_custom_fields(fields, update=True)

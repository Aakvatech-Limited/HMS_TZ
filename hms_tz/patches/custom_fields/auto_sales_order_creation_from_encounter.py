import frappe
import frappe.query_builder
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	create_custom_fields(get_fields(), update=True)
	frappe.clear_cache()

	meta = frappe.get_meta("Sales Order")
	if meta.get_field("patient_actual_name"):
		print("Renaming patient_actual_name to patient_name")
		so = frappe.qb.DocType("Sales Order")
		frappe.qb.update(so).set(so.patient_name, so.patient_actual_name).run()

		frappe.clear_cache()
		frappe.db.set_value(
			"Custom Field",
			"Sales Order-patient_actual_name",
			{
				"depends_on": "",
				"mandatory_depends_on": "",
				"hidden": 1,
				"read_only": 1,
			},
		)


def get_fields():
	return {
		"Sales Invoice Item": [
			{
				"fieldname": "dosage_info",
				"label": "Dosage Information",
				"fieldtype": "Small Text",
				"insert_after": "item_name",
				"red_only": 1,
				"bold": 1,
			},
		],
	}

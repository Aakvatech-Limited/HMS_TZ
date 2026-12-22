import frappe

from hms_tz.patches.custom_fields.create_custom_fields import create_fields_from_json, load_json


def execute():
	"""Copy the old patient_actual_name of Sales Orders into patient_name and hide the old field."""
	# patient_name is otherwise created after patches, in after_migrate
	create_fields_from_json(load_json("71_sales_order.json"))
	frappe.clear_cache()

	meta = frappe.get_meta("Sales Order")
	if meta.get_field("patient_actual_name"):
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

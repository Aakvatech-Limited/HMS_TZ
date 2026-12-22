import frappe
import frappe.query_builder

from hms_tz.patches.custom_fields.create_custom_fields import create_fields_from_json, load_json

OBSOLETE_FIELDS = {
	"Appointment Type": ["follow_up_item", "has_no_consultation_charges"],
}


def execute():
	"""Carry the old no-consultation-charge flag over to the insurance flag, then drop the obsolete fields."""
	# the new fields are otherwise created after patches, in after_migrate
	create_fields_from_json(load_json("01_appointment_type.json"))
	frappe.reload_doc("healthcare", "doctype", "appointment_type", force=True)

	update_has_cons_value()
	remove_obsolete_fields()


def update_has_cons_value():
	# Guard: on fresh installs, the old custom field may not exist
	if not frappe.db.has_column("Appointment Type", "has_no_consultation_charges"):
		return

	app_type = frappe.query_builder.DocType("Appointment Type")
	(
		frappe.qb.update(app_type)
		.set(app_type.has_no_consultation_charges_for_insurance, 1)
		.where(app_type.has_no_consultation_charges == 1)
	).run()


def remove_obsolete_fields():
	for doctype, fieldnames in OBSOLETE_FIELDS.items():
		for fieldname in fieldnames:
			custom_field = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": fieldname})
			if custom_field:
				frappe.delete_doc("Custom Field", custom_field)

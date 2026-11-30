import frappe

from hms_tz.patches.custom_fields.create_custom_fields import create_fields_from_json, load_json


def execute():
	"""Turn on Enable Signature Pointer on existing sites; the field default only covers new ones."""
	# the field is otherwise created after patches, in after_migrate
	create_fields_from_json(load_json("30_healthcare_settings.json"))
	frappe.db.set_single_value("Healthcare Settings", "enable_signature_pointer", 1, update_modified=False)

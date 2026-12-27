"""Which records were created from a starter row under a name of the user's own."""

import frappe

from hms_tz.hms_tz.setup_records.catalogue_entries import CONSULTATION

# Custom field of Item that holds "<service>:<starter name>"; every service has an Item.
FIELD = "hms_tz_starter_row"


def mark_renamed(doctype, name, key):
	item = name if doctype == CONSULTATION else frappe.db.get_value(doctype, name, "item")
	if item:
		frappe.db.set_value("Item", item, FIELD, f"{doctype}:{key}")


def get_renamed(doctype):
	"""{starter name: record name} of the services created under another name."""
	items = frappe.get_all(
		"Item", filters={FIELD: ["like", f"{doctype}:%"]}, fields=["name", f"{FIELD} as marker"]
	)
	keys = {item.name: item.marker.split(":", 1)[1] for item in items}
	if doctype == CONSULTATION:
		return {key: name for name, key in keys.items()}
	records = frappe.get_all(doctype, filters={"item": ["in", list(keys) or [""]]}, fields=["name", "item"])
	return {keys[record.item]: record.name for record in records if record.item}

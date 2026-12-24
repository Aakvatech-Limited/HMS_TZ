import os

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.patches.custom_fields import create_custom_fields


class TestItemCustomFields(FrappeTestCase):
	def test_every_value_copied_from_item_has_a_field_on_item(self):
		"""A copied value without its Item field breaks every save of the row, such as a delivery note."""
		fields = [field for file in get_field_files() for field in create_custom_fields.load_json(file)]
		defined = {field["fieldname"] for field in fields if field["dt"] == "Item"}
		defined.update(frappe.get_all("DocField", filters={"parent": "Item"}, pluck="fieldname"))
		copied = {
			field["fetch_from"].split(".")[1]
			for field in fields
			if (field.get("fetch_from") or "").startswith("item_code.")
		}
		self.assertEqual(copied - defined - {"name"}, set())


def get_field_files():
	folder = frappe.get_app_path("hms_tz", "patches", "custom_fields", "custom_fields_json")
	return sorted(file for file in os.listdir(folder) if file.endswith(".json"))

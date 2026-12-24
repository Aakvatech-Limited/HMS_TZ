from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.nhif.api import healthcare_utils

UNIT = "_Test Unit Without Warehouse"


def get_item_values(is_stock):
	def get_cached_value(doctype, name, fieldname, *args, **kwargs):
		if doctype == "Healthcare Service Unit":
			return None
		if doctype == "Medication":
			return "_Test Warehouse Item"
		return [is_stock, 0] if isinstance(fieldname, list) else is_stock

	return patch.object(healthcare_utils.frappe, "get_cached_value", get_cached_value)


class TestServiceUnitWarehouse(FrappeTestCase):
	def test_a_non_stock_item_needs_no_warehouse(self):
		with get_item_values(is_stock=0):
			self.assertIsNone(healthcare_utils.get_warehouse_from_service_unit(UNIT, "_Test Warehouse Item"))
			self.assertTrue(
				healthcare_utils.validate_stock_item(
					"_Test Drug", 1, "_Test Company", 1, healthcare_service_unit=UNIT, method="throw"
				)
			)

	def test_a_stock_item_needs_a_warehouse(self):
		with (
			get_item_values(is_stock=1),
			self.assertRaisesRegex(frappe.ValidationError, "Warehouse is missing"),
		):
			healthcare_utils.get_warehouse_from_service_unit(UNIT, "_Test Warehouse Item")

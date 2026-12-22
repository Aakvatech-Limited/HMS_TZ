from unittest.mock import patch

from frappe.tests.utils import FrappeTestCase

from hms_tz.api.setup import get_default_company

PERMISSIONS = "hms_tz.api.setup.get_user_permissions"
DEFAULT = "frappe.defaults.get_user_default"


def permission(company):
	return {"doc": company, "applicable_for": None}


class TestSetupDefaultCompany(FrappeTestCase):
	def test_uses_the_default_company(self):
		with patch(PERMISSIONS, return_value={}), patch("frappe.get_all", return_value=["A", "B"]):
			with patch(DEFAULT, return_value="B"):
				self.assertEqual(get_default_company(), "B")

	def test_uses_the_only_permitted_company(self):
		with patch(PERMISSIONS, return_value={"Company": [permission("A")]}):
			with patch(DEFAULT, return_value=None):
				self.assertEqual(get_default_company(), "A")

	def test_ignores_a_default_the_user_may_not_use(self):
		with patch(PERMISSIONS, return_value={"Company": [permission("A")]}):
			with patch(DEFAULT, return_value="B"):
				self.assertEqual(get_default_company(), "A")

	def test_leaves_the_choice_with_several_companies_and_no_default(self):
		with patch(PERMISSIONS, return_value={}), patch("frappe.get_all", return_value=["A", "B"]):
			with patch(DEFAULT, return_value=None):
				self.assertIsNone(get_default_company())

from unittest.mock import patch

from frappe.tests.utils import FrappeTestCase

from hms_tz.api.setup import get_desk_route


class TestSetupDeskRoute(FrappeTestCase):
	def test_goes_to_polyclinic_when_installed(self):
		with patch("frappe.get_installed_apps", return_value=["frappe", "hms_tz", "polyclinic_tz"]):
			self.assertEqual(get_desk_route(), "/desk/polyclinic")

	def test_goes_to_hms_tz_without_polyclinic(self):
		with patch("frappe.get_installed_apps", return_value=["frappe", "hms_tz"]):
			self.assertEqual(get_desk_route(), "/desk/patient-appointment")

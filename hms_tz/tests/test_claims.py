from base64 import b64encode
from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from PIL import Image, ImageDraw

from hms_tz.api import claims
from hms_tz.signatures import resolve_signature


def get_claimable_appointment(insurer):
	"""An appointment the claim form accepts and whose claim builds with items, or None."""
	appointments = frappe.get_all(
		"Patient Appointment",
		filters=claims.get_appointment_filters(insurer),
		order_by="appointment_date desc",
		pluck="name",
		limit=20,
	)
	for appointment in appointments:
		try:
			if claims.get_claim_preview(insurer, appointment)["items"]:
				return appointment
		except frappe.ValidationError:
			continue


class TestClaims(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_unknown_insurer_is_rejected(self):
		self.assertRaises(frappe.ValidationError, claims.get_appointment_filters, "AAR")

	def test_filters_match_the_claim_forms(self):
		self.assertEqual(
			claims.get_appointment_filters("NHIF"),
			{
				"nhif_patient_claim": ["in", ["", "None"]],
				"insurance_company": ["like", "NHIF%"],
				"insurance_subscription": ["not in", ["", "None"]],
			},
		)
		self.assertEqual(
			claims.get_appointment_filters("Jubilee")["insurance_company"], ["like", "%Jubilee%"]
		)

	def test_appointment_of_another_insurer_is_rejected(self):
		appointment = frappe.db.get_value(
			"Patient Appointment", {"insurance_company": ["like", "NHIF%"]}, "name"
		)
		if not appointment:
			self.skipTest("No NHIF appointment on this site")
		self.assertRaises(frappe.ValidationError, claims.get_claim, "Jubilee", appointment)

	def test_preview_leaves_no_claim(self):
		for insurer, config in claims.INSURERS.items():
			appointment = get_claimable_appointment(insurer)
			if not appointment:
				continue
			count = frappe.db.count(config["doctype"])
			preview = claims.get_claim_preview(insurer, appointment)
			self.assertTrue(preview["items"])
			self.assertEqual(
				preview["total_amount"], sum(item["amount_claimed"] for item in preview["items"])
			)
			self.assertEqual(frappe.db.count(config["doctype"]), count)
			self.assertFalse(frappe.db.get_value("Patient Appointment", appointment, config["link_field"]))

	def test_jubilee_claim_needs_drawn_signature(self):
		self.assertRaises(
			frappe.ValidationError,
			claims.create_claim,
			"Jubilee",
			get_claimable_appointment("Jubilee") or "",
			signature_method="fingerprint",
		)

	def test_claim_insurers_follow_create_permission(self):
		self.assertEqual(claims.get_claim_insurers(), ["NHIF", "Jubilee"])
		frappe.set_user("Guest")
		try:
			self.assertEqual(claims.get_claim_insurers(), [])
		finally:
			frappe.set_user("Administrator")

	def test_claim_gets_the_appointment_values(self):
		appointment = get_claimable_appointment("NHIF")
		if not appointment:
			self.skipTest("No claimable NHIF appointment on this site")
		claim = claims.get_claim("NHIF", appointment)
		self.assertEqual(
			(claim.authorization_no, claim.cardno),
			frappe.db.get_value(
				"Patient Appointment", appointment, ["authorization_number", "coverage_plan_card_number"]
			),
		)
		self.assertTrue(claim.patient_name)

	def test_search_returns_only_claimable_appointments(self):
		appointment = get_claimable_appointment("NHIF")
		if not appointment:
			self.skipTest("No claimable NHIF appointment on this site")
		card = frappe.db.get_value("Patient Appointment", appointment, "coverage_plan_card_number")
		rows = claims.search_claim_appointments({"insurer": "NHIF"}, txt=appointment)
		self.assertEqual([row.value for row in rows], [appointment])
		self.assertEqual(rows[0].coverage_plan_card_number, card)
		self.assertFalse(claims.search_claim_appointments({"insurer": "Jubilee"}, txt=appointment))

	def test_dot_signature_is_rejected(self):
		appointment = get_claimable_appointment("NHIF")
		if not appointment:
			self.skipTest("No claimable NHIF appointment on this site")
		image = Image.new("RGBA", (500, 200))
		ImageDraw.Draw(image).ellipse((250, 100, 254, 104), fill="black")
		buffer = BytesIO()
		image.save(buffer, "PNG")
		dot = "data:image/png;base64," + b64encode(buffer.getvalue()).decode()
		count = frappe.db.count("NHIF Patient Claim")
		self.assertRaises(frappe.ValidationError, claims.create_claim, "NHIF", appointment, signature=dot)
		self.assertEqual(frappe.db.count("NHIF Patient Claim"), count)

	def test_nhif_claim_is_kept_when_signing_fails(self):
		appointment = get_claimable_appointment("NHIF")
		signature = frappe.db.get_value(
			"Jubilee Patient Claim", {"patient_signature": ["is", "set"]}, "patient_signature"
		)
		if not appointment or not signature:
			self.skipTest("No claimable NHIF appointment or stored signature on this site")
		with patch.object(claims, "sign_folio", side_effect=frappe.AuthenticationError):
			result = claims.create_claim("NHIF", appointment, signature=resolve_signature(signature))
		self.assertFalse(result["signed"])
		self.assertTrue(frappe.db.get_value("NHIF Patient Claim", result["claim"], "patient_signature"))

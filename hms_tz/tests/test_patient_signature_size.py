# Copyright (c) 2026, Aakvatech and Contributors
# See license.txt
from base64 import b64encode
from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from PIL import Image, ImageDraw

from hms_tz import signatures
from hms_tz.signatures import is_too_small, validate_changed_signature, validate_drawn_signature

PEN = (54, 65, 76, 255)
BASELINE = (121, 121, 121, 255)


def draw(stroke=None, pen=PEN):
	"""A pad image like the Signature control's: the grey baseline plus an optional pen stroke."""
	image = Image.new("RGBA", (425, 300), (0, 0, 0, 0))
	pad = ImageDraw.Draw(image)
	pad.line([(88, 240), (337, 240)], fill=BASELINE, width=4)
	if stroke:
		pad.line(stroke, fill=pen, width=4)
	buffer = BytesIO()
	image.save(buffer, format="PNG")
	return f"data:image/png;base64,{b64encode(buffer.getvalue()).decode()}"


SIGNED = draw([(90, 200), (150, 120), (220, 210), (320, 130)])
DOT = draw([(200, 238), (202, 238)])
BLANK = draw()


class TestPatientSignatureSize(FrappeTestCase):
	def test_signature_is_accepted(self):
		self.assertFalse(is_too_small(SIGNED))

	def test_dot_and_blank_pad_are_rejected(self):
		self.assertTrue(is_too_small(DOT))
		self.assertTrue(is_too_small(BLANK))

	def test_single_letter_is_accepted(self):
		letters = {
			"A": [(200, 215), (215, 180), (230, 215), (222, 198), (208, 198)],
			"E": [(230, 180), (205, 180), (205, 197), (225, 197), (205, 197), (205, 215), (230, 215)],
			"Z": [(205, 180), (230, 180), (205, 215), (230, 215)],
		}
		for letter, stroke in letters.items():
			with self.subTest(letter=letter):
				self.assertFalse(is_too_small(draw(stroke)))

	def test_grey_pen_is_counted(self):
		letter_z = [(205, 180), (230, 180), (205, 215), (230, 215)]
		self.assertFalse(is_too_small(draw(letter_z, pen=BASELINE)))
		self.assertTrue(is_too_small(draw([(200, 238), (202, 238)], pen=BASELINE)))

	def test_short_stroke_is_rejected(self):
		self.assertTrue(is_too_small(draw([(200, 100), (210, 100)])))

	def test_fingerprint_text_is_not_checked(self):
		self.assertFalse(is_too_small("data:text/plain;base64,QUJD"))

	def test_dot_throws(self):
		self.assertRaisesRegex(frappe.ValidationError, "too small", validate_drawn_signature, DOT)

	def test_new_dot_on_claim_throws(self):
		claim = frappe.new_doc("NHIF Patient Claim")
		claim.patient_signature = DOT
		self.assertRaises(frappe.ValidationError, validate_changed_signature, claim, "patient_signature")

	def test_saved_signature_is_not_checked_again(self):
		claim = frappe.new_doc("NHIF Patient Claim")
		claim.patient_signature = DOT
		claim._doc_before_save = frappe._dict(patient_signature=DOT)
		with patch.object(signatures, "validate_drawn_signature") as validate:
			validate_changed_signature(claim, "patient_signature")
		validate.assert_not_called()

	def test_claim_validate_checks_signature(self):
		claim = frappe.new_doc("Jubilee Patient Claim")
		claim.patient_signature = DOT
		with patch.object(type(claim), "validate_appointment_info", new=lambda self: None):
			self.assertRaisesRegex(frappe.ValidationError, "too small", claim.run_method, "validate")

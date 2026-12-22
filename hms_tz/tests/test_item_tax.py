from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api.item_tax import (
	EXEMPT_VFD_TAXCODE,
	apply_item_tax_template,
	get_default_item_tax_template,
	get_exempt_item_tax_template,
	get_required_exempt_item_tax_template,
)
from hms_tz.api.make_payments import set_default_item_tax_template
from hms_tz.tests.utils import insert


class TestItemTax(FrappeTestCase):
	def setUp(self):
		self.company = frappe.db.get_value("Company", {}, "name")
		frappe.db.set_value("Item Tax Template", {"vfd_taxcode": EXEMPT_VFD_TAXCODE}, "disabled", 1)

	def tearDown(self):
		frappe.db.rollback()

	def make_template(self, vfd_taxcode):
		insert(
			"Item Tax Template",
			f"_Test {vfd_taxcode}",
			title=f"_Test {vfd_taxcode}",
			company=self.company,
			vfd_taxcode=vfd_taxcode,
		)
		return f"_Test {vfd_taxcode}"

	def test_finds_the_exempt_template_of_the_company(self):
		self.make_template("1- Standard Rate (18%)")
		exempt = self.make_template(EXEMPT_VFD_TAXCODE)

		self.assertEqual(get_exempt_item_tax_template(self.company), exempt)
		self.assertEqual(get_default_item_tax_template(self.company), exempt)

	def test_missing_template_tells_the_receptionist_to_inform_it(self):
		self.make_template("1- Standard Rate (18%)")

		self.assertIsNone(get_exempt_item_tax_template(self.company))
		self.assertRaisesRegex(
			frappe.ValidationError,
			"inform IT",
			get_required_exempt_item_tax_template,
			self.company,
		)

	def test_new_draft_invoice_gets_the_exempt_template(self):
		exempt = self.make_template(EXEMPT_VFD_TAXCODE)
		invoice = MagicMock(company=self.company)

		with (
			patch("hms_tz.api.make_payments.frappe.get_doc", return_value=invoice),
			patch("hms_tz.api.make_payments.apply_item_tax_template") as apply,
			patch("hms_tz.api.make_payments.add_item_taxes"),
		):
			set_default_item_tax_template("ACC-SINV-TEST")

		apply.assert_called_once_with(invoice, exempt)
		invoice.save.assert_called_once()

	def test_new_draft_invoice_is_left_alone_without_the_exempt_template(self):
		invoice = MagicMock(company=self.company)

		with patch("hms_tz.api.make_payments.frappe.get_doc", return_value=invoice):
			set_default_item_tax_template("ACC-SINV-TEST")

		invoice.save.assert_not_called()

	def test_apply_sets_the_template_and_its_rates_on_every_row(self):
		template = self.make_template(EXEMPT_VFD_TAXCODE)
		rows = [SimpleNamespace(), SimpleNamespace()]
		doc = SimpleNamespace(company=self.company, items=rows)

		apply_item_tax_template(doc, template)

		for row in rows:
			self.assertEqual(row.item_tax_template, template)
			self.assertEqual(row.item_tax_rate, "{}")

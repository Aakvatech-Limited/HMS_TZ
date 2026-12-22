import frappe
from erpnext.controllers.accounts_controller import add_taxes_from_tax_template
from erpnext.stock.get_item_details import _get_item_tax_map
from frappe import _

EXEMPT_VFD_TAXCODE = "5- Exempt"


def get_exempt_item_tax_template(company):
	"""The company's enabled Item Tax Template with VFD tax code "5- Exempt", or None."""
	if not frappe.get_meta("Item Tax Template").has_field("vfd_taxcode"):
		return None
	return frappe.db.get_value(
		"Item Tax Template",
		{"company": company, "vfd_taxcode": EXEMPT_VFD_TAXCODE, "disabled": 0},
		"name",
	)


def get_required_exempt_item_tax_template(company):
	"""As get_exempt_item_tax_template, but tells the receptionist to ask IT when it is missing."""
	template = get_exempt_item_tax_template(company)
	if not template:
		frappe.throw(
			_(
				"No enabled Item Tax Template with VFD tax code {0} exists for company {1}. Please inform IT to create it."
			).format(frappe.bold(EXEMPT_VFD_TAXCODE), frappe.bold(company)),
			title=_("Missing Item Tax Template"),
		)
	return template


@frappe.whitelist(methods=["GET"])
def get_default_item_tax_template(company: str) -> str | None:
	"""Default for the Item Tax Template fields of the reception dialogs."""
	frappe.has_permission("Item Tax Template", "read", throw=True)
	return get_exempt_item_tax_template(company)


def apply_item_tax_template(doc, item_tax_template):
	"""Set the template and its tax rates on every row, replacing each item's own template."""
	# The document is left out so only the template's rates are taken, as on version 15.
	item_tax_rate = _get_item_tax_map(
		doc={"company": doc.company}, tax_template=item_tax_template, as_json=True
	)
	for row in doc.items:
		row.item_tax_template = item_tax_template
		row.item_tax_rate = item_tax_rate


def add_item_taxes(doc):
	"""Add the tax rows the items' templates name, as the form does; VFD refuses an invoice without them."""
	for row in doc.items:
		add_taxes_from_tax_template(row, doc, db_insert=False)

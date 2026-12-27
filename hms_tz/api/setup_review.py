import frappe
from frappe.utils import cint

from hms_tz.hms_tz.setup_review.review import get_review
from hms_tz.hms_tz.setup_review.review_import import ReviewImport


def validate_read(company):
	setting = frappe.db.get_value("HMS TZ Setting", {"company": company})
	frappe.has_permission("HMS TZ Setting", "read", doc=setting, throw=True)


@frappe.whitelist()
def get_creation_review(company: str, service: str, created: str | None = None):
	"""The rows the service would create for the company, from NHIF items or the starter catalogue.

	created "Yes" or "No" lists only the rows that are, or are not, already created.
	"""
	validate_read(company)
	return get_review(company, service).get_review(created)


@frappe.whitelist(methods=["POST"])
def create_services(company: str, service: str, keys: str | list, edits: str | dict | None = None):
	"""Queue the creation of the chosen rows; return {key: problem} for the rows that stop it."""
	review = get_review(company, service)
	return review.queue_creation(frappe.parse_json(keys), frappe.parse_json(edits))


@frappe.whitelist()
def download_import_template(
	company: str, service: str, with_samples: str | int = 0, file_type: str = "Excel"
):
	"""Import template of the service, with column titles only or with a few sample rows."""
	validate_read(company)
	ReviewImport(company, service).download(cint(with_samples), file_type)


@frappe.whitelist(methods=["POST"])
def import_services(company: str, service: str, file_url: str):
	"""Queue the creation of the company's services from a filled import template."""
	ReviewImport(company, service).queue_import(file_url)
	return {}

import frappe

from hms_tz.api.setup_records import get_code_screen
from hms_tz.hms_tz.setup_screens.insurer_code_file import InsurerCodeFile


def get_code_file(company, permission):
	return InsurerCodeFile(get_code_screen(company, permission))


@frappe.whitelist(methods=["GET"])
def download_codes(company: str):
	"""Excel file of the insurer codes of all the company's services."""
	get_code_file(company, "read").download()


@frappe.whitelist(methods=["POST"])
def import_codes(company: str, file_url: str):
	"""Set the codes filled in the file; return how many services changed and the refused rows."""
	return get_code_file(company, "write").import_file(file_url)


@frappe.whitelist(methods=["POST"])
def save_codes(company: str, rows: str | dict):
	"""Set the edited codes, {item: {nhif_code, jubilee_code}}; return the saved items and the refused ones."""
	return get_code_screen(company, "write").save_rows(frappe.parse_json(rows))

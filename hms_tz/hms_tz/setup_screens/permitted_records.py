import frappe

from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords


class PermittedRecords(CompanyRecords):
	"""Setup screen of a DocType that controls access, giving a user no more than the desk does.

	Only a user who may create and change the DocType can open the screen, on every route.
	"""

	company_field = None

	def __init__(self, company):
		for permission in ("create", "write"):
			frappe.has_permission(self.doctype, permission, throw=True)
		super().__init__(company)

	def query_records(self, **query):
		return frappe.get_list(self.doctype, **query)

	def save_record(self, values, name=None):
		if name:
			frappe.get_doc(self.doctype, name).check_permission("write")
		return super().save_record(values, name)

	def download_template(self, samples="0", file_type="Excel"):
		frappe.permissions.can_export(self.doctype, raise_exception=True)
		super().download_template(samples, file_type)

	def import_file(self, file_url):
		frappe.permissions.can_import(self.doctype, raise_exception=True)
		# The importer reads any file of the site, so the caller must be allowed to read this one.
		frappe.get_doc("File", {"file_url": file_url}).check_permission("read")
		return super().import_file(file_url)

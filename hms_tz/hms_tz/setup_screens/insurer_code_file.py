import frappe
from frappe import _
from frappe.utils import cstr
from frappe.utils.xlsxutils import build_xlsx_response, read_xlsx_file_from_attached_file

from hms_tz.hms_tz.setup_review.review_import import validate_file

# Columns that name the service of a row.
SERVICE_HEADERS = ("Service type", "Service")
# Insurer key -> column of its code; the only values an import saves.
CODE_HEADERS = {"nhif_code": "NHIF code", "jubilee_code": "Jubilee code"}
NAME_HEADER = "Jubilee item name"
HEADERS = [*SERVICE_HEADERS, *CODE_HEADERS.values(), NAME_HEADER]


class InsurerCodeFile:
	"""The Excel file of the insurer codes of every service of a company, to fill and import back."""

	def __init__(self, screen):
		self.screen = screen

	def download(self):
		rows = [
			[
				record["service_type"],
				record["service"],
				record.get("nhif_code") or "",
				record.get("jubilee_code") or "",
				self.get_item_name(record),
			]
			for record in self.screen.get_all_records()
		]
		build_xlsx_response([HEADERS, *rows], "Insurer codes")

	def get_item_name(self, record):
		"""The name of the linked Jubilee item, else of the item proposed for the service."""
		if "jubilee_code" not in self.screen.insurers:
			return ""
		if record["jubilee_code"]:
			return record["jubilee_item"] or ""
		match = self.screen.get_match(record)
		return _("Suggested: {0}").format(match["jubilee_item"]) if match else ""

	def import_file(self, file_url):
		"""Set the filled codes of each row; a blank cell keeps the code, a refused row is reported."""
		self.screen.unlocked_setting  # noqa: B018 - refuses before anything is changed
		rows = self.get_rows(file_url)
		services = self.screen.get_offered_services()
		items = {(row["service_type"], row["service"]): item for item, row in services.items()}
		codes = self.screen.get_codes(list(services))
		result = {"updated": 0, "errors": {}}
		for number, row in rows:
			service = (row.get("Service type", ""), row.get("Service", ""))
			item = items.get(service)
			values = {
				key: row[header]
				for key, header in CODE_HEADERS.items()
				if row.get(header) and row[header] != get_text(codes.get(item, {}).get(key))
			}
			if not values:
				continue
			if not item:
				error = _("{0} {1} is not a service of {2}.").format(*service, self.screen.company)
			else:
				error = self.screen.try_set_codes(services, item, values)
			if error:
				result["errors"][str(number)] = error
			else:
				codes.setdefault(item, {}).update(values)
				result["updated"] += 1
		if result["updated"]:
			self.screen.tick_step()
		return result

	def get_rows(self, file_url):
		"""(file row number, {header: text}) of the rows below the header row."""
		validate_file(file_url)
		if not file_url.lower().endswith(".xlsx"):
			frappe.throw(_("Upload an Excel (.xlsx) file."))
		rows = read_xlsx_file_from_attached_file(file_url=file_url, read_only=True)
		titles = [get_text(cell) for cell in rows[0]] if rows else []
		missing = [header for header in (*SERVICE_HEADERS, *CODE_HEADERS.values()) if header not in titles]
		if missing:
			frappe.throw(_("The file lacks the columns {0}.").format(", ".join(missing)))
		return [
			(number, {title: get_text(cell) for title, cell in zip(titles, row, strict=False)})
			for number, row in enumerate(rows[1:], start=2)
		]


def get_text(cell):
	"""A cell as text; a code typed as a number is read without a decimal point."""
	if isinstance(cell, float) and cell.is_integer():
		cell = int(cell)
	return cstr(cell).strip()

from functools import cached_property

from hms_tz.hms_tz.setup_records.creator import SERVICE_GROUPS, load_templates

NAME_FIELDS = {doctype: name_field for doctype, name_field, _flag in SERVICE_GROUPS}


class CatalogueEntries:
	"""The starter file rows of the services, which hold their NHIF code and Jubilee item name."""

	@cached_property
	def rows(self):
		"""{DocType: {lower-case name: row}}, filled as the DocTypes are asked for."""
		return {}

	def get_rows(self, doctype):
		if doctype not in self.rows:
			name_field = NAME_FIELDS[doctype]
			self.rows[doctype] = {row[name_field].strip().lower(): row for row in load_templates(doctype)}
		return self.rows[doctype]

	def find(self, doctype, name, nhif_code=None):
		"""The row of the service by NHIF code, then by name; None when rows share the code and none the name."""
		rows = self.get_rows(doctype)
		by_name = rows.get(name.strip().lower())
		same_code = [row for row in rows.values() if nhif_code and row.get("nhif_code") == nhif_code]
		if not same_code or by_name in same_code:
			return by_name
		return same_code[0] if len(same_code) == 1 else None

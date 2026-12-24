import os
from functools import cached_property

import frappe

from hms_tz.hms_tz.setup_records.standard_records import DATA_DIR

# Service groups in creation order: (DocType, name field, Setup Status check of the facility offering it).
SERVICE_GROUPS = (
	("Lab Test Template", "lab_test_code", "offers_lab_tests"),
	("Radiology Examination Template", "procedure_name", "offers_radiology"),
	("Clinical Procedure Template", "template", "offers_procedures"),
	("Therapy Type", "therapy_type", "offers_therapies"),
	("Medication", "medication_name", "offers_medications"),
)
# Consultations are Items without a template; every facility has them.
CONSULTATION = "Consultation"
DATA_FILES = {
	CONSULTATION: "consultation.json",
	"Lab Test Template": "lab.json",
	"Radiology Examination Template": "radiology.json",
	"Clinical Procedure Template": "procedure.json",
	"Medication": "medication.json",
	"Therapy Type": "therapy.json",
}
NAME_FIELDS = {
	CONSULTATION: "item_name",
	**{doctype: name_field for doctype, name_field, _flag in SERVICE_GROUPS},
}


def load_templates(doctype):
	return frappe.get_file_json(os.path.join(DATA_DIR, DATA_FILES[doctype]))


class CatalogueEntries:
	"""The starter file rows of the services, which hold their details, NHIF code and Jubilee item name."""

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

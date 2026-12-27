import frappe

from hms_tz.hms_tz.setup_records.catalogue_entries import load_templates
from hms_tz.hms_tz.setup_records.creator import StarterCatalogue
from hms_tz.hms_tz.setup_records.renamed_rows import get_renamed, mark_renamed
from hms_tz.hms_tz.setup_review.review import CreationReview


class CatalogueReview(CreationReview):
	"""The starter catalogue rows of a service, keyed by their name."""

	source = "Starter catalogue"

	def get_rows(self):
		catalogue = StarterCatalogue(self.company)
		taken = catalogue.get_taken(self.service)
		components = catalogue.get_components(self.service)
		renamed = get_renamed(self.service)
		held = self.get_held_values({key: [renamed.get(key, key)] for key in taken})
		return [
			{
				"needs": components.get(row[self.name_field], ([], []))[0],
				"missing": components.get(row[self.name_field], ([], []))[1],
				"key": row[self.name_field],
				"name": renamed.get(row[self.name_field]) or row.get("lab_test_name") or row[self.name_field],
				**self.get_column_values(row, held.get(row[self.name_field])),
				"nhif_code": row.get("nhif_code"),
				"exists": row[self.name_field] in taken,
				"grouped": catalogue.is_grouped_test(row),
			}
			for row in load_templates(self.service)
		]

	def get_column_values(self, row, held):
		"""The values the row's template holds once created, else what the starter row gives, blank if nothing."""
		values = held or row
		return {column: values.get(field) for column, field in self.columns.items()}

	def get_row_errors(self, chosen, edits, rows):
		"""A test brought in by a grouped test needs its values too."""
		errors = super().get_row_errors(chosen, edits, rows)
		for key, row in chosen.items():
			for need in row["needs"]:
				error = None if need in chosen else self.get_record_error(rows[need])
				if error and key not in errors:
					errors[key] = f"{rows[need]['name']}: {error}"
		return errors

	def record_import(self, name, record, code):
		"""Tie the starter row of the code to the record, so that it is not offered again.

		A code that several rows share does not say which one the record is, so none is tied.
		"""
		matches = [row for row in load_templates(self.service) if code and row.get("nhif_code") == code]
		if len(matches) != 1:
			return
		key = matches[0][self.name_field]
		if frappe.db.exists(self.record_doctype, key) or key in get_renamed(self.service):
			return
		mark_renamed(self.service, record, key)

	def create(self, keys, edits=None):
		catalogue = StarterCatalogue(self.company)
		result = catalogue.create(self.service, keys, edits)
		self.jubilee_count = catalogue.jubilee_count
		return result

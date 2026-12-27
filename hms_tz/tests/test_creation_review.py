from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.api.setup import get_setup_navigation
from hms_tz.api.setup_review import create_services, get_creation_review, import_services
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_knowledge import get_knowledge
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import (
	NHIFTemplateCreator,
	clean_error,
	create_service_item,
)
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_mapping import classify_new_nhif_items
from hms_tz.hms_tz.doctype.setup_action_run.setup_action_run import run_action_job
from hms_tz.hms_tz.setup_records.service_units import get_unit_error, set_template_unit
from hms_tz.hms_tz.setup_review.review import create_selected, get_review
from hms_tz.hms_tz.setup_review.review_import import CODE_HEADER, UNIT_HEADER, ReviewImport
from hms_tz.tests.setup_template_helpers import (
	COMPANY,
	OTHER_COMPANY,
	column,
	delete_items,
	delete_templates,
	get_service_unit,
	prepare_company,
	upload_csv,
)
from hms_tz.tests.test_nhif_templates import add_nhif_item, delete_nhif_test_data, prepare_nhif_company

PROCEDURE = "Clinical Procedure Template"
LAB = "Lab Test Template"
SINGLE = "_Review Sodium"
GROUP = "_Review Electrolytes"
BROKEN_GROUP = "_Review Broken Panel"
OWN_LAB = "_Review Own Haemogram"
SECOND = "_Review Second Dressing"
OWN_SINGLE = "_Review Own Sodium"
OWN_GROUP = "_Review Own Electrolytes"
RADIOLOGY = "Radiology Examination Template"
CONSULTATION = "Consultation"
CUSTOMER = "_Test Customer"
UNIT_NAME = "_Review Room"
HELD = "_Review Held Scan"
DRESSING = "_Review Wound Dressing"
OWN_CONSULTATION = "_Review Daktari Bingwa"
SUGGESTED = "_Review Suturing"
ROW = {"template": SUGGESTED, "item_group": "Laboratory", "nhif_code": "T-SUTURE"}
LAB_ROWS = [
	{"lab_test_code": name, "lab_test_name": name, "lab_test_group": "Laboratory", **values}
	for name, values in (
		(SINGLE, {"nhif_code": "T-SUTURE"}),
		(GROUP, {"lab_test_template_type": "Grouped", "lab_test_groups": [{"lab_test_template": SINGLE}]}),
		(
			BROKEN_GROUP,
			{"lab_test_template_type": "Grouped", "lab_test_groups": [{"lab_test_template": "_Review None"}]},
		),
	)
]
VISIT = "_Review General Practitioner Consultation"
ROWS = {
	PROCEDURE: [ROW],
	LAB: LAB_ROWS,
	CONSULTATION: [{"item_name": VISIT, "nhif_code": "T-VISIT"}],
}


def create_message(company, service, keys, edits=None):
	return frappe.parse_json(create_selected(company, service, keys, edits))["message"]


def import_now(company, service, url):
	return ReviewImport(company, service).import_file(url)


def load_rows(doctype):
	return ROWS.get(doctype, [])


class TestCreationReview(FrappeTestCase):
	def setUp(self):
		prepare_company()
		self.setting = frappe.db.get_value("HMS TZ Setting", {"company": COMPANY})
		frappe.db.set_value(
			"HMS TZ Setting", self.setting, {"enable_nhif_api": 0, "nhif_customer_name": CUSTOMER}
		)
		prepare_visit_type()
		self.unit = get_service_unit(COMPANY, UNIT_NAME)
		self.foreign_unit = get_service_unit(OTHER_COMPANY, UNIT_NAME)
		for target in (
			"setup_records.creator",
			"setup_review.catalogue_review",
			"setup_review.review_import",
		):
			patcher = patch(f"hms_tz.hms_tz.{target}.load_templates", load_rows)
			patcher.start()
			self.addCleanup(patcher.stop)
		self.addCleanup(self.delete_test_records)

	def delete_test_records(self):
		delete_templates(PROCEDURE, [DRESSING, SUGGESTED, SECOND], [DRESSING, SUGGESTED, SECOND])
		labs = [GROUP, OWN_GROUP, BROKEN_GROUP, SINGLE, OWN_SINGLE, OWN_LAB]
		delete_templates(LAB, labs, labs)
		delete_items([OWN_CONSULTATION, VISIT])

	def get_codes(self, item):
		return frappe.get_all("Item Customer Detail", filters={"parent": item}, pluck="ref_code")

	def test_the_review_lists_the_catalogue_without_creating_anything(self):
		review = get_creation_review(COMPANY, PROCEDURE)
		self.assertEqual(review["source"], "Starter catalogue")
		self.assertEqual([(row["key"], row["exists"]) for row in review["rows"]], [(SUGGESTED, False)])
		self.assertFalse(frappe.db.exists(PROCEDURE, SUGGESTED))

	def get_other_item_group(self):
		return frappe.get_all(
			"Item Group", filters={"is_group": 0, "name": ["!=", "Laboratory"]}, pluck="name", limit=1
		)[0]

	def test_a_renamed_row_keeps_its_source_and_its_group_link(self):
		group = self.get_other_item_group()
		edits = {SINGLE: {"name": OWN_SINGLE, "item_group": group}, GROUP: {"name": OWN_GROUP}}
		self.assertEqual(create_message(COMPANY, LAB, [GROUP, SINGLE], edits), "2 created, 0 failed")
		item = frappe.db.get_value(LAB, OWN_SINGLE, "item")
		self.assertEqual(frappe.db.get_value("Item", item, "item_group"), group)
		self.assertEqual(self.get_codes(item), ["T-SUTURE"])
		self.assertEqual(
			[row.lab_test_template for row in frappe.get_doc(LAB, OWN_GROUP).lab_test_groups], [OWN_SINGLE]
		)
		rows = {row["key"]: row for row in get_creation_review(COMPANY, LAB)["rows"]}
		# The group has no NHIF code, so only the note on its Item says which row it came from.
		self.assertEqual((rows[GROUP]["exists"], rows[GROUP]["name"]), (True, OWN_GROUP))
		self.assertEqual((rows[SINGLE]["name"], rows[SINGLE]["item_group"]), (OWN_SINGLE, group))

	def test_a_bad_edit_is_named_on_its_row_and_nothing_is_queued(self):
		for edits, message in (
			({SINGLE: {"name": " "}}, "Fill in the name"),
			({SINGLE: {"name": BROKEN_GROUP}}, "Another row has this name"),
			({SINGLE: {"name": OWN_SINGLE}, GROUP: {"name": OWN_SINGLE}}, "Two chosen rows"),
			({SINGLE: {"item_group": "_Review No Group"}}, "does not exist"),
		):
			errors = create_services(COMPANY, LAB, [SINGLE, GROUP], edits)
			self.assertIn(message, errors[SINGLE])
		self.assertFalse(frappe.db.exists(LAB, OWN_SINGLE))

	def test_a_row_without_an_item_group_waits_for_one(self):
		rows = [{key: value for key, value in ROW.items() if key != "item_group"}]
		with patch.dict(ROWS, {PROCEDURE: rows}):
			self.assertIsNone(get_creation_review(COMPANY, PROCEDURE)["rows"][0]["item_group"])
			errors = create_services(COMPANY, PROCEDURE, [SUGGESTED])
		self.assertIn("Choose the item group", errors[SUGGESTED])

	def test_a_component_without_an_item_group_holds_back_its_grouped_test(self):
		single = {key: value for key, value in LAB_ROWS[0].items() if key != "lab_test_group"}
		with patch.dict(ROWS, {LAB: [single, *LAB_ROWS[1:]]}):
			errors = create_services(COMPANY, LAB, [GROUP], {GROUP: {"service_unit": self.unit}})
		self.assertIn(f"{SINGLE}: Choose the item group", errors[GROUP])
		self.assertFalse(frappe.db.exists(LAB, GROUP))

	def test_a_renamed_consultation_is_linked_by_its_starter_name(self):
		with patch("hms_tz.hms_tz.setup_records.creator.fill_links") as fill_links:
			create_selected(COMPANY, CONSULTATION, [VISIT], {VISIT: {"name": OWN_CONSULTATION}})
		self.assertEqual(fill_links.call_args[0][0], OWN_CONSULTATION)
		row = get_creation_review(COMPANY, CONSULTATION)["rows"][0]
		self.assertEqual((row["exists"], row["name"]), (True, OWN_CONSULTATION))
		self.assertTrue(get_setup_navigation(COMPANY)["created"][CONSULTATION])

	def test_a_consultation_takes_the_chosen_item_group(self):
		review = get_creation_review(COMPANY, CONSULTATION)
		self.assertIsNone(review["rows"][0]["item_group"])
		self.assertIn("item_group", review["options"])
		self.assertIn("Choose the item group", create_services(COMPANY, CONSULTATION, [VISIT])[VISIT])
		group = self.get_other_item_group()
		create_selected(COMPANY, CONSULTATION, [VISIT], {VISIT: {"item_group": group}})
		self.assertEqual(frappe.db.get_value("Item", VISIT, "item_group"), group)
		self.assertEqual(get_creation_review(COMPANY, CONSULTATION)["rows"][0]["item_group"], group)

	def get_units(self, doctype, name):
		rows = frappe.get_all(
			"Healthcare Company Option",
			filters={"parenttype": doctype, "parent": name},
			fields=["company", "service_unit"],
		)
		return {row.company: row.service_unit for row in rows}

	def test_a_template_waits_for_a_service_unit_of_the_company(self):
		review = get_creation_review(COMPANY, PROCEDURE)
		self.assertIn(self.unit, review["options"]["service_unit"])
		self.assertNotIn(self.foreign_unit, review["options"]["service_unit"])
		self.assertIn("Choose the service unit", create_services(COMPANY, PROCEDURE, [SUGGESTED])[SUGGESTED])
		errors = create_services(
			COMPANY, PROCEDURE, [SUGGESTED], {SUGGESTED: {"service_unit": self.foreign_unit}}
		)
		self.assertIn("is not one of the service units", errors[SUGGESTED])
		self.assertFalse(frappe.db.exists(PROCEDURE, SUGGESTED))

	def test_the_unit_goes_to_the_company_row_and_to_the_tests_of_a_group(self):
		create_selected(COMPANY, LAB, [GROUP], {GROUP: {"service_unit": self.unit}})
		for name in (GROUP, SINGLE):
			self.assertEqual(self.get_units(LAB, name)[COMPANY], self.unit)
		rows = {row["key"]: row for row in get_creation_review(COMPANY, LAB)["rows"]}
		self.assertEqual(rows[SINGLE]["service_unit"], self.unit)

	def test_setting_a_unit_keeps_the_rows_of_other_companies(self):
		create_selected(COMPANY, PROCEDURE, [SUGGESTED], {SUGGESTED: {"service_unit": self.unit}})
		set_template_unit(PROCEDURE, SUGGESTED, OTHER_COMPANY, self.foreign_unit)
		set_template_unit(PROCEDURE, SUGGESTED, COMPANY, self.unit)
		units = self.get_units(PROCEDURE, SUGGESTED)
		self.assertEqual((units[COMPANY], units[OTHER_COMPANY]), (self.unit, self.foreign_unit))

	def test_an_import_row_without_a_service_unit_is_rejected(self):
		rows = ReviewImport(COMPANY, PROCEDURE).get_rows(with_samples=False)
		row = [""] * len(rows[0])
		row[column(rows[0], "Template Name")] = DRESSING
		result = import_now(COMPANY, PROCEDURE, upload_csv([*rows, row], "review_no_unit.csv"))
		self.assertEqual(result["added"], 0)
		self.assertIn("Choose the service unit", result["errors"][0]["message"])

	def test_an_imported_consultation_without_an_item_group_takes_the_default(self):
		rows = ReviewImport(COMPANY, CONSULTATION).get_rows(with_samples=False)
		row = [""] * len(rows[0])
		row[column(rows[0], "Item Name")] = OWN_CONSULTATION
		result = import_now(COMPANY, CONSULTATION, upload_csv([*rows, row], "review_no_group.csv"))
		self.assertEqual(result, {"added": 1, "errors": []})
		default = get_knowledge().get_item_group("Item")
		self.assertEqual(frappe.db.get_value("Item", OWN_CONSULTATION, "item_group"), default)

	def add_jubilee_item(self, code, name, category):
		frappe.get_doc(
			{
				"doctype": "Jubilee Price Package",
				"company": COMPANY,
				"itemcode": code,
				"itemname": f"1:{name}-{category} - ( 700 TZS )",
				"cleanname": name,
			}
		).insert()
		self.addCleanup(frappe.db.delete, "Jubilee Price Package", {"company": COMPANY, "itemcode": code})

	def test_new_services_take_the_jubilee_code_of_the_same_name(self):
		frappe.db.set_value("HMS TZ Setting", self.setting, "jubilee_customer_name", "_Test Customer 1")
		self.add_jubilee_item("T-JUB-LAB", SINGLE, "Lab Fees")
		self.add_jubilee_item("T-JUB-ONE", SUGGESTED, "Procedure Fees")
		self.add_jubilee_item("T-JUB-TWO", SUGGESTED, "Procedure Fees")
		self.assertEqual(create_message(COMPANY, LAB, [SINGLE]), "1 created, 0 failed, 1 with a Jubilee code")
		self.assertIn("T-JUB-LAB", self.get_codes(frappe.db.get_value(LAB, SINGLE, "item")))
		self.assertEqual(create_message(COMPANY, PROCEDURE, [SUGGESTED]), "1 created, 0 failed")

	def test_service_units_are_read_once_for_all_rows(self):
		frappe.local.request_cache.clear()
		with patch.object(frappe, "get_all", wraps=frappe.get_all) as get_all:
			for name in ("first", "second", "third"):
				get_unit_error(COMPANY, name)
		self.assertEqual(get_all.call_count, 1)

	def test_the_list_filters_by_already_created(self):
		create_selected(COMPANY, LAB, [SINGLE])
		keys = {
			created: {row["key"] for row in get_creation_review(COMPANY, LAB, created)["rows"]}
			for created in ("All", "Yes", "No")
		}
		self.assertEqual(keys["Yes"], {SINGLE})
		self.assertEqual(keys["No"], {GROUP, BROKEN_GROUP})
		self.assertEqual(keys["All"], keys["Yes"] | keys["No"])
		for created in ("All", "Yes", "No"):
			review = get_creation_review(COMPANY, LAB, created)
			self.assertEqual((review["existing_count"], review["total_count"]), (1, 3))

	def test_the_preview_adds_no_masters(self):
		with patch("hms_tz.hms_tz.setup_records.creator.create_template_masters") as creator_masters:
			with patch(
				"hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator.create_template_masters"
			) as masters:
				get_creation_review(COMPANY, PROCEDURE)
				ReviewImport(COMPANY, PROCEDURE).get_rows(with_samples=True)
		self.assertEqual((creator_masters.call_count, masters.call_count), (0, 0))

	def test_nothing_is_created_before_the_standard_records(self):
		frappe.db.set_value("HMS TZ Setting", self.setting, "nhif_customer_name", None)
		with patch("hms_tz.hms_tz.setup_review.review.get_nhif_customer", return_value=None):
			self.assertIn("Run setup first", get_creation_review(COMPANY, PROCEDURE)["blocked"])
			with self.assertRaisesRegex(frappe.ValidationError, "Run setup first"):
				create_services(COMPANY, PROCEDURE, [SUGGESTED])

	def test_a_grouped_test_brings_its_tests_or_is_refused(self):
		rows = {row["key"]: row for row in get_creation_review(COMPANY, LAB)["rows"]}
		self.assertEqual(rows[GROUP]["needs"], [SINGLE])
		self.assertEqual(rows[BROKEN_GROUP]["missing"], ["_Review None"])
		self.assertEqual(create_message(COMPANY, LAB, [GROUP, BROKEN_GROUP]), "2 created, 1 failed")
		self.assertEqual(
			[row.lab_test_template for row in frappe.get_doc(LAB, GROUP).lab_test_groups], [SINGLE]
		)
		self.assertFalse(frappe.db.exists(LAB, BROKEN_GROUP))

	def test_a_code_of_another_service_does_not_block_a_row(self):
		create_selected(COMPANY, LAB, [SINGLE])
		row = get_creation_review(COMPANY, PROCEDURE)["rows"][0]
		self.assertFalse(row["exists"])

	def test_only_the_chosen_rows_are_created_and_the_check_ticked(self):
		self.assertEqual(create_message(COMPANY, PROCEDURE, []), "0 created, 0 failed")
		self.assertFalse(frappe.db.exists(PROCEDURE, SUGGESTED))
		self.assertEqual(create_message(COMPANY, PROCEDURE, [SUGGESTED]), "1 created, 0 failed")
		self.assertTrue(frappe.db.exists(PROCEDURE, SUGGESTED))
		self.assertTrue(get_setup_navigation(COMPANY)["created"][PROCEDURE])

	def test_creation_needs_a_choice_and_a_known_service(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Select what to create"):
			create_services(COMPANY, PROCEDURE, "[]")
		with self.assertRaisesRegex(frappe.ValidationError, "not a service"):
			get_creation_review(COMPANY, "User")

	def test_the_import_file_has_only_titles_or_a_few_samples(self):
		importer = ReviewImport(COMPANY, PROCEDURE)
		titles = importer.get_rows(with_samples=False)
		self.assertEqual(len(titles), 1)
		self.assertEqual(titles[0][-1], CODE_HEADER)
		samples = importer.get_rows(with_samples=True)
		self.assertTrue(1 < len(samples) <= 6)
		self.assertTrue(samples[1][column(samples[0], "Template Name")])

	def test_importing_own_names_creates_them_with_their_codes(self):
		rows = ReviewImport(COMPANY, PROCEDURE).get_rows(with_samples=False)
		row = [""] * len(rows[0])
		row[column(rows[0], "Template Name")] = DRESSING
		row[column(rows[0], UNIT_HEADER)] = self.unit
		row[-1] = "T-DRESS"
		url = upload_csv([*rows, row], "review_procedures.csv")
		self.assertEqual(import_now(COMPANY, PROCEDURE, url), {"added": 1, "errors": []})
		item = frappe.db.get_value(PROCEDURE, DRESSING, "item")
		self.assertEqual(self.get_codes(item), ["T-DRESS"])
		default = get_knowledge().get_item_group(PROCEDURE)
		self.assertEqual(frappe.db.get_value("Item", item, "item_group"), default)
		result = import_now(COMPANY, PROCEDURE, url)
		self.assertIn("already exists", result["errors"][0]["message"])

	def test_a_bad_row_is_rejected_alone(self):
		rows = ReviewImport(COMPANY, PROCEDURE).get_rows(with_samples=False)
		frappe.get_doc(
			{"doctype": "Item", "item_code": OWN_CONSULTATION, "item_group": "All Item Groups"}
		).insert()
		filled = []
		for name, code in (
			(DRESSING, "T-DRESS"),
			(OWN_CONSULTATION, ""),
			(SECOND, "T-DRESS"),
			(SUGGESTED, ""),
		):
			row = [""] * len(rows[0])
			row[column(rows[0], "Template Name")] = name
			row[column(rows[0], UNIT_HEADER)] = self.unit
			row[-1] = code
			filled.append(row)
		result = import_now(COMPANY, PROCEDURE, upload_csv([*rows, *filled], "review_bad_rows.csv"))
		self.assertEqual((result["added"], [error["row"] for error in result["errors"]]), (2, [3, 4]))
		self.assertIn("already on Item", result["errors"][1]["message"])

	def upload_procedure(self, name, code, file_name):
		rows = ReviewImport(COMPANY, PROCEDURE).get_rows(with_samples=False)
		row = [""] * len(rows[0])
		row[column(rows[0], "Template Name")] = name
		row[column(rows[0], UNIT_HEADER)] = self.unit
		row[column(rows[0], CODE_HEADER)] = code
		return upload_csv([*rows, row], file_name)

	def test_a_row_imported_under_an_own_name_is_not_offered_again(self):
		url = self.upload_procedure(DRESSING, "T-SUTURE", "review_own_name.csv")
		self.assertEqual(import_now(COMPANY, PROCEDURE, url), {"added": 1, "errors": []})
		row = get_creation_review(COMPANY, PROCEDURE)["rows"][0]
		self.assertEqual((row["key"], row["exists"], row["name"]), (SUGGESTED, True, DRESSING))

	def test_a_renamed_row_gives_its_item_the_new_name(self):
		rows = [{**ROW, "item_code": "_Review Other Code"}]
		edits = {SUGGESTED: {"name": DRESSING, "service_unit": self.unit}}
		with patch.dict(ROWS, {PROCEDURE: rows}):
			create_selected(COMPANY, PROCEDURE, [SUGGESTED], edits)
		self.assertEqual(frappe.db.get_value(PROCEDURE, DRESSING, "item"), DRESSING)

	def test_a_row_that_fails_says_why(self):
		rows = [{**ROW, "item_code": OWN_CONSULTATION, "template": SUGGESTED}]
		frappe.get_doc({"doctype": "Item", "item_code": SUGGESTED, "item_group": "All Item Groups"}).insert()
		self.addCleanup(delete_items, [SUGGESTED])
		with patch.dict(ROWS, {PROCEDURE: rows}):
			edits = {SUGGESTED: {"service_unit": self.unit}}
			run = frappe.parse_json(create_selected(COMPANY, PROCEDURE, [SUGGESTED], edits))
		self.assertEqual(run["message"], "0 created, 1 failed")
		self.assertTrue(run["row_errors"][SUGGESTED])

	def test_an_import_is_queued_and_its_run_reports_refused_rows(self):
		url = self.upload_procedure("", "", "review_queued.csv")
		with patch("frappe.enqueue") as enqueue, patch("frappe.db.commit"):
			self.assertEqual(import_services(COMPANY, PROCEDURE, url), {})
			job = enqueue.call_args.kwargs
			run_action_job(COMPANY, job["row"], job["action"])
		run = get_creation_review(COMPANY, PROCEDURE)["import_run"]
		result = frappe.parse_json(run.result)
		self.assertEqual((run.status, result["message"]), ("Done", "0 added, 1 failed"))
		self.assertEqual(len(result["row_errors"]), 1)

	def test_samples_leave_out_grouped_tests(self):
		rows = ReviewImport(COMPANY, LAB).get_rows(with_samples=True)
		names = [row[column(rows[0], "Test Name")] for row in rows[1:]]
		self.assertEqual(names, [SINGLE])

	def test_a_row_that_breaks_is_reported_and_the_rest_imported(self):
		rows = ReviewImport(COMPANY, PROCEDURE).get_rows(with_samples=False)
		filled = []
		for name in ("_Review <Broken>", DRESSING):
			row = [""] * len(rows[0])
			row[column(rows[0], "Template Name")] = name
			row[column(rows[0], UNIT_HEADER)] = self.unit
			filled.append(row)
		result = import_now(COMPANY, PROCEDURE, upload_csv([*rows, *filled], "review_broken.csv"))
		self.assertEqual((result["added"], [error["row"] for error in result["errors"]]), (1, [2]))

	def test_an_error_keeps_its_angle_brackets_readable(self):
		message = "<a href='/app/item/x'>Item x</a> has special characters like '<', '>'<br>"
		self.assertEqual(clean_error(message), "Item x has special characters like '‹', '›'")

	def test_only_a_file_the_user_can_read_is_imported(self):
		for url in ("/private/files/review_missing.csv", "/etc/passwd"):
			self.assertRaises(frappe.PermissionError, import_services, COMPANY, PROCEDURE, url)

	def test_a_parent_item_group_is_not_offered_or_accepted(self):
		parent = frappe.get_all("Item Group", filters={"is_group": 1}, pluck="name", limit=1)[0]
		self.assertNotIn(parent, get_creation_review(COMPANY, PROCEDURE)["options"]["item_group"])
		edits = {SUGGESTED: {"item_group": parent, "service_unit": self.unit}}
		errors = create_services(COMPANY, PROCEDURE, [SUGGESTED], edits)
		self.assertIn("holds other groups", errors[SUGGESTED])

	def test_an_imported_lab_test_needs_no_rate(self):
		rows = ReviewImport(COMPANY, LAB).get_rows(with_samples=False)
		self.assertFalse({"Standard Selling Rate", "Rate", "Is Billable"} & set(rows[0]))
		row = [""] * len(rows[0])
		row[column(rows[0], "Test Name")] = OWN_LAB
		row[column(rows[0], UNIT_HEADER)] = self.unit
		url = upload_csv([*rows, row], "review_labs.csv")
		self.assertEqual(import_now(COMPANY, LAB, url), {"added": 1, "errors": []})
		self.assertEqual(frappe.db.get_value(LAB, OWN_LAB, ["is_billable", "lab_test_rate"]), (0, 0))
		for doctype, fieldname in (
			(LAB, "lab_test_rate"),
			(PROCEDURE, "rate"),
			("Therapy Type", "rate"),
			("Radiology Examination Template", "rate"),
			("Medication", "rate"),
		):
			self.assertFalse(frappe.get_meta(doctype).get_field(fieldname).mandatory_depends_on)

	def test_an_imported_consultation_is_one_whatever_its_name(self):
		rows = ReviewImport(COMPANY, CONSULTATION).get_rows(with_samples=False)
		group = self.get_other_item_group()
		row = [""] * len(rows[0])
		row[column(rows[0], "Item Name")] = OWN_CONSULTATION
		row[column(rows[0], "Item Group")] = group
		url = upload_csv([*rows, row], "review_consultations.csv")
		self.assertEqual(import_now(COMPANY, CONSULTATION, url)["added"], 1)
		self.assertEqual(frappe.db.get_value("Item", OWN_CONSULTATION, "item_group"), group)
		self.assertTrue(get_setup_navigation(COMPANY)["created"][CONSULTATION])


def prepare_visit_type():
	"""The standard visit type that imported and created consultations are linked to."""
	name = get_knowledge().rules["consultations"]["appointment_type"]
	if not frappe.db.exists("Appointment Type", name):
		frappe.get_doc({"doctype": "Appointment Type", "appointment_type": name}).insert(
			ignore_mandatory=True
		)


class TestNHIFCreationReview(FrappeTestCase):
	def setUp(self):
		delete_nhif_test_data()
		prepare_nhif_company()
		prepare_visit_type()
		frappe.db.set_value("HMS TZ Setting", {"company": COMPANY}, "enable_nhif_api", 1)
		add_nhif_item("T-XR", "X-Ray Left Femur AP and Lateral", 5, 11)
		classify_new_nhif_items(COMPANY)

	def tearDown(self):
		delete_nhif_test_data()

	def test_an_nhif_consultation_takes_the_chosen_item_group(self):
		add_nhif_item("T-GP", "_Review NHIF Consultation", 6, 12)
		classify_new_nhif_items(COMPANY)
		frappe.db.set_value("NHIF Template Mapping", "T-GP", "proposed_doctype", "Consultation Item")
		group = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", limit=1)[0]
		edits = {"T-GP": {"item_group": group}}
		self.assertEqual(create_message(COMPANY, CONSULTATION, ["T-GP"], edits), "1 created, 0 failed")
		row = next(row for row in get_creation_review(COMPANY, CONSULTATION)["rows"] if row["key"] == "T-GP")
		self.assertEqual((row["exists"], row["item_group"]), (True, group))

	def open_the_settings_gate(self):
		# The NHIF test company has no API settings, which the settings gate asks for.
		gate = patch("hms_tz.hms_tz.doctype.setup_status.setup_status.SetupStatus.validate_settings_complete")
		gate.start()
		self.addCleanup(gate.stop)

	def hold_code_on(self, item):
		self.open_the_settings_gate()
		# Queuing commits, which would keep the test records.
		queue = patch("hms_tz.hms_tz.setup_review.review.queue_action_run")
		queue.start()
		self.addCleanup(queue.stop)
		creator = NHIFTemplateCreator(COMPANY)
		creator.add_code(item, "T-XR")

	def get_radiology_edits(self):
		return {
			"T-XR": {
				"service_unit": get_service_unit(COMPANY, UNIT_NAME),
				"item_group": frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", limit=1)[0],
				"modality_type": frappe.get_all("Modality Type", pluck="name", limit=1)[0],
			}
		}

	def test_a_code_on_a_templates_item_saves_the_unit_on_that_template(self):
		edits = self.get_radiology_edits()
		template = frappe.get_doc(
			{"doctype": RADIOLOGY, "procedure_name": HELD, "item_code": HELD, "abbr": HELD}
			| {"item_group": edits["T-XR"]["item_group"], "is_billable": 0}
		)
		template.flags.ignore_mandatory = True
		template.insert(ignore_permissions=True)
		self.addCleanup(delete_templates, RADIOLOGY, [HELD], [HELD])
		self.hold_code_on(template.item)
		self.assertEqual(create_services(COMPANY, RADIOLOGY, ["T-XR"], edits), {})
		self.assertEqual(create_message(COMPANY, RADIOLOGY, ["T-XR"], edits), "1 created, 0 failed")
		row = next(row for row in get_creation_review(COMPANY, RADIOLOGY)["rows"] if row["key"] == "T-XR")
		self.assertEqual(
			(row["exists"], row["name"], row["service_unit"], row["modality_type"]),
			(True, HELD, edits["T-XR"]["service_unit"], edits["T-XR"]["modality_type"]),
		)

	def test_a_chosen_item_group_replaces_the_group_of_an_existing_item_and_template(self):
		edits = self.get_radiology_edits()
		groups = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", limit=2)
		template = frappe.get_doc(
			{"doctype": RADIOLOGY, "procedure_name": HELD, "item_code": HELD, "abbr": HELD}
			| {"item_group": groups[0], "is_billable": 0}
		)
		template.flags.ignore_mandatory = True
		template.insert(ignore_permissions=True)
		self.addCleanup(delete_templates, RADIOLOGY, [HELD], [HELD])
		self.hold_code_on(template.item)

		def get_groups():
			return (
				frappe.db.get_value("Item", template.item, "item_group"),
				frappe.db.get_value(RADIOLOGY, HELD, "item_group"),
			)

		NHIFTemplateCreator(COMPANY).add_item(template.item, "T-XR")
		self.assertEqual(get_groups(), (groups[0], groups[0]))
		edits["T-XR"]["item_group"] = groups[1]
		self.assertEqual(create_message(COMPANY, RADIOLOGY, ["T-XR"], edits), "1 created, 0 failed")
		self.assertEqual(get_groups(), (groups[1], groups[1]))

	def test_a_code_on_an_item_is_not_renamed(self):
		delete_items([HELD])
		create_service_item(HELD, "All Item Groups")
		self.addCleanup(delete_items, [HELD])
		self.hold_code_on(HELD)
		edits = self.get_radiology_edits()
		edits["T-XR"]["name"] = "_Review Other Name"
		errors = create_services(COMPANY, RADIOLOGY, ["T-XR"], edits)
		self.assertIn("cannot be renamed", errors["T-XR"])

	def test_a_shared_code_is_not_marked_created_by_one_import(self):
		add_nhif_item("T-SHARED", "_Review Shared Therapy", 7, 13)
		classify_new_nhif_items(COMPANY)
		with patch.object(type(get_knowledge()), "is_shared_code", return_value=True):
			get_review(COMPANY, RADIOLOGY).record_import("any", "any", "T-SHARED")
		self.assertNotEqual(frappe.db.get_value("NHIF Template Mapping", "T-SHARED", "status"), "Created")

	def test_a_code_on_an_item_without_a_template_is_reported_on_the_row(self):
		delete_items([HELD])
		create_service_item(HELD, "All Item Groups")
		self.addCleanup(delete_items, [HELD])
		self.hold_code_on(HELD)
		errors = create_services(COMPANY, RADIOLOGY, ["T-XR"], self.get_radiology_edits())
		self.assertIn(f"already on Item {HELD}", errors["T-XR"])

	def test_an_imported_code_shows_as_created(self):
		self.open_the_settings_gate()
		self.addCleanup(delete_templates, RADIOLOGY, [HELD], [HELD])
		rows = ReviewImport(COMPANY, RADIOLOGY).get_rows(with_samples=False)
		row = [""] * len(rows[0])
		row[column(rows[0], "Procedure Name")] = HELD
		row[column(rows[0], "Modality Type")] = frappe.get_all("Modality Type", pluck="name", limit=1)[0]
		row[column(rows[0], UNIT_HEADER)] = get_service_unit(COMPANY, UNIT_NAME)
		row[column(rows[0], CODE_HEADER)] = "T-XR"
		url = upload_csv([*rows, row], "review_nhif.csv")
		self.assertEqual(ReviewImport(COMPANY, RADIOLOGY).import_file(url), {"added": 1, "errors": []})
		mapping = frappe.get_doc("NHIF Template Mapping", "T-XR")
		self.assertEqual(mapping.status, "Created")
		self.assertEqual(
			[record.reference_doctype for record in mapping.created_records], [RADIOLOGY, "Item"]
		)
		found = next(row for row in get_creation_review(COMPANY, RADIOLOGY)["rows"] if row["key"] == "T-XR")
		self.assertEqual((found["exists"], found["name"]), (True, HELD))

	def test_the_review_lists_proposals_and_creates_the_chosen_ones(self):
		review = get_creation_review(COMPANY, RADIOLOGY)
		self.assertEqual((review["source"], review["unclassified"]), ("NHIF", 0))
		row = next(row for row in review["rows"] if row["key"] == "T-XR")
		self.assertFalse(row["exists"])
		# A new site has no point of care until something creates it.
		default = frappe.get_meta(RADIOLOGY).get_field("points_of_care").default
		frappe.db.delete("Healthcare Points of Care", {"name": default})
		modality = frappe.get_all("Modality Type", pluck="name", order_by="name desc", limit=1)[0]
		group = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", limit=1)[0]
		unit = get_service_unit(COMPANY, UNIT_NAME)
		edits = {
			"T-XR": {
				"name": "_Review Own Femur",
				"modality_type": modality,
				"item_group": group,
				"service_unit": unit,
			}
		}
		self.assertEqual(create_message(COMPANY, RADIOLOGY, ["T-XR"], edits), "1 created, 0 failed")
		review = get_creation_review(COMPANY, RADIOLOGY)
		row = next(row for row in review["rows"] if row["key"] == "T-XR")
		self.assertEqual(
			(row["exists"], row["name"], row["modality_type"], row["item_group"]),
			(True, "_Review Own Femur", modality, group),
		)
		self.assertEqual(row["service_unit"], unit)

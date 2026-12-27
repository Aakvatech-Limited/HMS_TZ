from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils.file_manager import save_file
from frappe.utils.xlsxutils import make_xlsx, read_xlsx_file_from_attached_file

from hms_tz.api.insurer_codes import download_codes, import_codes, save_codes
from hms_tz.api.setup import get_company_setup
from hms_tz.api.setup_records import get_screen, search_jubilee_items, search_nhif_items
from hms_tz.hms_tz.doctype.nhif_template_mapping.nhif_template_creator import create_service_item
from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.setup_screens.insurer_codes import InsurerCodes
from hms_tz.tests.setup_template_helpers import COMPANY, delete_items, delete_templates, prepare_company

LAB = "Lab Test Template"
NHIF_CUSTOMER = "_Test Customer"
JUBILEE_CUSTOMER = "_Test Customer 1"
CODES = {"nhif": "T-NHIF-1", "jubilee": "T-JUB-1"}
HEADER = ["Service type", "Service", "NHIF code", "Jubilee code", "Jubilee item name"]
TEMPLATES = ("_ICODE-A", "_ICODE-B", "_ICODE-OFF", "_ICODE-NONE")


def add_template(code, company_option=None):
	template = frappe.get_doc(
		{
			"doctype": LAB,
			"lab_test_name": code,
			"lab_test_code": code,
			"lab_test_group": "Laboratory",
			"is_billable": 0,
		}
	)
	if company_option is not None:
		template.append("company_options", {"company": COMPANY, "is_not_available": company_option})
	template.flags.ignore_mandatory = True
	template.insert()
	return template.item


class TestSetupInsurerCodes(FrappeTestCase):
	def setUp(self):
		prepare_company()
		self.setting = frappe.db.get_value("HMS TZ Setting", {"company": COMPANY})
		frappe.db.set_value(
			"HMS TZ Setting",
			self.setting,
			{"nhif_customer_name": NHIF_CUSTOMER, "jubilee_customer_name": JUBILEE_CUSTOMER},
		)
		self.items = {
			"a": add_template("_ICODE-A", 0),
			"b": add_template("_ICODE-B", 0),
			"off": add_template("_ICODE-OFF", 1),
			"none": add_template("_ICODE-NONE"),
		}
		for doctype, code in (
			("NHIF Price Package", CODES["nhif"]),
			("Jubilee Price Package", CODES["jubilee"]),
		):
			frappe.get_doc({"doctype": doctype, "company": COMPANY, "itemcode": code}).insert()
		self.addCleanup(self.clean_up)
		self.screen = get_screen("insurer_codes", COMPANY)

	def clean_up(self):
		delete_templates(LAB, list(TEMPLATES), list(TEMPLATES))
		frappe.db.delete("NHIF Price Package", {"company": COMPANY, "itemcode": CODES["nhif"]})
		frappe.db.delete("Jubilee Price Package", {"company": COMPANY, "itemcode": CODES["jubilee"]})

	def get_codes(self, item):
		rows = frappe.get_all(
			"Item Customer Detail",
			filters={
				"parenttype": "Item",
				"parent": item,
				"customer_name": ["in", [NHIF_CUSTOMER, JUBILEE_CUSTOMER]],
			},
			fields=["customer_name", "ref_code"],
		)
		return {row.customer_name: row.ref_code for row in rows}

	def test_lists_only_the_services_the_company_offers(self):
		result = self.screen.get_records()
		self.assertEqual([record["name"] for record in result["records"]], [self.items["a"], self.items["b"]])
		self.assertEqual(result["unlinked_count"], 2)

	def test_saving_sets_both_codes_and_shows_them(self):
		self.screen.save({"nhif_code": CODES["nhif"], "jubilee_code": CODES["jubilee"]}, self.items["a"])
		self.assertEqual(
			self.get_codes(self.items["a"]),
			{NHIF_CUSTOMER: CODES["nhif"], JUBILEE_CUSTOMER: CODES["jubilee"]},
		)
		record = self.screen.get_records()["records"][0]
		self.assertEqual((record["nhif_code"], record["jubilee_code"]), (CODES["nhif"], CODES["jubilee"]))

	def test_a_code_that_was_not_downloaded_is_refused(self):
		with self.assertRaisesRegex(frappe.ValidationError, "not an item code in the NHIF items"):
			self.screen.save({"nhif_code": "T-NOPE"}, self.items["a"])

	def test_a_blank_code_removes_the_link(self):
		self.screen.save({"nhif_code": CODES["nhif"]}, self.items["a"])
		self.screen.save({"nhif_code": ""}, self.items["a"])
		self.assertEqual(self.get_codes(self.items["a"]), {})

	def test_a_service_the_company_does_not_offer_is_refused(self):
		for key in ("off", "none"):
			with self.assertRaisesRegex(frappe.ValidationError, "is not a service of"):
				self.screen.save({"nhif_code": CODES["nhif"]}, self.items[key])

	def test_filters_show_the_services_without_a_code(self):
		self.screen.save({"nhif_code": CODES["nhif"], "jubilee_code": CODES["jubilee"]}, self.items["a"])
		self.screen.save({"nhif_code": CODES["nhif"]}, self.items["b"])
		names = lambda status: [  # noqa: E731
			record["name"] for record in self.screen.get_records({"link_status": status})["records"]
		]
		self.assertEqual(names("Unlinked"), [self.items["b"]])
		self.assertEqual(names("No Jubilee code"), [self.items["b"]])
		self.assertEqual(names("No NHIF code"), [])

	def test_the_step_is_ticked_when_no_offered_service_lacks_a_code(self):
		codes = {"nhif_code": CODES["nhif"], "jubilee_code": CODES["jubilee"]}
		self.screen.save(codes, self.items["a"])
		self.assertFalse(get_setup_status(self.setting).get_step("Item Customer Detail").completed)
		self.screen.save(codes, self.items["b"])
		self.assertTrue(get_setup_status(self.setting).get_step("Item Customer Detail").completed)

	def test_the_screen_needs_an_insurer_customer(self):
		frappe.db.set_value(
			"HMS TZ Setting", self.setting, {"nhif_customer_name": "", "jubilee_customer_name": ""}
		)
		frappe.clear_document_cache("HMS TZ Setting", self.setting)
		with (
			patch("hms_tz.hms_tz.setup_screens.insurer_codes.get_nhif_customer", return_value=None),
			self.assertRaisesRegex(frappe.ValidationError, "customer of"),
		):
			get_screen("insurer_codes", COMPANY).get_records()

	def test_an_unset_nhif_customer_is_that_of_the_nhif_insurer(self):
		frappe.db.set_value("HMS TZ Setting", self.setting, "nhif_customer_name", "")
		frappe.clear_document_cache("HMS TZ Setting", self.setting)
		customer = frappe.db.get_value(
			"Healthcare Insurance Company",
			{"company": COMPANY, "insurance_company_name": ["like", "NHIF%"]},
			"customer",
		)
		self.assertEqual(get_screen("insurer_codes", COMPANY).insurers["nhif_code"][0], customer)

	def test_a_code_of_an_insurer_without_a_customer_is_refused(self):
		frappe.db.set_value("HMS TZ Setting", self.setting, "jubilee_customer_name", "")
		frappe.clear_document_cache("HMS TZ Setting", self.setting)
		screen = get_screen("insurer_codes", COMPANY)
		with self.assertRaisesRegex(frappe.ValidationError, "Set the Jubilee customer"):
			screen.save({"jubilee_code": CODES["jubilee"]}, self.items["a"])
		self.assertEqual(
			[field["fieldname"] for field in get_screen("insurer_codes").fields][-3:],
			["nhif_code", "jubilee_code", "jubilee_item"],
		)

	def add_jubilee_item(self, code, name, category="Lab Fees"):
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

	def get_suggestions(self, list_filters=None):
		records = get_screen("insurer_codes", COMPANY).get_records(list_filters)["records"]
		return {record["name"]: record["suggestion"] for record in records if record["suggestion"]}

	def get_match_codes(self):
		return {name: match["jubilee_code"] for name, match in self.get_suggestions().items()}

	def test_the_item_with_the_service_name_is_proposed(self):
		self.add_jubilee_item("T-MATCH", "_icode a")
		self.add_jubilee_item("T-DRUG", "_ICODE-B", "Prescription")
		self.assertEqual(self.get_match_codes(), {self.items["a"]: "T-MATCH"})

	def test_two_items_with_the_service_name_are_not_proposed(self):
		self.add_jubilee_item("T-ONE", "_ICODE-A")
		self.add_jubilee_item("T-TWO", "_icode a")
		self.assertEqual(self.get_match_codes(), {})

	def test_a_count_and_a_share_are_not_the_same_test(self):
		self.add_jubilee_item("T-PLAIN", "_ICODE-A%")
		self.assertEqual(self.get_match_codes(), {})

	def test_a_close_name_is_proposed_apart_from_the_same_name(self):
		self.add_jubilee_item("T-CLOSE", "_ICODEs-A")
		self.add_jubilee_item("T-SAME", "_ICODE-B")
		suggestions = self.get_suggestions()
		self.assertEqual(
			{name: (match["jubilee_code"], match["is_exact"]) for name, match in suggestions.items()},
			{self.items["a"]: ("T-CLOSE", False), self.items["b"]: ("T-SAME", True)},
		)

	def test_every_listed_service_gets_its_suggestion_and_only_those(self):
		self.add_jubilee_item("T-A", "_ICODE-A")
		self.add_jubilee_item("T-B", "_ICODE-B")
		self.assertEqual(list(self.get_suggestions({"service": "_ICODE-B"})), [self.items["b"]])
		with patch.object(InsurerCodes, "page_length", 1):
			self.assertEqual(list(self.get_suggestions()), [self.items["a"]])

	def test_another_strength_is_not_a_close_name(self):
		self.add_jubilee_item("T-STRENGTH", "_ICODE-A 5mg")
		self.assertEqual(self.get_match_codes(), {})

	def test_saving_rows_sets_both_codes_and_reports_the_refused_row(self):
		self.add_jubilee_item("T-MATCH", "_ICODE-A")
		result = save_codes(
			COMPANY,
			{
				self.items["a"]: {"nhif_code": CODES["nhif"], "jubilee_code": "T-MATCH"},
				self.items["b"]: {"nhif_code": CODES["nhif"], "jubilee_code": "T-NOPE"},
			},
		)
		self.assertEqual(result["saved"], [self.items["a"]])
		self.assertIn("not an item code", result["errors"][self.items["b"]])
		self.assertEqual(
			self.get_codes(self.items["a"]), {NHIF_CUSTOMER: CODES["nhif"], JUBILEE_CUSTOMER: "T-MATCH"}
		)
		self.assertEqual(self.get_codes(self.items["b"]), {})
		record = self.screen.get_records()["records"][0]
		self.assertEqual(record["jubilee_item"], "_ICODE-A-Lab Fees - ( 700 TZS )")

	def test_nhif_search_lists_each_code_once_closest_to_the_service_first(self):
		for code, name, scheme in (
			("T-N-ALP", "Alkaline Phosphatase", "1"),
			("T-N-ALP", "Alkaline Phosphatase", "2"),
			("T-N-ALB", "Albumin", "1"),
		):
			values = {"company": COMPANY, "itemcode": code, "itemname": name, "schemeid": scheme}
			frappe.get_doc({"doctype": "NHIF Price Package", **values}).insert()
		self.addCleanup(
			frappe.db.delete, "NHIF Price Package", {"company": COMPANY, "itemcode": ["like", "T-N-%"]}
		)
		filters = {"company": COMPANY, "service": "Albumin"}
		self.assertEqual([row["value"] for row in search_nhif_items("t-n-", filters)], ["T-N-ALB", "T-N-ALP"])
		self.assertEqual([row["value"] for row in search_nhif_items("phosph alk", filters)], ["T-N-ALP"])
		self.assertTrue(self.screen.get_records()["has_nhif_items"])

	def test_items_of_another_company_never_appear(self):
		for doctype in ("NHIF Price Package", "Jubilee Price Package"):
			values = {"doctype": doctype, "company": "_Test Company 1", "itemcode": "T-OTHER"}
			values |= {"itemname": "1:_ICODE-A-Lab Fees - ( 700 TZS )", "cleanname": "_ICODE-A"}
			frappe.get_doc(values).insert(ignore_links=True)
			self.addCleanup(frappe.db.delete, doctype, {"itemcode": "T-OTHER"})
		filters = {"company": COMPANY, "service": "_ICODE-A", "service_type": LAB}
		for search in (search_nhif_items, search_jubilee_items):
			self.assertNotIn("T-OTHER", [row["value"] for row in search("", filters)])
			self.assertEqual(search("t-other", filters), [])
		self.assertEqual(self.get_suggestions(), {})
		result = save_codes(COMPANY, {self.items["a"]: {"nhif_code": "T-OTHER"}})
		self.assertEqual(result["saved"], [])

	def test_search_finds_items_by_words_or_code(self):
		self.add_jubilee_item("T-ALP", "Alkaline Phosphatase")
		items = self.screen.jubilee_items
		for text in ("phosphatase alk", "t-alp"):
			self.assertEqual([row["value"] for row in items.search(text)], ["T-ALP"])

	def test_the_first_code_in_the_system_does_not_tick_the_step(self):
		self.screen.save({"nhif_code": CODES["nhif"]}, self.items["a"])
		get_company_setup(COMPANY)
		self.assertFalse(get_setup_status(self.setting).get_step("Item Customer Detail").completed)

	def use_rows(self, *rows):
		patcher = patch(
			"hms_tz.hms_tz.setup_records.catalogue_entries.load_templates",
			lambda doctype: list(rows) if doctype == LAB else [],
		)
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_the_name_in_the_starter_row_of_the_nhif_code_is_used(self):
		self.use_rows(
			{"lab_test_code": "Other name", "nhif_code": CODES["nhif"], "jubilee_item_name": "Iron"}
		)
		self.screen.save({"nhif_code": CODES["nhif"]}, self.items["a"])
		self.add_jubilee_item("T-IRON", "Iron")
		self.assertEqual(self.get_match_codes(), {self.items["a"]: "T-IRON"})

	def test_rows_sharing_the_code_give_no_name_unless_one_has_the_service_name(self):
		rows = [
			{"lab_test_code": name, "nhif_code": CODES["nhif"], "jubilee_item_name": "Iron"}
			for name in ("First", "Second")
		]
		self.use_rows(*rows)
		self.screen.save({"nhif_code": CODES["nhif"]}, self.items["a"])
		self.add_jubilee_item("T-IRON", "Iron")
		self.assertEqual(self.get_match_codes(), {})

	def test_a_code_that_is_no_longer_listed_is_flagged_and_replaced(self):
		self.screen.save({"jubilee_code": CODES["jubilee"]}, self.items["a"])
		frappe.db.delete("Jubilee Price Package", {"company": COMPANY, "itemcode": CODES["jubilee"]})
		self.add_jubilee_item("T-NEW", "_ICODE-A")
		result = get_screen("insurer_codes", COMPANY).get_records({"link_status": "Jubilee code not listed"})
		self.assertEqual([record["name"] for record in result["records"]], [self.items["a"]])
		self.assertEqual(result["unlisted_count"], 1)
		match = self.get_suggestions()[self.items["a"]]
		self.assertEqual((match["jubilee_code"], match["is_exact"]), ("T-NEW", True))
		self.assertEqual(self.get_codes(self.items["a"]), {JUBILEE_CUSTOMER: CODES["jubilee"]})

	def test_a_listed_code_gets_no_suggestion(self):
		self.screen.save({"jubilee_code": CODES["jubilee"]}, self.items["a"])
		self.add_jubilee_item("T-NEW", "_ICODE-A")
		self.assertEqual(self.get_suggestions(), {})

	def test_an_unlisted_code_left_unchanged_does_not_block_the_other(self):
		self.screen.save({"jubilee_code": CODES["jubilee"]}, self.items["a"])
		frappe.db.delete("Jubilee Price Package", {"company": COMPANY, "itemcode": CODES["jubilee"]})
		self.screen.save({"nhif_code": CODES["nhif"], "jubilee_code": CODES["jubilee"]}, self.items["a"])
		self.assertEqual(
			self.get_codes(self.items["a"]),
			{NHIF_CUSTOMER: CODES["nhif"], JUBILEE_CUSTOMER: CODES["jubilee"]},
		)

	def test_consultation_items_are_listed_and_take_the_jubilee_consultation(self):
		rows = [{"item_name": "_ICODE Consultation", "nhif_code": "T-CONS", "jubilee_item_name": "Gp"}]
		patcher = patch(
			"hms_tz.hms_tz.setup_records.catalogue_entries.load_templates",
			lambda doctype: rows if doctype == "Consultation" else [],
		)
		patcher.start()
		self.addCleanup(patcher.stop)
		create_service_item("_ICODE Consultation", "Services")
		self.addCleanup(delete_items, ["_ICODE Consultation"])
		self.add_jubilee_item("T-GP", "Gp", "Consultation")
		records = get_screen("insurer_codes", COMPANY).get_records({"service_type": "Consultation"})
		self.assertEqual([record["name"] for record in records["records"]], ["_ICODE Consultation"])
		self.assertEqual(self.get_match_codes(), {"_ICODE Consultation": "T-GP"})

	def upload(self, *rows, header=HEADER):
		content = make_xlsx([header, *rows], "codes").getvalue()
		return save_file(f"{frappe.generate_hash()}.xlsx", content, None, None, is_private=1).file_url

	def test_the_download_holds_every_service_with_its_codes(self):
		self.screen.save({"nhif_code": CODES["nhif"]}, self.items["a"])
		self.add_jubilee_item("T-MATCH", "_ICODE-B")
		with patch.object(InsurerCodes, "page_length", 1):
			download_codes(COMPANY)
		rows = read_xlsx_file_from_attached_file(fcontent=frappe.response["filecontent"])
		self.assertEqual(rows[0], HEADER)
		self.assertEqual(rows[1][:3], [LAB, "_ICODE-A", CODES["nhif"]])
		self.assertEqual(rows[2][4], "Suggested: _ICODE-B-Lab Fees - ( 700 TZS )")

	def test_import_saves_good_rows_and_reports_bad_ones(self):
		self.screen.save({"nhif_code": CODES["nhif"]}, self.items["a"])
		file_url = self.upload(
			[LAB, "_ICODE-A", "", CODES["jubilee"], "ignored"],
			[LAB, "_ICODE-B", "T-NOPE", "", ""],
			[LAB, "_ICODE-OFF", CODES["nhif"], "", ""],
			[LAB, "_ICODE-B", "", "", ""],
		)
		result = import_codes(COMPANY, file_url)
		self.assertEqual(result["updated"], 1)
		self.assertEqual(sorted(result["errors"]), ["3", "4"])
		self.assertEqual(
			self.get_codes(self.items["a"]),
			{NHIF_CUSTOMER: CODES["nhif"], JUBILEE_CUSTOMER: CODES["jubilee"]},
		)
		self.assertEqual(self.get_codes(self.items["b"]), {})
		self.assertEqual(import_codes(COMPANY, file_url)["updated"], 0)

	def test_import_refuses_a_file_without_the_columns(self):
		with self.assertRaisesRegex(frappe.ValidationError, "columns"):
			import_codes(COMPANY, self.upload(["x"], header=["Service"]))

	def test_import_refuses_a_file_that_was_not_uploaded(self):
		with self.assertRaises(frappe.PermissionError):
			import_codes(COMPANY, "/private/files/_no_such_codes.xlsx")

	def test_the_notice_says_what_jubilee_lacks(self):
		self.assertIsNone(self.screen.get_records()["notice"])
		frappe.db.delete("Jubilee Price Package", {"company": COMPANY})
		self.assertIn("Download", get_screen("insurer_codes", COMPANY).notice)
		frappe.db.set_value("HMS TZ Setting", self.setting, "jubilee_customer_name", "")
		frappe.clear_document_cache("HMS TZ Setting", self.setting)
		result = get_screen("insurer_codes", COMPANY).get_records({"link_status": "No Jubilee code"})
		self.assertIn("Jubilee customer", result["notice"])
		self.assertEqual(len(result["records"]), 2)

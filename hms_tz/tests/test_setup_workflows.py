import frappe
from frappe.tests.utils import FrappeTestCase

from hms_tz.hms_tz.doctype.setup_status.setup_runner import SETUP_RUNNER_STEPS
from hms_tz.hms_tz.setup_records.standard_records import load_records
from hms_tz.hms_tz.setup_records.workflows import WORKFLOWS_FILE, create_workflows


class FakeProgress:
	def __init__(self):
		self.added = 0

	def set_total(self, total):
		self.total = total

	def advance(self, count=1, added=0):
		self.added += added


class TestSetupWorkflows(FrappeTestCase):
	def setUp(self):
		self.data = load_records(WORKFLOWS_FILE)
		self.doctypes = [workflow["document_type"] for workflow in self.data["workflows"]]
		for name in frappe.get_all(
			"Workflow", filters={"document_type": ["in", self.doctypes]}, pluck="name"
		):
			frappe.delete_doc("Workflow", name, force=True)

	def get_workflow(self, document_type):
		name = next(w["workflow_name"] for w in self.data["workflows"] if w["document_type"] == document_type)
		return frappe.get_doc("Workflow", name)

	def run_step(self):
		progress = FakeProgress()
		create_workflows(None, progress)
		return progress

	def test_step_runs_before_the_permissions(self):
		self.assertEqual(SETUP_RUNNER_STEPS[-2]["key"], "workflows")
		self.assertEqual(len(SETUP_RUNNER_STEPS), 20)

	def test_each_document_type_gets_its_active_workflow(self):
		self.assertEqual(self.run_step().added, 5)
		for expected in self.data["workflows"]:
			workflow = frappe.get_doc("Workflow", expected["workflow_name"])
			self.assertTrue(workflow.is_active)
			self.assertEqual(len(workflow.states), len(expected["states"]))
			self.assertEqual(len(workflow.transitions), len(expected["transitions"]))
			self.assertTrue(frappe.get_meta(workflow.document_type).has_field("workflow_state"))

	def test_delivery_note_conditions_are_set(self):
		self.run_step()
		conditions = {
			row.action: row.condition
			for row in self.get_workflow("Delivery Note").transitions
			if row.condition
		}
		self.assertEqual(
			conditions,
			{
				"Return": "doc.is_return == 1",
				"Request Changes": 'doc.reference_doctype == "Patient Encounter"',
			},
		)

	def test_a_second_run_adds_nothing(self):
		self.run_step()
		self.assertEqual(self.run_step().added, 0)

	def test_a_workflow_the_site_already_has_is_kept(self):
		self.run_step()
		name = self.get_workflow("Lab Test").name
		frappe.db.set_value("Workflow", name, "is_active", 0)
		self.assertEqual(self.run_step().added, 0)
		self.assertFalse(frappe.db.get_value("Workflow", name, "is_active"))

	def test_existing_records_get_the_state_of_their_status(self):
		expected = {
			("Completed", 1): "Completed",
			("In Progress", 1): "In Progress",
			("Not Serviced", 1): "Submitted but Not Serviced",
			("Not Serviced", 0): "Not Serviced",
			("Pending", 1): "Pending",
		}
		names = {}
		for status, docstatus in expected:
			procedure = frappe.get_doc(
				{"doctype": "Clinical Procedure", "status": status, "docstatus": docstatus}
			)
			procedure.name = f"_Test Procedure {status} {docstatus}"
			procedure.db_insert()
			names[(status, docstatus)] = procedure.name

		self.run_step()

		for key, name in names.items():
			self.assertEqual(frappe.db.get_value("Clinical Procedure", name, "workflow_state"), expected[key])

	def test_returns_and_cancellations_need_the_lrpmt_returns_role(self):
		self.run_step()
		for document_type in ("Therapy Session", "Delivery Note"):
			roles = {
				row.allowed
				for row in self.get_workflow(document_type).transitions
				if row.action in ("Not Serviced", "Return", "Issue Returns")
			}
			self.assertEqual(roles, {"LRPMT Returns"})

	def test_a_lab_test_can_be_returned_before_its_results_are_submitted(self):
		self.run_step()
		states = {
			row.state for row in self.get_workflow("Lab Test").transitions if row.action == "Not Serviced"
		}
		self.assertLessEqual({"Lab Test Requested", "Sample Collected", "Sample Analyzed"}, states)

	def test_delivery_note_and_therapy_cannot_be_cancelled(self):
		self.run_step()
		for document_type in ("Therapy Session", "Delivery Note"):
			states = self.get_workflow(document_type).states
			self.assertNotIn("2", [str(row.doc_status) for row in states])

	def test_status_can_change_after_submit_where_a_transition_sets_it(self):
		for name in frappe.get_all(
			"Property Setter",
			filters={
				"doc_type": ["in", self.doctypes],
				"field_name": "status",
				"property": "allow_on_submit",
			},
			pluck="name",
		):
			frappe.delete_doc("Property Setter", name, force=True)

		self.run_step()

		for doctype in ("Lab Test", "Clinical Procedure"):
			self.assertTrue(frappe.get_meta(doctype).get_field("status").allow_on_submit, doctype)

import frappe
from frappe import _
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from hms_tz.hms_tz.setup_records.standard_records import load_records

WORKFLOWS_STEP = {
	"key": "workflows",
	"label": "Workflows",
	"method": "hms_tz.hms_tz.setup_records.workflows.create_workflows",
}
WORKFLOWS_FILE = "workflows.json"


def create_workflows(setting, progress):
	"""Setup runner step: add the healthcare workflows the site misses. They apply to every company."""
	data = load_records(WORKFLOWS_FILE)
	progress.set_total(len(data["workflows"]))
	created = 0
	for workflow in data["workflows"]:
		added = not has_workflow(workflow)
		if added:
			create_workflow(workflow, data["state_styles"])
			created += 1
		progress.advance(added=int(added))
	return _("{0} workflows created, {1} already set up").format(created, len(data["workflows"]) - created)


def has_workflow(workflow):
	"""A workflow of the same name, or any active one on the DocType, is the site's own choice."""
	return bool(
		frappe.db.exists("Workflow", workflow["workflow_name"])
		or frappe.db.exists("Workflow", {"document_type": workflow["document_type"], "is_active": 1})
	)


def create_workflow(workflow, state_styles):
	for row in workflow["states"]:
		add_missing(
			"Workflow State", row["state"], workflow_state_name=row["state"], style=state_styles[row["state"]]
		)
		add_role(row["allow_edit"])
	for row in workflow["transitions"]:
		add_missing("Workflow Action Master", row["action"], workflow_action_name=row["action"])
		add_role(row["allowed"])
	doc = frappe.get_doc(
		{
			"doctype": "Workflow",
			"workflow_state_field": "workflow_state",
			"is_active": 1,
			"send_email_alert": 0,
			**workflow,
		}
	)
	doc.create_custom_field_for_workflow_state()
	set_states_from_status(doc)
	doc.insert(ignore_permissions=True)
	allow_status_after_submit(doc)


def set_states_from_status(workflow):
	"""Give existing records the state matching their status.

	Frappe would otherwise put every record in the first state of its docstatus.
	"""
	for state in workflow.states:
		if state.update_field != "status":
			continue
		frappe.db.set_value(
			workflow.document_type,
			{
				"docstatus": state.doc_status,
				"status": state.update_value,
				workflow.workflow_state_field: ["is", "not set"],
			},
			workflow.workflow_state_field,
			state.state,
			update_modified=False,
		)


def allow_status_after_submit(workflow):
	"""A transition of a submitted record sets its status, which Frappe refuses unless the field allows it."""
	if not any(state.update_field == "status" and str(state.doc_status) == "1" for state in workflow.states):
		return
	if not frappe.get_meta(workflow.document_type).get_field("status").allow_on_submit:
		make_property_setter(workflow.document_type, "status", "allow_on_submit", 1, "Check")


def add_role(role):
	add_missing("Role", role, role_name=role, desk_access=1)


def add_missing(doctype, name, **values):
	if not frappe.db.exists(doctype, name):
		frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)

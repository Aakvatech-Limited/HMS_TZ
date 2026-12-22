import frappe

from hms_tz.api.setup import get_company_setup
from hms_tz.hms_tz.doctype.setup_status.catalogue import (
	SOURCE_STEPS,
	get_catalogue_source,
	get_used_source,
	set_catalogue_source,
)
from hms_tz.hms_tz.doctype.setup_status.setup_runner import (
	is_setup_running,
	start_setup,
	sync_run_steps,
)
from hms_tz.hms_tz.doctype.setup_status.setup_status import get_setup_status
from hms_tz.hms_tz.starter_catalogue.creator import SERVICE_GROUPS

STEP_FIELDS = ("step", "label", "app", "status", "done", "total", "added", "result", "error")


@frappe.whitelist()
def get_setup_run(company):
	"""The setup page banner, whether the runner is unlocked, and each runner step with its progress."""
	setup = get_company_setup(company)
	run = {"setting": setup["setting"], "settings_complete": setup["settings_complete"]}
	run.update(standard_records=get_standard_record_counts(company), steps=[], is_running=False)
	run["catalogue"] = None
	if not setup["setting"]:
		return run

	status = get_setup_status(setup["setting"])
	sync_run_steps(status)
	run["is_running"] = is_setup_running(setup["setting"])
	run["steps"] = [get_step_values(row) for row in status.run_steps]
	run["catalogue"] = get_catalogue_values(status)
	return run


def get_catalogue_values(status):
	"""The catalogue choices of the setting: the source, the one that is locked in, and the groups offered."""
	setting = status.hms_tz_setting
	return {
		"source": get_catalogue_source(setting),
		"sources": list(SOURCE_STEPS),
		"used_source": get_used_source(setting),
		"groups": [
			{"fieldname": flag, "label": doctype, "offered": status.get(flag)}
			for doctype, _name_field, flag in SERVICE_GROUPS
		],
	}


@frappe.whitelist(methods=["POST"])
def save_catalogue_choices(company, source=None, offers=None):
	"""Save the catalogue source and which service groups the facility offers."""
	frappe.has_permission("HMS TZ Setting", "write", throw=True)
	setting = frappe.db.get_value("HMS TZ Setting", {"company": company}, pluck="name")
	if not setting:
		frappe.throw(frappe._("Create the HMS TZ Setting of {0} first.").format(company))
	status = get_setup_status(setting)
	flags = {flag for _doctype, _name_field, flag in SERVICE_GROUPS}
	for flag, offered in frappe.parse_json(offers or {}).items():
		if flag not in flags:
			frappe.throw(frappe._("{0} is not a service group.").format(flag))
		status.set(flag, int(bool(offered)))
	status.save(ignore_permissions=True)
	if source:
		set_catalogue_source(setting, source)


def get_step_values(row):
	"""A run step for the page, with the title of the app that registered it."""
	app_title = frappe.get_hooks("app_title", app_name=row.app)[0] if row.app else None
	return {**{field: row.get(field) for field in STEP_FIELDS}, "app_title": app_title}


@frappe.whitelist(methods=["POST"])
def start_company_setup(company, from_step=None):
	"""Start setup, or try again from a failed step."""
	frappe.has_permission("HMS TZ Setting", "write", throw=True)
	setting = frappe.db.get_value("HMS TZ Setting", {"company": company})
	if not setting:
		frappe.throw(frappe._("Create the HMS TZ Setting of {0} first.").format(company))
	start_setup(setting, from_step)


def get_standard_record_counts(company):
	"""Counts of the standard records that HMS TZ creates in stage 1."""
	return {
		"insurers": frappe.db.count("Healthcare Insurance Company", {"company": company}),
		"plans": frappe.db.count("Healthcare Insurance Coverage Plan", {"company": company}),
		"schedules": frappe.db.count("Practitioner Schedule"),
		"room_types": frappe.db.count("Healthcare Room Type"),
	}

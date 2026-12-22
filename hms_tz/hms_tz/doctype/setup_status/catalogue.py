import frappe
from frappe import _

NHIF_SOURCE = "NHIF items"
STARTER_SOURCE = "Starter catalogue"
SOURCES = (NHIF_SOURCE, STARTER_SOURCE)


def get_catalogue_source(setting):
	"""The source the facility chose, or NHIF items when NHIF is on and the starter catalogue when it is off."""
	source = frappe.db.get_value("Setup Status", setting, "catalogue_source")
	if source:
		return source
	return (
		NHIF_SOURCE if frappe.db.get_value("HMS TZ Setting", setting, "enable_nhif_api") else STARTER_SOURCE
	)


def get_used_source(setting):
	"""The source that already created records, or None."""
	status = frappe.db.get_value(
		"Setup Status", setting, ["catalogue_source", "catalogue_locked"], as_dict=True
	)
	return status.catalogue_source if status and status.catalogue_locked else None


def lock_catalogue_source(setting, source):
	"""Remember that the source created records; a run again adds nothing, so the run steps cannot tell."""
	frappe.db.set_value("Setup Status", setting, {"catalogue_source": source, "catalogue_locked": 1})


def set_catalogue_source(setting, source):
	"""Choose the source; blocked once the other source has created records, so no service is made twice."""
	if source not in SOURCES:
		frappe.throw(_("{0} is not a catalogue source.").format(source))
	used = get_used_source(setting)
	if used and used != source:
		frappe.throw(
			_("The catalogue was already created from {0}. It cannot be changed to {1}.").format(used, source)
		)
	frappe.db.set_value("Setup Status", setting, "catalogue_source", source)


def get_skip_text(setting, source):
	"""Result text of a step whose source the facility did not choose; empty for the chosen source."""
	chosen = get_catalogue_source(setting)
	if chosen != source:
		return _("Skipped: the catalogue source is {0}").format(chosen)
	return ""


def check_source_allowed(company, source):
	"""Block work of a source the facility explicitly turned down."""
	setting = frappe.db.get_value("HMS TZ Setting", {"company": company})
	chosen = frappe.db.get_value("Setup Status", setting, "catalogue_source") if setting else None
	if chosen and chosen != source:
		frappe.throw(_("The catalogue source of {0} is {1}, not {2}.").format(company, chosen, source))

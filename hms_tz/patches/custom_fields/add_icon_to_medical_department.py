import json
import os
import re

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

# Name fragment to icon; the first match wins, so specific names come before general ones.
NAME_ICONS = [
	("accident", "ambulance"),
	("emergency", "ambulance"),
	("cardio", "heart-pulse"),
	("dental", "smile"),
	("derma", "hand-heart"),
	("optom", "glasses"),
	("eye", "eye"),
	("orthop", "bone"),
	("physio", "accessibility"),
	("pediatric", "baby"),
	("paediatric", "baby"),
	("obstetric", "venus"),
	("gynae", "venus"),
	("maternity", "venus"),
	("oncology", "ribbon"),
	("pathology", "microscope"),
	("psychiatr", "brain"),
	("neuro", "brain"),
	("pulmon", "wind"),
	("nephro", "droplets"),
	("urolog", "droplets"),
	("surg", "scissors"),
]
# Matched as whole words, since they are short enough to sit inside other names.
WORD_ICONS = {"ent": "ear", "ipd": "bed"}


def get_icons():
	"""The Lucide icons a Medical Department can use; the frontend build reads the same file."""
	with open(os.path.join(os.path.dirname(__file__), "medical_department_icons.json")) as icons_file:
		return json.load(icons_file)


def get_icon_for_name(name):
	"""The icon whose fragment the department name holds, else None."""
	name = name.lower()
	words = set(re.split(r"\W+", name))
	for word, icon in WORD_ICONS.items():
		if word in words:
			return icon
	return next((icon for fragment, icon in NAME_ICONS if fragment in name), None)


def execute():
	"""Add an icon to Medical Department for the Appointments page, and set one on each department by name."""
	create_custom_fields(
		{
			"Medical Department": [
				{
					"fieldname": "icon",
					"label": "Icon",
					"fieldtype": "Select",
					"options": "\n" + "\n".join(get_icons()),
					"insert_after": "department",
					"description": "Shown on the Appointments page; a stethoscope when empty.",
				}
			]
		},
		update=True,
	)
	for department in frappe.get_all("Medical Department", filters={"icon": ("is", "not set")}, pluck="name"):
		icon = get_icon_for_name(department)
		if icon:
			frappe.db.set_value("Medical Department", department, "icon", icon, update_modified=False)

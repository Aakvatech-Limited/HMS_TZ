from functools import cached_property

import frappe
from rapidfuzz import fuzz, process

from hms_tz.hms_tz.setup_screens.jubilee_items import normalize


class NHIFItems:
	"""The NHIF price package items downloaded for one company, to find the item of a service."""

	def __init__(self, company):
		self.company = company

	@cached_property
	def items(self):
		"""{item code: item name}; a code has a row per scheme, so only one of them is kept."""
		rows = frappe.get_all(
			"NHIF Price Package",
			filters={"company": self.company, "itemcode": ["is", "set"]},
			fields=["itemcode", "itemname"],
			distinct=True,
			as_list=True,
		)
		return {code: name or "" for code, name in rows}

	def search(self, text, service=None, limit=20):
		"""Items holding every word of the text in their name or code; those closest to it or the service first."""
		words = (text or "").lower().split()
		names = {
			code: normalize(name)
			for code, name in self.items.items()
			if all(word in f"{code} {name}".lower() for word in words)
		}
		hits = process.extract(normalize(text or service), names, scorer=fuzz.ratio, limit=limit)
		return [{"value": code, "description": self.items[code]} for _name, _score, code in hits]

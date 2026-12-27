import re
from difflib import SequenceMatcher
from functools import cached_property

import frappe
from rapidfuzz import fuzz, process

# Service type -> the category Jubilee writes in the names of its items for such services.
CATEGORIES = {
	"Lab Test Template": "Lab Fees",
	"Radiology Examination Template": "X-Ray",
	"Clinical Procedure Template": "Procedure Fees",
	"Therapy Type": "Procedure Fees",
	"Medication": "Prescription",
	"Consultation": "Consultation",
}
# "#", "%" and "+" after a word tell tests apart, such as ALY# (count) and ALY% (share).
WORDS = re.compile(r"\d+(?:\.\d+)?|[a-z]+[#%+]?")
# A close name is proposed from this score, when it leads the next item by the margin.
CLOSE_SCORE = 85
CLOSE_MARGIN = 3
SPELLINGS = {"uss": "ultrasound", "us": "ultrasound", "and": "", "of": "", "the": "", "with": ""}
# Numbers, symbols and single letters must be the same in close names, so a strength or "B" is never mistaken.
EXACT_PARTS = re.compile(r"\d+(?:\.\d+)?|[#%+]|(?<![a-z])[a-z](?![a-z])")


def normalize(name):
	"""A name as its words and numbers, so case, punctuation and "5mg" against "5 mg" do not matter."""
	return " ".join(WORDS.findall((name or "").lower()))


class JubileeItems:
	"""The Jubilee price package items downloaded for one company, to find the item of a service."""

	def __init__(self, company):
		self.company = company

	@cached_property
	def items(self):
		rows = frappe.get_all(
			"Jubilee Price Package",
			filters={"company": self.company, "itemcode": ["is", "set"]},
			fields=["itemcode", "itemname", "cleanname"],
		)
		return {
			row.itemcode: {
				# Jubilee names read "820:Name-Category - ( 700 TZS )".
				"label": re.sub(r"^\d+:", "", row.itemname or row.cleanname or ""),
				"name": normalize(row.cleanname or row.itemname),
			}
			for row in rows
		}

	@cached_property
	def codes_by_name(self):
		codes = {}
		for code, item in self.items.items():
			codes.setdefault(item["name"], []).append(code)
		return codes

	@cached_property
	def words(self):
		return {code: get_words(item["name"]) for code, item in self.items.items()}

	@cached_property
	def words_by_category(self):
		"""{service type: {code: words}}, filled as close names are asked for."""
		return {}

	def get_category_words(self, service_type):
		if service_type not in self.words_by_category:
			self.words_by_category[service_type] = {
				code: words for code, words in self.words.items() if self.is_of_category(code, service_type)
			}
		return self.words_by_category[service_type]

	def is_unlisted(self, code):
		"""Whether the downloaded items no longer list a service's code; never before any are downloaded."""
		return bool(code and self.items and code not in self.items)

	def get_label(self, code):
		return self.items.get(code, {}).get("label")

	def get_exact_code(self, service, service_type):
		"""The only item of the service's category with the service's name; None when none or several."""
		codes = [
			code
			for code in self.codes_by_name.get(normalize(service), [])
			if self.is_of_category(code, service_type)
		]
		return codes[0] if len(codes) == 1 else None

	def is_of_category(self, code, service_type):
		return f"-{CATEGORIES[service_type]} - (" in self.items[code]["label"]

	def get_close_code(self, service, service_type):
		"""The item of the service's category whose name is nearly the service's; None when unsure."""
		target = get_words(service)
		names = self.get_category_words(service_type)
		parts = sorted(EXACT_PARTS.findall(target))
		hits = [
			(score, code)
			for name, score, code in process.extract(target, names, scorer=fuzz.ratio, limit=5)
			if sorted(EXACT_PARTS.findall(name)) == parts
		]
		if not hits or hits[0][0] < CLOSE_SCORE:
			return None
		if len(hits) > 1 and hits[0][0] - hits[1][0] < CLOSE_MARGIN:
			return None
		return hits[0][1]

	def search(self, text, service=None, service_type=None, limit=20):
		"""Items holding every word of the text in their name or code; without text, those closest to the service."""
		words = (text or "").lower().split()
		if words:
			codes = [
				code
				for code, item in self.items.items()
				if all(word in f"{code} {item['label']}".lower() for word in words)
			]
		else:
			codes = [code for code in self.items if self.is_of_category(code, service_type)]
		target = normalize(text or service)
		codes.sort(
			key=lambda code: SequenceMatcher(None, target, self.items[code]["name"]).ratio(), reverse=True
		)
		return [{"value": code, "description": self.items[code]["label"]} for code in codes[:limit]]


def get_words(name):
	"""The words of a name in any order, with the usual spellings, such as "USS" and "X-Ray"."""
	words = normalize(name).replace("x ray", "xray").split()
	return " ".join(sorted(filter(None, (SPELLINGS.get(word, word) for word in words))))

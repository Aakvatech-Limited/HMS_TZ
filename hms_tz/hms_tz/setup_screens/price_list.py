from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords


class PriceList(CompanyRecords):
	"""Setup screen of the Price Lists, which all companies share; their Item Prices are not part of it.

	A price list is named by its price list name, so the name is fixed once it exists. The controller
	requires selling or buying.
	"""

	doctype = "Price List"
	company_field = None
	label = "price list"
	plural_label = "price lists"
	extra_fields = {
		"price_list_name": {"set_only_once": 1},
		"enabled": {},
		"selling": {},
		"buying": {},
	}
	match_field = "price_list_name"

from hms_tz.hms_tz.setup_screens.company_records import CompanyRecords


class ModeOfPayment(CompanyRecords):
	"""Setup screen of the Modes of Payment, which all companies share.

	Each mode holds one account per company. The screen shows and saves the screen company's account, and
	its setup step counts those rows. A mode is named by its own name, so the name is fixed once it exists.
	"""

	doctype = "Mode of Payment"
	company_field = None
	label = "mode of payment"
	plural_label = "modes of payment"
	extra_fields = {
		"mode_of_payment": {"set_only_once": 1},
		"type": {},
		"price_list": {
			"link_filters": [["Price List", "selling", "=", 1], ["Price List", "enabled", "=", 1]]
		},
		"enabled": {},
	}
	match_field = "mode_of_payment"
	company_table = "accounts"
	company_table_fields = {
		"default_account": {
			"reqd": 1,
			"link_filters": [
				["Account", "company", "=", "eval: doc.company"],
				["Account", "is_group", "=", 0],
				["Account", "account_type", "in", ["Bank", "Cash", "Receivable"]],
			],
		}
	}

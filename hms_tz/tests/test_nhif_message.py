from types import SimpleNamespace

from frappe.tests.utils import FrappeTestCase

from hms_tz.nhif.doctype.nhif_response_log.nhif_response_log import get_nhif_message


def reply(text):
	return SimpleNamespace(text=text)


class TestNHIFMessage(FrappeTestCase):
	def test_returns_the_message_key(self):
		text = '{"httpStatusCode": 400, "message": "Disease code is required", "errors": []}'
		self.assertEqual(get_nhif_message(reply(text)), "Disease code is required")

	def test_returns_the_capitalised_message_key(self):
		text = '{"StatusCode": 406, "Message": "Invalid Disease Code K040"}'
		self.assertEqual(get_nhif_message(reply(text)), "Invalid Disease Code K040")

	def test_returns_the_reason_phrase_without_a_message(self):
		self.assertEqual(get_nhif_message(reply('{"reasonPhrase": "Card not found"}')), "Card not found")

	def test_returns_the_whole_json_without_a_message(self):
		self.assertEqual(get_nhif_message(reply('{"status": 400}')), '{"status": 400}')

	def test_returns_plain_text_and_empty_replies_unchanged(self):
		self.assertEqual(get_nhif_message(reply("Service Unavailable")), "Service Unavailable")
		self.assertEqual(get_nhif_message(reply("")), "")

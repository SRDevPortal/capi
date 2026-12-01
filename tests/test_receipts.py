import unittest
from unittest.mock import MagicMock
from test_workflow import Doc, provider

class ReceiptWarningTests(unittest.TestCase):
    def classify(self, messages=None, **extra):
        body = {"events_received": 1}
        if messages is not None:
            body["messages"] = messages
        response = MagicMock(status_code=200)
        response.json.return_value = {"event_id": "E", "meta_http_status": 200, "meta_response": body, **extra}
        return provider.classify_delivery(Doc(delivery_transport="Make Webhook"),
            {"data": [{"event_id": "E"}]}, response)

    def test_invalid_session_never_verifies_or_stores_raw_text(self):
        status, info = self.classify(['test_event_code "SECRET" does not match an active Test Events session'])
        self.assertEqual(status, "Meta Accepted")
        self.assertTrue(info["test_session_invalid"])
        self.assertFalse(provider.test_receipt_result(status, info)[0])
        self.assertNotIn("SECRET", str(info))

    def test_missing_make_warning_metadata_never_verifies(self):
        self.assertFalse(provider.test_receipt_result(*self.classify())[0])

    def test_empty_messages_or_zero_count_verifies(self):
        self.assertTrue(provider.test_receipt_result(*self.classify([]))[0])
        self.assertTrue(provider.test_receipt_result(*self.classify(meta_warning_count=0))[0])

    def test_generic_warnings_preserve_receipt_but_block_verification(self):
        for result in (self.classify(["warning"]), self.classify(meta_warning_count=1)):
            self.assertEqual(result[0], "Meta Accepted")
            self.assertFalse(provider.test_receipt_result(*result)[0])

    def test_malformed_count_is_unknown(self):
        for value in (True, "0", -1):
            self.assertEqual(self.classify(meta_warning_count=value)[0], "Unknown")

    def test_zero_count_cannot_hide_messages(self):
        self.assertFalse(provider.test_receipt_result(*self.classify(["warning"], meta_warning_count=0))[0])

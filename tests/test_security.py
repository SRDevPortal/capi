"""Routing permissions: blank defaults must not block ordinary invoice saves."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from capi import security


class Doc(dict):
    def __init__(self, doctype="Sales Invoice", old=None, **values):
        super().__init__(values)
        self.doctype = doctype
        self.old = old

    def get_doc_before_save(self):
        return self.old

    def set(self, key, value):
        self[key] = value

    def __getattr__(self, key):
        return self.get(key)


class RoutingPermissionTests(unittest.TestCase):
    fields = ("capi_conversion_channel", "capi_event_source_url", "capi_client_user_agent")

    def setUp(self):
        enabled = patch.object(security, "is_enabled", return_value=True)
        enabled.start()
        self.addCleanup(enabled.stop)
        self.frappe = MagicMock()
        self.frappe.flags = SimpleNamespace(in_install=False)
        self.frappe.get_roles.return_value = ["Sales User"]
        self.frappe.throw.side_effect = PermissionError("Routing override denied")
        patcher = patch.object(security, "frappe", self.frappe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_new_invoice_with_blank_defaults_is_allowed(self):
        security.protect_routing(Doc(**dict.fromkeys(self.fields, "")))
        self.frappe.throw.assert_not_called()

    def test_existing_invoice_blank_representation_changes_are_allowed(self):
        for before, after in ((None, ""), ("", None)):
            with self.subTest(before=before, after=after):
                security.protect_routing(Doc(old=dict.fromkeys(self.fields, before),
                                            **dict.fromkeys(self.fields, after)))
        self.frappe.throw.assert_not_called()

    def test_actual_override_changes_remain_blocked_for_each_field(self):
        for field in self.fields:
            for before, after in ((None, "value"), ("value", "other"), ("value", ""), ("value", None)):
                with self.subTest(field=field, before=before, after=after):
                    with self.assertRaises(PermissionError):
                        security.protect_routing(Doc(old={field: before}, **{field: after}))
            with self.subTest(field=field, new_invoice=True):
                with self.assertRaises(PermissionError):
                    security.protect_routing(Doc(**{field: "value"}))

    def test_existing_override_unchanged_is_allowed(self):
        values = dict(zip(self.fields, ("Website", "https://example.com", "browser")))
        security.protect_routing(Doc(old=values.copy(), **values))
        self.frappe.throw.assert_not_called()

    def test_system_manager_can_change_overrides(self):
        self.frappe.get_roles.return_value = ["System Manager"]
        security.protect_routing(Doc(capi_conversion_channel="Website"))
        self.frappe.throw.assert_not_called()

    def test_blank_channel_account_is_allowed_and_clears_fetched_fields(self):
        doc = Doc(doctype="Chat Channel Account", capi_destination="", capi_page_id="old")
        security.protect_routing(doc)
        self.assertIsNone(doc["capi_page_id"])
        self.frappe.db.get_value.assert_not_called()
        self.frappe.throw.assert_not_called()

    def test_channel_account_destination_change_remains_blocked(self):
        with self.assertRaises(PermissionError):
            security.protect_routing(Doc(doctype="Chat Channel Account", capi_destination="Destination"))
        self.frappe.db.get_value.assert_not_called()

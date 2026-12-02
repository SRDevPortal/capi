"""Disabled CAPI must not affect business documents or start processing."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from test_workflow import api, attribution, events
from capi import security


class DisabledTests(unittest.TestCase):
    def test_business_hooks_return_before_touching_documents(self):
        hooks = [
            (security, "protect_routing", ()),
            (attribution, "capture_lead", ()),
            (attribution, "capture_encounter", ()),
            (attribution, "protect_customer", ()),
            (attribution, "before_rename", ("before_rename", "old", "new", True)),
            (events, "capture", ()),
        ]
        for module, name, args in hooks:
            with self.subTest(hook=name), patch.object(module, "is_enabled", return_value=False), \
                    patch.object(module, "frappe") as fake:
                document = MagicMock()
                getattr(module, name)(document, *args)
                self.assertEqual(document.mock_calls, [])
                self.assertEqual(fake.mock_calls, [])

    def test_disabled_trigger_dispatch_does_not_enqueue(self):
        with patch.object(events, "is_enabled", return_value=False), patch.object(events, "frappe") as fake:
            events.enqueue_trigger("trigger")
            self.assertEqual(fake.mock_calls, [])

    def test_disabled_jobs_do_not_read_lock_write_or_enqueue(self):
        for name, args in [("process_trigger", ("trigger",)), ("evaluate", ("invoice", None)),
                           ("enqueue_delivery", ("event",)), ("deliver", ("event",))]:
            with self.subTest(job=name), \
                    patch.object(api, "settings_doc", return_value=SimpleNamespace(enabled=0)), \
                    patch.object(api, "frappe") as fake:
                self.assertIsNone(getattr(api, name)(*args))
                self.assertEqual(fake.mock_calls, [])

    def test_manual_actions_require_enable_before_processing(self):
        actions = [("preview_invoice", ("invoice",)), ("verify_destination", ("destination",)),
                   ("test_destination", ("destination",)), ("process_pending", ()),
                   ("reprocess_trigger", ("trigger",)), ("reevaluate", ("event",)),
                   ("correct_acquisition", ("customer", "conversation", "reason")),
                   ("backfill_customers", ()),
                   ("reconcile_make_receipt", ("event", "{}", "reason"))]
        for name, args in actions:
            with self.subTest(action=name), \
                    patch.object(api, "settings_doc", return_value=SimpleNamespace(enabled=0)), \
                    patch.object(api, "frappe") as fake, patch.object(api, "provider") as provider:
                fake.throw.side_effect = RuntimeError("CAPI disabled")
                with self.assertRaisesRegex(RuntimeError, "CAPI disabled"):
                    getattr(api, name)(*args)
                fake.db.assert_not_called()
                self.assertEqual(fake.db.mock_calls, [])
                fake.get_doc.assert_not_called()
                fake.get_all.assert_not_called()
                self.assertEqual(provider.mock_calls, [])

    def test_missing_settings_doctype_is_disabled(self):
        with patch.object(events, "frappe") as fake:
            fake.db.exists.return_value = False
            self.assertFalse(events.is_enabled())
            fake.get_cached_doc.assert_not_called()

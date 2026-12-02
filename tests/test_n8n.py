"""N8N payload/receipt parity, URL safety, and legacy transport compatibility."""
import json
import socket
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import requests
import test_workflow as workflow
from test_workflow import Doc, provider
from capi import n8n_transport


class N8NTests(unittest.TestCase):
    def destination(self, **overrides):
        doc = Doc(delivery_transport="N8N", page_id="123", dataset_id="456", waba_id="",
                  graph_version="v27.0", matching_policy="Prefer CTWA, allow hashed matching",
                  configuration_revision=1)
        doc.update(overrides)
        secrets = {"n8n_webhook_url": "https://automation.example.com/webhook/capi-purchase",
                   "n8n_api_key": "synthetic-key", "access_token": "synthetic-meta-token"}
        doc.get_password = lambda field, **kwargs: secrets[field]
        return doc, secrets

    def test_legacy_and_new_labels_have_identical_snapshots_and_fingerprints(self):
        for old, new in (("Direct Meta", "Meta"), ("Make Webhook", "Make")):
            doc, _ = self.destination(delivery_transport=old)
            frozen = provider.snapshot(doc)
            fingerprint = provider.fingerprint(doc)
            doc.delivery_transport = new
            self.assertTrue(provider.configuration_matches(doc, frozen))
            self.assertEqual(provider.fingerprint(doc), fingerprint)
        doc, _ = self.destination(delivery_transport="Make")
        frozen = provider.snapshot(doc)
        doc.delivery_transport = "N8N"
        self.assertFalse(provider.configuration_matches(doc, frozen))

    def test_n8n_requires_meta_configuration_and_allows_missing_waba(self):
        doc, _ = self.destination()
        with patch.object(n8n_transport, "public_addresses", return_value=["8.8.8.8"]):
            provider.validate_delivery(doc)
            self.assertTrue(provider.verify(doc)[0])
        for fields in ({"page_id": ""}, {"dataset_id": ""}, {"graph_version": ""}, {"dataset_id": "not-numeric"},
                       {"waba_id": "invalid"}):
            doc, _ = self.destination(**fields)
            with self.assertRaises(ValueError):
                provider.validate_configuration(doc)

    def test_rejects_unsafe_and_test_urls(self):
        doc, secrets = self.destination()
        for url in ("http://example.com/webhook/capi", "https://localhost/webhook/capi",
                    "https://127.0.0.1/webhook/capi", "https://example.com:8443/webhook/capi",
                    "https://user:pass@example.com/webhook/capi", "https://example.com/webhook-test/capi",
                    "https://example.com/webhook/capi?token=secret", "https://example.com/webhook/capi#x",
                    "https://example.local/webhook/capi", "https://example.com/webhook/../admin"):
            with self.subTest(url=url):
                secrets["n8n_webhook_url"] = url
                with self.assertRaises(ValueError):
                    n8n_transport.configuration(doc)

    def test_rejects_private_or_mixed_dns_answers(self):
        for addresses in (["127.0.0.1"], ["10.0.0.1"], ["169.254.169.254"], ["::1"],
                          ["8.8.8.8", "192.168.1.1"], []):
            answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in addresses]
            with self.subTest(addresses=addresses), patch.object(socket, "getaddrinfo", return_value=answers):
                with self.assertRaises(ValueError):
                    n8n_transport.public_addresses("automation.example.com")

    def test_n8n_requires_safe_authentication_key(self):
        doc, secrets = self.destination()
        for key in ("has space", "line\nbreak", "x" * 513):
            secrets["n8n_api_key"] = key
            with self.assertRaises(ValueError):
                n8n_transport.configuration(doc)

    def test_n8n_blank_api_key_omits_authentication_header(self):
        doc, secrets = self.destination()
        secrets["n8n_api_key"] = ""
        self.assertEqual(n8n_transport.configuration(doc)[1], {"Content-Type": "application/json"})

    def test_payload_and_test_code_preserved_with_pinned_tls_and_no_retry(self):
        doc, _ = self.destination()
        payload = {"data": [{"event_id": "event", "event_time": 123}], "test_event_code": "TEST"}
        pool = MagicMock()
        pool.urlopen.return_value = MagicMock(status=200, data=b'{"ok": true}', headers={})
        with patch.object(n8n_transport, "public_addresses", return_value=["8.8.8.8"]), \
                patch.object(n8n_transport.urllib3, "HTTPSConnectionPool", return_value=pool) as constructor:
            response = provider.send(doc, payload)
        self.assertEqual(response.json(), {"ok": True})
        self.assertEqual(constructor.call_args.args, ("8.8.8.8",))
        self.assertEqual(constructor.call_args.kwargs["server_hostname"], "automation.example.com")
        self.assertEqual(constructor.call_args.kwargs["assert_hostname"], "automation.example.com")
        args = pool.urlopen.call_args.kwargs
        outbound = json.loads(args["body"])
        self.assertEqual(outbound["data"], payload["data"])
        self.assertEqual(outbound["test_event_code"], "TEST")
        self.assertEqual(outbound["meta"], {"dataset_id": "456", "graph_version": "v27.0", "access_token": "synthetic-meta-token"})
        self.assertNotIn("meta", payload)
        self.assertEqual(args["headers"]["x-capi-key"], "synthetic-key")
        self.assertNotIn("Authorization", args["headers"])
        self.assertFalse(args["retries"])
        self.assertFalse(args["redirect"])
        pool.close.assert_called_once()

    def test_network_error_is_sanitized_and_not_retried(self):
        doc, _ = self.destination()
        pool = MagicMock()
        pool.urlopen.side_effect = n8n_transport.urllib3.exceptions.HTTPError("secret-url")
        with patch.object(n8n_transport, "public_addresses", return_value=["8.8.8.8"]), \
                patch.object(n8n_transport.urllib3, "HTTPSConnectionPool", return_value=pool):
            with self.assertRaises(requests.RequestException) as error:
                provider.send(doc, {"data": []})
        self.assertNotIn("secret", str(error.exception))
        pool.urlopen.assert_called_once()
        pool.close.assert_called_once()

    def test_n8n_receipts_require_event_and_dataset_correlation(self):
        doc, _ = self.destination()
        payload = {"data": [{"event_id": "event"}]}
        receipt = {"event_id": "event", "dataset_id": "456", "meta_http_status": 200,
                   "meta_response": {"events_received": 1}, "meta_warning_count": 0}
        response = MagicMock(status_code=200)
        response.json.return_value = receipt
        status, info = provider.classify_delivery(doc, payload, response)
        self.assertEqual(status, "Meta Accepted")
        self.assertTrue(provider.test_receipt_result(status, info)[0])
        for update in ({"event_id": "wrong"}, {"dataset_id": "wrong"}, {"meta_http_status": "200"}):
            response.json.return_value = dict(receipt, **update)
            self.assertEqual(provider.classify_delivery(doc, payload, response)[0], "Unknown")
        response.json.return_value = {"accepted": True}
        self.assertEqual(provider.classify_delivery(doc, payload, response)[0], "Webhook Accepted")
        response.json.return_value = dict(receipt, meta_warning_count=1)
        status, info = provider.classify_delivery(doc, payload, response)
        self.assertFalse(provider.test_receipt_result(status, info)[0])

    def test_snapshot_never_contains_n8n_credentials(self):
        doc, secrets = self.destination()
        doc.update(secrets)
        frozen = json.dumps(provider.snapshot(doc))
        self.assertNotIn("synthetic-key", frozen)
        self.assertNotIn("https://", frozen)

    def test_form_schema_has_expected_options_and_encrypted_fields(self):
        path = Path(__file__).parents[1] / "capi/capi/doctype/capi_destination/capi_destination.json"
        schema = json.loads(path.read_text())
        fields = {f["fieldname"]: f for f in schema["fields"]}
        self.assertEqual(set(schema["field_order"]), set(fields))
        self.assertEqual(len(schema["field_order"]), len(fields))
        for name in ("dataset_id", "graph_version", "access_token", "page_id"):
            self.assertEqual(fields[name]["reqd"], 1)
            self.assertFalse(fields[name].get("depends_on"))
        for name in ("waba_id", "make_api_key", "n8n_api_key"):
            self.assertFalse(fields[name].get("reqd"))
            self.assertFalse(fields[name].get("mandatory_depends_on"))
        self.assertEqual(fields["connection_section"]["label"], "Meta Connection")
        self.assertNotIn("Expected Dataset", json.dumps(schema))
        self.assertEqual(fields["delivery_transport"]["options"].splitlines(), ["Meta", "Make", "N8N"])
        for name in ("n8n_api_key", "n8n_webhook_url", "make_api_key", "make_webhook_url", "access_token"):
            self.assertEqual(fields[name]["fieldtype"], "Password")


class DestinationMigrationTests(unittest.TestCase):
    def test_label_migration_is_idempotent_and_preserves_event_state(self):
        from capi import migrate_transport_labels
        rows = [{"delivery_transport": "Direct Meta", "configuration_revision": 7,
                 "transport_test_fingerprint": "verified", "access_token": "encrypted"},
                {"delivery_transport": "Make Webhook", "make_webhook_url": "encrypted"},
                {"delivery_transport": "N8N", "n8n_api_key": "encrypted"}]
        events = [{"destination_snapshot": '{"delivery_transport":"Make Webhook"}', "status": "Pending"}]
        old_events = json.dumps(events)
        def update(query, args):
            self.assertIn("UPDATE `tabCAPI Destination` SET delivery_transport", query)
            new, old = args
            for row in rows:
                if row["delivery_transport"] == old:
                    row["delivery_transport"] = new
        with patch.object(migrate_transport_labels, "frappe") as fake:
            fake.db.sql.side_effect = update
            migrate_transport_labels.execute()
            first = json.dumps(rows)
            migrate_transport_labels.execute()
            self.assertEqual(json.dumps(rows), first)
        self.assertEqual([row["delivery_transport"] for row in rows], ["Meta", "Make", "N8N"])
        self.assertEqual(rows[0]["configuration_revision"], 7)
        self.assertEqual(rows[0]["transport_test_fingerprint"], "verified")
        self.assertEqual(rows[1]["make_webhook_url"], "encrypted")
        self.assertEqual(json.dumps(events), old_events)

    def test_n8n_credentials_invalidate_verification_and_increment_revision(self):
        import importlib.util
        import sys
        import types
        document_module = types.ModuleType("frappe.model.document")
        document_module.Document = Doc
        path = Path(__file__).parents[1] / "capi/capi/doctype/capi_destination/capi_destination.py"
        spec = importlib.util.spec_from_file_location("destination_test_controller", path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe.model.document": document_module}):
            spec.loader.exec_module(module)
        for changed in ("n8n_webhook_url", "n8n_api_key"):
            with self.subTest(field=changed):
                old = Doc(delivery_transport="N8N", matching_policy="Prefer CTWA, allow hashed matching",
                          page_id="123", dataset_id="456", graph_version="v27.0", configuration_revision=4,
                          n8n_webhook_url="*****", n8n_api_key="*****",
                          transport_test_status="Verified", transport_test_fingerprint="previous",
                          verification_status="Configured")
                doc = module.CAPIDestination(old)
                doc.get_doc_before_save = lambda: old
                doc.is_new = lambda: False
                doc.is_dummy_password = lambda value: set(value) == {"*"}
                doc[changed] = "new-secret"
                doc.validate()
                self.assertEqual(doc.configuration_revision, 5)
                self.assertEqual(doc.verification_status, "Unverified")
                self.assertEqual(doc.transport_test_status, "Not Tested")
                self.assertIsNone(doc.transport_test_fingerprint)

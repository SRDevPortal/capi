"""Transactional installation smoke checks. No invoices changed, no HTTP calls.

Run with bench --site SITE execute capi.site_smoke.run. All test rows and
password entries are rolled back, and callbacks are discarded.
"""
import uuid
from unittest.mock import patch
import frappe
from capi import events
from capi.checks import verify


def run():
    frappe.only_for("System Manager")
    result = verify()
    if result["enabled"]:
        frappe.throw("Run this installation smoke check only while CAPI is disabled")
    prefix = "CAPI-SMOKE-" + uuid.uuid4().hex
    invoice = frappe.get_all("Sales Invoice", pluck="name", limit_page_length=1)
    destination_name = None
    try:
        dest = frappe.get_doc({
            "doctype": "CAPI Destination", "destination_name": prefix,
            "enabled": 0, "delivery_transport": "Meta", "page_id": "789",
            "waba_id": "123", "dataset_id": "456",
            "graph_version": "v27.0", "access_token": "synthetic-smoke-token",
        }).insert(ignore_permissions=True)
        destination_name = dest.name
        assert dest.verification_status == "Unverified"
        assert dest.get_password("access_token") == "synthetic-smoke-token"
        assert frappe.db.exists("__Auth", {"doctype": "CAPI Destination", "name": dest.name,
                                          "fieldname": "access_token"})
        result["password_roundtrip"] = True
        if invoice:
            doc = frappe._dict(doctype="Payment Entry", name=prefix,
                references=[frappe._dict(reference_doctype="Sales Invoice", reference_name=invoice[0])])
            with patch.object(events, "is_enabled", return_value=True), patch.object(events, "enqueue_trigger") as dispatch:
                events.capture(doc, "on_submit")
                events.capture(doc, "on_submit")
                triggers = frappe.get_all("CAPI Invoice Trigger", filters={"source_name": prefix}, pluck="name")
                assert len(triggers) == 1
                dispatch.assert_not_called()
                result["transaction_trigger_dedup"] = True
                event = frappe.get_doc({"doctype": "CAPI Conversion Event", "sales_invoice": invoice[0],
                                        "status": "Tested", "delivery_mode": "Local Preview",
                                        "destination": dest.name})
                if not frappe.db.exists("CAPI Conversion Event", {"sales_invoice": invoice[0]}):
                    event.insert(ignore_permissions=True)
                    frappe.db.savepoint("duplicate_event")
                    try:
                        frappe.get_doc({"doctype":"CAPI Conversion Event","sales_invoice":invoice[0],
                                        "status":"Tested"}).insert(ignore_permissions=True)
                    except (frappe.DuplicateEntryError, frappe.UniqueValidationError):
                        frappe.db.rollback(save_point="duplicate_event")
                        result["invoice_unique_constraint"] = True
                    else:
                        raise AssertionError("Duplicate invoice event was accepted")
                frappe.db.rollback()
                dispatch.assert_not_called()
                assert not frappe.db.exists("CAPI Invoice Trigger", {"source_name": prefix})
                result["rollback_discards_triggers_and_dispatch"] = True
        else:
            result["transaction_trigger_dedup"] = "No invoice available; skipped"
    finally:
        frappe.db.rollback()
    assert not frappe.db.exists("CAPI Destination", destination_name)
    assert not frappe.db.exists("__Auth", {"doctype": "CAPI Destination", "name": destination_name})
    result["synthetic_rows_removed"] = True
    return result



def transport_upgrade():
    """Rollback-only schema/encryption/worker smoke; blocks ALL outgoing HTTP."""
    import json
    import time
    from capi import api, provider
    frappe.only_for("System Manager")
    prefix = "CAPI-TRANSPORT-SMOKE-" + uuid.uuid4().hex
    before = frappe.get_single("CAPI Settings").as_dict()
    result = verify()
    try:
        with patch.object(provider.requests, "post", side_effect=AssertionError("No external requests")), \
             patch.object(provider.requests, "get", side_effect=AssertionError("No external requests")), \
             patch.object(frappe, "enqueue", side_effect=AssertionError("No jobs")):
            dest = frappe.get_doc({"doctype":"CAPI Destination", "destination_name":prefix,
                "enabled":1, "delivery_transport":"Make Webhook",
                "matching_policy":"Prefer CTWA, allow hashed matching", "page_id":"123",
                "waba_id":"", "dataset_id":"789", "graph_version":"v27.0",
                "access_token":"synthetic-meta-token",
                "make_webhook_url":"https://hook.us1.make.com/" + "a"*32,
                "make_api_key":"synthetic-smoke-key", "test_event_code":"TEST-SMOKE"}).insert(ignore_permissions=True)
            for field in ("make_webhook_url", "make_api_key", "access_token"):
                stored = frappe.db.get_value("__Auth", {"doctype":"CAPI Destination", "name":dest.name,
                                                        "fieldname":field}, "password", order_by="name")
                assert stored and stored != dest.get_password(field)
            result["make_secrets_encrypted"] = True
            assert provider.verify(dest)[0]  # Local Make verification MUST NOT call HTTP.
            original_revision = dest.configuration_revision
            dest.make_api_key = "rotated-synthetic-key"
            dest.save(ignore_permissions=True)
            assert dest.configuration_revision > original_revision
            assert dest.transport_test_status == "Not Tested"
            result["credential_rotation_invalidates_verification"] = True
            dest.reload()
            revision = dest.configuration_revision
            dest.save(ignore_permissions=True)
            assert dest.configuration_revision == revision
            dest.make_api_key = ""
            dest.save(ignore_permissions=True)
            assert dest.configuration_revision > revision
            assert provider.make_headers(dest) == {"Content-Type":"application/json"}
            assert provider.verify(dest)[0]
            result["make_without_key_waba_dataset_or_graph_version"] = True
            invoices = frappe.db.sql("""select si.name from `tabSales Invoice` si
                where not exists (select 1 from `tabCAPI Conversion Event` e where e.sales_invoice=si.name)
                limit 1""", as_dict=True)
            if invoices:
                invoice = frappe.get_doc("Sales Invoice", invoices[0].name)
                dest.verification_status = "Configured"
                frappe.db.set_value("CAPI Destination", dest.name, "verification_status", "Configured")
                body = {"data":[{"event_id":prefix,"event_time":int(time.time())}],"test_event_code":"TEST-SMOKE"}
                event = frappe.get_doc({"doctype":"CAPI Conversion Event", "sales_invoice":invoice.name,
                    "customer":invoice.customer,"source_encounter":invoice.get("source_encounter"),
                    "destination":dest.name,"status":"Pending","delivery_mode":"Meta Test Events",
                    "delivery_transport":"Make Webhook", "event_id":prefix,
                    "destination_snapshot":json.dumps(provider.snapshot(dest)),
                    "payload_snapshot":json.dumps(body)}).insert(ignore_permissions=True)
                from unittest.mock import MagicMock
                response = MagicMock(status_code=200)
                response.json.return_value = {"event_id":prefix,"dataset_id":"789",
                    "meta_http_status":200,"meta_response":{"events_received":1,"messages":[]}}
                settings = frappe._dict(enabled=1,delivery_mode="Meta Test Events")
                with patch.object(api,"current_context",return_value=(settings,invoice,frappe._dict(),"")), \
                     patch.object(provider,"send",return_value=response) as send, \
                     patch.object(frappe.db,"commit"):
                    api.deliver(event.name)
                    api.deliver(event.name)
                assert send.call_count == 1
                assert frappe.db.get_value("CAPI Conversion Event",event.name,"status") == "Tested"
                assert frappe.db.count("CAPI Delivery Attempt",{"conversion_event":event.name}) == 1
                result["persisted_worker_receipt_and_dedup"] = True
                frozen = provider.snapshot(dest)
                dest.reload()
                dest.delivery_transport = "Direct Meta"
                dest.waba_id = "456"
                dest.dataset_id = "789"
                dest.graph_version = "v27.0"
                dest.access_token = "synthetic-direct-token"
                dest.save(ignore_permissions=True)
                provider.validate_delivery(dest)
                assert dest.verification_status == "Unverified"
                assert not provider.configuration_matches(dest, frozen)
                result["used_make_destination_can_switch_to_direct"] = True
            else:
                result["persisted_worker_receipt_and_dedup"] = "No unused invoice; skipped"
    finally:
        frappe.db.rollback()
    assert not frappe.db.exists("CAPI Destination",prefix)
    assert not frappe.db.exists("__Auth",{"doctype":"CAPI Destination","name":prefix})
    after=frappe.get_single("CAPI Settings").as_dict()
    assert all(after.get(k)==before.get(k) for k in ("enabled","delivery_mode","allowed_invoice_statuses"))
    result["rolled_back"] = True
    result["events_sent"] = 0
    return result

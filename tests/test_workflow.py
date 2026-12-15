"""Isolated orchestration tests: fake Frappe, no DB or network."""
import importlib
import json
import sys
import types
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

class Doc(dict):
    def __getattr__(self, key):
        return self.get(key)
    def __setattr__(self, key, value):
        self[key] = value
    def precision(self, field):
        return 2
    def save(self, **kw):
        return self
    def insert(self, **kw):
        self.setdefault("name", "TRIGGER")
        return self

fake = types.ModuleType("frappe")
fake.whitelist = lambda: lambda fn: fn
fake.utils = types.SimpleNamespace(now_datetime=lambda:datetime(2026,11,25,10),
                                  get_datetime=lambda x:x,
                                  get_system_timezone=lambda:"Asia/Kolkata",
                                  cint=lambda x:int(x))
fake.throw = lambda msg: (_ for _ in ()).throw(ValueError(msg))
fake._dict = Doc
with patch.dict(sys.modules, {"frappe":fake}):
    api = importlib.import_module("capi.api")
    events = importlib.import_module("capi.events")
    provider = importlib.import_module("capi.provider")
    attribution = importlib.import_module("capi.attribution")
    payload = importlib.import_module("capi.payload")

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        for name in ("db","get_doc","get_all","get_cached_doc","get_single","get_roles",
                     "enqueue","log_error","only_for","new_doc"):
            setattr(fake,name,MagicMock())
        fake.local = types.SimpleNamespace(capi_trigger_invoices=None)
        fake.flags = types.SimpleNamespace()
        fake.session = Doc(user="Administrator")
        self.settings = Doc(enabled=1, delivery_mode="Local Preview", allowed_invoice_statuses="Paid",
                            installation_id="site-id")
        fake.get_single.return_value = self.settings
        fake.get_cached_doc.return_value = self.settings

    def invoice(self, **kw):
        return Doc(doctype="Sales Invoice", name="INV", customer="CUST",
                   source_encounter="ENC", docstatus=1,status="Paid",outstanding_amount=0,
                   currency="INR",grand_total=1200, **kw)

    def acquisition_save(self, doctype="CRM Lead", **changes):
        stored = Doc(capi_captured_at=datetime(2026, 12, 14, 13, 18, 14, 640064),
                     capi_acquisition_status="Verified", capi_source_conversation="00993010",
                     capi_ad_id=None, status="Fresh")
        incoming = Doc(json.loads(json.dumps(stored, default=str)))
        incoming.update(status="Follow up", capi_ad_id="")
        incoming.update(changes)
        incoming.doctype = doctype
        incoming.is_new = lambda: False
        incoming.get_doc_before_save = lambda: stored
        incoming.set = incoming.__setitem__
        attribution.protect_customer(incoming)
        return incoming

    def test_status_save_preserves_serialized_acquisition_values(self):
        for doctype in ("CRM Lead", "Customer"):
            with self.subTest(doctype=doctype):
                doc = self.acquisition_save(doctype)
                self.assertEqual(doc.status, "Follow up")
                self.assertEqual(doc.capi_captured_at, datetime(2026, 12, 14, 13, 18, 14, 640064))
                self.assertIsNone(doc.capi_ad_id)
                self.assertEqual(doc.capi_source_conversation, "00993010")

    def test_acquisition_guard_rejects_stale_or_changed_values(self):
        for changes in (
            {"capi_captured_at": "2026-12-14 13:18:14.640065"},
            {"capi_captured_at": None}, {"capi_captured_at": "invalid"},
            {"capi_source_conversation": "993010"}, {"capi_acquisition_status": "Unresolved"},
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "Reload the lead"):
                self.acquisition_save(**changes)
        with self.assertRaisesRegex(ValueError, "audited CAPI"):
            self.acquisition_save("Customer", capi_destination="another destination")

    def test_payment_and_journal_targets(self):
        pe=Doc(doctype="Payment Entry",references=[Doc(reference_doctype="Sales Invoice",reference_name="A"),
             Doc(reference_doctype="Sales Invoice",reference_name="A"),
             Doc(reference_doctype="Purchase Invoice",reference_name="B")])
        self.assertEqual(events.affected_invoices(pe),["A"])
        je=Doc(doctype="Journal Entry",accounts=[Doc(reference_type="Sales Invoice",reference_name="A")])
        self.assertEqual(events.affected_invoices(je),["A"])

    def test_reconciliation_ledger_targets(self):
        ledger=Doc(doctype="Payment Ledger Entry", against_voucher_type="Sales Invoice",
                   against_voucher_no="A",voucher_type="Payment Entry",voucher_no="PAY")
        self.assertEqual(events.affected_invoices(ledger),["A"])

    def test_after_commit_dedup_and_final_state(self):
        fake.db.get_value.return_value = Doc(status="Partly Paid",outstanding_amount=500,docstatus=1)
        fake.get_doc.side_effect = lambda data:Doc(data)
        events.capture(self.invoice(),"on_submit")
        fake.db.get_value.return_value = Doc(status="Paid",outstanding_amount=0,docstatus=1)
        events.capture(self.invoice(),"on_submit")
        fake.get_doc.assert_called_once()
        fake.db.set_value.assert_called_once()
        self.assertEqual(fake.db.set_value.call_args.args[2]["observed_status"],"Paid")
        fake.enqueue.assert_not_called()
        self.assertEqual(fake.db.after_commit.add.call_count,2) # clear + dispatch
        callback=fake.db.after_commit.add.call_args.args[0]
        callback()
        fake.enqueue.assert_called_once()
        self.assertTrue(fake.enqueue.call_args.kwargs["deduplicate"])

    def test_rollback_never_dispatches(self):
        fake.db.get_value.return_value=Doc(status="Paid",outstanding_amount=0,docstatus=1)
        fake.get_doc.side_effect=lambda data:Doc(data)
        events.capture(self.invoice(),"on_submit")
        fake.db.after_rollback.add.call_args.args[0]()
        fake.enqueue.assert_not_called()
        self.assertIsNone(fake.local.capi_trigger_invoices)

    def test_queue_failure_is_recoverable(self):
        fake.enqueue.side_effect=RuntimeError("offline")
        events.enqueue_trigger("T")
        fake.log_error.assert_called_once()

    def test_old_paid_invoice_remark_edit_is_not_new_purchase(self):
        inv=self.invoice()
        inv.get_doc_before_save=lambda:Doc(status="Paid",outstanding_amount=0)
        events.capture(inv,"on_update_after_submit")
        fake.get_doc.assert_not_called()

    def test_disabled_does_not_capture(self):
        self.settings.enabled=0
        events.capture(self.invoice(),"on_submit")
        fake.get_doc.assert_not_called()

    def test_late_partial_trigger_does_not_use_current_paid_time(self):
        trigger=Doc(name="T",status="Pending",observed_status="Partly Paid",observed_docstatus=1)
        fake.get_doc.return_value=trigger
        with patch.object(api,"evaluate") as evaluate:
            api.process_trigger("T")
        evaluate.assert_not_called()
        self.assertEqual(trigger.status,"Processed")

    def test_trigger_failure_keeps_request(self):
        trigger=Doc(name="T",status="Pending",observed_status="Paid",observed_outstanding=0,
                    observed_docstatus=1,sales_invoice="INV",occurred_at=fake.utils.now_datetime())
        fake.get_doc.return_value=trigger
        with patch.object(api,"evaluate",side_effect=RuntimeError("oops")):
            api.process_trigger("T")
        self.assertEqual(trigger.status,"Failed")
        fake.db.rollback.assert_called_once()

    def test_accepted_event_cannot_requalify(self):
        fake.db.get_value.return_value=Doc(name="E",status="Meta Accepted")
        with patch.object(api,"current_context") as context:
            self.assertEqual(api.evaluate("INV",fake.utils.now_datetime()),"E")
        context.assert_not_called()

    def test_existing_customer_destination_is_permanent(self):
        customer=Doc(name="C",capi_acquisition_status="Verified",capi_destination="A")
        fake.get_doc.return_value=customer
        self.assertIs(attribution.capture_customer("C","NEW-LEAD-FROM-B"),customer)
        fake.db.set_value.assert_not_called()

    def test_conflicting_unresolved_customer_is_not_overwritten(self):
        customer=Doc(name="C",capi_acquisition_status="Unresolved",capi_source_lead="OLD")
        fake.get_doc.return_value=customer
        attribution.capture_customer("C","NEW")
        self.assertEqual(fake.db.set_value.call_args.args[2:],
                         ("capi_acquisition_status","Conflict"))

    def test_missing_original_click_does_not_choose_later_conversation(self):
        fake.get_doc.return_value=Doc(name="L")
        fake.get_all.return_value=[
            Doc(name="old",creation=1,channel_account="A",ctwa_clid=None,source_id=None),
            Doc(name="new",creation=2,channel_account="B",ctwa_clid="later",source_id="ad")]
        self.assertIsNone(attribution.lead_snapshot("L"))
        fake.db.set_value.assert_not_called()

    def test_endpoint_is_meta_only(self):
        dest=Doc(graph_version="v27.0")
        self.assertEqual(provider.endpoint(dest,"123","events"),"https://graph.facebook.com/v27.0/123/events")
        for asset in ("https://evil","123?token=1","../x"):
            with self.assertRaises(ValueError):provider.endpoint(dest,asset,"events")

    def test_response_acceptance_and_uncertainty(self):
        for code,body,status in [(200,{"events_received":1},"Meta Accepted"),
                                  (200,{},"Unknown"),(503,{"error":{"code":2}},"Unknown"),
                                  (400,{"error":{"code":100}},"Failed")]:
            response=MagicMock(status_code=code)
            response.json.return_value=body
            actual,info=provider.classify(response)
            self.assertEqual(actual,status)
            self.assertNotIn("message",info)

    def test_token_not_in_url_or_body(self):
        dest=Doc(graph_version="v27.0",dataset_id="123")
        dest.get_password=lambda *a,**k:"secret"
        with patch.object(provider.requests,"post") as post:
            provider.send(dest,{"data":[]})
        self.assertNotIn("secret",post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"],"Bearer secret")
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    def test_matching_owned_contact_and_billing_address(self):
        inv=self.invoice(contact_mobile="+16505551212",contact_email="invoice@example.com",
                         contact_person="CONTACT",customer_address="ADDRESS")
        contact=Doc(first_name="Alice",last_name="Example",email_id="other@example.com")
        address=Doc(city="New York",state="NY",pincode="10001",country="United States")
        fake.get_doc.side_effect=lambda dt,name:contact if dt=="Contact" else address
        fake.db.get_value.return_value="us"
        settings=Doc(self.settings,send_phone=1,send_email=1,send_names=1,send_address=1,send_external_id=1)
        with patch.object(payload,"linked_to_customer",return_value=True):
            user,diagnostics=payload.sources(inv,settings)
        from capi.matching import digest
        self.assertEqual(user["em"],[digest("invoice@example.com")])
        self.assertEqual(user["country"],[digest("us")])
        self.assertNotIn("invoice@example.com",json.dumps(diagnostics))

    def test_unrelated_contact_and_address_not_used(self):
        inv=self.invoice(contact_person="C",customer_address="A")
        settings=Doc(self.settings,send_phone=1,send_email=1,send_names=1,send_address=1)
        with patch.object(payload,"linked_to_customer",return_value=False):
            user,_=payload.sources(inv,settings)
        self.assertEqual(user,{})
        fake.get_doc.assert_not_called()

    def test_whatsapp_payload_value_and_click_not_hashed(self):
        inv=self.invoice(capi_conversion_channel="WhatsApp")
        customer=Doc(capi_ctwa_clid="click")
        destination=Doc(waba_id="123")
        with patch.object(payload,"sources",return_value=({},[])):
            body,_,_=payload.build(inv,customer,destination,self.settings,datetime(2026,11,25,10))
        event=body["data"][0]
        self.assertEqual(event["custom_data"]["value"],1200)
        self.assertEqual(event["user_data"]["ctwa_clid"],"click")
        self.assertEqual(event["user_data"]["whatsapp_business_account_id"],"123")
        self.assertEqual(event["event_time"],payload.timestamp(datetime(2026,11,25,10)))
        self.assertNotIn("partner_agent",body)
        self.assertNotIn("ad_id",event["user_data"])

    def test_website_requires_real_browser_data(self):
        inv=self.invoice(capi_conversion_channel="Website")
        with patch.object(payload,"sources",return_value=({"em":["hash"]},[])):
            with self.assertRaisesRegex(ValueError,"Website"):
                payload.build(inv,Doc(capi_ctwa_clid="x"),Doc(),self.settings,datetime(2026,11,25))

    def test_nonmessaging_payload_has_no_messaging_channel(self):
        with patch.object(payload,"sources",return_value=({"em":["hash"]},[])):
            body,_,_=payload.build(self.invoice(capi_conversion_channel="Phone"),
                                    Doc(capi_ctwa_clid="x"),Doc(),self.settings,datetime(2026,11,25))
        self.assertEqual(body["data"][0]["action_source"],"phone_call")
        self.assertNotIn("messaging_channel",body["data"][0])

    def test_missing_click_blocks_even_with_phone(self):
        with self.assertRaisesRegex(ValueError,"click"):
            payload.build(self.invoice(capi_conversion_channel="WhatsApp"),Doc(),Doc(),
                          self.settings,datetime(2026,11,25))

class DeliverySafetyTests(unittest.TestCase):
    setUp = WorkflowTests.setUp
    invoice = WorkflowTests.invoice
    """Actual orchestrator with fake persistence and mocked external transport."""
    def setup_delivery(self):
        import time
        self.settings.delivery_mode = "Live"
        dest=Doc(name="D",enabled=1,verification_status="Verified",graph_version="v27.0",
                 waba_id="1",dataset_id="2",page_id="3")
        dest.get_password=lambda *a,**k:"synthetic"
        event=Doc(name="E",status="Pending",sales_invoice="INV",customer="CUST",
                  source_encounter="ENC",destination="D",delivery_mode="Live",
                  destination_snapshot=json.dumps({k:dest.get(k) for k in provider.ASSET_FIELDS}),
                  payload_snapshot=json.dumps({"data":[{"event_time":int(time.time())}]}))
        fake.get_doc.side_effect=lambda dt,name=None:Doc(dt) if isinstance(dt,dict) else (event if dt=="CAPI Conversion Event" else dest)
        return event,dest

    def test_delivery_rechecks_cancellation(self):
        event,dest=self.setup_delivery()
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"Invoice cancelled")), \
             patch.object(provider,"send") as send:
            api.deliver("E")
        send.assert_not_called()
        self.assertEqual(event.status,"Skipped")

    def test_live_delivery_does_not_query_other_conversion_apps(self):
        event,dest=self.setup_delivery()
        response=MagicMock(status_code=200)
        response.json.return_value={"events_received":1}
        fake.db.exists.side_effect=AssertionError("Unexpected cross-app lookup")
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"")), \
             patch.object(provider,"send",return_value=response) as send:
            api.deliver("E")
        send.assert_called_once()
        fake.db.exists.assert_not_called()
        self.assertEqual(fake.db.set_value.call_args.args[2]["status"],"Meta Accepted")

    def test_asset_change_never_reroutes_event(self):
        event,dest=self.setup_delivery()
        dest.dataset_id="OTHER"
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"")), \
             patch.object(provider,"send") as send:
            api.deliver("E")
        send.assert_not_called()
        self.assertIn("changed",event.detail)

    def test_unknown_network_result_never_retried(self):
        event,dest=self.setup_delivery()
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"")), \
             patch.object(provider,"send",side_effect=provider.requests.Timeout) as send:
            api.deliver("E")
            self.assertEqual(fake.db.set_value.call_args.args[2]["status"],"Unknown")
            event.status="Unknown"
            api.deliver("E")
        send.assert_called_once()
        fake.db.commit.assert_called_once()

    def test_mode_change_requires_explicit_action(self):
        event,dest=self.setup_delivery()
        self.settings.delivery_mode="Local Preview"
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"")), \
             patch.object(provider,"send") as send:
            api.deliver("E")
        send.assert_not_called()

    def test_success_is_receipt_not_attribution(self):
        event,dest=self.setup_delivery()
        response=MagicMock(status_code=200)
        response.json.return_value={"events_received":1,"fbtrace_id":"trace"}
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"")), \
             patch.object(provider,"send",return_value=response):
            api.deliver("E")
        self.assertEqual(fake.db.set_value.call_args.args[2]["status"],"Meta Accepted")

    def test_test_code_not_live(self):
        event,dest=self.setup_delivery()
        dest.test_event_code="TEST123"
        response=MagicMock(status_code=200)
        response.json.return_value={"events_received":1}
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"")), \
             patch.object(provider,"send",return_value=response) as send:
            api.deliver("E")
        self.assertNotIn("test_event_code",send.call_args.args[1])

    def test_meta_test_events_uses_code(self):
        event,dest=self.setup_delivery()
        self.settings.delivery_mode=event.delivery_mode="Meta Test Events"
        dest.test_event_code="TEST123"
        response=MagicMock(status_code=200)
        response.json.return_value={"events_received":1}
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"")), \
             patch.object(provider,"send",return_value=response) as send:
            api.deliver("E")
        self.assertEqual(send.call_args.args[1]["test_event_code"],"TEST123")
        self.assertEqual(fake.db.set_value.call_args.args[2]["status"],"Tested")

class VerificationTests(unittest.TestCase):
    def test_permission_denial_actionable_without_raw_message(self):
        ok, detail = provider.verification_result(403, {"error":{"code":200, "message":"secret-token"}}, "123")
        self.assertFalse(ok)
        self.assertIn("whatsapp_business_management", detail)
        self.assertIn("whatsapp_business_manage_events", detail)
        self.assertIn("system user", detail)
        self.assertNotIn("secret-token", detail)

    def test_expired_token(self):
        ok, detail = provider.verification_result(400, {"error":{"code":190}}, "123")
        self.assertFalse(ok)
        self.assertIn("expired", detail)

    def test_success_response_shapes(self):
        for body in ({"id":"123"}, {"data":[{"id":"123"}]}, {"data":{"id":"123"}}):
            self.assertTrue(provider.verification_result(200,body,"123")[0])

    def test_dataset_mismatch_is_distinct_from_permission_error(self):
        ok, detail = provider.verification_result(200, {"data":[{"id":"456"}]}, "123")
        self.assertFalse(ok)
        self.assertIn("Dataset mismatch", detail)
        self.assertIn("456", detail)

    def test_empty_and_unexpected_response(self):
        for body in ({}, {"data":[]}, {"data":None}, {"data":"unexpected"}, []):
            self.assertFalse(provider.verification_result(200,body,"123")[0])

    def test_bad_request_does_not_assert_asset_missing(self):
        ok, detail = provider.verification_result(400,{"error":{"code":100}},"123")
        self.assertFalse(ok)
        self.assertIn("token asset access",detail)

    def test_non_success_status_cannot_verify(self):
        self.assertFalse(provider.verification_result(503,{"id":"123"},"123")[0])

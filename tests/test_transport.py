"""Transport/matching regression tests. All network calls are mocked."""
import json
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch
import test_workflow as workflow
from test_workflow import Doc, fake, provider, payload, api, attribution


class TransportTests(unittest.TestCase):
    def destination(self, **values):
        d = Doc(name="D", delivery_transport="Make Webhook", dataset_id="123", waba_id="456",
                page_id="789", graph_version="v27.0", matching_policy="Prefer CTWA, allow hashed matching")
        d.update(values)
        d.get_password = lambda key, **kw: {
            "make_webhook_url": "https://hook.us1.make.com/" + "a"*32,
            "make_api_key": "synthetic-key", "access_token": "meta-secret"}[key]
        return d

    def response(self, body, code=200):
        r = MagicMock(status_code=code)
        r.json.return_value = body
        return r

    def receipt(self, **kw):
        b = dict(event_id="E", dataset_id="123", meta_http_status=200,
                 meta_response={"events_received":1,"fbtrace_id":"trace"})
        b.update(kw)
        return b

    def classify(self, body, code=200):
        return provider.classify_delivery(self.destination(), {"data":[{"event_id":"E"}]}, self.response(body, code))

    def test_make_sends_identical_payload_without_meta_token(self):
        body = {"data":[{"event_id":"E"}],"test_event_code":"TEST"}
        with patch.object(provider.requests,"post") as post:
            provider.send(self.destination(), body)
        kw = post.call_args.kwargs
        self.assertEqual(kw["json"]["data"], body["data"])
        self.assertEqual(kw["json"]["test_event_code"], body["test_event_code"])
        self.assertEqual(kw["json"]["meta"], {"dataset_id":"123", "graph_version":"v27.0", "access_token":"meta-secret"})
        self.assertNotIn("meta", body)
        self.assertEqual(kw["headers"]["x-make-apikey"],"synthetic-key")
        self.assertNotIn("Authorization", kw["headers"])
        self.assertNotIn("meta-secret", json.dumps(provider.snapshot(self.destination())))
        self.assertFalse(kw["allow_redirects"])

    def test_only_correlated_meta_receipt_is_accepted(self):
        self.assertEqual(self.classify(self.receipt())[0],"Meta Accepted")
        for kw in (dict(event_id="other"),dict(dataset_id="other"),dict(meta_http_status="200")):
            self.assertEqual(self.classify(self.receipt(**kw))[0],"Unknown")
        self.assertEqual(self.classify(self.receipt(),500)[0],"Unknown")

    def test_plain_ack_is_not_meta_acceptance(self):
        for body in ({}, {"events_received":1}, "Accepted", None):
            self.assertEqual(self.classify(body)[0],"Webhook Accepted")
        r = self.response(None); r.json.side_effect=ValueError
        self.assertEqual(provider.classify_delivery(self.destination(),{},r)[0],"Webhook Accepted")

    def test_meta_error_sanitized_and_retryable_only_when_explicit(self):
        status, info = self.classify(self.receipt(meta_http_status=400,
            meta_response={"error":{"code":100,"message":"secret PII"}}))
        self.assertEqual(status,"Failed")
        self.assertNotIn("secret",json.dumps(info))
        self.assertEqual(self.classify(None,500)[0],"Unknown")
        self.assertEqual(self.classify(self.receipt(meta_response={"error":"malformed"}))[0],"Unknown")

    def test_webhook_url_rejects_arbitrary_hosts_and_credentials(self):
        for url in ("http://hook.us1.make.com/"+"a"*32, "https://127.0.0.1/"+"a"*32,
                    "https://hook.us1.make.com.evil.test/"+"a"*32,
                    "https://hook.us1.make.com/"+"a"*32+"?token=x",
                    "https://user@hook.us1.make.com/"+"a"*32,
                    "https://hook.us1.make.com:443/"+"a"*32):
            d=self.destination(); d.get_password=lambda *a,**kw:url
            with self.assertRaises(ValueError):provider.webhook_url(d)

    def test_snapshot_contains_no_secrets_and_detects_transport_change(self):
        d=self.destination(); snap=provider.snapshot(d)
        self.assertNotIn("secret",json.dumps(snap))
        self.assertNotIn("hook.us1",json.dumps(snap))
        self.assertTrue(provider.configuration_matches(d,snap))
        d.delivery_transport="Direct Meta"
        self.assertFalse(provider.configuration_matches(d,snap))

    def test_legacy_snapshot_cannot_silently_switch_to_make(self):
        d=self.destination(); frozen={f:d.get(f) for f in provider.ASSET_FIELDS}
        self.assertFalse(provider.configuration_matches(d,frozen))
        d.delivery_transport="Direct Meta";d.matching_policy="CTWA required"
        self.assertTrue(provider.configuration_matches(d,frozen))
        d.configuration_revision=1
        self.assertFalse(provider.configuration_matches(d,frozen))

    def test_make_verify_never_posts_or_claims_meta_verification(self):
        with patch.object(provider.requests,"get") as get, patch.object(provider.requests,"post") as post:
            ok, detail=provider.verify(self.destination())
        self.assertTrue(ok);self.assertIn("locally",detail)
        get.assert_not_called();post.assert_not_called()

    def test_fallback_verification_reads_selected_dataset_only(self):
        d=self.destination(delivery_transport="Direct Meta")
        with patch.object(provider.requests,"get",return_value=self.response({"id":"123"})) as get, patch.object(provider.requests,"post") as post:
            self.assertTrue(provider.verify(d)[0])
        self.assertEqual(get.call_args.args[0],"https://graph.facebook.com/v27.0/123")
        post.assert_not_called()


class MatchingTests(unittest.TestCase):
    setUp=workflow.WorkflowTests.setUp
    invoice=workflow.WorkflowTests.invoice

    def build(self, customer=None, dest=None, matching=None, channel="WhatsApp"):
        with patch.object(payload,"sources",return_value=(matching if matching is not None else {"ph":["hash"]},[])):
            return payload.build(self.invoice(capi_conversion_channel=channel),customer or Doc(),
                dest or Doc(page_id="1",waba_id="2",matching_policy="Prefer CTWA, allow hashed matching",content_name="Order"),
                self.settings, datetime(2026,11,30))

    def test_fallback_page_and_phone_without_click(self):
        body, diagnostics, _=self.build()
        u=body["data"][0]["user_data"]
        self.assertEqual(u["page_id"],"1");self.assertNotIn("ctwa_clid",u)
        self.assertEqual(body["data"][0]["custom_data"]["content_name"],"Order")
        self.assertIn("Hashed",diagnostics[-1]["reason"])

    def test_weak_matching_and_missing_page_blocked(self):
        with self.assertRaisesRegex(ValueError,"phone or email"):self.build(matching={"country":["hash"]})
        with self.assertRaisesRegex(ValueError,"Page ID"):
            self.build(dest=Doc(waba_id="2",matching_policy="Prefer CTWA, allow hashed matching"))

    def test_click_preferred_and_not_hashed(self):
        body,diag,_=self.build(customer=Doc(capi_ctwa_clid="original"),matching={})
        self.assertEqual(body["data"][0]["user_data"]["ctwa_clid"],"original")
        self.assertEqual(diag[-1]["reason"],"CTWA")

    def test_test_code_frozen_and_live_omits_it(self):
        dest=Doc(page_id="1",waba_id="2",matching_policy="Prefer CTWA, allow hashed matching",test_event_code="TEST")
        self.assertNotIn("test_event_code",self.build(dest=dest)[0])
        self.settings.delivery_mode="Meta Test Events"
        self.assertEqual(self.build(dest=dest)[0]["test_event_code"],"TEST")

    def test_other_channel_does_not_send_whatsapp_identifiers(self):
        body,_,_=self.build(customer=Doc(capi_ctwa_clid="click"),channel="Phone")
        event=body["data"][0]
        self.assertEqual(event["action_source"],"phone_call")
        for key in ("ctwa_clid","page_id","whatsapp_business_account_id"):
            self.assertNotIn(key,event["user_data"])

    def test_original_no_click_source_kept_with_fallback_enabled(self):
        fake.get_doc.return_value=Doc(name="L")
        fake.get_all.return_value=[Doc(name="old",creation=1,channel_account="A",ctwa_clid=None,source_id=None),
                                   Doc(name="new",creation=2,channel_account="B",ctwa_clid="later",source_id="ad")]
        fake.db.get_value.side_effect=lambda dt,*args,**kw: "D" if dt=="Chat Channel Account" else "Prefer CTWA, allow hashed matching"
        result=attribution.lead_snapshot("L")
        self.assertEqual(result["capi_channel_account"],"A")
        self.assertIsNone(result["capi_ctwa_clid"])


class MakeDeliveryTests(unittest.TestCase):
    setUp=workflow.WorkflowTests.setUp
    invoice=workflow.WorkflowTests.invoice
    setup_delivery=workflow.DeliverySafetyTests.setup_delivery

    def test_live_requires_confirmed_transport_test(self):
        event,dest=self.setup_delivery()
        dest.delivery_transport="Make Webhook";event.destination_snapshot=json.dumps(provider.snapshot(dest))
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"")), patch.object(provider,"send") as send:
            api.deliver("E")
        self.assertIn("confirmed test",event.detail);send.assert_not_called()

    def test_accepted_and_unknown_and_webhook_receipts_never_replayed(self):
        for status in ("Meta Accepted","Unknown","Webhook Accepted","Sending"):
            event,dest=self.setup_delivery();event.status=status
            with patch.object(api,"current_context") as context:
                api.deliver("E")
            context.assert_not_called()
            with self.assertRaises(ValueError):api.reevaluate("E")

    def test_transport_revision_change_blocks_queued_event(self):
        event,dest=self.setup_delivery();event.destination_snapshot=json.dumps(provider.snapshot(dest))
        dest.configuration_revision=2
        with patch.object(api,"current_context",return_value=(self.settings,self.invoice(),Doc(),"")), patch.object(provider,"send") as send:
            api.deliver("E")
        self.assertIn("changed",event.detail);send.assert_not_called()


class ReconciliationTests(unittest.TestCase):
    setUp=workflow.WorkflowTests.setUp

    def setup_event(self):
        event=Doc(name="E",status="Unknown",destination="D",event_id="id",delivery_mode="Live",
                  destination_snapshot=json.dumps({"delivery_transport":"Make Webhook","dataset_id":"123"}),
                  payload_snapshot=json.dumps({"data":[{"event_id":"id"}]}))
        fake.get_doc.side_effect=lambda dt,name=None:Doc(dt) if isinstance(dt,dict) else event
        return event

    def test_reconcile_records_receipt_and_never_sends(self):
        self.setup_event()
        receipt=json.dumps({"event_id":"id","dataset_id":"123","meta_http_status":200,
                            "meta_response":{"events_received":1}})
        with patch.object(provider,"send") as send:
            result=api.reconcile_make_receipt("E",receipt,"Make run receipt")
        self.assertEqual(result,{"status":"Meta Accepted","events_sent":0})
        send.assert_not_called();fake.enqueue.assert_not_called()
        audit=fake.get_doc.call_args.args[0]
        self.assertEqual(audit["attempt_kind"],"Reconciliation")
        self.assertEqual(audit["recorded_by"],"Administrator")

    def test_reconcile_requires_matching_receipt_and_reason(self):
        self.setup_event()
        with self.assertRaises(ValueError):api.reconcile_make_receipt("E","{}","")
        with self.assertRaises(ValueError):api.reconcile_make_receipt("E","{}","run")
        fake.db.set_value.assert_not_called()

    def test_template_error_code_is_classified_without_raw_messages(self):
        d=Doc(delivery_transport="Make Webhook",dataset_id="123")
        response=MagicMock(status_code=200)
        response.json.return_value={"event_id":"id","dataset_id":"123","meta_http_status":400,
            "meta_error_code":100,"meta_error_subcode":1,"meta_response":{"events_received":0}}
        status,info=provider.classify_delivery(d,{"data":[{"event_id":"id"}]},response)
        self.assertEqual(status,"Failed");self.assertEqual(info["error_code"],100)

    def test_boolean_count_is_not_valid_meta_receipt(self):
        r=MagicMock(status_code=200);r.json.return_value={"events_received":True}
        self.assertEqual(provider.classify(r)[0],"Unknown")

    def test_cancellation_with_saved_acquisition_does_not_raise(self):
        helper=workflow.DeliverySafetyTests();helper.setUp()
        event,dest=helper.setup_delivery();event.attribution_snapshot=json.dumps({"capi_destination":"D"})
        with patch.object(api,"current_context",return_value=(helper.settings,helper.invoice(),None,"Invoice cancelled")), patch.object(provider,"send") as send:
            api.deliver("E")
        self.assertEqual(event.status,"Skipped");send.assert_not_called()


class ConditionalMakeConfigurationTests(unittest.TestCase):
    def destination(self, **kw):
        d=Doc(delivery_transport="Make Webhook",matching_policy="Prefer CTWA, allow hashed matching",
              page_id="123",dataset_id="456",waba_id=None,graph_version="v27.0")
        d.update(kw)
        d.get_password=lambda field,**options: "https://hook.us1.make.com/"+"a"*32 if field=="make_webhook_url" else ("synthetic-token" if field=="access_token" else None)
        return d

    def test_make_accepts_meta_connection_without_waba_or_webhook_api_key(self):
        d=self.destination()
        provider.validate_delivery(d)
        self.assertEqual(provider.make_headers(d),{"Content-Type":"application/json"})
        with patch.object(provider.requests,"post") as post:
            provider.send(d,{"data":[]})
        self.assertNotIn("x-make-apikey",post.call_args.kwargs["headers"])

    def test_make_still_requires_page_dataset_and_ctwa_identity(self):
        for kw in ({"page_id":None},{"dataset_id":"invalid"},{"waba_id":"invalid"}):
            with self.assertRaises(ValueError):provider.validate_configuration(self.destination(**kw))

    def test_direct_requires_version_and_token_without_waba(self):
        d=self.destination(delivery_transport="Direct Meta",graph_version=None)
        d.get_password=lambda *a,**k:None
        with self.assertRaises(ValueError):provider.validate_delivery(d)
        d.graph_version="v27.0"
        with self.assertRaisesRegex(ValueError,"access token"):provider.validate_delivery(d)
        d.get_password=lambda *a,**k:"synthetic-token"
        provider.validate_delivery(d)
        with patch.object(provider.requests,"post") as post:
            provider.send(d,{"data":[]})
        self.assertEqual(post.call_args.args[0],"https://graph.facebook.com/v27.0/456/events")
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"],"Bearer synthetic-token")

    def test_hashed_payload_omits_stored_waba_and_ctwa_allows_it_absent(self):
        helper=workflow.WorkflowTests();helper.setUp()
        inv=helper.invoice(capi_conversion_channel="WhatsApp")
        with patch.object(payload,"sources",return_value=({"em":["hash"]},[])):
            body,_,_=payload.build(inv,Doc(),self.destination(waba_id="789"),helper.settings,datetime(2026,12,1))
            self.assertNotIn("whatsapp_business_account_id",body["data"][0]["user_data"])
            for transport in ("Meta", "Make", "N8N"):
                dest = self.destination(delivery_transport=transport, matching_policy="CTWA required", graph_version="v27.0")
                provider.validate_configuration(dest)
                body,_,_=payload.build(inv,Doc(capi_ctwa_clid="click"),dest,helper.settings,datetime(2026,12,1))
                self.assertEqual(body["data"][0]["user_data"]["ctwa_clid"], "click")
                self.assertNotIn("whatsapp_business_account_id",body["data"][0]["user_data"])

    def test_direct_ctwa_without_waba_verifies_dataset_access(self):
        dest = self.destination(delivery_transport="Meta", matching_policy="CTWA required", graph_version="v27.0")
        dest.get_password = lambda *a, **k: "synthetic-token"
        response = MagicMock(status_code=200)
        response.json.return_value = {"id": "456"}
        with patch.object(provider.requests, "get", return_value=response) as get:
            self.assertTrue(provider.verify(dest)[0])
        self.assertEqual(get.call_args.args[0], "https://graph.facebook.com/v27.0/456")


class RequiredMetaConnectionTests(unittest.TestCase):
    def test_all_transports_require_meta_fields(self):
        helper=ConditionalMakeConfigurationTests()
        for transport in ("Meta", "Make", "N8N"):
            for field in ("dataset_id", "graph_version", "page_id"):
                with self.subTest(transport=transport, field=field):
                    d=helper.destination(delivery_transport=transport, **{field: ""})
                    with self.assertRaises(ValueError):provider.validate_configuration(d)
            d=helper.destination(delivery_transport=transport)
            d.get_password=lambda *a, **k: None
            with self.assertRaisesRegex(ValueError,"access token"):provider.validate_delivery(d)

    def test_direct_without_dataset_is_rejected(self):
        d=Doc(delivery_transport="Direct Meta",page_id="123",waba_id="456",graph_version="v27.0")
        with self.assertRaisesRegex(ValueError,"Dataset ID"):provider.validate_configuration(d)

    def test_configured_make_dataset_is_still_cross_checked(self):
        d=Doc(delivery_transport="Make Webhook",dataset_id="123")
        response=MagicMock(status_code=200)
        response.json.return_value={"event_id":"E","dataset_id":"456","meta_http_status":200,"meta_response":{"events_received":1}}
        body={"data":[{"event_id":"E"}]}
        self.assertEqual(provider.classify_delivery(d,body,response)[0],"Unknown")
        response.json.return_value["dataset_id"]="123"
        status,info=provider.classify_delivery(d,body,response)
        self.assertEqual(status,"Meta Accepted")
        self.assertTrue(info["dataset_cross_checked"])

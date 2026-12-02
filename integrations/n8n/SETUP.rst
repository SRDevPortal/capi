CAPI to Meta through N8N
=======================
Import capi-to-meta.workflow.json using Import from File. It is inactive and
contains no credentials. Validate the import on your installed N8N version.

1. Import the bundled inactive workflow. Dataset ID, Graph API Version and Meta
   Access Token now come from the incoming meta object; there are no hard-coded
   dataset/version placeholders or separate Meta credential to configure.
   Auto mode preserves test_event_code; requests without it are Live.
2. Webhook authentication is optional. With a key, create a Header Auth credential
   for CAPI Webhook: name x-capi-key, value your chosen key. Without a key, change
   CAPI Webhook Authentication to None and leave ERP Webhook API Key blank.
3. Publish/activate the workflow. In CAPI Destination select N8N and enter its
   Production Webhook URL. Use HTTPS port 443 and /webhook/... on a public hostname.
   Test URLs, private/local networks, redirects, URL credentials and queries are refused.
4. In Meta Connection enter Dataset ID, Graph API Version, Access Token and Page ID.
   WABA ID is optional. Receipts are checked against that same Dataset ID.
   Send to Meta reads incoming meta.access_token into its Authorization header;
   it sends only data and optional test_event_code to the Meta events endpoint.
   Execution persistence is disabled in the template because the webhook receives
   credentials. Manual debugging can display the incoming token; avoid exporting it.
5. Save configuration while CAPI is disabled. To test, select Local Preview in
   CAPI Settings before enabling CAPI. Add a current Meta Test Event Code to the
   destination, save, then use Verify Connection and Send Test Event. The test
   action sends synthetic data with that code even in Local Preview. Normal
   invoice processing in Local Preview never sends externally. Confirm the test
   in Meta Events Manager before selecting Meta Test Events or Live processing.
6. Keep automatic HTTP retries disabled. Set your proxy timeout above the
   40-second Meta timeout. CAPI waits up to 70 seconds for the webhook response.

Payload and receipt
-------------------
The workflow preserves event IDs, event times, hashes and payload fields. It
supports WhatsApp, phone, physical-store and website Purchase events. It never
hashes customer information again or regenerates the conversion timestamp.
The response includes event_id, dataset_id, meta_http_status, meta_response and
meta_warning_count. An outer HTTP 200 alone is not Meta acceptance. Missing,
conflicting or uncorrelated receipts must be investigated, not blindly retried.
Use Reconcile Webhook Receipt on uncertain CAPI events once a correlated result
is available; that action records the receipt without sending another request.

Use one workflow per destination/dataset/token combination. Page ID does not
select a dataset automatically. An N8N Test URL does not make an event Meta test
traffic; only test_event_code does that.

Delivery limits
---------------
The bundled workflow has no persistent idempotency store. Stable IDs are preserved
and CAPI prevents automatic replay of uncertain sends, but manual workflow retries
can still forward again. Before enabling independent retries or additional senders,
add a durable atomic claim keyed by dataset + mode + event_name + event_id and
cache completed receipts. Block uncertain/in-progress claims. Do not use workflow
static data as a lock or restart whole executions after a timeout.

No N8N workflow is imported or published by installing CAPI. No Meta requests are
made during install or migration. Import, credentials and Meta acceptance must be
verified in your own environment.

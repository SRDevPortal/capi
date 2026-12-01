CAPI to Meta through n8n
========================
Import capi-to-meta.workflow.json using Import from File. It is inactive and
contains no credentials. Uses core Webhook, Code, If, HTTP Request and Respond
nodes. Validate import on your installed n8n version before publishing.

1. Create a Header Auth credential for the inbound webhook: name x-capi-key,
   value your generated private key. Select it in CAPI Webhook.
2. Create a SEPARATE Header Auth credential for Meta: name Authorization,
   value Bearer YOUR_META_ACCESS_TOKEN. Select it in Send to Meta. Do not paste
   tokens into code or URL. Replace previously exposed tokens before use.
3. Config uses dataset_id 1634164988755252, graph_version v21.0 and mode Live.
   Page ID is read from incoming user_data.page_id; WABA is not required or added.
   Optional ctwa_clid is forwarded unchanged. Dataset ID is the
   endpoint target, not an extra required field in the incoming JSON. Meta may
   upgrade a deprecated API version even when the URL specifies v21.0.
4. In Live the payload has only data, with no test_event_code. Supplying a test
   code is rejected rather than silently turning a synthetic test into live data.
   For synthetic testing duplicate the workflow, use a different webhook path,
   set mode Test and send the active session's test_event_code. The n8n Test URL
   alone does NOT make a Meta event test traffic.
5. Listen for Test Event and POST the existing Postman JSON to the displayed Test
   URL with Content-Type application/json and x-capi-key. Payload values must be
   substituted: no literal {{variables}}, asterisks or escaped JSON strings.
   Phone/email/name/country must already be normalized and SHA-256 hashed. The
   workflow does not hash again, regenerate timestamps or change event IDs.
6. Inspect the Meta response. Receipt includes event_id, dataset_id,
   meta_http_status, error codes, warning count, count received and trace ID.
   Outer HTTP 200 is only an envelope: check meta_http_status, events_received
   and meta_warning_count. Unknown outcomes return 502 and must be investigated.
7. Publish/activate and use the Production URL. Configure your n8n proxy timeout
   above the 40-second Meta timeout. Keep automatic HTTP retry disabled.

Multiple destinations
---------------------
Duplicate this workflow per Page/WABA/dataset/token combination and give each a
unique webhook path. Multiple Interakt accounts may share that destination.
The incoming Page ID is checked for numeric format, not ownership or association.
Meta validates the supplied identifiers against the configured dataset. Different
Page IDs do not automatically select different datasets. This template handles
WhatsApp Purchase events only.

Current ERP compatibility
-------------------------
CAPI v0.2 only accepts Make-hosted URLs in Make Webhook transport. This workflow
is usable with Postman now; it is NOT yet directly selectable in CAPI Destination.
An n8n transport update must add destination URL/auth fields, allowed HTTPS host
validation, conditional form fields, timeouts and correlated receipt handling.
Do not paste an n8n URL into the existing Make field or disable host checks.
The returned receipt already follows the CAPI Make receipt contract.

Delivery limits
---------------
This forwarding workflow has no persistent idempotency store. Stable event IDs
are preserved, but a second invocation sends again. Before unattended production
use, add a durable atomic claim keyed by dataset + mode + event_name + event_id
and cache completed receipts. Block concurrent/uncertain claims; do not replay
whole executions after a timeout. Do not use workflow static data as a lock.
CAPI's own invoice deduplication does not cover manual Postman retries.
No real Meta request or n8n account import was performed while building this file.

References
----------
https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/
https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/
https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.respondtowebhook/

CAPI Make delivery setup
========================

This is a setup template, not a connected or activated scenario. Import and
bind account-owned resources in Make before testing. No credentials, webhook
IDs, production datasets, or customer data are bundled. Import/runtime behavior
must be confirmed in your Make account; local tests cannot validate that UI.

One scenario per CAPI Destination
--------------------------------

1. Import capi-to-meta.blueprint.json into an inactive scenario. Keep instant
   execution, sequential processing, auto-commit ON, and incomplete execution
   auto-retry OFF. Never auto-retry the Meta HTTP module after an uncertain send.
2. Module 1: create a custom webhook. API Key authentication is optional; enable
   it if desired. Enable JSON pass-through. This intentionally exposes the raw body as ``1.value``;
   ERP still sends a normal JSON object with ``data``, not a value wrapper.
   Set the webhook URL in the destination. If authentication is enabled, enter
   the same API key; otherwise leave Make Webhook API Key blank.
3. Module 2: generate its JSON structure from sample-request.json. Require one
   data item with event_id and meta.dataset_id, meta.graph_version, meta.access_token.
   Keep test_event_code and user_data.ctwa_clid optional. Module 5 (Create JSON)
   needs a separate structure containing only data and optional test_event_code,
   preserving all fields within data. Configure it to omit absent optional values:
   Live requests must not acquire a blank/null test_event_code. Never include meta
   in module 5 or forward the original raw webhook body to Meta.
4. Create one data store using sample-data-store.json (state and receipt text).
   Bind modules 3 and 8 to it. Module 3 must ADD with overwrite disabled.
   Duplicate claims return 409 without reaching Meta; unfinished claims stay Sending.
5. Dataset and Graph version are mapped from 2.meta.dataset_id and
   2.meta.graph_version. The same dataset is used in the deduplication key and
   receipt. There is no separate Expected Dataset ID or hard-coded dataset.
6. Module 6 uses the mapped Authorization header: Bearer followed by
   2.meta.access_token. No separate stored Meta credential is needed. Its body
   is module 5 JSON, excluding connection credentials. Leave redirects OFF,
   timeout 40 seconds, parse response ON and stopOnHttpError OFF. Keep the
   scenario confidential so incoming credentials are not retained in run history.
7. Module 7: create the response JSON structure using sample-response.json.
   Keep numeric status/error/count fields numeric. This preserves only codes,
   count, trace, event ID, and dataset ID; it does not cache raw error messages.
8. Module 8 caches the receipt before module 9 returns it. Preserve the network
   error handler and duplicate handler. A storage failure after Meta accepted
   the request is uncertain; never replay the Meta module to recover it.
9. Enable the scenario for instant execution. In ERP, save the destination,
   Verify Destination (local configuration check), then use Send Synthetic Test
   Event with a valid Meta Test Event Code and Page ID. This is an explicit
   outgoing test. Check the intended dataset in Meta Events Manager.
10. Submit the identical synthetic request again: it must return 409 and must
    not execute the Meta HTTP module again. Check both a success and explicit
    rejection receipt before enabling Live. Do not enable auto-resume/retry.

ERP keeps Webhook Accepted separate from Meta Accepted. A 200 plain Accepted
is not delivery confirmation. A correlated events_received=1 receipt is needed.
A timeout remains Unknown even if Meta later receives the event. Inspect the
Make data-store receipt and run history; do not change to direct delivery to
replay the same invoice. Failed records require explicit reconciliation before
any data-store reset. Never clear accepted or uncertain claims.

The ERP Make read timeout is 70 seconds, while the Meta HTTP module uses 40.
A busy sequential queue may exceed that budget; the result then remains Unknown.
There is no scheduler, callback, polling, or automatic uncertain retry in v1.

If Make asks to reselect a module or data structure after import, select the
module with the same displayed name and retain the mappings above. Resource
IDs cannot be portable across Make accounts. The duplicate, error, and receipt
checks are mandatory before Live delivery.

References
----------
https://apps.make.com/gateway
https://apps.make.com/http
https://apps.make.com/json
https://developers.facebook.com/documentation/ads-commerce/conversions-api/business-messaging

Required ERP configuration
--------------------------
All routes require Dataset ID, Graph API Version, Access Token and Page ID.
Make also requires Webhook URL. WABA ID and Webhook API Key are optional.
The webhook receives these Meta credentials in meta at dispatch; CAPI stored event
and audit payloads exclude them. Existing scenarios must update their mappings
before Live delivery. A Test Event Code is required for synthetic/Meta test events.

Version 0.2 receipt contract
----------------------------
Return meta_warning_count as a NUMBER (0 when Meta messages is empty), as mapped
in module 7, or forward meta_response.messages as an array. Missing warning
metadata or any Meta warnings prevent test verification even when events_received
is 1. Raw warning text is not stored by ERP. Inspect Make for the full message.
An invalid test-session code must be corrected in the matching dataset/action
source Test Events session. Successful receipt is not proof of ad attribution.

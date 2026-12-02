# CAPI

Event-driven Meta conversion reporting for Frappe/ERPNext v15. This is a separate
app; it neither imports nor modifies the meta_conversion app.

## Installation

Install the package in the bench environment, register capi in sites/apps.txt,
then run:

    bench --site SITE install-app capi
    bench build --app capi
    bench --site SITE execute capi.checks.verify

Installation creates CAPI-owned DocTypes and capi_* custom fields. Defaults:
disabled, Local Preview, Paid only. Existing Meta tokens are not imported.
While disabled, CAPI business-document hooks and queued processing return without
processing or enforcing CAPI-specific restrictions. Manual preview, verification,
transport tests, correction, backfill and retry actions require Enabled. Settings
and destination configuration remain available so the app can be configured first.
Required apps: ERPNext, Healthcare, CRM, WA Chat Hub, with the clinic field
contract validated by capi.install.before_install.

## Settings and destinations

Open /app/capi-settings. Select invoice statuses, encounter types, sales types
and places using the multi-select controls. Sales types come from the existing
SR Sales Type master; encounter type/place choices come from Patient Encounter.
Keep Allowed Invoice Statuses set to Paid for fully paid invoices. Every filter group must match. Go Live filters invoice creation time;
it does not rewrite payment timestamps.

Create destinations at /app/capi-destination. All routes require Dataset ID,
Graph API Version, encrypted Access Token, and Page ID in Meta Connection.
WABA ID is optional and is included only for CTWA matching when supplied.
Make and N8N additionally require their encrypted Webhook URL; Webhook API Key
is optional. There is no separate Expected Dataset ID: receipts must match Dataset ID.
At dispatch only, webhook requests add a meta object containing dataset_id,
graph_version, and access_token. Make/N8N use it for the Meta URL and Authorization
header, and forward only data and optional test_event_code as the Meta body.
The token is never added to CAPI event snapshots or delivery audit records.
Leave Webhook API Key blank when webhook authentication is disabled.
Use separate destinations when Page, WABA, dataset or delivery configuration
changes. Several Interakt accounts may share a destination.

Verify Destination is read-only: strict Direct Meta checks WABA association when supplied, otherwise dataset access;
hashed-fallback Direct Meta checks access to the selected dataset; Make checks
local configuration only and displays Configured. It never creates/replaces a
dataset. Send Synthetic Test Event uses a mandatory Meta test code and example.com
identity, never customer/invoice data. Make and hashed-fallback Live delivery
require a confirmed transport test for the current configuration. Changing a
credential or configuration invalidates verification and freezes queued delivery
until explicitly re-evaluated. Used Page ID and populated Dataset/WABA IDs are immutable; create another
destination for different assets. Absent Dataset/WABA IDs can be filled, and Graph Version
can be changed, with verification reset and prepared-event configuration checks. Tokens are never copied to customers or conversion events.

Map each Chat Channel Account to a destination. These fields and invoice channel
overrides are System Manager-only. Multiple source accounts may share a verified
destination. Customer acquisition is captured from the earliest explicitly
linked conversation, not phone/name matching or the latest conversation.
The original destination remains unresolved if unmapped. Missing clicks are
allowed only when the destination explicitly enables hashed fallback. Channel
Account displays the linked Page, WABA, dataset and transport as read-only fields. The customer never
automatically switches acquisition because of a later enquiry.

The Patient.customer relationship must be explicit for automatic invoice
acquisition. Some legacy clinic flows reuse customers by name; CAPI intentionally
does not trust that inference. Use the audited Correct Meta Acquisition button
on Customer after verifying the original relationship.

## No scheduled scans

Sales Invoice, Payment Ledger Entry, Payment Entry and Journal Entry hooks create
CAPI Invoice Trigger rows in the accounting transaction. Per-transaction requests
are deduplicated and updated to the final observed state. Dispatch happens only
after commit. Workers reload committed invoice eligibility before preparing or
sending anything.

There is NO scheduler_events registration, cron, polling, or timed retry job.
Payment ledger hooks cover reconciliation/advance allocation paths that create
or save ledger records. Raw SQL changes bypassing normal ERPNext document events
are not an integration API and cannot trigger CAPI. In particular, changing an old
paid invoice's remarks is not treated as a new purchase.

Workers and Redis must be available. If queue dispatch fails, committed triggers
remain Pending. Process Pending Triggers queues up to 100 trigger requests and
100 pending deliveries per explicit action; it does not scan invoices. Failed
triggers have a Reprocess action. No Meta request is made inside payment posting.

## Payload

One event per Sales Invoice; every eligible repeat invoice uses the customer's
original acquisition destination. Value is full rounded invoice total (grand total
when rounded totals are disabled), not paid amount/outstanding. Currently INR only.
Draft, return, cancelled, non-positive invoices are excluded. Paid additionally
requires no positive outstanding balance at currency precision.

Invoice contact_mobile/contact_email take precedence over verified customer-linked
Contact values. Structured Contact names and customer-linked billing Address
city/state/postcode/country are optional. Country.code supplies ISO alpha-2.
National phone numbers require a known billing country; there is no implicit India
fallback. Fields are normalized and hashed once with SHA-256. Click/WABA identifiers
remain unhashed. Clinical data, street lines, company addresses, shipping-recipient
guesses and invoice item descriptions are excluded.

Choose exact Order Source + Encounter Place rules for actual purchase channel,
or set an invoice Conversion Channel override. Online alone is not WhatsApp.
Website events require the customer's actual conversion URL and user agent;
staff or server details are never substituted.

An event freezes its route, attribution, hashed matching data, value and occurrence
time. Original ad-click attribution is not guaranteed for repeat purchases.
New destinations default to Prefer CTWA, allow hashed matching. CTWA required remains available. Prefer CTWA, allow
hashed matching enables WhatsApp events without a click ID only with Page ID
and a valid hashed phone or email. Non-messaging purchases require a phone/email
and do not send WhatsApp-specific identifiers. A configured neutral content_name
is optional; item descriptions and clinical details are not inferred.

## Modes and recovery

Local Preview prepares events without HTTP calls. Preview Invoice displays hashed
payload fields, sources and omissions; its timestamp is illustrative only.
Meta Test Events requires a destination test-event code. Live omits that code.

Meta Accepted means receipt, not confirmed attribution. Timeouts, interrupted
Sending and uncertain server responses are never automatically replayed.
Only definitively Failed, Skipped, Local Preview or Tested records can be explicitly re-evaluated,
retaining the original occurrence time. Meta's seven-day event submission limit is
checked before sending. Each actual request writes a durable CAPI Delivery Attempt
before dispatch, then records a sanitized receipt. Local Preview has its own
status. Webhook Accepted means Make receipt only, never Meta acceptance.

Uncertain Make events have a Reconcile Make Receipt action: an administrator
pastes the cached correlated receipt and a reason. It records an audited result
without sending anything. Unknown direct delivery and refunds still require
external investigation; there is no automatic replay or refund reporting.

CAPI does not query or depend on meta_conversion settings or events. Its own
invoice uniqueness, send claims and receipt checks prevent repeats within CAPI.
It does not deduplicate against other senders. When moving production traffic,
stop the other sender and choose the go-live cutoff to avoid overlapping invoices.
The legacy settings import action has been removed; configure CAPI directly.

Customer corrections create a restricted CAPI Acquisition Audit. Conflicting
customer/lead merges are blocked. Destination/route changes never silently modify
prepared events; explicitly re-evaluate an unaccepted event if appropriate.

## Backfill and verification

Preview Customer Backfill examines the first 100 customers. For explicit paginated
administration use capi.api.backfill_customers(after_name=..., apply=False).
Only apply=True writes; missing/conflicting original evidence stays unresolved.
This resolves attribution only, never resends historical purchases.

    cd apps/capi
    ../../env/bin/python -m unittest discover -s tests -v

    bench --site SITE execute capi.site_smoke.run

The site smoke check requires CAPI disabled. It tests actual DocTypes, encrypted
password storage, transaction deduplication, invoice uniqueness and rollback using
synthetic rows, then rolls everything back. It does not post payments, change
invoice balances, send Meta events or require credentials.

Before Live, verify every destination/channel with Meta Test Events and review
dataset restrictions for the business. Keep the site encryption key securely
backed up with the database. Event snapshots contain hashed identifiers and are
restricted to System Managers.

## Make setup and upgrading

See integrations/make/SETUP.rst and capi-to-meta.blueprint.json. Bind the webhook,
data store and JSON structures in Make; no external resources are bundled
or activated. Meta connection details come from ERP. Module 5 constructs the
Meta event body without the credential object.
The scenario claims each event before sending and stores a sanitized receipt.
Disable automatic incomplete-execution retries. A successful test does not prove
ad attribution; inspect the correct dataset in Events Manager.

For an existing site (settings are preserved, no events queued):

    bench --site SITE execute capi.upgrade.run
    bench build --app capi
    bench --site SITE execute capi.site_smoke.transport_upgrade

The transport smoke check blocks HTTP and enqueue calls, uses synthetic database
records, and rolls back all writes. It can run without disabling operational
settings. Unit tests mock external requests; actual Make import and Meta receipt
must be validated after configuring your account resources.

## Meta reference

- https://developers.facebook.com/documentation/ads-commerce/conversions-api/parameters
- https://developers.facebook.com/documentation/ads-commerce/conversions-api/parameters/customer-information-parameters
- https://developers.facebook.com/documentation/ads-commerce/conversions-api/business-messaging

The interactive Payload Helper was unavailable during implementation; live payload
acceptance must be verified with the configured assets in Meta Test Events.


## Switching an existing destination from Make to Direct Meta

Keep the same Page and Dataset and customer/channel mappings. Resolve any uncertain
Make deliveries first; they must not be replayed through another transport.
Select Direct Meta, supply Dataset ID, optional WABA ID, Graph Version, and encrypted Meta
Access Token, then save. Make-only credentials become hidden and are not sent.
Verification is reset. Run Verify Destination and Send Synthetic Test Event with
a valid test code. Confirm the intended dataset before enabling Live. Existing
accepted events are not resent. Pending events with the old configuration are
blocked and need explicit re-evaluation if safe. No scheduler is introduced.

## Production release

See PRODUCTION.rst for installation, prerequisites, upgrade and rollback.
Version 0.2 prevents Meta warnings or missing Make warning metadata from marking a
test verified. Test Warning means receipt with an unverified test session.
Existing transport verification must be repeated. Meta may upgrade deprecated
API versions. Make controls its own endpoint version independently of ERP.


## Destination form and N8N

CAPI Destination uses Destination, Meta Connection, conditional Webhook,
Matching, and Testing & Status sections. Send Via offers Meta, Make and N8N.
Dataset ID, Graph API Version, Access Token and Page ID are required for every
route; WABA ID is optional. The shared Meta Connection remains visible.
Make/N8N require their Webhook URL and optionally an API key. N8N sends x-capi-key
only when supplied; Make uses x-make-apikey. N8N accepts public HTTPS production
URLs with DNS addresses checked and pinned for each request.
The global CAPI Enabled setting controls processing and test actions independently
of Use this destination. Configuration stays editable while processing is disabled.
Existing webhook destinations must supply missing Meta connection fields and
verify/test again. Update existing Make/N8N flows for the meta envelope before Live.
See integrations/n8n/SETUP.rst and integrations/make/SETUP.rst.

Run bench --site SITE migrate after deploying this version, then build assets and
restart web/workers using the normal deployment procedure. The migration renames
Direct Meta to Meta and Make Webhook to Make on destinations only. Existing event
snapshots, credentials, verification fingerprints and configuration revisions are
preserved. Changing the actual transport or credentials still invalidates
verification and blocks prepared events until explicitly reviewed.

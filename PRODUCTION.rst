CAPI 0.2.0 production installation
==================================

Prerequisites
-------------
Portable source release: no site configuration, credentials or customer records.
Requires Frappe/ERPNext v15, Python >=3.10, Healthcare, CRM and local wa_chat_hub
installed on the site, plus Redis and background workers. No scheduler required.
CAPI does not depend on meta_conversion. Currently INR invoices only.

The clinic schema in capi/install.py must exist: Sales Invoice order source/place;
Patient Encounter CRM lead/type/place/sales type; Chat Conversation lead/channel/
click/source fields; CRM Lead WhatsApp click/source; Patient.customer;
SR Sales Type and SR Lead Source masters. Encounter type/place fields must expose
Select choices. This is not a standalone app for stock Frappe. Preflight lists
missing fields/DocTypes; install their owning customizations first.

Fresh installation
------------------
Use the bench service account. Replace SITE and paths below. Back up first.
If apps/capi already exists, use the upgrade procedure instead of extraction.

::

    cd /path/to/frappe-bench
    bench --site SITE backup --with-files
    tar -xzf /path/to/capi-0.2.0.tar.gz -C apps
    ./env/bin/pip install -e ./apps/capi

Add capi exactly once to sites/apps.txt. Then:

::

    bench --site SITE execute capi.install.before_install
    bench --site SITE install-app capi
    bench build --app capi
    bench --site SITE clear-cache
    bench --site SITE execute capi.checks.verify
    bench --site SITE execute capi.site_smoke.run

Restart web/workers with the existing process manager (bench restart for a bench
managed production setup). Fresh settings are disabled, Local Preview, Paid only.

Configure each site
-------------------
1. In CAPI Settings choose allowed invoice statuses, encounter types, sales types,
   places and the go-live cutoff. Upgrades preserve existing selections.
2. Create a destination per Page/WABA/delivery configuration. For Make supply
   name, Page ID, Webhook URL and hashed fallback policy. API key is optional.
   Dataset is optional in ERP because Make selects it in its HTTP URL. Maintain
   WABA when known; a real CTWA click requires it. See integrations/make/SETUP.rst
   for the scenario template and required webhook/data store/JSON/credential bindings.
3. Map each Chat Channel Account to its destination. Multiple Interakt accounts
   may share one destination with the same Meta identity. Original customer
   acquisition stays fixed. Verify conversation-to-lead and Patient.customer links.
4. Add exact source/place channel rules, for example Whatsapp Meta + Online and
   Whatsapp + Online -> WhatsApp, using your site's source names. No matching
   rule skips an invoice unless its Conversion Channel override is selected.
5. Enable Local Preview and inspect a newly triggered eligible invoice's route,
   amount, original acquisition and hashed phone/email before external delivery.
6. Verify Destination and explicitly send a synthetic test using the current
   test code for the correct dataset/action source. Make must return a correlated
   receipt with numeric meta_warning_count (0 when none) or meta_response.messages.
   Plain Accepted is only Webhook Accepted. Warnings or missing warning metadata
   cannot verify a test. Confirm the test appears in Meta Events Manager.
7. Select Live and check one real eligible invoice through normal document/payment
   events. Live omits test_event_code. Old preview/test invoices are not replayed
   automatically. Stop other conversion senders to avoid overlapping invoices.

For multiple datasets use destination-specific Make scenarios/webhooks or
configure explicit routing in Make. One fixed dataset URL cannot select datasets
from Page ID automatically. Validate the blueprint bindings in your Make account.

Direct Meta
-----------
Select Direct Meta; fill Dataset ID, WABA ID, Graph Version and Meta Access Token.
Keep Page ID/matching policy, verify again and repeat the synthetic test.
Credentials use Frappe Password encryption with the target site's encryption key.
Back up that key securely with the database; never copy credentials from this
release or another site. Existing accepted events are not resent on switching.

New destinations default to v21.0 as requested. Direct mode sends the configured
version literally; Meta may upgrade deprecated versions. Make's version is set
in Make, independently of the ERP payload. Existing versions are preserved.

Upgrade
-------
Use a maintenance window. Record the settings, disable CAPI and drain in-flight
requests. Back up the database, files, encryption key and old app source. Extract
the release to a staging directory and review it; replace apps/capi with the
staged source, retaining the old source outside apps for rollback. Then:

::

    ./env/bin/pip install -e ./apps/capi
    bench --site SITE execute capi.upgrade.run
    bench build --app capi
    bench --site SITE clear-cache
    bench --site SITE execute capi.checks.verify
    bench --site SITE execute capi.site_smoke.transport_upgrade

Restart web/workers. Repeat destination verification: 0.2 invalidates old transport
fingerprints for the new warning-aware receipt contract. Upgrade preserves enabled,
mode, statuses and cutoff and sends no events. Restore intended settings after
verification. Upgrade every capi-installed site in the bench before resuming shared
workers: source is shared, but configuration and credentials are per-site.

Recovery and rollback
---------------------
No polling or automatic uncertain retries. Failed queue dispatch leaves Pending
triggers for the explicit Process Pending Triggers action. Investigate Sending,
Unknown, Webhook Accepted or Test Warning before replaying; use Reconcile Make
Receipt with the cached receipt when appropriate. CAPI deduplicates only its own
invoices, not other apps' deliveries.

Rollback: stop delivery/workers, restore old source and its matching database/files
backup, reinstall the package, rebuild and restart. Restoring a database cannot
undo Meta receipts. Reconcile events accepted since backup before resuming.

Validation boundaries
---------------------
Unit and rollback-only site smoke tests send no external events. The app bundle
still needs installation checks on each new target and a configured Make/Meta
receipt test. Receipt acceptance does not guarantee attribution. The source
includes tests and Make templates; no external resources are activated.

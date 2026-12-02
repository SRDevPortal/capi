"""Event-driven orchestration. No scheduled entrypoint is provided."""
import json
from datetime import datetime, timezone
import frappe
import requests
from capi import attribution, payload, provider, delivery_audit
from capi.rules import eligibility, values


def settings_doc():
    return frappe.get_single("CAPI Settings")


def current_context(invoice_name, resolve=False):
    settings = settings_doc()
    invoice = frappe.get_doc("Sales Invoice", invoice_name)
    encounter = (frappe.get_doc("Patient Encounter", invoice.source_encounter)
                 if invoice.get("source_encounter") else None)
    if not settings.go_live or frappe.utils.get_datetime(invoice.creation) < frappe.utils.get_datetime(settings.go_live):
        return settings, invoice, None, "Invoice predates go-live"
    reason = eligibility(invoice, encounter, settings, invoice.precision("outstanding_amount") or 2)
    if reason:
        return settings, invoice, None, reason
    customer = attribution.from_invoice(invoice) if resolve else frappe.get_doc("Customer", invoice.customer)
    if customer.get("capi_acquisition_status") != "Verified":
        return settings, invoice, customer, "Customer original acquisition is unresolved or conflicting"
    if not customer.get("capi_destination"):
        return settings, invoice, customer, "Missing original destination"
    return settings, invoice, customer, ""


def safe_detail(message):
    # Only application-generated explanations are passed here, never raw HTTP exceptions.
    return str(message)[:500]


def process_trigger(trigger_name):
    if not settings_doc().enabled:
        return
    frappe.db.sql("select name from `tabCAPI Invoice Trigger` where name=%s for update", trigger_name)
    trigger = frappe.get_doc("CAPI Invoice Trigger", trigger_name)
    if trigger.status != "Pending":
        return
    if not settings_doc().enabled:
        return
    # A delayed partial-payment trigger must not borrow a later paid state/time.
    observed = trigger.get("observed_status")
    if observed not in values(settings_doc().allowed_invoice_statuses) or trigger.observed_docstatus != 1:
        trigger.status, trigger.detail = "Processed", "Trigger did not observe a selected submitted invoice state"
        trigger.save(ignore_permissions=True)
        return
    if observed == "Paid" and round(float(trigger.observed_outstanding or 0), 2) > 0:
        trigger.status, trigger.detail = "Processed", "Trigger observed an outstanding balance"
        trigger.save(ignore_permissions=True)
        return
    frappe.db.savepoint("capi_processing")
    try:
        event = evaluate(trigger.sales_invoice, trigger.occurred_at)
        trigger.status = "Processed"
        trigger.conversion_event = event
        trigger.detail = "Invoice evaluated"
        trigger.save(ignore_permissions=True)
    except Exception:
        frappe.db.rollback(save_point="capi_processing")
        trigger.status = "Failed"
        trigger.detail = "Processing failed; inspect configuration and use Reprocess. No automatic retry."
        trigger.save(ignore_permissions=True)
        # Do not log source records, credentials, or raw payloads.
        frappe.log_error("CAPI trigger processing failed: " + trigger.name, "CAPI Processing")


def evaluate(invoice_name, occurred_at):
    if not settings_doc().enabled:
        return
    # Serialize independent requests for the same invoice before checking uniqueness.
    frappe.db.sql("select name from `tabSales Invoice` where name=%s for update", invoice_name)
    existing = frappe.db.get_value("CAPI Conversion Event", {"sales_invoice": invoice_name}, ["name", "status"], as_dict=True)
    if existing and existing.status != "Skipped":
        return existing.name
    settings, invoice, customer, reason = current_context(invoice_name, resolve=True)
    event = frappe.get_doc("CAPI Conversion Event", existing.name) if existing else frappe.new_doc("CAPI Conversion Event")
    event.sales_invoice = invoice_name
    event.customer = invoice.customer
    event.source_encounter = invoice.get("source_encounter")
    event.occurred_at = event.occurred_at or occurred_at
    event.delivery_mode = settings.delivery_mode
    event.status = "Skipped"
    if not reason:
        destination = frappe.get_doc("CAPI Destination", customer.capi_destination)
        if not destination.enabled:
            reason = "Destination is disabled"
        else:
            try:
                body, diagnostics, channel = payload.build(invoice, customer, destination, settings, event.occurred_at)
            except ValueError as exc:
                reason = str(exc)
            else:
                event.destination = destination.name
                event.event_id = body["data"][0]["event_id"]
                event.conversion_channel = channel
                event.payload_snapshot = json.dumps(body)
                event.mapping_diagnostics = json.dumps(diagnostics)
                event.attribution_snapshot = json.dumps({f: str(customer.get(f) or "") for f in attribution.FIELDS})
                event.destination_snapshot = json.dumps(provider.snapshot(destination))
                event.delivery_transport = provider.transport(destination)
                event.matching_method = next(d["reason"] for d in diagnostics if d["field"] == "matching_method")
                event.configuration_snapshot = json.dumps({
                    f: settings.get(f) for f in ("allowed_invoice_statuses", "encounter_types",
                                                 "sales_types", "encounter_places", "go_live")
                }, default=str)
                event.amount = float(body["data"][0]["custom_data"]["value"])
                event.status = "Local Preview" if settings.delivery_mode == "Local Preview" else "Pending"
    event.detail = safe_detail(reason or ("Local preview only; no request sent" if event.status == "Local Preview" else "Prepared"))
    event.save(ignore_permissions=True)
    if event.status == "Pending":
        frappe.db.after_commit.add(lambda name=event.name: enqueue_delivery(name))
    return event.name


def enqueue_delivery(name):
    if not settings_doc().enabled:
        return
    try:
        frappe.enqueue("capi.api.deliver", event_name=name, queue="short",
                       job_id="capi-delivery-" + name, deduplicate=True)
    except Exception:
        frappe.log_error("CAPI event remains Pending; use Process Pending Triggers.", "CAPI Dispatch")


def deliver(event_name):
    if not settings_doc().enabled:
        return
    frappe.db.sql("select name from `tabCAPI Conversion Event` where name=%s for update", event_name)
    event = frappe.get_doc("CAPI Conversion Event", event_name)
    if event.status != "Pending":
        return
    settings, invoice, customer, reason = current_context(event.sales_invoice)
    if not settings.enabled:
        return
    if event.delivery_mode != settings.delivery_mode or event.delivery_mode == "Local Preview":
        reason = "Delivery mode changed; explicitly re-evaluate before sending"
    if invoice.customer != event.customer or invoice.get("source_encounter") != event.source_encounter:
        reason = "Invoice customer or encounter changed after qualification"
    destination = frappe.get_doc("CAPI Destination", event.destination)
    frozen = json.loads(event.destination_snapshot)
    if not provider.configuration_matches(destination, frozen):
        reason = "Destination asset configuration changed after qualification"
    valid_statuses = ("Configured", "Verified") if provider.is_webhook(destination) else ("Verified",)
    if not destination.enabled or destination.verification_status not in valid_statuses:
        reason = "Destination must be enabled and verified"
    if event.delivery_mode == "Live" and (provider.is_webhook(destination)
            or destination.get("matching_policy") == "Prefer CTWA, allow hashed matching"):
        if (destination.get("transport_test_status") != "Verified"
                or destination.get("transport_test_fingerprint") != provider.fingerprint(destination)):
            reason = "Live delivery requires a confirmed test for this configuration"
    if customer is not None and event.get("attribution_snapshot"):
        original = json.loads(event.attribution_snapshot)
        if any(str(customer.get(f) or "") != original.get(f, "") for f in attribution.FIELDS):
            reason = "Customer original acquisition changed after qualification"
    body = json.loads(event.payload_snapshot)
    age = int(datetime.now(timezone.utc).timestamp()) - body["data"][0]["event_time"]
    if age < -60 or age > 7 * 86400:
        reason = "Conversion time is future-dated or older than Meta's seven-day submission limit"
    if event.delivery_mode == "Meta Test Events":
        if not destination.test_event_code:
            reason = "Missing Meta test-event code"
        else:
            body["test_event_code"] = destination.test_event_code
    if reason:
        event.status, event.detail = "Skipped", safe_detail(reason)
        event.save(ignore_permissions=True)
        return
    # Resolve credentials before the durable send claim, so configuration failures
    # cannot be mistaken for an ambiguous network send.
    try:
        provider.validate_delivery(destination)
    except ValueError as exc:
        event.status, event.detail = "Failed", safe_detail(exc)
        event.save(ignore_permissions=True)
        return
    attempt = delivery_audit.start(destination, body, event.delivery_mode, event.name)
    event.status = "Sending"
    event.detail = "Dispatch claimed; interrupted requests require reconciliation"
    event.save(ignore_permissions=True)
    frappe.db.commit()
    try:
        response = provider.send(destination, body)
        status, info = provider.classify_delivery(destination, body, response)
    except ValueError:
        status, info = "Failed", {"reason": "Invalid delivery configuration; no request sent"}
    except requests.RequestException:
        status, info = "Unknown", {"reason": "Network failure; reconcile before retrying"}
    delivery_audit.finish(attempt, status, info)
    if status == "Meta Accepted" and event.delivery_mode == "Meta Test Events":
        valid, test_detail = provider.test_receipt_result(status, info)
        record_transport_test(destination, valid, test_detail)
        status = "Tested" if valid else "Test Warning"
    frappe.db.set_value("CAPI Conversion Event", event.name, {
        "status": status, "response_summary": json.dumps(info),
        "detail": test_detail if status in ("Tested", "Test Warning") else status,
    })


@frappe.whitelist()
def preview_invoice(invoice_name):
    frappe.only_for("System Manager")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI in CAPI Settings first")
    settings, invoice, customer, reason = current_context(invoice_name)
    if reason:
        return {"eligible": False, "reason": reason}
    destination = frappe.get_doc("CAPI Destination", customer.capi_destination)
    try:
        body, diagnostics, channel = payload.build(invoice, customer, destination, settings, frappe.utils.now_datetime())
    except ValueError as exc:
        return {"eligible": False, "reason": str(exc)}
    return {"eligible": True, "preview_only": True, "time_is_preview": True,
            "destination": destination.name, "transport": provider.transport(destination), "channel": channel,
            "payload": body, "diagnostics": diagnostics}


@frappe.whitelist()
def verify_destination(destination_name):
    frappe.only_for("System Manager")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI in CAPI Settings first")
    destination = frappe.get_doc("CAPI Destination", destination_name)
    try:
        valid, detail = provider.verify(destination)
    except (requests.RequestException, ValueError):
        valid, detail = False, "Unable to verify destination. Check credentials, asset access, and transport configuration."
    frappe.db.set_value("CAPI Destination", destination.name, {
        "verification_status": ("Configured" if provider.is_webhook(destination) else "Verified") if valid else "Failed",
        "verification_detail": detail, "verified_at": frappe.utils.now_datetime()})
    return {"verified": valid, "detail": detail}


@frappe.whitelist()
def process_pending():
    frappe.only_for("System Manager")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI in CAPI Settings first")
    from capi.events import enqueue_trigger
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI processing first")
    for name in frappe.get_all("CAPI Invoice Trigger", filters={"status": "Pending"}, pluck="name", limit_page_length=100):
        frappe.db.after_commit.add(lambda name=name: enqueue_trigger(name))
    for name in frappe.get_all("CAPI Conversion Event", filters={"status": "Pending"}, pluck="name", limit_page_length=100):
        frappe.db.after_commit.add(lambda name=name: enqueue_delivery(name))
    return "Queued up to 100 pending triggers and 100 pending deliveries"


@frappe.whitelist()
def reprocess_trigger(trigger_name):
    frappe.only_for("System Manager")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI in CAPI Settings first")
    from capi.events import enqueue_trigger
    trigger = frappe.get_doc("CAPI Invoice Trigger", trigger_name)
    if trigger.status not in ("Failed", "Pending"):
        frappe.throw("Only failed or pending triggers can be reprocessed")
    frappe.db.set_value("CAPI Invoice Trigger", trigger.name, "status", "Pending")
    frappe.db.after_commit.add(lambda: enqueue_trigger(trigger.name))


@frappe.whitelist()
def reevaluate(event_name):
    frappe.only_for("System Manager")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI in CAPI Settings first")
    frappe.db.sql("select name from `tabCAPI Conversion Event` where name=%s for update", event_name)
    event = frappe.get_doc("CAPI Conversion Event", event_name)
    if event.status not in ("Skipped", "Local Preview", "Tested", "Failed"):
        frappe.throw("Accepted, sending, or uncertain events cannot be replayed")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI first")
    # Explicit correction of an unsent/rejected event; preserve occurrence time.
    frappe.db.set_value("CAPI Conversion Event", event.name, "status", "Skipped")
    return evaluate(event.sales_invoice, event.occurred_at)


@frappe.whitelist()
def correct_acquisition(customer_name, conversation_name, reason):
    frappe.only_for("System Manager")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI in CAPI Settings first")
    if not (reason or "").strip():
        frappe.throw("A correction reason is required")
    convo = frappe.get_doc("Chat Conversation", conversation_name)
    if not convo.linked_crm_lead or not convo.channel_account:
        frappe.throw("Conversation must have a CRM lead and channel account")
    dest = frappe.db.get_value("Chat Channel Account", convo.channel_account, "capi_destination")
    if not dest:
        frappe.throw("Map the source channel account to a CAPI Destination")
    if not convo.ctwa_clid and frappe.db.get_value(
            "CAPI Destination", dest, "matching_policy") != "Prefer CTWA, allow hashed matching":
        frappe.throw("This destination requires an original click ID")
    attribution.lock("Customer", customer_name)
    customer = frappe.get_doc("Customer", customer_name)
    before = {f: customer.get(f) for f in attribution.FIELDS}
    data = dict(capi_destination=dest, capi_source_lead=convo.linked_crm_lead,
                capi_source_conversation=convo.name, capi_channel_account=convo.channel_account,
                capi_ctwa_clid=convo.ctwa_clid, capi_ad_id=convo.source_id,
                capi_captured_at=frappe.utils.now_datetime(), capi_acquisition_status="Verified")
    frappe.db.set_value("Customer", customer.name, data)
    # Audit stays in a System Manager-only DocType, not a public customer comment.
    frappe.get_doc({"doctype": "CAPI Acquisition Audit", "customer": customer.name,
                    "reason": reason, "changed_by": frappe.session.user,
                    "before_snapshot": json.dumps(before, default=str),
                    "after_snapshot": json.dumps(data, default=str)}).insert(ignore_permissions=True)
    return "Acquisition corrected. Existing events were not changed."


@frappe.whitelist()
def backfill_customers(after_name="", apply=False):
    frappe.only_for("System Manager")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI in CAPI Settings first")
    apply = bool(frappe.utils.cint(apply))
    rows = frappe.get_all("Customer", filters={"name": [">", after_name]},
                          pluck="name", order_by="name", limit_page_length=100)
    report = []
    for name in rows:
        customer = frappe.get_doc("Customer", name)
        if customer.get("capi_acquisition_status") == "Verified":
            continue
        invoices = frappe.get_all("Sales Invoice", filters={"customer": name, "docstatus": 1},
                                 pluck="name", order_by="creation asc, name asc", limit_page_length=1)
        if not invoices:
            report.append({"customer": name, "status": "No explicit invoice evidence"})
            continue
        frappe.db.savepoint("capi_backfill")
        result = attribution.from_invoice(frappe.get_doc("Sales Invoice", invoices[0]))
        report.append({"customer": name, "status": result.get("capi_acquisition_status") or "Unresolved"})
        if not apply:
            frappe.db.rollback(save_point="capi_backfill")
    return {"dry_run": not apply, "rows": report, "next_after": rows[-1] if rows else None}


def record_transport_test(destination, valid, detail):
    frappe.db.set_value("CAPI Destination", destination.name, {
        "transport_test_status": "Verified" if valid else "Failed",
        "transport_test_detail": safe_detail(detail),
        "transport_test_at": frappe.utils.now_datetime(),
        "transport_test_fingerprint": provider.fingerprint(destination) if valid else None,
    })


@frappe.whitelist()
def test_destination(destination_name):
    """Explicit admin test only; synthetic data, mandatory Meta test code, no invoice."""
    import uuid
    from capi.matching import digest
    frappe.only_for("System Manager")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI in CAPI Settings first")
    destination = frappe.get_doc("CAPI Destination", destination_name)
    if not destination.test_event_code or not destination.page_id:
        frappe.throw("Set a Page ID and Meta Test Event Code before testing the transport")
    provider.validate_delivery(destination)
    body = {"data": [{"event_name": "Purchase", "event_id": "capi-test-" + uuid.uuid4().hex,
        "event_time": int(datetime.now(timezone.utc).timestamp()),
        "action_source": "business_messaging", "messaging_channel": "whatsapp",
        "user_data": {"page_id": destination.page_id,
                      "em": [digest("capi-synthetic-test@example.com")]},
        "custom_data": {"currency": "INR", "value": 1, "content_name": "Synthetic test"}}],
        "test_event_code": destination.test_event_code}
    attempt = delivery_audit.start(destination, body, "Meta Test Events")
    frappe.db.commit()
    try:
        response = provider.send(destination, body)
        status, info = provider.classify_delivery(destination, body, response)
    except ValueError:
        status, info = "Failed", {"reason": "Invalid delivery configuration; no request sent"}
    except requests.RequestException:
        status, info = "Unknown", {"reason": "Network failure; inspect the webhook/Meta result before repeating"}
    delivery_audit.finish(attempt, status, info)
    valid, detail = provider.test_receipt_result(status, info)
    record_transport_test(destination, valid, detail)
    return {"verified": valid, "status": status, "detail": detail, "receipt": info}



@frappe.whitelist()
def reconcile_make_receipt(event_name, receipt_json, reason):
    """Admin supplies the cached webhook receipt; never sends or requeues an event."""
    frappe.only_for("System Manager")
    if not settings_doc().enabled:
        frappe.throw("Enable CAPI in CAPI Settings first")
    if not (reason or "").strip():
        frappe.throw("Explain where the receipt was obtained")
    frappe.db.sql("select name from `tabCAPI Conversion Event` where name=%s for update", event_name)
    event = frappe.get_doc("CAPI Conversion Event", event_name)
    frozen = frappe._dict(json.loads(event.destination_snapshot or "{}"))
    if not provider.is_webhook(frozen) or event.status not in ("Unknown", "Webhook Accepted", "Sending"):
        frappe.throw("Only uncertain webhook events can be reconciled")
    try:
        receipt = json.loads(receipt_json)
    except (TypeError, ValueError):
        frappe.throw("Paste a valid JSON receipt from the webhook execution store")
    class ReceiptResponse:
        status_code = 200
        def json(self):
            return receipt
    status, info = provider.classify_delivery(frozen, json.loads(event.payload_snapshot), ReceiptResponse())
    if status not in ("Meta Accepted", "Failed"):
        frappe.throw("Receipt must identify this event and dataset with an explicit Meta result")
    frappe.get_doc({"doctype": "CAPI Delivery Attempt", "conversion_event": event.name,
        "destination": event.destination, "delivery_transport": provider.transport(frozen),
        "delivery_mode": event.delivery_mode, "event_id": event.event_id,
        "started_at": frappe.utils.now_datetime(), "finished_at": frappe.utils.now_datetime(),
        "status": status, "attempt_kind": "Reconciliation", "recorded_by": frappe.session.user,
        "reconciliation_reason": reason, "response_summary": json.dumps(info)}).insert(ignore_permissions=True)
    final_status = status
    if status == "Meta Accepted" and event.delivery_mode == "Meta Test Events":
        valid, _ = provider.test_receipt_result(status, info)
        final_status = "Tested" if valid else "Test Warning"
    frappe.db.set_value("CAPI Conversion Event", event.name, {
        "status": final_status, "response_summary": json.dumps(info),
        "detail": "Manually reconciled against a correlated webhook receipt; no request sent"})
    return {"status": final_status, "events_sent": 0}


@frappe.whitelist()
def processing_enabled():
    """Expose only the processing switch to forms; no settings or credentials."""
    from capi.events import is_enabled
    return bool(is_enabled())

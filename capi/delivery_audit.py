"""Durable per-attempt audit, with no payloads or secrets."""
import json
import frappe
from capi import provider


def start(destination, body, mode, event_name=None):
    attempt = frappe.get_doc({"doctype": "CAPI Delivery Attempt",
        "conversion_event": event_name, "destination": destination.name,
        "delivery_transport": provider.transport(destination), "delivery_mode": mode,
        "event_id": body["data"][0].get("event_id"),
        "started_at": frappe.utils.now_datetime(), "status": "Sending",
        "attempt_kind": "Delivery", "recorded_by": frappe.session.user,
        "configuration_fingerprint": provider.fingerprint(destination)}).insert(ignore_permissions=True)
    return attempt.name


def finish(name, status, info):
    frappe.db.set_value("CAPI Delivery Attempt", name, {
        "status": status, "finished_at": frappe.utils.now_datetime(),
        "response_summary": json.dumps(info)})

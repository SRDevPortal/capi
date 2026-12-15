"""Original acquisition is immutable in normal workflows."""
from datetime import datetime

import frappe
from capi.events import is_enabled

FIELDS = ("capi_destination", "capi_source_lead", "capi_source_conversation",
          "capi_channel_account", "capi_ctwa_clid", "capi_ad_id",
          "capi_captured_at", "capi_acquisition_status")


def lock(dt, name):
    # Only these fixed doctype names can reach the interpolated identifier.
    if dt not in {"Customer", "CRM Lead"}:
        raise ValueError("Invalid acquisition owner")
    frappe.db.sql("select name from `tab" + dt + "` where name=%s for update", name)


def lead_snapshot(lead_name):
    lock("CRM Lead", lead_name)
    lead = frappe.get_doc("CRM Lead", lead_name)
    if lead.get("capi_acquisition_status") == "Verified":
        return {f: lead.get(f) for f in FIELDS}
    # Earliest explicit conversation, never latest and never a phone/name guess.
    rows = frappe.get_all("Chat Conversation", filters={"linked_crm_lead": lead_name},
                          fields=["name", "creation", "channel_account", "ctwa_clid", "source_id"],
                          order_by="creation asc, name asc", limit_page_length=0)
    if not rows:
        return None
    first = rows[0]
    same_time = [r for r in rows if r.creation == first.creation]
    if len({(r.channel_account, r.ctwa_clid) for r in same_time}) > 1:
        frappe.db.set_value("CRM Lead", lead_name, "capi_acquisition_status", "Conflict", update_modified=False)
        return None
    if not first.channel_account:
        return None
    destination = frappe.db.get_value("Chat Channel Account", first.channel_account, "capi_destination")
    if not destination:
        return None
    if not first.ctwa_clid and frappe.db.get_value(
            "CAPI Destination", destination, "matching_policy") != "Prefer CTWA, allow hashed matching":
        return None
    data = dict(capi_destination=destination, capi_source_lead=lead_name,
                capi_source_conversation=first.name, capi_channel_account=first.channel_account,
                capi_ctwa_clid=first.ctwa_clid, capi_ad_id=first.source_id,
                capi_captured_at=frappe.utils.now_datetime(), capi_acquisition_status="Verified")
    frappe.db.set_value("CRM Lead", lead_name, data, update_modified=False)
    return data


def capture_lead(doc, method=None):
    if not is_enabled():
        return
    if not doc.get("linked_crm_lead") or not frappe.db.has_column("CRM Lead", "capi_destination"):
        return
    lead_snapshot(doc.linked_crm_lead)


def capture_encounter(doc, method=None):
    if not is_enabled():
        return
    if not doc.get("patient") or not doc.get("sr_source_crm_lead"):
        return
    customer = frappe.db.get_value("Patient", doc.patient, "customer")
    # Only a recorded Patient.customer link establishes this identity.
    if customer:
        originals = frappe.get_all("Patient Encounter", filters={"patient": doc.patient},
                                   fields=["name", "sr_source_crm_lead"], order_by="creation asc, name asc",
                                   limit_page_length=1)
        original_lead = originals[0].sr_source_crm_lead if originals else None
        if original_lead:
            capture_customer(customer, original_lead)


def capture_customer(customer, lead_name):
    lock("Customer", customer)
    current = frappe.get_doc("Customer", customer)
    if current.get("capi_acquisition_status") in ("Verified", "Conflict"):
        return current
    if current.get("capi_source_lead") and current.capi_source_lead != lead_name:
        frappe.db.set_value("Customer", customer, "capi_acquisition_status", "Conflict")
        return frappe.get_doc("Customer", customer)
    # Bind original lead even if destination/click is unresolved; a later lead
    # cannot silently replace missing original acquisition.
    frappe.db.set_value("Customer", customer, "capi_source_lead", lead_name, update_modified=False)
    snapshot = lead_snapshot(lead_name)
    if snapshot:
        frappe.db.set_value("Customer", customer, snapshot, update_modified=False)
    return frappe.get_doc("Customer", customer)


def from_invoice(invoice):
    customer = frappe.get_doc("Customer", invoice.customer)
    if customer.get("capi_acquisition_status") in ("Verified", "Conflict"):
        return customer
    if customer.get("capi_source_lead"):
        return capture_customer(customer.name, customer.capi_source_lead)
    # Refuse name-based legacy customer resolution: require explicit identity.
    if not invoice.get("patient") or frappe.db.get_value("Patient", invoice.patient, "customer") != invoice.customer:
        return customer
    previous = frappe.get_all("Sales Invoice",
        filters={"customer": invoice.customer, "docstatus": 1},
        fields=["name", "source_encounter", "creation"], order_by="creation asc, name asc", limit_page_length=1)
    original = previous[0] if previous else invoice
    encounter = original.get("source_encounter")
    if not encounter:
        return customer
    lead = frappe.db.get_value("Patient Encounter", encounter, "sr_source_crm_lead")
    return capture_customer(customer.name, lead) if lead else customer


def protect_customer(doc, method=None):
    if not is_enabled():
        return
    if getattr(frappe.flags, "capi_correction", False) or doc.is_new():
        return
    old = doc.get_doc_before_save()
    if not old:
        return
    for field in FIELDS:
        stored = old.get(field)
        incoming = doc.get(field)
        if incoming == stored:
            continue

        # Desk serializes Datetime as ISO text, including fractional seconds.
        if field == "capi_captured_at" and isinstance(incoming, str) and incoming:
            try:
                incoming = datetime.fromisoformat(incoming)
            except ValueError:
                pass  # A malformed timestamp is a mismatch.

        both_empty = incoming in (None, "") and stored in (None, "")
        if incoming == stored or (both_empty and field != "capi_acquisition_status"):
            doc.set(field, stored)
            continue

        if doc.doctype == "CRM Lead":
            frappe.throw("Acquisition details differ from the saved lead. Reload the lead and reapply your changes.")
        frappe.throw("Use the audited CAPI acquisition correction action.")


def before_rename(doc, method, old, new, merge=False):
    if not is_enabled():
        return
    if not merge:
        return
    target = frappe.get_doc(doc.doctype, new)
    left = tuple(doc.get(f) for f in FIELDS[:6])
    right = tuple(target.get(f) for f in FIELDS[:6])
    if left != right and (any(left) or any(right)):
        frappe.throw("Resolve conflicting CAPI acquisition before merging these records.")

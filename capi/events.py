"""Accounting hooks create a durable request inside the business transaction."""
import frappe


def affected_invoices(doc):
    result = set()
    if doc.doctype == "Sales Invoice":
        result.add(doc.name)
    elif doc.doctype == "Payment Ledger Entry":
        if doc.get("against_voucher_type") == "Sales Invoice":
            result.add(doc.get("against_voucher_no"))
        if doc.get("voucher_type") == "Sales Invoice":
            result.add(doc.get("voucher_no"))
    elif doc.doctype == "Payment Entry":
        result.update(row.reference_name for row in doc.get("references", [])
                      if row.reference_doctype == "Sales Invoice")
    elif doc.doctype == "Journal Entry":
        result.update(row.reference_name for row in doc.get("accounts", [])
                      if row.reference_type == "Sales Invoice")
    return sorted(x for x in result if x)


def is_enabled():
    return (frappe.db.exists("DocType", "CAPI Settings")
            and frappe.get_cached_doc("CAPI Settings").enabled)


def capture(doc, method=None):
    if not is_enabled():
        return
    if doc.doctype == "Sales Invoice" and method == "on_update_after_submit":
        old = doc.get_doc_before_save()
        if old and old.status == doc.status and old.outstanding_amount == doc.outstanding_amount:
            return  # Editing remarks on an old paid invoice is not a new purchase.
    seen = getattr(frappe.local, "capi_trigger_invoices", None)
    if seen is None:
        seen = frappe.local.capi_trigger_invoices = {}
        frappe.db.after_commit.add(clear_seen)
        frappe.db.after_rollback.add(clear_seen)
    for invoice in affected_invoices(doc):
        observed = frappe.db.get_value("Sales Invoice", invoice,
                                       ["status", "outstanding_amount", "docstatus"], as_dict=True)
        if not observed:
            continue
        data = {
            "observed_status": observed.status,
            "observed_outstanding": observed.outstanding_amount,
            "observed_docstatus": observed.docstatus,
        }
        if invoice in seen:
            # Final ledger hook in this transaction replaces an intermediate state.
            frappe.db.set_value("CAPI Invoice Trigger", seen[invoice], data, update_modified=False)
            continue
        trigger = frappe.get_doc({
            "doctype": "CAPI Invoice Trigger", "sales_invoice": invoice,
            "source_doctype": doc.doctype, "source_name": doc.name,
            "source_event": method or "update", "occurred_at": frappe.utils.now_datetime(),
            "status": "Pending", **data,
        }).insert(ignore_permissions=True)
        seen[invoice] = trigger.name
        frappe.db.after_commit.add(lambda name=trigger.name: enqueue_trigger(name))


def clear_seen():
    frappe.local.capi_trigger_invoices = None


def enqueue_trigger(name):
    if not is_enabled():
        return
    try:
        frappe.enqueue("capi.api.process_trigger", trigger_name=name, queue="short",
                       job_id="capi-trigger-" + name, deduplicate=True)
    except Exception:
        frappe.log_error("CAPI queue dispatch failed. Use Process Pending Triggers.", "CAPI Dispatch")

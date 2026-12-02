"""Idempotent display-label migration; credentials and event snapshots stay intact."""
import frappe


def execute():
    for old, new in (("Direct Meta", "Meta"), ("Make Webhook", "Make")):
        frappe.db.sql("UPDATE `tabCAPI Destination` SET delivery_transport=%s WHERE delivery_transport=%s", (new, old))
    frappe.clear_cache(doctype="CAPI Destination")

"""Targeted, idempotent CAPI schema upgrade; no external calls or event enqueueing."""
import frappe


def run():
    if "capi" not in frappe.get_installed_apps():
        frappe.throw("Install capi on this site first")
    before = dict(frappe.get_single("CAPI Settings").as_dict())
    from frappe.model.sync import sync_for
    sync_for("capi", force=True)
    from capi.migrate_transport_labels import execute
    execute()
    from capi.install import setup
    setup()
    for name in frappe.get_all("CAPI Destination", pluck="name"):
        doc = frappe.get_doc("CAPI Destination", name)
        defaults = {}
        for field, default in (("delivery_transport", "Meta"), ("matching_policy", "CTWA required"),
                               ("transport_test_status", "Not Tested")):
            if not doc.get(field):
                defaults[field] = default
        if defaults:
            frappe.db.set_value("CAPI Destination", name, defaults, update_modified=False)
    # Old Local Preview events were labeled Tested. Make the distinction explicit.
    frappe.db.sql("""update `tabCAPI Conversion Event` set status='Local Preview'
                     where status='Tested' and delivery_mode='Local Preview'""")
    after = frappe.get_single("CAPI Settings")
    for field in ("enabled", "delivery_mode", "allowed_invoice_statuses", "go_live"):
        assert after.get(field) == before.get(field), "Upgrade must preserve operational settings"
    frappe.clear_cache()
    frappe.db.commit()
    return {"upgraded": True, "delivery_mode": after.delivery_mode,
            "enabled": bool(after.enabled), "settings_preserved": True, "events_sent": 0}

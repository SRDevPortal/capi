import frappe


def protect_routing(doc, method=None):
    fields = ("capi_destination",) if doc.doctype == "Chat Channel Account" else (
        "capi_conversion_channel", "capi_event_source_url", "capi_client_user_agent")
    old = doc.get_doc_before_save()
    changed = any(doc.get(f) != (old.get(f) if old else None) for f in fields)
    if changed and not getattr(frappe.flags, "in_install", False):
        if "System Manager" not in frappe.get_roles():
            frappe.throw("Only a System Manager may configure CAPI routing or conversion-channel overrides.")

    if doc.doctype == "Chat Channel Account":
        source = frappe.db.get_value("CAPI Destination", doc.capi_destination,
            ["page_id", "waba_id", "dataset_id", "delivery_transport"], as_dict=True) if doc.get("capi_destination") else {}
        for field in ("page_id", "waba_id", "dataset_id", "delivery_transport"):
            doc.set("capi_" + field, (source or {}).get(field))

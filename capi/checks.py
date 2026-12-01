"""Read-only installation verification."""
import frappe
from capi import hooks
from capi.install import before_install


def verify():
    before_install()
    assert not getattr(hooks, "scheduler_events", None), "CAPI must be event-driven"
    assert frappe.get_meta("CAPI Conversion Event").get_field("sales_invoice").unique
    scheduled = frappe.get_all("Scheduled Job Type", filters={"method": ["like", "capi.%"]}, pluck="method")
    if scheduled:
        frappe.throw("Unexpected scheduled CAPI jobs: " + ", ".join(scheduled))
    destination = frappe.get_meta("CAPI Destination")
    assert destination.get_field("make_webhook_url").fieldtype == "Password"
    assert destination.get_field("make_api_key").fieldtype == "Password"
    assert frappe.db.exists("DocType", "CAPI Delivery Attempt")
    assert frappe.get_meta("Chat Channel Account").has_field("capi_page_id")
    settings = frappe.get_single("CAPI Settings")
    return {"app": "capi", "event_driven": True, "scheduled_jobs": scheduled,
            "access_token_max_length": frappe.get_meta("CAPI Destination").get_field("access_token").length, "enabled": bool(settings.enabled), "delivery_mode": settings.delivery_mode,
            "allowed_invoice_statuses": settings.allowed_invoice_statuses}

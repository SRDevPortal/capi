"""Only this app owns its capi_* custom fields. No other app source is changed."""
import uuid
import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def before_install():
    if "wa_chat_hub" not in frappe.get_installed_apps():
        frappe.throw("Install the local wa_chat_hub app on this site before CAPI.")
    expected = {
        "Sales Invoice": ["customer", "status", "outstanding_amount", "sr_si_order_source", "sr_si_encounter_place"],
        "Patient Encounter": ["sr_source_crm_lead", "sr_encounter_type",
                              "sr_encounter_place", "sr_sales_type"],
        "Chat Conversation": ["linked_crm_lead", "channel_account", "ctwa_clid", "source_id"],
        "Chat Channel Account": ["channel_type"],
        "CRM Lead": ["sr_w_ctwa_clid", "sr_w_source_id"],
        "Patient": ["customer"],
        "SR Sales Type": [],
        "SR Lead Source": [],
    }
    errors = []
    for dt, fields in expected.items():
        if not frappe.db.exists("DocType", dt):
            errors.append("Missing DocType: " + dt)
            continue
        meta = frappe.get_meta(dt)
        errors.extend(f"Missing {dt}.{f}" for f in fields if not meta.has_field(f))
    if errors:
        frappe.throw("\n".join(errors))

    # A newly registered app may be absent from the module map loaded at site
    # initialization. clear_cache() does not rebuild that in-memory map, and
    # sync_for() silently skips apps absent from it. Refresh before installer sync.
    frappe.cache.delete_value("app_modules")
    frappe.setup_module_map(include_all_apps=True)


def cf(name, label, kind="Data", **kw):
    return dict(fieldname=name, label=label, fieldtype=kind, module="CAPI", **kw)


def acquisition_fields():
    return [
        cf("capi_acquisition_section", "Original Meta Acquisition", "Section Break"),
        cf("capi_destination", "Original Meta Destination", "Link", options="CAPI Destination", read_only=1),
        cf("capi_source_lead", "Original CRM Lead", "Link", options="CRM Lead", read_only=1),
        cf("capi_source_conversation", "Original Conversation", "Link", options="Chat Conversation", read_only=1),
        cf("capi_channel_account", "Original Channel Account", "Link", options="Chat Channel Account", read_only=1),
        cf("capi_ctwa_clid", "Original WhatsApp Click ID", "Small Text", read_only=1),
        cf("capi_ad_id", "Original Ad ID", read_only=1),
        cf("capi_captured_at", "Acquisition Captured At", "Datetime", read_only=1),
        cf("capi_acquisition_status", "Acquisition Status", "Select",
           options="Unresolved\nVerified\nConflict", default="Unresolved", read_only=1),
    ]


def setup():
    before_install()
    fields = {
        "Chat Channel Account": [cf("capi_destination", "Meta Conversion Destination", "Link",
                                   options="CAPI Destination", permlevel=1)] + [
            cf("capi_" + name, label, read_only=1, fetch_from="capi_destination." + name,
               permlevel=1) for name, label in (
                   ("page_id", "Meta Page ID"), ("waba_id", "Meta WABA ID"),
                   ("dataset_id", "Meta Dataset ID"), ("delivery_transport", "CAPI Delivery Transport"))],
        "CRM Lead": acquisition_fields(),
        "Customer": acquisition_fields(),
        "Sales Invoice": [
            cf("capi_conversion_channel", "Conversion Channel", "Select",
               options="\nWhatsApp\nPhone\nPhysical Store\nWebsite", allow_on_submit=1, permlevel=1),
            cf("capi_event_source_url", "Actual Conversion URL", allow_on_submit=1, permlevel=1),
            cf("capi_client_user_agent", "Customer Browser User Agent", "Small Text", allow_on_submit=1, permlevel=1),
        ],
    }
    if not frappe.get_meta("Sales Invoice").has_field("source_encounter"):
        fields["Sales Invoice"].append(cf("source_encounter", "Source Encounter", "Link",
                                          options="Patient Encounter", read_only=1))
    create_custom_fields(fields, update=False)
    # Fields at permlevel 1 are editable only by System Managers.
    from frappe.permissions import add_permission, update_permission_property
    for dt in ("Chat Channel Account", "Sales Invoice"):
        if not frappe.db.exists("Custom DocPerm", {"parent": dt, "role": "System Manager", "permlevel": 1}):
            add_permission(dt, "System Manager", permlevel=1)
        for permission in ("read", "write"):
            update_permission_property(dt, "System Manager", 1, permission, 1)
    settings = frappe.get_single("CAPI Settings")
    if not settings.installation_id:
        settings.installation_id = str(uuid.uuid4())
        settings.enabled = 0
        settings.delivery_mode = "Local Preview"
        settings.allowed_invoice_statuses = "Paid"
        settings.go_live = frappe.utils.now_datetime()
        settings.save(ignore_permissions=True)

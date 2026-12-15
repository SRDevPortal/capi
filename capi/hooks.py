app_name = "capi"
app_title = "CAPI"
app_publisher = "SRIAAS"
app_description = "Event-driven invoice conversions for Meta"
app_email = "admin@example.com"
app_license = "MIT"
required_apps = ["erpnext", "healthcare", "crm"]
# WA Chat Hub is a local app; validate its installation instead of resolving a GitHub remote.
before_install = "capi.install.before_install"
after_install = "capi.install.setup"
after_migrate = "capi.install.setup"

# Deliberately no scheduler_events: recovery is explicit, never a timed invoice scan.
doc_events = {
    "Sales Invoice": {
        "validate": "capi.security.protect_routing",
        "on_submit": "capi.events.capture",
        "on_update_after_submit": "capi.events.capture",
        "on_cancel": "capi.events.capture",
    },
    "Payment Ledger Entry": {"on_update": "capi.events.capture"},
    "Payment Entry": {
        "on_submit": "capi.events.capture",
        "on_cancel": "capi.events.capture",
    },
    "Journal Entry": {
        "on_submit": "capi.events.capture",
        "on_cancel": "capi.events.capture",
    },
    "Chat Conversation": {"on_update": "capi.attribution.capture_lead"},
    "Patient Encounter": {"on_update": "capi.attribution.capture_encounter"},
    "Customer": {"validate": "capi.attribution.protect_customer", "before_rename": "capi.attribution.before_rename"},
    "CRM Lead": {"validate": "capi.attribution.protect_customer", "before_rename": "capi.attribution.before_rename"},
    "Chat Channel Account": {"validate": "capi.security.protect_routing"},
}

doctype_js = {"CRM Lead": "public/js/crm_lead.js", "Customer": "public/js/customer.js", "Chat Channel Account": "public/js/channel_account.js"}

app_include_css = ["/assets/capi/css/destination.css?v=20261202-6"]

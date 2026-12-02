"""Selection options from the owning ERP fields; stored filter values remain compatible."""
import frappe
from capi.rules import STATUSES, values


def options():
    encounter = frappe.get_meta("Patient Encounter")
    def choices(field):
        df = encounter.get_field(field)
        if not df:
            frappe.throw("Patient Encounter is missing field " + field)
        if df.fieldtype == "Select":
            return list(dict.fromkeys(v.strip() for v in (df.options or "").splitlines() if v.strip()))
        if df.fieldtype == "Link" and df.options:
            # Link.options identifies the master DocType, not a selectable value.
            # Store record names because those are the values on the encounter.
            return frappe.get_all(df.options, pluck="name", order_by="name", limit_page_length=0)
        frappe.throw("Patient Encounter field " + field + " must be a Select or Link field")
    return {
        "allowed_invoice_statuses": [s for s in ("Paid", "Partly Paid", "Unpaid", "Overdue") if s in STATUSES],
        "encounter_types": choices("sr_encounter_type"),
        "sales_types": choices("sr_sales_type"),
        "encounter_places": choices("sr_encounter_place"),
    }


def validate(settings):
    for field, allowed in options().items():
        if values(settings.get(field)) - set(allowed):
            frappe.throw("Select valid values for " + settings.meta.get_label(field))


@frappe.whitelist()
def get_options():
    frappe.only_for("System Manager")
    return options()

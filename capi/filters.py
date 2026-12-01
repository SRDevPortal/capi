"""Selection options from the owning ERP fields; stored filter values remain compatible."""
import frappe
from capi.rules import STATUSES, values


def options():
    encounter = frappe.get_meta("Patient Encounter")
    def choices(field):
        return [v.strip() for v in (encounter.get_field(field).options or "").splitlines() if v.strip()]
    return {
        "allowed_invoice_statuses": [s for s in ("Paid", "Partly Paid", "Unpaid", "Overdue") if s in STATUSES],
        "encounter_types": choices("sr_encounter_type"),
        "sales_types": frappe.get_all("SR Sales Type", pluck="name", order_by="name", limit_page_length=0),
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

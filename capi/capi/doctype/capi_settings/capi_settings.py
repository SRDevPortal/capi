import frappe
from frappe.model.document import Document
from capi.rules import STATUSES, values
from capi.filters import validate as validate_filter_selections

class CAPISettings(Document):
    def validate(self):
        validate_filter_selections(self)
        if values(self.allowed_invoice_statuses) - STATUSES:
            frappe.throw("Unsupported invoice status. Use Paid, Partly Paid, Unpaid, or Overdue.")
        pairs = [(r.order_source, r.encounter_place) for r in self.get("channel_rules", [])]
        if len(set(pairs)) != len(pairs):
            frappe.throw("Each order-source/encounter-place combination may have only one conversion channel.")
        if self.enabled:
            if not self.go_live or not all(values(self.get(f)) for f in (
                "allowed_invoice_statuses", "encounter_types", "sales_types", "encounter_places")):
                frappe.throw("Set the go-live cutoff and all invoice/encounter filters.")
    def on_update(self):
        frappe.clear_document_cache("CAPI Settings", "CAPI Settings")

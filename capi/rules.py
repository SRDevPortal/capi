"""Pure qualification logic shared by event processing and preview."""
from decimal import Decimal

STATUSES = {"Paid", "Partly Paid", "Unpaid", "Overdue"}
CHANNELS = {"WhatsApp": "business_messaging", "Phone": "phone_call",
            "Physical Store": "physical_store", "Website": "website"}


def values(text):
    return {line.strip() for line in (text or "").splitlines() if line.strip()}


def amount(invoice):
    value = invoice.get("grand_total") if invoice.get("disable_rounded_total") else (
        invoice.get("rounded_total") or invoice.get("grand_total"))
    return Decimal(str(value or 0))


def eligibility(invoice, encounter, settings, precision=2):
    if invoice.get("docstatus") != 1 or invoice.get("is_return"):
        return "Invoice is not a submitted non-return sale"
    if invoice.get("status") not in values(settings.get("allowed_invoice_statuses")):
        return "Invoice status is not selected"
    if invoice.get("status") == "Paid":
        outstanding = Decimal(str(invoice.get("outstanding_amount") or 0))
        if outstanding.quantize(Decimal(10) ** -precision) > 0:
            return "Paid invoice still has an outstanding balance"
    if invoice.get("currency") != "INR":
        return "Only INR invoices are supported"
    if amount(invoice) <= 0:
        return "Invoice total must be positive"
    if not encounter:
        return "Missing source encounter"
    for field, setting in (("sr_encounter_type", "encounter_types"),
                           ("sr_sales_type", "sales_types"),
                           ("sr_encounter_place", "encounter_places")):
        if encounter.get(field) not in values(settings.get(setting)):
            return "Encounter does not match " + field
    return ""


def conversion_channel(invoice, settings):
    override = invoice.get("capi_conversion_channel")
    if override:
        return override if override in CHANNELS else None
    matches = {row.get("channel") for row in settings.get("channel_rules", [])
               if row.get("order_source") == invoice.get("sr_si_order_source")
               and row.get("encounter_place") == invoice.get("sr_si_encounter_place")}
    return next(iter(matches)) if len(matches) == 1 else None

"""Build only allowlisted fields from invoice-owned contact/address records."""
from datetime import timezone
from urllib.parse import urlsplit
import frappe
import pytz
from capi.matching import build_matching, digest
from capi.rules import CHANNELS, amount, conversion_channel


def linked_to_customer(dt, name, customer):
    return bool(name and frappe.db.exists("Dynamic Link", {
        "parenttype": dt, "parent": name, "link_doctype": "Customer", "link_name": customer}))


def sources(invoice, settings):
    contact = {}
    if linked_to_customer("Contact", invoice.get("contact_person"), invoice.customer):
        contact = frappe.get_doc("Contact", invoice.contact_person)
    address = {}
    if linked_to_customer("Address", invoice.get("customer_address"), invoice.customer):
        address = frappe.get_doc("Address", invoice.customer_address)
    country = None
    if address.get("country"):
        country = frappe.db.get_value("Country", address.get("country"), "code")
    raw = {
        "ph": invoice.get("contact_mobile") or contact.get("mobile_no") or contact.get("phone"),
        "em": invoice.get("contact_email") or contact.get("email_id"),
        "fn": contact.get("first_name"), "ln": contact.get("last_name"),
        "ct": address.get("city"), "st": address.get("state"),
        "zp": address.get("pincode"), "country": country,
        "external_id": settings.installation_id + ":" + invoice.customer,
    }
    enabled = set()
    for toggle, keys in (
        ("send_phone", ("ph",)), ("send_email", ("em",)),
        ("send_names", ("fn", "ln")), ("send_address", ("ct", "st", "zp", "country")),
        ("send_external_id", ("external_id",)),
    ):
        if settings.get(toggle):
            enabled.update(keys)
    user_data, diagnostics = build_matching(raw, enabled)
    paths = {
        "ph": "Sales Invoice.contact_mobile / customer-linked Contact.mobile_no or phone",
        "em": "Sales Invoice.contact_email / customer-linked Contact.email_id",
        "fn": "customer-linked Contact.first_name", "ln": "customer-linked Contact.last_name",
        "ct": "billing Address.city", "st": "billing Address.state",
        "zp": "billing Address.pincode", "country": "billing Address.country → Country.code",
        "external_id": "CAPI Settings.installation_id + Customer.name",
    }
    for key in user_data:
        diagnostics.append({"field": key, "reason": "Normalized and hashed", "source": paths[key]})
    return user_data, diagnostics


def timestamp(value):
    date = frappe.utils.get_datetime(value)
    if date.tzinfo is None:
        date = pytz.timezone(frappe.utils.get_system_timezone()).localize(date)
    return int(date.astimezone(timezone.utc).timestamp())


def build(invoice, customer, destination, settings, occurred_at):
    channel = conversion_channel(invoice, settings)
    if not channel:
        raise ValueError("Missing or ambiguous conversion channel")
    fallback = destination.get("matching_policy") == "Prefer CTWA, allow hashed matching"
    if channel == "WhatsApp" and not customer.get("capi_ctwa_clid") and not fallback:
        raise ValueError("Missing original WhatsApp click ID")
    user_data, diagnostics = sources(invoice, settings)
    if channel == "WhatsApp" and customer.get("capi_ctwa_clid"):
        user_data["ctwa_clid"] = customer.capi_ctwa_clid
        if destination.get("waba_id"):
            if not str(destination.waba_id).isdigit():
                raise ValueError("WABA ID must contain digits only")
            user_data["whatsapp_business_account_id"] = destination.waba_id
        matching_method = "CTWA"
    else:
        matching_method = "Hashed customer information"
        if not (user_data.get("ph") or user_data.get("em")):
            raise ValueError("Hashed matching requires a valid phone or email")
    diagnostics.append({"field": "matching_method", "reason": matching_method})
    event_id = digest(settings.installation_id + ":Purchase:" + invoice.name)
    item = {
        "event_name": "Purchase", "event_id": event_id,
        "event_time": timestamp(occurred_at), "action_source": CHANNELS[channel],
        "user_data": user_data,
        "custom_data": {"currency": invoice.currency, "value": float(amount(invoice)),
                        "order_id": event_id},
    }
    if channel == "WhatsApp":
        item["messaging_channel"] = "whatsapp"
        if destination.get("page_id"):
            user_data["page_id"] = destination.page_id
        elif matching_method != "CTWA":
            raise ValueError("Hashed WhatsApp matching requires a Page ID")
    if destination.get("content_name"):
        item["custom_data"]["content_name"] = destination.content_name
    if channel == "Website":
        url = invoice.get("capi_event_source_url") or ""
        parsed = urlsplit(url)
        if parsed.scheme not in ("https", "http") or not parsed.netloc or not invoice.get("capi_client_user_agent"):
            raise ValueError("Website events require actual conversion URL and customer browser user agent")
        item["event_source_url"] = url
        user_data["client_user_agent"] = invoice.capi_client_user_agent
    body = {"data": [item]}
    if settings.delivery_mode == "Meta Test Events":
        if not destination.get("test_event_code"):
            raise ValueError("Missing Meta test-event code")
        body["test_event_code"] = destination.test_event_code
    return body, diagnostics, channel

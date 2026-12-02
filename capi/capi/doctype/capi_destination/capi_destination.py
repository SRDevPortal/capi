import frappe
from frappe.model.document import Document
from capi import provider


class CAPIDestination(Document):
    def before_validate(self):
        old = self.get_doc_before_save()
        if not old or provider.transport(self) == provider.transport(old):
            return
        selected = provider.transport(self)
        for transport, fields in (
            ("Make Webhook", ("make_webhook_url", "make_api_key")),
            ("N8N", ("n8n_webhook_url", "n8n_api_key")),
        ):
            for field in fields:
                value = self.get(field)
                # API saves may submit masked old credentials. Only newly supplied
                # values for the selected provider survive a route change.
                if transport != selected or (value and self.is_dummy_password(value)):
                    self.set(field, "")

    def validate(self):
        self.delivery_transport = {"Direct Meta": "Meta", "Make Webhook": "Make"}.get(
            self.delivery_transport, self.delivery_transport) or "Meta"
        self.matching_policy = self.matching_policy or "CTWA required"
        try:
            provider.validate_configuration(self)
        except ValueError as exc:
            frappe.throw(str(exc))
        # Password values on a save can still be masked. Validate delivery credentials
        # via Verify Destination after Frappe has stored the encrypted values.
        old = self.get_doc_before_save()
        # A version is operational configuration, not a business identity. Allow
        # absent Dataset/WABA IDs to be supplied when moving Make to direct.
        # Existing populated identities cannot be replaced or removed on used routes.
        identity_changed = old and (self.get("page_id") != old.get("page_id")
            or any(old.get(f) and self.get(f) != old.get(f) for f in ("dataset_id", "waba_id")))
        if identity_changed:
            if frappe.db.exists("CAPI Conversion Event", {"destination": self.name}) or frappe.db.exists("Customer", {"capi_destination": self.name}):
                frappe.throw("Used destination assets are immutable. Create a replacement destination.")
        secret_changed = any(
            (self.get(f) and not self.is_dummy_password(self.get(f)))
            or (old and old.get(f) and not self.get(f))
            for f in ("access_token", "make_webhook_url", "make_api_key", "n8n_webhook_url", "n8n_api_key"))
        config_changed = old and any(provider.snapshot(self)[f] != provider.snapshot(old)[f]
                                    for f in provider.CONFIG_FIELDS if f != "configuration_revision")
        changed = self.is_new() or secret_changed or config_changed
        self.configuration_revision = int(old.get("configuration_revision") or 0) if old else 0
        if changed:
            self.configuration_revision += 1
            self.verification_status = "Unverified"
            self.verification_detail = "Configuration changed; verify before delivery."
            self.verified_at = None
            self.transport_test_status = "Not Tested"
            self.transport_test_detail = None
            self.transport_test_at = None
            self.transport_test_fingerprint = None
        elif old:
            for field in ("verification_status", "verification_detail", "verified_at",
                          "transport_test_status", "transport_test_detail", "transport_test_at",
                          "transport_test_fingerprint"):
                self.set(field, old.get(field))

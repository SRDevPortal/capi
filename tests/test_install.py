"""Exercise Frappe module discovery without a site, database, or Redis."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.model import sync
from capi import install


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.cache_values = {"app_modules": {"frappe": ["core"]}}
        self.cache = MagicMock()
        self.cache.get_value.side_effect = self.cache_values.get
        self.cache.delete_value.side_effect = lambda key: self.cache_values.pop(key, None)
        self.cache.set_value.side_effect = self.cache_values.__setitem__
        self.local = SimpleNamespace(app_modules={"frappe": ["core"]})
        self.db = MagicMock()
        self.db.exists.return_value = True
        self.meta = MagicMock()
        self.meta.has_field.return_value = True
        for name, value in (
            ("local", self.local), ("cache", self.cache), ("db", self.db),
            ("get_all", MagicMock(return_value=[])),
            ("get_all_apps", MagicMock(return_value=["capi"])),
            ("get_installed_apps", MagicMock(return_value=["wa_chat_hub"])),
            ("get_meta", MagicMock(return_value=self.meta)),
        ):
            patcher = patch.object(frappe, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_fresh_install_discovers_doctypes_before_custom_fields(self):
        imported = set()

        def import_file(path, **kwargs):
            with open(path) as source:
                doc = json.load(source)
            if doc["doctype"] == "DocType":
                imported.add(doc["name"])

        with patch.object(sync, "import_file_by_path", side_effect=import_file), \
                patch.object(sync, "update_progress_bar"):
            # Reproduce the original failure: cached discovery skips CAPI.
            sync.sync_for("capi")
            self.assertEqual(imported, set())
            install.before_install()
            sync.sync_for("capi")

        self.assertIn("CAPI Destination", imported)
        self.assertIn("CAPI Settings", imported)
        self.assertEqual(self.local.module_app["capi"], "capi")

        def create_fields(fields, **kwargs):
            for name, (_, target) in install.ACQUISITION_REFERENCES.items():
                lead = next(f for f in fields["CRM Lead"] if f["fieldname"] == name)
                customer = next(f for f in fields["Customer"] if f["fieldname"] == name)
                self.assertEqual((lead["fieldtype"], lead.get("options"), lead["read_only"]), ("Data", None, 1))
                self.assertEqual((customer["fieldtype"], customer["options"]), ("Link", target))
            for definitions in fields.values():
                for field in definitions:
                    if field.get("options", "").startswith("CAPI "):
                        self.assertIn(field["options"], imported)

        with patch.object(install, "create_custom_fields", side_effect=create_fields) as create, \
                patch.object(frappe, "get_single", return_value=SimpleNamespace(installation_id="existing")), \
                patch("frappe.permissions.add_permission"), \
                patch("frappe.permissions.update_permission_property"):
            install.setup()
            create.assert_called_once()

    def test_repeated_preflight_preserves_module_discovery(self):
        install.before_install()
        install.before_install()
        self.assertEqual(self.local.app_modules["capi"], ["capi"])
        self.assertEqual(self.local.module_app["capi"], "capi")

    def test_missing_dependency_still_blocks_installation(self):
        frappe.get_installed_apps.return_value = []
        with patch.object(frappe, "throw", side_effect=RuntimeError) as throw:
            with self.assertRaises(RuntimeError):
                install.before_install()
        self.assertIn("wa_chat_hub", throw.call_args.args[0])
        self.cache.delete_value.assert_not_called()

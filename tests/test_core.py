import json
import unittest
from pathlib import Path
from capi.matching import normalize, digest, build_matching
from capi.rules import eligibility, amount, conversion_channel

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.invoice = dict(docstatus=1, status="Paid", outstanding_amount=0,
                            currency="INR", grand_total=1000, rounded_total=999)
        self.encounter = dict(sr_encounter_type="Order", sr_sales_type="New", sr_encounter_place="Online")
        self.settings = dict(allowed_invoice_statuses="Paid", encounter_types="Order",
                             sales_types="New", encounter_places="Online")

    def test_paid_is_eligible(self):
        self.assertEqual(eligibility(self.invoice, self.encounter, self.settings), "")

    def test_unpaid_partial_overdue_excluded_by_default(self):
        for status in ("Unpaid", "Partly Paid", "Overdue"):
            self.invoice["status"] = status
            self.assertTrue(eligibility(self.invoice, self.encounter, self.settings))

    def test_paid_positive_outstanding_rejected(self):
        self.invoice["outstanding_amount"] = 1
        self.assertIn("outstanding", eligibility(self.invoice, self.encounter, self.settings))

    def test_currency_precision(self):
        self.invoice["outstanding_amount"] = 0.001
        self.assertEqual(eligibility(self.invoice, self.encounter, self.settings), "")

    def test_status_stays_configurable(self):
        self.settings["allowed_invoice_statuses"] = "Paid\nUnpaid"
        self.invoice["status"] = "Unpaid"
        self.assertEqual(eligibility(self.invoice, self.encounter, self.settings), "")

    def test_return_cancelled_zero_noninr(self):
        for field, value in (("docstatus", 2), ("is_return", 1), ("currency", "USD")):
            item = dict(self.invoice, **{field: value})
            self.assertTrue(eligibility(item, self.encounter, self.settings))
        self.assertTrue(eligibility(dict(self.invoice, grand_total=0, rounded_total=0),
                                    self.encounter, self.settings))

    def test_empty_filters_do_not_mean_all(self):
        self.settings["sales_types"] = ""
        self.assertTrue(eligibility(self.invoice, self.encounter, self.settings))

    def test_full_value_not_outstanding(self):
        self.assertEqual(float(amount(self.invoice)), 999)
        self.invoice["disable_rounded_total"] = 1
        self.assertEqual(float(amount(self.invoice)), 1000)

    def test_channel_no_guessing(self):
        self.assertIsNone(conversion_channel({"sr_si_encounter_place":"Online"}, self.settings))

    def test_channel_override_and_exact_mapping(self):
        self.assertEqual(conversion_channel({"capi_conversion_channel":"Phone"}, {}), "Phone")
        self.settings["channel_rules"] = [dict(order_source="Meta",encounter_place="Online",channel="WhatsApp")]
        self.assertEqual(conversion_channel(dict(sr_si_order_source="Meta",sr_si_encounter_place="Online"),
                                           self.settings), "WhatsApp")

    def test_documented_email_hash(self):
        result = digest(normalize("em", " John_Smith@gmail.com "))
        self.assertEqual(result, "62a14e44f765419d10fea99367361a727c12365e2520f32218d505ed9aa0f62f")

    def test_documented_phone_hash(self):
        self.assertEqual(digest(normalize("ph", "(650)555-1212", "us")),
                         "e323ec626319ca94ee8bff2e4c87cf613be6ea19919ed1364124e16807ab3176")

    def test_international_phone_no_default_country(self):
        self.assertIsNone(normalize("ph", "6505551212"))
        self.assertEqual(normalize("ph", "+1 650-555-1212"), "16505551212")
        self.assertEqual(normalize("ph", "+44 20 7946 0958"), "442079460958")

    def test_bad_phone_email_omitted(self):
        user, diagnostic = build_matching({"ph":"hello", "em":"bad"}, {"ph","em"})
        self.assertEqual(user, {})
        self.assertTrue(diagnostic)

    def test_address_rules(self):
        self.assertEqual(normalize("country","IN"), "in")
        self.assertEqual(normalize("st","Uttar Pradesh","in"), "uttarpradesh")
        self.assertEqual(normalize("zp","110 001","in"), "110001")
        self.assertEqual(normalize("zp","94035-1234","us"), "94035")
        self.assertEqual(normalize("ct","New Delhi"), "newdelhi")

    def test_unicode_names(self):
        self.assertEqual(normalize("fn"," Valéry "), "valéry")

    def test_hash_once_and_disable(self):
        user, _ = build_matching({"em":"a@example.com","ph":"+16505551212"}, {"em"})
        self.assertEqual(user, {"em":[digest("a@example.com")]})

    def test_no_scheduler_and_unique_invoice_schema(self):
        root = Path(__file__).resolve().parents[1] / "capi"
        import ast
        tree = ast.parse((root / "hooks.py").read_text())
        assignments = [n.id for node in ast.walk(tree) if isinstance(node, ast.Assign)
                       for n in node.targets if isinstance(n, ast.Name)]
        self.assertNotIn("scheduler_events", assignments)
        schema = json.loads((root/"capi/doctype/capi_conversion_event/capi_conversion_event.json").read_text())
        self.assertTrue(next(f for f in schema["fields"] if f["fieldname"]=="sales_invoice")["unique"])
        self.assertEqual(schema["permissions"][0]["export"],0)

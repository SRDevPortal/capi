"""Cross-site Select and Link metadata compatibility; no database or network."""
import importlib
import unittest
from unittest.mock import MagicMock, patch
from test_workflow import Doc, fake
with patch.dict("sys.modules", {"frappe": fake}):
    filters = importlib.import_module("capi.filters")

class FilterOptionsTests(unittest.TestCase):
    def options(self, definitions, records):
        meta=MagicMock()
        meta.get_field.side_effect=lambda name:definitions.get(name)
        def get_all(doctype, **kwargs):
            self.assertEqual(kwargs,dict(pluck="name",order_by="name",limit_page_length=0))
            return records[doctype]
        with patch.object(filters.frappe,"get_meta",return_value=meta,create=True), \
             patch.object(filters.frappe,"get_all",side_effect=get_all,create=True):
            return filters.options()

    def test_select_sites_keep_literal_values(self):
        result=self.options({
            "sr_encounter_type":Doc(fieldtype="Select",options="\nOrder\nConsultation\nOrder"),
            "sr_encounter_place":Doc(fieldtype="Select",options="\nOnline\nOPD"),
            "sr_sales_type":Doc(fieldtype="Link",options="SR Sales Type")
        },{"SR Sales Type":["New","Repeat"]})
        self.assertEqual(result["encounter_types"],["Order","Consultation"])
        self.assertEqual(result["encounter_places"],["Online","OPD"])
        self.assertEqual(result["sales_types"],["New","Repeat"])

    def test_link_sites_return_master_record_names_not_doctype_names(self):
        result=self.options({
            "sr_encounter_type":Doc(fieldtype="Link",options="SR Encounter Type"),
            "sr_encounter_place":Doc(fieldtype="Link",options="SR Encounter Place"),
            "sr_sales_type":Doc(fieldtype="Select",options="New\nRepeat")
        },{"SR Encounter Type":["Consultation","Order"],"SR Encounter Place":["Clinic","Online"]})
        self.assertEqual(result["encounter_types"],["Consultation","Order"])
        self.assertEqual(result["encounter_places"],["Clinic","Online"])
        self.assertNotIn("SR Encounter Type",result["encounter_types"])
        self.assertNotIn("SR Encounter Place",result["encounter_places"])

    def test_empty_link_master_does_not_offer_doctype_name(self):
        result=self.options({name:Doc(fieldtype="Link",options="Empty Master") for name in
            ("sr_encounter_type","sr_encounter_place","sr_sales_type")},{"Empty Master":[]})
        self.assertEqual(result["encounter_types"],[])
        self.assertEqual(result["encounter_places"],[])

    def test_validation_rejects_old_doctype_names_but_accepts_records(self):
        allowed={"encounter_types":["Order"],"encounter_places":["Online"]}
        settings=Doc(encounter_types="Order",encounter_places="Online",meta=Doc(get_label=lambda field:field))
        with patch.object(filters,"options",return_value=allowed):
            filters.validate(settings)
            settings.encounter_types="SR Encounter Type"
            with self.assertRaisesRegex(ValueError,"encounter_types"):
                filters.validate(settings)

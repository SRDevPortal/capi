frappe.ui.form.on("CAPI Destination", {
 refresh(frm) {
  capi_destination_layout(frm);
  frappe.db.get_single_value("CAPI Settings", "delivery_mode").then(mode => {
   frm.__capi_delivery_mode = mode;
   capi_destination_layout(frm);
  });
  const options = frm.add_custom_button(
   frm.__capi_more_options ? __("Fewer Options") : __("More Options"), () => {
    frm.__capi_more_options = !frm.__capi_more_options;
    options.text(frm.__capi_more_options ? __("Fewer Options") : __("More Options"));
    capi_destination_layout(frm);
   });
  frm.add_custom_button(__("Test Settings"), () => {
   frm.__capi_show_test_settings = !frm.__capi_show_test_settings;
   capi_destination_layout(frm);
  }, __("Testing"));
  if (frm.is_new()) return;
  frm.dashboard.add_indicator(
   __("Configuration: {0}", [frm.doc.verification_status || "Unverified"]),
   ["Configured", "Verified"].includes(frm.doc.verification_status) ? "green" : "orange");
  const run = method => {
   if (frm.is_dirty()) { frappe.msgprint(__("Save the destination first.")); return; }
   frappe.call({method: "capi.api." + method, args: {destination_name: frm.doc.name},
    freeze: true, callback: r => {frappe.msgprint(r.message.detail); frm.reload_doc();}});
  };
  frm.add_custom_button(__("Verify Destination"), () => run("verify_destination"));
  frm.add_custom_button(__("Send Synthetic Test Event"), () => {
   if (!frm.doc.test_event_code) {
    frm.__capi_show_test_settings = true;
    capi_destination_layout(frm);
    frappe.msgprint(__("Enter a Test Event Code and save before sending a synthetic test."));
    return;
   }
   frappe.confirm(__("Send a synthetic Purchase using the configured Meta Test Event Code? No invoice or customer data is used."),
    () => run("test_destination"));
  }, __("Testing"));
 },
 delivery_transport: capi_destination_layout,
 matching_policy: capi_destination_layout
});

function capi_destination_layout(frm) {
 const direct = frm.doc.delivery_transport === "Direct Meta";
 const strict = frm.doc.matching_policy === "CTWA required";
 const more = Boolean(frm.__capi_more_options);
 frm.toggle_display("meta_assets_section", direct || strict || more);
 frm.toggle_display("waba_id", direct || strict || more);
 frm.toggle_display("dataset_id", direct || more);
 frm.toggle_display("graph_version", direct);
 frm.toggle_display("meta_assets_column", direct);
 frm.toggle_display("optional_section", more);
 frm.toggle_display("testing_section", Boolean(frm.__capi_show_test_settings) || frm.__capi_delivery_mode === "Meta Test Events");
 frm.toggle_display("status_section", more && !frm.is_new());
 // Explicitly keep credentials and unused metadata out of the other transport's UI.
 frm.toggle_display("access_token", direct);
 frm.toggle_display("make_webhook_url", !direct);
 frm.toggle_display("make_api_key", !direct && more);
 frm.toggle_display("business_id", false);
}

frappe.ui.form.on("Chat Channel Account", {
 refresh: show_capi_destination,
 capi_destination: show_capi_destination
});
async function show_capi_destination(frm) {
 const {message: enabled} = await frappe.call("capi.api.processing_enabled");
 if (!enabled) return;
 if (!frappe.user.has_role("System Manager")) return;
 const fields = ["page_id", "waba_id", "dataset_id", "delivery_transport"];
 if (!frm.doc.capi_destination) {
  fields.forEach(f => {frm.doc["capi_" + f] = ""; frm.refresh_field("capi_" + f);});
  return;
 }
 const destination = frm.doc.capi_destination;
 frappe.db.get_value("CAPI Destination", destination, fields).then(r => {
  if (frm.doc.capi_destination !== destination) return;
  fields.forEach(f => {frm.doc["capi_" + f] = (r.message || {})[f] || "";
                       frm.refresh_field("capi_" + f);});
 });
}

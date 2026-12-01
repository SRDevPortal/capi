frappe.ui.form.on("CAPI Invoice Trigger", {
 refresh(frm) {
  if (["Failed","Pending"].includes(frm.doc.status))
   frm.add_custom_button(__("Reprocess"), () => frappe.call({
    method:"capi.api.reprocess_trigger",args:{trigger_name:frm.doc.name},
    callback:()=>frappe.show_alert(__("Queued for processing"))
   }));
 }
});
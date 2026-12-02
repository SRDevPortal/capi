frappe.ui.form.on("CAPI Conversion Event", {
 refresh(frm) {
  frm.add_custom_button(__("Delivery Attempts"), () => frappe.set_route("List", "CAPI Delivery Attempt", {conversion_event: frm.doc.name}));
  if (["Make Webhook", "Make", "N8N"].includes(frm.doc.delivery_transport) && ["Unknown", "Webhook Accepted", "Sending"].includes(frm.doc.status)) {
   frm.add_custom_button(__("Reconcile Webhook Receipt"), () => {
    const dialog = new frappe.ui.Dialog({title: __("Reconcile cached webhook receipt"), fields: [
     {fieldname: "receipt_json", fieldtype: "Code", options: "JSON", label: __("Cached JSON Receipt"), reqd: 1},
     {fieldname: "reason", fieldtype: "Small Text", label: __("Receipt Source / Reason"), reqd: 1}
    ], primary_action_label: __("Record Result Without Resending"), primary_action(values) {
     frappe.call({method: "capi.api.reconcile_make_receipt", args: {event_name: frm.doc.name, ...values},
      freeze: true, callback: () => {dialog.hide(); frm.reload_doc();}});
    }});
    dialog.show();
   });
  }
  if (["Skipped","Local Preview","Tested","Failed"].includes(frm.doc.status))
   frm.add_custom_button(__("Re-evaluate"), () => frappe.confirm(
    __("Rebuild this unaccepted event using current configuration while retaining its original occurrence time?"),
    () => frappe.call({method:"capi.api.reevaluate",args:{event_name:frm.doc.name},
      freeze:true,callback:()=>frm.reload_doc()})));
 }
});
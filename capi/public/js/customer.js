frappe.ui.form.on("Customer", {
 async refresh(frm) {
  const {message: enabled} = await frappe.call("capi.api.processing_enabled");
  if (!enabled) return;
  if (!frm.is_new() && frappe.user.has_role("System Manager"))
   frm.add_custom_button(__("Correct Meta Acquisition"), () => frappe.prompt([
    {fieldname:"conversation",fieldtype:"Link",options:"Chat Conversation",label:"Original Conversation",reqd:1},
    {fieldname:"reason",fieldtype:"Small Text",label:"Correction Reason",reqd:1}
   ], v => frappe.call({method:"capi.api.correct_acquisition",
     args:{customer_name:frm.doc.name,conversation_name:v.conversation,reason:v.reason},
     freeze:true,callback:()=>frm.reload_doc()})));
 }
});
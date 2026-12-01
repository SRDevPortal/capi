frappe.ui.form.on("CAPI Settings", {
 refresh(frm) {
  capi_filter_selections(frm);
  frm.add_custom_button(__("Process Pending Triggers"), () => frappe.call({
   method: "capi.api.process_pending", freeze: true,
   callback: r => frappe.msgprint(r.message)
  }));
  frm.add_custom_button(__("Preview Invoice"), () => frappe.prompt([
   {fieldname:"invoice",label:"Sales Invoice",fieldtype:"Link",options:"Sales Invoice",reqd:1}
  ], v => frappe.call({method:"capi.api.preview_invoice",args:{invoice_name:v.invoice},
   callback:r=>frappe.msgprint({title:__("CAPI Payload Preview"),
    message:"<pre>"+frappe.utils.escape_html(JSON.stringify(r.message,null,2))+"</pre>"})})));
  frm.add_custom_button(__("Preview Customer Backfill"), () => frappe.call({
   method:"capi.api.backfill_customers",args:{apply:0},
   callback:r=>frappe.msgprint({title:__("First 100 Customers"),
    message:"<pre>"+frappe.utils.escape_html(JSON.stringify(r.message,null,2))+"</pre>"})
  }));
 }
});

async function capi_filter_selections(frm) {
 const names = ["allowed_invoice_statuses", "encounter_types", "sales_types", "encounter_places"];
 const request = (frm.__capi_filter_request || 0) + 1;
 frm.__capi_filter_request = request;
 try {
  const result = await frappe.call({method: "capi.filters.get_options"});
  if (frm.__capi_filter_request !== request) return;
  const choices = result.message;
  names.forEach(name => frm.toggle_display(name, false));
  frm.__capi_filter_controls = {};
  for (const name of names) {
   const wrapper = frm.fields_dict[name + "_selection"].$wrapper;
   wrapper.empty();
   const selected = (frm.doc[name] || "").split("\n").map(v => v.trim()).filter(Boolean);
   // Retain existing selections on load; server validation checks them on save.
   const available = [...new Set([...(choices[name] || []), ...selected])];
   let loading = true;
   const control = frappe.ui.form.make_control({parent: wrapper, render_input: true, df: {
    fieldtype: "MultiSelectList", fieldname: name + "_picker",
    label: __(frm.get_docfield(name).label),
    description: name === "sales_types" ? __("Select existing SR Sales Type records.") : "",
    placeholder: __("Select values"),
    get_data(txt) {
     return available.filter(v => v.toLowerCase().includes((txt || "").toLowerCase()))
      .map(v => ({value: v, label: frappe.utils.escape_html(v), description: ""}));
    },
    onchange() {
     if (!loading) return frm.set_value(name, (control.get_value() || []).join("\n"));
    }
   }});
   // Loading is display-only: do not dirty the form or rewrite persisted filters.
   control.values = selected;
   await control.set_options();
   selected.forEach(value => control.update_selected_values(value));
   control.update_status();
   loading = false;
   frm.__capi_filter_controls[name] = control;
  }
 } catch (error) {
  // Preserve editability if metadata could not be loaded.
  names.forEach(name => frm.toggle_display(name, true));
  frappe.msgprint(__("Selection options could not be loaded. Existing filter values have been preserved."));
 }
}

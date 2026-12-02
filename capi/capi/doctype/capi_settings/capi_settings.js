frappe.ui.form.on("CAPI Settings", {
 refresh(frm) {
  $(frm.page.wrapper).addClass("capi-destination-page capi-settings-page");
  frm.page.set_title(__("CAPI Settings"));
  $(frm.wrapper).off("dirty.capi_settings").on("dirty.capi_settings", () => capi_settings_status(frm));
  for (const label of ["Process Pending Triggers", "Preview Invoice", "Preview Customer Backfill"]) {
   frm.remove_custom_button(__(label));
  }
  capi_settings_layout(frm);
  capi_settings_sidebar(frm);
  capi_filter_selections(frm);
 },
 enabled: capi_settings_status,
 delivery_mode: capi_settings_status,
 dirty: capi_settings_status
});

function capi_settings_ready(frm) {
 return Boolean(Number(frm.doc.enabled)) && !frm.is_dirty() && !frm.is_new();
}

function capi_settings_layout(frm) {
 frm.fields_dict.processing_banner.$wrapper.closest(".form-section").addClass("capi-banner-section");
 for (const [field, section, text] of [
  ["filters_intro", "filters_section", "Invoices must match all selected filter groups."],
  ["channels_intro", "channels_section", "Map order source and encounter place to a conversion channel."],
  ["matching_intro", "matching_section", "Enabled matching fields are normalized and SHA-256 hashed before sending."]
 ]) {
  const wrapper = frm.fields_dict[field].$wrapper;
  wrapper.addClass("capi-settings-intro").html($("<p>").text(__(text)));
  wrapper.insertAfter($(frm.wrapper).find(`[data-fieldname="${section}"].form-section`).children(".section-head"));
 }
 capi_settings_status(frm);
}

function capi_settings_status(frm) {
 if (!frm.fields_dict.processing_banner) return;
 const enabled = Boolean(Number(frm.doc.enabled));
 const dirty = frm.is_dirty();
 const mode = frm.doc.delivery_mode || "Local Preview";
 let title = "CAPI processing is disabled";
 let detail = "Configuration can be saved. Event processing and test actions remain off until CAPI is enabled.";
 if (dirty) {
  title = "Unsaved settings changes";
  detail = "Save to apply these changes. Processing continues using the last saved settings.";
 } else if (enabled) {
  title = mode === "Local Preview" ? "CAPI is enabled — Local Preview" :
   mode === "Meta Test Events" ? "CAPI is enabled — Meta Test Events" : "CAPI is enabled — Live";
  detail = mode === "Local Preview"
   ? "Eligible events are prepared locally. Automatic delivery to Meta and webhooks is off."
   : mode === "Meta Test Events" ? "Eligible events use each destination's Meta test event code."
   : "Eligible events can be sent through enabled and verified destinations.";
 }
 const banner = $("<div class='capi-processing-banner'>").toggleClass("is-enabled", enabled && !dirty);
 banner.append($("<strong>").text(__(title)), $("<div>").text(__(detail)));
 frm.fields_dict.processing_banner.$wrapper.empty().append(banner);
 const descriptions = {
  "Local Preview": "Preview eligible events without sending to Meta or webhooks.",
  "Meta Test Events": "Send eligible events with the destination's Meta test event code.",
  "Live": "Send eligible events to Meta through their configured destinations."
 };
 frm.set_df_property("delivery_mode", "description", __(descriptions[mode] || ""));
 const actions = $("<div class='capi-testing-actions'>");
 for (const [label, action] of [
  ["Preview Invoice", () => frappe.prompt([
   {fieldname:"invoice",label:__("Sales Invoice"),fieldtype:"Link",options:"Sales Invoice",reqd:1}
  ], values => {
   if (!capi_settings_ready(frm)) return;
   frappe.call({method:"capi.api.preview_invoice",args:{invoice_name:values.invoice},
    callback:r => capi_settings_result("CAPI Payload Preview", r.message)});
  })],
  ["Process Pending Triggers", () => frappe.call({method:"capi.api.process_pending",freeze:true,
   callback:r => frappe.msgprint(r.message)})],
  ["Preview Customer Backfill", () => frappe.call({method:"capi.api.backfill_customers",args:{apply:0},
   callback:r => capi_settings_result("First 100 Customers", r.message)})]
 ]) {
  $("<button type='button' class='btn btn-default btn-sm'>").text(__(label))
   .prop("disabled", !capi_settings_ready(frm))
   .on("click", () => { if (capi_settings_ready(frm)) action(); }).appendTo(actions);
 }
 frm.fields_dict.tools_actions.$wrapper.empty().append(actions,
  $("<p class='text-muted capi-tools-hint'>").text(__(capi_settings_ready(frm)
   ? "Preview actions do not send conversion events. Process Pending Triggers uses the saved delivery mode."
   : "Enable CAPI and save changes to use these actions.")));
}

function capi_settings_result(title, result) {
 frappe.msgprint({title:__(title),message:"<pre>"+frappe.utils.escape_html(JSON.stringify(result,null,2))+"</pre>"});
}

function capi_settings_sidebar(frm) {
 const sections = [
  ["processing_section", "Processing", "settings"],
  ["filters_section", "Invoice Filters", "filter"],
  ["channels_section", "Channel Rules", "layers"],
  ["matching_section", "Customer Matching", "users"],
  ["tools_section", "Tools", "tool"]
 ];
 const paths = {
  settings:'<circle cx="12" cy="12" r="4"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10l2 2M5 19l2-2M17 7l2-2"/>',
  filter:'<path d="M3 3h18l-7 8v9l-4-2v-7z"/>',
  layers:'<path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/>',
  users:'<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M16 4a3 3 0 0 1 0 6M21 21v-3a6 6 0 0 0-3-5"/>',
  tool:'<path d="M14 6a5 5 0 0 0-6 6L2 18l4 4 6-6a5 5 0 0 0 6-6l-4 3-3-3z"/>'
 };
 const sidebar = frm.page.sidebar;
 sidebar.removeClass("hide-sidebar").find(".capi-settings-nav").remove();
 const nav = $("<nav class='capi-destination-nav capi-settings-nav' aria-label='Settings sections'>");
 for (const [field, title, icon] of sections) {
  const svg = `<svg class="capi-nav-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[icon]}</svg>`;
  $("<button type='button' class='capi-nav-item'>").append(svg, $("<span class='capi-nav-label'>").text(__(title)))
   .attr("data-capi-section",field).on("click", function () {
    nav.find("button").removeClass("active").removeAttr("aria-current");
    $(this).addClass("active").attr("aria-current","location");
    $(frm.wrapper).find(`[data-fieldname="${field}"].form-section`).get(0)?.scrollIntoView({behavior:"smooth",block:"start"});
   }).appendTo(nav);
 }
 sidebar.prepend(nav);
 nav.find("button").first().addClass("active").attr("aria-current","location");
 if (frm.__capi_settings_observer) frm.__capi_settings_observer.disconnect();
 if (window.IntersectionObserver) {
  const elements = sections.map(([field]) => $(frm.wrapper).find(`[data-fieldname="${field}"].form-section`).get(0)).filter(Boolean);
  frm.__capi_settings_observer = new IntersectionObserver(() => {
   const current = elements.filter(el => el.getClientRects().length && el.getBoundingClientRect().bottom > 125)
    .sort((a,b) => Math.abs(a.getBoundingClientRect().top-125)-Math.abs(b.getBoundingClientRect().top-125))[0];
   if (!current) return;
   nav.find("button").removeClass("active").removeAttr("aria-current");
   nav.find(`[data-capi-section="${current.dataset.fieldname}"]`).addClass("active").attr("aria-current","location");
  }, {rootMargin:"-120px 0px -50% 0px",threshold:0});
  elements.forEach(el => frm.__capi_settings_observer.observe(el));
 }
}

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
    description: __("Select values from this site’s Patient Encounter field."),
    placeholder: __("Select values"),
    get_data(txt) {
     return available.filter(v => v.toLowerCase().includes((txt || "").toLowerCase()))
      .map(v => ({value: v, label: frappe.utils.escape_html(v), description: (choices[name] || []).includes(v) ? "" : __("Previously selected value is no longer valid. Remove it before saving.")}));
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

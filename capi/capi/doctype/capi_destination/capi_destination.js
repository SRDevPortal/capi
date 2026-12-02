frappe.ui.form.on("CAPI Destination", {
 setup(frm) {
  frm.__capi_enabled = false;
 },
 async refresh(frm) {
  $(frm.page.wrapper).addClass("capi-destination-page");
  $(frm.wrapper).off("dirty.capi_destination").on("dirty.capi_destination", () => capi_destination_status(frm));
  capi_destination_layout(frm);
  capi_destination_sidebar(frm);
  frm.page.set_title(__("CAPI Destination"));
  frm.page.set_title_sub(frm.is_new() ? __("New destination") : frm.doc.destination_name);
  // Fail closed while loading. Configuration stays editable; actions require Enabled.
  frm.__capi_enabled = false;
  capi_destination_status(frm);
  try {
   const result = await frappe.call("capi.api.processing_enabled");
   frm.__capi_enabled = Boolean(result.message);
  } catch (error) {
   frm.__capi_enabled = false;
  }
  capi_destination_status(frm);
 },
 async delivery_transport(frm) {
  // Switching starts a fresh webhook connection. Persist removal only on Save.
  await frm.set_value({make_webhook_url: "", make_api_key: "", n8n_webhook_url: "", n8n_api_key: ""});
  capi_destination_layout(frm);
  capi_destination_sidebar(frm);
 },
 matching_policy: capi_destination_layout,
 enabled: capi_destination_status,
 dirty(frm) { capi_destination_status(frm); }
});

function capi_destination_layout(frm) {
 const transport = {"Direct Meta": "Meta", "Make Webhook": "Make"}[frm.doc.delivery_transport]
  || frm.doc.delivery_transport || "Meta";
 const direct = transport === "Meta";
 // Frappe hides field-based naming fields on saved records. Keep identity visible.
 frm.toggle_display("destination_name", true);
 frm.set_df_property("destination_name", "read_only", !frm.is_new());
 frm.set_df_property("connection_section", "label", __("Meta Connection"));
 frm.set_df_property("dataset_id", "label", __("Dataset ID"));
 frm.set_df_property("dataset_id", "description", __("The Meta dataset that receives your events. Webhook receipts must match this ID."));
 for (const field of ["dataset_id", "graph_version", "access_token", "page_id"]) {
  frm.toggle_reqd(field, true);
  frm.toggle_display(field, true);
 }
 frm.toggle_reqd("waba_id", false);
 frm.toggle_display("webhook_section", !direct);
 frm.set_df_property("webhook_section", "label", __("{0} Webhook", [transport]));
 $(frm.wrapper).find('[data-fieldname="webhook_section"].form-section').children(".section-head").text(__("{0} Webhook", [transport]));
 for (const field of ["make_webhook_url", "make_api_key"]) frm.toggle_display(field, transport === "Make");
 for (const field of ["n8n_webhook_url", "n8n_api_key"]) frm.toggle_display(field, transport === "N8N");
 frm.toggle_reqd("make_webhook_url", transport === "Make");
 frm.toggle_reqd("n8n_webhook_url", transport === "N8N");
 frm.toggle_reqd("n8n_api_key", false);
 frm.toggle_reqd("make_api_key", false);
 const descriptions = {
  Meta: "CAPI sends directly to Meta.",
  Make: "CAPI sends these Meta connection details to your Make webhook to forward the event.",
  N8N: "CAPI sends these Meta connection details to your N8N webhook to forward the event."
 };
 frm.fields_dict.connection_intro.$wrapper.html(
  $("<p class='capi-connection-description'>").text(__(descriptions[transport] || "")));
 const connection = $(frm.wrapper).find('[data-fieldname="connection_section"].form-section');
 connection.children(".section-head").text(__("Meta Connection"));
 // Place the explanation above both columns so URL and API Key align.
 frm.fields_dict.connection_intro.$wrapper.insertAfter(connection.children(".section-head"));
 frm.fields_dict.processing_banner.$wrapper.closest(".form-section").addClass("capi-banner-section");
 // These are integration settings, not login credentials. Keep saved ERP values
 // intact while asking browsers/password managers not to insert account logins.
 for (const field of ["access_token", "page_id"]) {
  const input = frm.fields_dict[field]?.$input;
  if (!input) continue;
  input.attr({
   autocomplete: field === "access_token" ? "new-password" : "off",
   autocapitalize: "none",
   autocorrect: "off",
   spellcheck: "false",
   "data-lpignore": "true",
   "data-1p-ignore": "true",
   "data-bwignore": "true"
  });
 }

 capi_destination_status(frm);
}

function capi_destination_icon(name) {
 const paths = {
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h6"/>',
  link: '<path d="M10 13a5 5 0 0 0 7 .1l3-3a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7-.1l-3 3a5 5 0 0 0 7 7l2-2"/>',
  users: '<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M16 4a3 3 0 0 1 0 6M21 21v-3a6 6 0 0 0-3-5"/>',
  check: '<path d="M9 3h6M10 3v7L4 20a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1l-6-10V3M8 15h8"/>'
 };
 return `<svg class="capi-nav-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`;
}

function capi_destination_sidebar(frm) {
 const sidebar = frm.page.sidebar;
 sidebar.removeClass("hide-sidebar");
 sidebar.find(".capi-destination-nav").remove();
 const nav = $("<nav class='capi-destination-nav' aria-label='Destination sections'>");
 for (const [field, title, icon] of [
  ["destination_section", "Destination", "file"], ["connection_section", "Meta Connection", "link"],
  ["webhook_section", "Webhook", "link"],
  ["matching_section", "Matching", "users"], ["testing_section", "Testing & Status", "check"]
 ]) {
  if (field === "webhook_section" && ["Meta", "Direct Meta"].includes(frm.doc.delivery_transport)) continue;
  $("<button type='button' class='capi-nav-item'>")
   .append(capi_destination_icon(icon), $("<span class='capi-nav-label'>").text(__(title)))
   .attr("data-capi-section", field)
   .on("click", function () {
    nav.find("button").removeClass("active").removeAttr("aria-current");
    $(this).addClass("active").attr("aria-current", "location");
    const section = $(frm.wrapper).find(`[data-fieldname="${field}"]`).get(0);
    if (section) section.scrollIntoView({behavior: "smooth", block: "start"});
   }).appendTo(nav);
 }
 nav.find("button").first().addClass("active").attr("aria-current", "location");
 sidebar.prepend(nav);
 if (frm.__capi_section_observer) frm.__capi_section_observer.disconnect();
 if (window.IntersectionObserver) {
  frm.__capi_section_observer = new IntersectionObserver(() => {
   // Observer entries contain only changed intersections, not all visible cards.
   const sections = ["destination_section", "connection_section", "webhook_section", "matching_section", "testing_section"]
    .map(field => $(frm.wrapper).find(`[data-fieldname="${field}"].form-section`).get(0))
    .filter(section => section && section.getClientRects().length && section.getBoundingClientRect().bottom > 125);
   const current = sections.sort((a, b) => Math.abs(a.getBoundingClientRect().top - 125)
    - Math.abs(b.getBoundingClientRect().top - 125))[0];
   if (!current) return;
   nav.find("button").removeClass("active").removeAttr("aria-current");
   nav.find(`[data-capi-section="${current.dataset.fieldname}"]`)
    .addClass("active").attr("aria-current", "location");
  }, {rootMargin: "-120px 0px -50% 0px", threshold: 0});
  for (const field of ["destination_section", "connection_section", "webhook_section", "matching_section", "testing_section"]) {
   const section = $(frm.wrapper).find(`[data-fieldname="${field}"].form-section`).get(0);
   if (section) frm.__capi_section_observer.observe(section);
  }
 }
}

function capi_destination_status(frm) {
 if (!frm.fields_dict.processing_banner) return;
 const enabled = Boolean(frm.__capi_enabled);
 const destinationEnabled = Boolean(Number(frm.doc.enabled));
 let title, detail;
 if (frm.is_new()) {
  title = "New destination — not active";
  detail = "Save this destination before using it. Automatic delivery also requires Use this destination and global CAPI processing to be enabled.";
 } else if (!enabled) {
  title = "CAPI processing is disabled";
  detail = "Configuration can be saved. Processing and test actions remain off until CAPI is enabled in CAPI Settings.";
 } else if (frm.is_dirty()) {
  title = "Unsaved destination changes";
  detail = "Save your changes to apply them. Delivery continues to use the last saved configuration.";
 } else if (!destinationEnabled) {
  title = "This destination is disabled";
  detail = "Automatic delivery is off for this destination. You can configure it and run an explicit test before selecting Use this destination.";
 } else {
  title = "This destination is enabled";
  detail = "Delivery follows the mode in CAPI Settings and requires the appropriate verification. Enabled does not mean a test has passed.";
 }
 const active = enabled && destinationEnabled && !frm.is_new() && !frm.is_dirty();
 const banner = $("<div class='capi-processing-banner' role='status'>").toggleClass("is-enabled", active);
 banner.append($("<strong>").text(__(title)));
 banner.append($("<div>").text(__(detail)));
 banner.append($("<div class='capi-global-status'>").text(__(enabled
  ? "Global CAPI setting: enabled" : "Global CAPI setting: disabled")));
 frm.fields_dict.processing_banner.$wrapper.empty().append(banner);
 const actions = $("<div class='capi-testing-actions'>");
 const unavailable = !enabled || frm.is_new() || frm.is_dirty();
 for (const [label, method] of [["Verify Connection", "verify_destination"], ["Send Test Event", "test_destination"]]) {
  $("<button type='button' class='btn btn-default btn-sm'>").text(__(label))
   .prop("disabled", unavailable)
   .attr("title", __(unavailable ? "Enable CAPI and save this destination first." : label))
   .on("click", () => capi_destination_action(frm, method)).appendTo(actions);
 }
 frm.fields_dict.testing_actions.$wrapper.empty().append(actions);
 const status = $("<div class='capi-delivery-status'>");
 const testStatus = frm.doc.transport_test_status || "Not Tested";
 status.append($("<div class='capi-status-row'>").append($("<strong>").text(__("Status")),
  $("<span class='indicator-pill'>").addClass(testStatus === "Verified" ? "green" : "gray").text(__(testStatus))));
 status.append($("<div class='capi-status-row'>").append($("<strong>").text(__("Last Response")),
  $("<span class='capi-response'>").text(frm.doc.transport_test_detail || frm.doc.verification_detail || __("No delivery attempts"))));
 if (!frm.is_new()) {
  const details = $("<details class='capi-status-details'>").append($("<summary>").text(__("Verification details")));
  for (const [label, value] of [["Configuration", frm.doc.verification_status], ["Verified At", frm.doc.verified_at],
   ["Transport Tested At", frm.doc.transport_test_at]]) {
   if (value) details.append($("<div>").text(`${__(label)}: ${value}`));
  }
  status.append(details);
 }
 frm.fields_dict.delivery_status.$wrapper.empty().append(status);
}

function capi_destination_action(frm, method) {
 if (!frm.__capi_enabled || frm.is_new() || frm.is_dirty()) {
  frappe.msgprint(__("Enable CAPI and save this destination first."));
  return;
 }
 const run = () => frappe.call({method: "capi.api." + method,
  args: {destination_name: frm.doc.name}, freeze: true,
  callback: r => { frappe.msgprint(r.message.detail); frm.reload_doc(); }});
 if (method === "test_destination") {
  if (!frm.doc.test_event_code) {
   frappe.msgprint(__("Enter a Meta Test Event Code and save before testing."));
   return;
  }
  frappe.confirm(__("Send a synthetic Purchase using the configured Meta Test Event Code? No invoice or customer data is used."), run);
 } else run();
}

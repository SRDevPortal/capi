// Run with node tests/test_destination_ui.js. Exercise the real form script.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
class Element {
 constructor(tag = "") { this.tag = tag; this.nodes = []; this.props = {}; }
 text(value) { this.value = value; return this; }
 html(value) { this.nodes = [value]; return this; }
 empty() { this.nodes = []; return this; }
 append(...values) { this.nodes.push(...values); return this; }
 appendTo(parent) { parent.append(this); return this; }
 find() { return new Element(); }
 children() { return new Element(); }
 insertAfter() { return this; }
 closest() { return this; }
 toggleClass() { return this; }
 addClass() { return this; }
 prop(name, value) { this.props[name] = value; return this; }
 attr() { return this; }
 on() { return this; }
}
const context = {frappe: {ui: {form: {on() {}}}}, __: text => text, $: tag => new Element(tag)};
vm.createContext(context);
const script = path.join(__dirname, "../capi/capi/doctype/capi_destination/capi_destination.js");
vm.runInContext(fs.readFileSync(script, "utf8"), context);
function form(transport, enabled = false, dirty = false, fresh = false) {
 return {doc: {delivery_transport: transport, matching_policy: "Prefer CTWA, allow hashed matching"},
  __capi_enabled: enabled, properties: {}, visible: {}, required: {},
  fields_dict: Object.fromEntries(["connection_intro", "processing_banner", "testing_actions", "delivery_status"]
   .map(name => [name, {$wrapper: new Element()}])),
  set_df_property(field, property, value) { this.properties[field + "." + property] = value; },
  toggle_display(field, value) { this.visible[field] = value; },
  toggle_reqd(field, value) { this.required[field] = value; },
  is_new() { return fresh; }, is_dirty() { return dirty; }};
}
for (const [transport, visible] of [["Meta", "access_token"], ["Make", "make_webhook_url"], ["N8N", "n8n_webhook_url"]]) {
 const frm = form(transport);
 context.capi_destination_layout(frm);
 assert.equal(frm.visible[visible], true);
 assert.equal(frm.visible.destination_name, true);
 assert.equal(frm.properties["destination_name.read_only"], true);
 for (const other of ["make_webhook_url", "n8n_webhook_url"].filter(x => x !== visible)) {
  assert.equal(frm.visible[other], false);
 }
 for (const field of ["dataset_id", "graph_version", "access_token", "page_id"]) {
  assert.equal(frm.required[field], true);
  assert.equal(frm.visible[field], true);
 }
 assert.equal(frm.required.n8n_api_key, false);
 assert.equal(frm.required.waba_id, false);
 assert.equal(frm.visible.webhook_section, transport !== "Meta");
 const buttons = frm.fields_dict.testing_actions.$wrapper.nodes[0].nodes;
 assert.equal(buttons.length, 2);
 assert.ok(buttons.every(button => button.props.disabled));
}
for (const [enabled, dirty, fresh, disabled] of [[true, false, false, false], [true, true, false, true], [true, false, true, true], [false, false, false, true]]) {
 const frm = form("N8N", enabled, dirty, fresh);
 context.capi_destination_status(frm);
 assert.ok(frm.fields_dict.testing_actions.$wrapper.nodes[0].nodes.every(button => button.props.disabled === disabled));
}
const strict = form("N8N");
strict.doc.matching_policy = "CTWA required";
context.capi_destination_layout(strict);
assert.equal(strict.required.waba_id, false);
console.log("Destination UI: conditional fields and action states passed");

for (const transport of ["Meta", "Make", "N8N"]) {
 for (const globalEnabled of [false, true]) {
  const fresh = form(transport, globalEnabled, true, true);
  context.capi_destination_status(fresh);
  const banner = fresh.fields_dict.processing_banner.$wrapper.nodes[0];
  assert.equal(banner.nodes[0].value, "New destination — not active");
  assert.ok(fresh.fields_dict.testing_actions.$wrapper.nodes[0].nodes.every(button => button.props.disabled));
 }
 for (const [globalEnabled, destinationEnabled, expected] of [
  [false, 0, "CAPI processing is disabled"], [false, 1, "CAPI processing is disabled"],
  [true, 0, "This destination is disabled"], [true, 1, "This destination is enabled"]
 ]) {
  const saved = form(transport, globalEnabled);
  saved.doc.enabled = destinationEnabled;
  context.capi_destination_status(saved);
  assert.equal(saved.fields_dict.processing_banner.$wrapper.nodes[0].nodes[0].value, expected);
 }
}
console.log("Destination status: new, disabled and enabled states passed for all transports");

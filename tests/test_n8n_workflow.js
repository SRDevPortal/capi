const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.join(__dirname, "../integrations/n8n");
const workflow = JSON.parse(fs.readFileSync(path.join(root, "capi-to-meta.workflow.json"), "utf8"));
const code = fs.readFileSync(path.join(root, "validate-and-configure.js"), "utf8").trim();
assert.equal(code, workflow.nodes.find(node => node.name === "Validate and Configure").parameters.jsCode.trim());
const run = new Function("$input", code.replace("YOUR_DATASET_ID", "123").replace("YOUR_GRAPH_VERSION", "v27.0"));
for (const source of ["business_messaging", "phone_call", "physical_store", "website"]) {
 for (const test of [false, true]) {
  const event = {event_name: "Purchase", event_id: "stable", event_time: 123, action_source: source,
   user_data: {ph: ["a".repeat(64)]}, custom_data: {currency: "INR", value: 100}};
  if (source === "business_messaging") { event.messaging_channel = "whatsapp"; event.user_data.page_id = "123"; }
  if (source === "website") { event.event_source_url = "https://example.com/order"; event.user_data.client_user_agent = "browser"; }
  const body = {data: [event], meta: {dataset_id: "123", graph_version: "v27.0", access_token: "synthetic-meta-token"}};
  if (test) body.test_event_code = "TEST";
  const result = run({first: () => ({json: {body}})})[0].json;
  assert.equal(result.valid, true);
  const {meta, ...expected} = body;
  assert.deepEqual(result.payload, expected);
  assert.equal(result.config.dataset_id, meta.dataset_id);
  assert.equal(result.config.graph_version, meta.graph_version);
  assert.ok(!JSON.stringify(result).includes(meta.access_token));
 }
}
console.log("N8N workflow: all four channels preserve Live and test payloads");

const sample = {data: [{event_name: "Purchase", event_id: "E", event_time: 123,
 action_source: "phone_call", user_data: {ph: ["a".repeat(64)]},
 custom_data: {currency: "INR", value: 100}}],
 meta: {dataset_id: "123", graph_version: "v27.0", access_token: "synthetic-meta-token"}};
for (const field of ["dataset_id", "graph_version", "access_token"]) {
 const body = JSON.parse(JSON.stringify(sample));
 delete body.meta[field];
 const result = run({first: () => ({json: {body}})})[0].json;
 assert.equal(result.valid, false);
 assert.ok(!JSON.stringify(result).includes("synthetic-meta-token"));
}
const http = workflow.nodes.find(node => node.name === "Send to Meta").parameters;
assert.equal(http.jsonBody, "={{ $json.payload }}");
assert.ok(http.headerParameters.parameters[0].value.includes("meta.access_token"));
assert.equal(workflow.settings.saveDataSuccessExecution, "none");
assert.equal(workflow.settings.saveDataErrorExecution, "none");
console.log("N8N Meta envelope: credentials required and excluded from forwarded event and validation output");

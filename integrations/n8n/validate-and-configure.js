// Meta connection is supplied by CAPI; never echo credentials in receipts.
const reject = (reason) => [{json:{valid:false,reply_status:400,receipt:{status:"Rejected",reason,events_sent:0}}}];
let input = $input.first().json.body;
if (typeof input === "string") { try { input=JSON.parse(input); } catch { return reject("Invalid JSON"); } }
const meta = input && input.meta;
if (!meta || typeof meta.dataset_id !== "string" || !/^\d+$/.test(meta.dataset_id)) return reject("Numeric meta.dataset_id required");
if (typeof meta.graph_version !== "string" || !/^v\d+\.0$/.test(meta.graph_version)) return reject("Valid meta.graph_version required");
if (typeof meta.access_token !== "string" || !meta.access_token.trim() || /[\r\n]/.test(meta.access_token)) return reject("Meta access token required");
const config = {dataset_id: meta.dataset_id, graph_version: meta.graph_version, mode: "Auto"};
if (!input || !Array.isArray(input.data) || input.data.length !== 1) return reject("Exactly one event is required");
const e = input.data[0];
if (!e || e.event_name !== "Purchase" || typeof e.event_id !== "string" || !e.event_id.trim()) return reject("Purchase and stable event_id required");
if (!Number.isInteger(e.event_time) || e.event_time <= 0) return reject("Unix event_time required");
if (!["business_messaging", "phone_call", "physical_store", "website"].includes(e.action_source)) return reject("Unsupported action_source");
if (e.action_source === "business_messaging" && e.messaging_channel !== "whatsapp") return reject("WhatsApp messaging_channel required");
const u=e.user_data;
if (!u || typeof u !== "object") return reject("user_data required");
if (e.action_source === "business_messaging" && (typeof u.page_id !== "string" || !/^\d+$/.test(u.page_id))) return reject("Numeric Page ID string required in user_data.page_id");
if (e.action_source === "website" && (!/^https?:\/\//.test(e.event_source_url || "") || !u.client_user_agent)) return reject("Website source URL and user agent required");
if (u.ctwa_clid !== undefined && (typeof u.ctwa_clid !== "string" || !u.ctwa_clid.trim())) return reject("ctwa_clid must be a nonempty string when provided");
// Preserve the supplied identifiers; Meta validates their association with the dataset.
const hashed = k => Array.isArray(u[k]) && u[k].length > 0 && u[k].every(v => typeof v === "string" && /^[a-f0-9]{64}$/.test(v));
if (!u.ctwa_clid && !hashed("ph") && !hashed("em")) return reject("Hashed phone or email required without CTWA");
for (const k of ["em","ph","fn","ln","ct","st","zp","country","external_id"]) if (u[k] !== undefined && !hashed(k)) return reject("Invalid hashed user_data field: " + k);
if (!e.custom_data || !/^[A-Z]{3}$/.test(e.custom_data.currency || "") || typeof e.custom_data.value !== "number" || !Number.isFinite(e.custom_data.value) || e.custom_data.value <= 0) return reject("Valid currency and positive numeric value required");
const payload={data:[e]};
if (config.mode === "Test" || (config.mode === "Auto" && input.test_event_code)) {
 if (typeof input.test_event_code !== "string" || !input.test_event_code.trim()) return reject("Test mode requires the current Meta test_event_code");
 payload.test_event_code=input.test_event_code.trim();
} else if (input.test_event_code) {
 return reject("Live mode rejects test_event_code; use a separate Test workflow");
}
return [{json:{valid:true,config,payload,event_id:e.event_id}}];

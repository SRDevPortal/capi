// One workflow per destination. No secrets here.
const config = { dataset_id: "1634164988755252", graph_version: "v21.0", mode: "Live" };
const reject = (reason) => [{json:{valid:false,reply_status:400,receipt:{status:"Rejected",reason,events_sent:0}}}];
if (!/^\d+$/.test(config.dataset_id)) return reject("Configure dataset_id in Validate and Configure");
if (!/^v\d+\.0$/.test(config.graph_version) || !["Live","Test"].includes(config.mode)) return reject("Invalid workflow configuration");
let input = $input.first().json.body;
if (typeof input === "string") { try { input=JSON.parse(input); } catch { return reject("Invalid JSON"); } }
if (!input || !Array.isArray(input.data) || input.data.length !== 1) return reject("Exactly one event is required");
const e = input.data[0];
if (!e || e.event_name !== "Purchase" || typeof e.event_id !== "string" || !e.event_id.trim()) return reject("Purchase and stable event_id required");
if (!Number.isInteger(e.event_time) || e.event_time <= 0) return reject("Unix event_time required");
if (e.action_source !== "business_messaging" || e.messaging_channel !== "whatsapp") return reject("This workflow accepts WhatsApp business messaging only");
const u=e.user_data;
if (!u || typeof u.page_id !== "string" || !/^\d+$/.test(u.page_id)) return reject("Numeric Page ID string required in user_data.page_id");
if (u.ctwa_clid !== undefined && (typeof u.ctwa_clid !== "string" || !u.ctwa_clid.trim())) return reject("ctwa_clid must be a nonempty string when provided");
// Preserve the supplied identifiers; Meta validates their association with the dataset.
const hashed = k => Array.isArray(u[k]) && u[k].length > 0 && u[k].every(v => typeof v === "string" && /^[a-f0-9]{64}$/.test(v));
if (!u.ctwa_clid && !hashed("ph") && !hashed("em")) return reject("Hashed phone or email required without CTWA");
for (const k of ["em","ph","fn","ln","ct","st","zp","country","external_id"]) if (u[k] !== undefined && !hashed(k)) return reject("Invalid hashed user_data field: " + k);
if (!e.custom_data || !/^[A-Z]{3}$/.test(e.custom_data.currency || "") || typeof e.custom_data.value !== "number" || !Number.isFinite(e.custom_data.value) || e.custom_data.value <= 0) return reject("Valid currency and positive numeric value required");
const payload={data:[e]};
if (config.mode === "Test") {
 if (typeof input.test_event_code !== "string" || !input.test_event_code.trim()) return reject("Test mode requires the current Meta test_event_code");
 payload.test_event_code=input.test_event_code.trim();
} else if (input.test_event_code) {
 return reject("Live mode rejects test_event_code; use a separate Test workflow");
}
return [{json:{valid:true,config,payload,event_id:e.event_id}}];

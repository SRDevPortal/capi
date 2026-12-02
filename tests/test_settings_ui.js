const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
class Element {
 constructor() { this.nodes=[]; this.props={}; this.handlers={}; }
 text(v) { this.value=v; return this; }
 empty() { this.nodes=[]; return this; }
 append(...v) { this.nodes.push(...v); return this; }
 appendTo(p) { p.append(this); return this; }
 toggleClass() { return this; }
 prop(k,v) { this.props[k]=v; return this; }
 on(k,v) { this.handlers[k]=v; return this; }
}
let calls=0;
const context={frappe:{ui:{form:{on(){}}},call(){calls++;},prompt(){calls++;}},__:x=>x,$:()=>new Element()};
vm.createContext(context);
vm.runInContext(fs.readFileSync("capi/capi/doctype/capi_settings/capi_settings.js","utf8"),context);
for (const mode of ["Local Preview","Meta Test Events","Live"]) {
 for (const enabled of [0,1]) {
  for (const dirty of [false,true]) {
   const frm={doc:{enabled,delivery_mode:mode},is_dirty:()=>dirty,is_new:()=>false,
    fields_dict:{processing_banner:{$wrapper:new Element()},tools_actions:{$wrapper:new Element()}},set_df_property(){}};
   context.capi_settings_status(frm);
   const ready=!!enabled&&!dirty;
   const buttons=frm.fields_dict.tools_actions.$wrapper.nodes[0].nodes;
   assert.equal(buttons.length,3);
   assert.ok(buttons.every(b=>b.props.disabled===!ready));
   const title=frm.fields_dict.processing_banner.$wrapper.nodes[0].nodes[0].value;
   assert.ok(dirty?title.includes("Unsaved"):enabled?title.includes(mode):title.includes("disabled"));
   if (!ready) {
    const before=calls;
    buttons.forEach(b=>b.handlers.click());
    assert.equal(calls,before);
   } else {
    frm.is_dirty=()=>true;
    const before=calls;
    buttons.forEach(b=>b.handlers.click());
    assert.equal(calls,before,"stale enabled buttons must recheck dirty state");
   }
  }
 }
}
const schema=JSON.parse(fs.readFileSync("capi/capi/doctype/capi_settings/capi_settings.json","utf8"));
assert.deepEqual(new Set(schema.field_order),new Set(schema.fields.map(f=>f.fieldname)));
assert.equal(schema.field_order.length,schema.fields.length);
console.log("Settings UI: mode banners, disabled/dirty action guards, and schema passed");

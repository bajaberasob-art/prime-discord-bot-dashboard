// Fast, dependency-free DOM and network mock of the public landing's actual script.
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const path=require("node:path");
const root=path.join(__dirname,"../dashboard");
const html=fs.readFileSync(path.join(root,"login.html"),"utf8");
const ids=new Map();
class El {
  constructor(text="") {this.textContent=text;this.dataset={};this.style={};this.attrs={};this.handlers={};this.disabled=false;this.hidden=false;this.classList={toggle(){}};}
  setAttribute(k,v){this.attrs[k]=v}
  addEventListener(k,v){this.handlers[k]=v}
  click(){if(!this.disabled)this.handlers.click?.()}
}
for(const match of html.matchAll(/id="([^"]+)"/g))ids.set(match[1],new El());
const tabs=["welcome","tickets","security","levels","ai"].map(demo=>Object.assign(new El(),{dataset:{demo}}));
const links=tabs.map(t=>Object.assign(new El(),{dataset:{demoLink:t.dataset.demo}}));
const label=Object.assign(new El("أضف إيجوس"),{dataset:{en:"Add AIGES"}});
const selectors=new Map([["nav",new El()],[".demo-sidebar",new El()],[".live-strip",new El()]]);
const intervals=[];
let calls=0;
const location={href:"https://aiges.example/",search:""};
const document={
  title:"AIGES — إيجوس",hidden:false,documentElement:{},
  getElementById:id=>{assert.ok(ids.has(id),"Missing live DOM id "+id);return ids.get(id);},
  querySelectorAll:s=>({"[data-en]":[label],"[data-demo]":tabs,"[data-demo-link]":links}[s]||[]),
  querySelector:s=>selectors.get(s),
  addEventListener:()=>{}
};
const context={document,location,URL,URLSearchParams,Intl,Date,AbortController,history:{replaceState(a,b,url){location.href=url}},fetch:async(path,options)=>{
  calls++;assert.equal(path,"./api/login/status");assert.equal(options.cache,"no-store");
  return {ok:true,json:async()=>({connected:true,database:true,guilds:7,members:284,uptime:123})};
},setTimeout:()=>1,clearTimeout(){},setInterval:(fn,ms)=>{intervals.push(ms)}};
vm.runInNewContext(fs.readFileSync(path.join(root,"login.js"),"utf8"),context);
setImmediate(()=>{
  const get=id=>ids.get(id);
  assert.equal(calls,1);assert.ok(intervals.includes(60000));
  assert.equal(get("guilds").textContent,"7");assert.equal(get("members").textContent,"284");
  assert.equal(get("connection").dataset.ok,"true");
  get("demo-action").click();assert.equal(get("demo-setting-value").textContent,"متوقفة");
  get("demo-reset").click();assert.equal(get("demo-setting-value").textContent,"مفعّلة");
  tabs[1].click();get("demo-action").click();assert.equal(get("demo-setting-value").textContent,"مفتوحة");
  get("demo-action").click();assert.equal(get("demo-setting-value").textContent,"مستلمة");
  get("demo-action").click();assert.equal(get("demo-setting-value").textContent,"مغلقة");
  tabs[2].click();get("demo-action").click();assert.equal(get("demo-setting-value").textContent,"تم الرصد");
  tabs[3].click();for(let i=0;i<4;i++)get("demo-action").click();
  assert.equal(get("demo-setting-value").textContent,"100 / 100 XP");assert.ok(get("demo-action").disabled);
  get("demo-reset").click();assert.equal(get("demo-setting-value").textContent,"40 / 100 XP");
  tabs[4].click();get("demo-action").click();
  get("language").click();assert.equal(document.documentElement.dir,"ltr");
  assert.equal(get("demo-result-title").textContent,"Request understood");
  assert.equal(get("connection").textContent,"Bot connected");assert.equal(label.textContent,"Add AIGES");
  assert.match(location.href,/lang=en/);assert.equal(calls,1,"Demo and translation must never send API requests");
  get("language").click();assert.equal(document.documentElement.dir,"rtl");
  console.log("PASS landing DOM, five demo flows, translations, status and API cadence");
});

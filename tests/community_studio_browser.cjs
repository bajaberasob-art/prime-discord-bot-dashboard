const assert = require("node:assert/strict");
const {chromium}=require("playwright");
const path=require("node:path");
const root=path.join(__dirname,"../dashboard/static");
(async()=>{
 const browser=await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH});
 try{
  const page=await browser.newPage();
  const errors=[];
  page.on("pageerror",e=>errors.push(String(e)));
  await page.setContent('<html dir="rtl"><meta charset="utf-8"><section class="prime-os"></section></html>');
  await page.addStyleTag({path:path.join(root,"community-os.css")});
  await page.addScriptTag({path:path.join(root,"community-os.js")});
  await page.evaluate(async()=>{
    const config={enabled:false,dual:false,world:false,channel:"",staff:"",greeting:"أهلاً",edition:"",price:100,stock:30,reward:0,goal:1000,project:"",question:"",answer:"",aliases:"",responses:[],rules:[],revision:0};
    const data={config,shifts:{},stats:{ledger:[],staff:[],total:200},roles:[],channels:[{id:"100",name:"الساحة"}],team:"—",world:[],history:{},delivery:{},transfers:{}};
    window.calls=[];
    await window.PrimeStudio(document.querySelector("section"),{guildId:"1",api:async()=>({ok:true,body:data}),readJson:async r=>r.body,writeApi:async(url,body)=>{calls.push(structuredClone(body));return {ok:true,body:{result:body.op==="simulate"?[]:"saved"}}},views:{}});
  });
  const click=name=>page.getByRole("button",{name,exact:true}).click({timeout:2400});
  await page.locator("select").first().selectOption("100");
  await click("الأتمتة");await click("بطولة الخميس");await click("اختبار المسودة");
  await click("حفظ مسودة");
  const draft=await page.evaluate(()=>calls.at(-1));
  assert.equal(draft.op,"draft");assert.equal(draft.config.rules[0].action,"tournament");assert.equal(draft.config.channel,"100");
  for(const width of [320,390,768,1440]){
   await page.setViewportSize({width,height:800});
   for(const tab of ["البداية","الأتمتة","A1 والأوامر","الموسم والسوق","الفريق والقضايا","مختبر النشاط","المراجعة"]){
    await click(tab);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),tab+" at "+width);
   }
  }
  await click("نشر التعديلات");
  assert.equal(await page.evaluate(()=>calls.at(-1).op),"publish");
  assert.deepEqual(errors,[]);
  console.log("PASS studio mobile, tablet, desktop, simulation, draft and publication");
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

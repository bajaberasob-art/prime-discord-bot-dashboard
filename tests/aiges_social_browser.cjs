/* Actual SOCIAL dashboard through a synthetic API. No live Discord or providers. */
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const root = path.join(__dirname,"..","dashboard");
const one = "100000000000000001", two = "100000000000000002";
const social = {style:"adaptive",length:40,humor:45,emoji:20,initiative:65,attention:"smart",
  mood:true,room_cooldown:4,member_cooldown:8,anti_spam:true,memory:true,personalization:true,
  shared_context:true,long_memory:true,typing:true};
const cfg = {mode:"CHAT",modes:{chat:true},agent:{groq:true},
  talk_channel:{enabled:true,agent_routing:true,channel_id:one,public_chat_enabled:true,public_channel_id:two},
  social, natural_commands:{enabled:true}, safety:{p1_paused:false,enabled:true,dry_run:false,
  protected_channel_ids:[],protected_role_ids:[],instant_owner:false,instant_role_ids:[]},
  access:{blocked_channels:[],allowed_channels:[]},context:{max_messages:12},retention:{conversation_days:7}};
const initial = {settings:{enabled:true,revision:0},control:{config:cfg,revision:0},
  is_guild_owner:true,agent:{loaded:true,models:{groq:"test"},defaults:cfg},channels:
  [{id:one,name:"الإدارة",type:"TextChannel",text_based:true},{id:two,name:"السوالف",type:"TextChannel",text_based:true}],
  roles:[],skills:[],analytics:{budget:{settings:{}},totals:{requests:0,successful:0,failed:0,tokens:0}},
  provider_fallbacks:{groq_primary:true},provider_engine:{},memories:[],operations:[],action_registry:{}};

async function mount(browser,width) {
  const page=await browser.newPage({viewport:{width,height:850},reducedMotion:"reduce"});
  const errors=[];
  page.on("pageerror",e=>errors.push(String(e)));
  page.on("dialog",d=>d.accept());
  await page.route("http://social.test/**",async route=>{
    const url=new URL(route.request().url());
    if(url.pathname==="/")return route.fulfill({contentType:"text/html",body:`<!doctype html><meta charset="utf-8"><html dir="rtl"><body style="background:#090909;color:#fff;font-family:Arial;margin:10px"><main id="host"></main></body></html>`});
    if(url.pathname==="/static/aiges-emblem-v1.png")return route.fulfill({contentType:"image/png",path:path.join(root,"aiges-emblem-v1.png")});
    return route.abort();
  });
  await page.goto("http://social.test/");
  await page.addStyleTag({path:path.join(root,"p1-agent.css")});
  await page.addScriptTag({path:path.join(root,"p1-agent.js")});
  await page.evaluate(initial=>{
    let server=structuredClone(initial);window.requests=[];
    const request=async(method,url,payload)=>{
      requests.push({method,url,payload:structuredClone(payload)});
      let data;
      if(url.endsWith("/control")) {
        if(method==="POST"){server.control={revision:server.control.revision+1,config:structuredClone(payload.config)};data={ok:true,control:server.control};}
        else data=server;
      } else if(url.endsWith("/agent/social")) {
        if(payload.action==="preview")data={message:"أهلًا بك، بخير.",latency_ms:120};
        else if(payload.action==="stats")data={metrics:{seen:12,replied:8,skipped:3,errors:1,active:0,avg_ms:250,metered:8,tokens:600,requests:9},memory:{turns:10,members:3,own_turns:1}};
        else if(payload.action==="memory")data={turns:[{role:"user",content:"سالفتي السابقة"}],message:"محادثات حسابك"};
        else if(payload.action==="forget")data={turns:[],message:"تم حذف سياق سوالفك"};
      }
      if(!data)throw Error("Unexpected API "+url);
      return {ok:true,json:async()=>structuredClone(data)};
    };
    window.disposeSocial=window.PrimeP1Agent.mount(document.querySelector("#host"),{guildId:"1",request,
      toast:()=>{},guardNavigation:()=>{}});
  },initial);
  await page.getByRole("button",{name:"AIGES SOCIAL",exact:true}).click();
  await page.locator(".social-hero img").waitFor();
  await page.locator(".social-hero img").evaluate(img=>img.decode());
  const check=async()=>{
    const size=await page.evaluate(()=>({scroll:document.documentElement.scrollWidth,width:document.documentElement.clientWidth}));
    assert.ok(size.scroll<=size.width+1,`overflow at ${width}: ${size.scroll} > ${size.width}`);
  };
  await check();
  await page.getByRole("button",{name:"الشخصية",exact:true}).click();
  await page.locator('[data-control-path="social.style"]').selectOption("formal");
  await page.locator('[data-control-path="social.length"]').fill("20");
  assert.equal(await page.locator(".social-value").first().textContent(),"20%");
  await check();
  await page.getByRole("button",{name:"مختبر SOCIAL",exact:true}).click();
  await page.getByRole("button",{name:"توليد رد حقيقي"}).click();
  await page.getByText("أهلًا بك، بخير.",{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>requests.find(r=>r.payload?.action==="preview").payload.style.style),"formal");
  await page.locator('[data-action="save-control"]').click();
  await page.getByText("AIGES SOCIAL",{exact:true}).first().waitFor();
  assert.equal(await page.evaluate(()=>requests.find(r=>r.method==="POST"&&r.url.endsWith("/control")).payload.config.social.length),20);
  await page.getByRole("button",{name:"سلوك التفاعل",exact:true}).click();
  await page.locator('[data-control-path="social.attention"]').waitFor();
  await check();
  await page.getByRole("button",{name:"النشاط",exact:true}).click();
  await page.getByText("رموز أبلغ عنها المزوّد",{exact:true}).waitFor();
  await check();
  await page.getByRole("button",{name:"الذاكرة",exact:true}).click();
  await page.getByRole("button",{name:"عرض سوالفي المحفوظة"}).click();
  await page.getByText("سالفتي السابقة",{exact:true}).waitFor();
  await page.getByRole("button",{name:"حذف سياق سوالفي في القناة"}).click();
  await page.getByText("تم حذف سياق سوالفك",{exact:true}).waitFor();
  await check();
  assert.deepEqual(errors,[]);
  await page.evaluate(()=>window.disposeSocial());
  await page.close();
}

async function verify(browser) {
  for(const width of [1280,390,320])await mount(browser,width);
  console.log("AIGES SOCIAL desktop/mobile passed");
}
module.exports={verify};
if(require.main===module)(async()=>{
  const browser=await chromium.launch({headless:true,args:["--no-sandbox","--disable-dev-shm-usage"],
    ...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{})});
  try {await verify(browser);}
  finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});

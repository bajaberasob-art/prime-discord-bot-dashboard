const assert = require("node:assert/strict");
const path = require("node:path");

exports.verify = async (browser, cssPaths) => {
  for (const width of [390, 1280]) {
    const page = await browser.newPage({viewport:{width, height:844}});
    page.setDefaultTimeout(6000);
    try {
      await page.setContent('<!doctype html><html dir="rtl" lang="ar"><body><main class="economy-view"></main></body></html>');
      for(const file of cssPaths) await page.addStyleTag({path:file});
      await page.addScriptTag({path:path.join(__dirname,"../dashboard/activity.js")});
      await page.evaluate(()=>{
        const config = {enabled:false, cap:2000, mute:true, deaf:true, start:0, hours:0, factor:200,
          ignored:[], bypass:[], include:[], exclude:[], boost:{}, rules:{}, routes:{}, ttl:5, mode:"guide",hint:"{member} {channel}"};
        for(const [k,target] of Object.entries({text:120,voice:300,streak:7,level:1,messages:50,minutes:30,peers:5,complete:1}))
          config.rules[k]={on:true,target,low:5,high:5};
        for(const k of ["profile","top","wallet","bank","shop"])config.routes[k]=[];
        const data={config,revision:0,paid:0,members:0,spent:0,roles:{"44":"VIP"},texts:{"55":"الأوامر"},channels:{"55":"الأوامر","56":"صوت"}};
        document.querySelector("main").append(window.aigonActivity({
          guild:{id:"123"},api:async()=>Response.json(data),
          writeApi:async(url,body)=>{window.saved=body;return Response.json({...data,...body,revision:1});}
        }));
      });
      await page.locator("summary").first().click();
      await page.locator(".ac-list input").first().check();
      await page.locator(".ac-check").filter({hasText:"تفعيل صرف"}).click();
      await page.getByLabel("قناة جميع أوامر الأعضاء").selectOption("55");
      assert.equal(await page.locator(".ac-split").isVisible(),false);
      await page.locator(".ac-save").click();
      await page.getByText("تم الحفظ").waitFor();
      assert.equal(await page.getByLabel("قناة جميع أوامر الأعضاء").inputValue(),"55");
      assert.equal(await page.evaluate(()=>saved.config.command_channel),"55");
      const state=await page.evaluate(()=>({route:saved.config.routes.profile, active:saved.config.enabled,
        overflow:document.documentElement.scrollWidth>innerWidth+1}));
      assert.deepEqual(state,{route:["55"],active:true,overflow:false});
      console.log("PASS activity controls", width);
    } finally {
      await page.close();
    }
  }
};

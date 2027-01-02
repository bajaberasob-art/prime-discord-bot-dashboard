// Real Chromium geometry checks for the shared shell, not a live Discord integration test.
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {chromium}=require("playwright");
const root=path.join(__dirname,"../dashboard");
const html=fs.readFileSync(path.join(root,"index.html"),"utf8");
const cssPaths=[...html.matchAll(/href="static\/([^"?]+\.css)\?[^"]+"/g)].map(m=>{
  const file=path.join(root,m[1]);
  return fs.existsSync(file)?file:path.join(root,"static",m[1]);
});
const source=fs.readFileSync(path.join(root,"app.js"),"utf8");
const labelBlock=source.split("const viewLabels = {")[1].split("\n  };")[0];
const labels=Object.fromEntries([...labelBlock.matchAll(/^    (\w+): \{ label: "([^"]+)"/gm)].map(m=>[m[1],m[2]]));
const expectedViews = [
  "overview", "studio", "controlCenter", "reputation", "tickets", "subscriptions",
  "clan", "broadcast", "dmBroadcast", "announcements", "interactiveInfo", "tempVoice",
  "commands", "onboarding", "security", "moderation", "analytics", "leveling", "economy",
  "community", "applications", "ai", "appearance", "settings", "backup", "system",
];
assert.deepEqual(Object.keys(labels).sort(), expectedViews.sort(), "dashboard navigation views");
assert.ok(labels.ai, "P1 Agent is available in the dashboard");
assert.ok(!Object.hasOwn(labels, "talk"), "the retired Talk page has no separate navigation entry");
const esc=s=>String(s).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll('"',"&quot;");
const button=(key,active=false)=>'<button class="nav-item sidebar-item nav-link '+(active?'active':'')+'" data-nav-view="'+key+'"><span class="nav-icon">○</span><span class="nav-copy"><b>'+esc(labels[key])+'</b><small>Service</small></span></button>';
const groups=Object.entries(labels).map(([k,v])=>'<details class="pc3-nav-group" open><summary><span class="nav-icon">○</span><span class="pc31-group-label">'+esc(v)+'</span><span class="pc31-group-count">1</span><span class="pc3-chevron">⌄</span></summary><div class="pc3-nav-group-items">'+button(k)+'</div></details>').join("");
const doc='<!doctype html><html lang="ar" dir="rtl"><head><meta name="viewport" content="width=device-width,initial-scale=1"></head><body><div id="app" class="app pc3-shell"><header class="topbar"><div class="topbar-inner">PRIME CONTROL</div></header><div class="workspace-layout"><aside class="workspace-nav"><div class="workspace-nav-head"><div class="pc31-nav-brand"><span class="nav-icon">P</span><div class="pc31-brand-copy"><strong>PRIME CONTROL</strong><small>مركز القيادة · 3.1</small></div><button class="pc3-tool-button pc31-rail-toggle">⇔</button><button class="pc3-tool-button pc31-drawer-close">×</button></div></div><nav class="nav-list">'+groups+'</nav><div class="workspace-nav-foot">متصل</div></aside><main id="main" class="page"><div class="pc3-workspace-toolbar"><div class="pc3-breadcrumb"><strong>مركز الخدمات والإعدادات</strong></div><div class="pc3-workspace-actions"><button class="pc3-tool-button">بحث الأقسام</button><button class="pc3-tool-button">تثبيت</button><details class="pc31-action-menu"><summary class="pc3-tool-button">أدوات إضافية</summary><div class="pc31-action-list"><button class="pc3-tool-button">مراجعة التعديلات</button></div></details><button class="pc3-tool-button">تركيز</button></div></div><section class="card"><div class="card-head"><h2>إعدادات الخدمة</h2></div><div class="fields"><label class="field">اسم الإعداد<input value="PRIME"></label></div><div style="height:600px"></div></section></main></div><button class="drawer-scrim"></button><div class="mobile-nav-wrap"><div class="mobile-more-menu" hidden><div class="pc31-more-heading"><strong>الأقسام والخدمات</strong></div>'+groups+'</div><nav class="mobile-nav">'+button("overview",true)+button("interactiveInfo")+button("commands")+'<button class="nav-item"><span class="nav-icon">•••</span><span class="nav-copy"><b>المزيد</b></span></button></nav></div></div><div class="dock pc3-save-dock show" aria-busy="false"><div class="dock-text">لديك تعديلات غير محفوظة</div><button class="btn primary">حفظ التغييرات</button><button class="btn cancel">إلغاء</button></div></body></html>';
(async()=>{
  const browser=await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH});
  try {
    const page=await browser.newPage({reducedMotion:"reduce"});
    await page.setViewportSize({width:390,height:844});
    await page.setContent(doc);
    for(const file of cssPaths) await page.addStyleTag({content:fs.readFileSync(file,"utf8")});
    const measure=()=>page.evaluate(()=>{
      for(const [selector,key] of [[".mobile-nav-wrap","--pc3-mobile-nav-height"],[".pc3-save-dock","--pc3-save-dock-height"]]){
        const h=Math.ceil(document.querySelector(selector).getBoundingClientRect().height);
        if(h)document.body.style.setProperty(key,h+"px");else document.body.style.removeProperty(key);
      }
    });
    const geometry=selector=>page.locator(selector).first().boundingBox();
    const inWidth=(rect,w)=>rect && rect.x>=-1 && rect.x+rect.width<=w+1;
    for(const [width,height] of [[320,568],[360,800],[390,844],[430,932],[600,900],[720,950],[667,375],[768,1024],[1024,768],[1440,900]]){
      await page.setViewportSize({width,height});
      await measure();
      const main=await geometry("#main"), dock=await geometry(".pc3-save-dock");
      assert.ok(inWidth(main,width),"main bounds "+width);
      assert.ok(inWidth(dock,width),"save bounds "+width);
      if(width<=720){
        const nav=await geometry(".mobile-nav-wrap");
        assert.ok(inWidth(nav,width),"navigation bounds "+width);
        assert.ok(dock.y+dock.height<=nav.y-3,"save overlap "+width);
        assert.ok(dock.y>=0,"save outside viewport "+width);
        const save=await geometry(".dock .primary");
        assert.ok(save.height>=44,"save target "+width);
        await page.locator(".mobile-more-menu").evaluate(n=>n.hidden=false);
        assert.equal(await page.locator(".pc3-save-dock").evaluate(n=>getComputedStyle(n).visibility),"hidden");
        await page.locator(".mobile-more-menu").evaluate(n=>n.hidden=true);
        await page.evaluate(()=>{document.body.classList.add("drawer-visible");document.querySelector(".workspace-nav").classList.add("drawer-open");});
        const drawer=await geometry(".workspace-nav");
        assert.ok(inWidth(drawer,width),"drawer bounds "+width);
        assert.ok(drawer.y>=0 && drawer.y+drawer.height<=height+1,"drawer height "+width);
        const columns=await page.locator(".workspace-nav .nav-list").evaluate(n=>getComputedStyle(n).gridTemplateColumns);
        assert.equal(columns.trim().split(/\s+/).length,1,"one column "+width);
        await page.evaluate(()=>{document.body.classList.remove("drawer-visible");document.querySelector(".workspace-nav").classList.remove("drawer-open");});
      }else{
        await page.locator("#app").evaluate(n=>n.classList.add("pc31-rail"));
        assert.ok((await geometry(".workspace-nav")).width<=70,"collapsed rail "+width);
        await page.locator("#app").evaluate(n=>n.classList.remove("pc31-rail"));
      }
      console.log("PASS browser shell "+width+"×"+height);
    }
    await page.setViewportSize({width:390,height:844});
    await page.evaluate(()=>{document.documentElement.classList.add("dashboard-theme-enabled");document.documentElement.style.setProperty("--surface","#f6f7fa");document.documentElement.style.setProperty("--text","#172033");document.documentElement.style.setProperty("--blue","#2855a0");});
    await measure();
    assert.ok((await geometry(".pc3-save-dock")).y+(await geometry(".pc3-save-dock")).height< (await geometry(".mobile-nav-wrap")).y);
    console.log("PASS light theme shell geometry");
    await require("./aiges_social_browser.cjs").verify(browser);
    await require("./folio_browser.cjs").verify(browser);
    await require("./activity_browser.cjs").verify(browser, cssPaths);
    require("./community_studio_browser.cjs");
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

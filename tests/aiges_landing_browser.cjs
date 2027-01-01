/* Exercise the real public landing assets in Chromium with synthetic status data.
 * No Discord credentials, network dependencies or production writes are used.
 */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");
const { chromium } = require("playwright");

const root = path.resolve(__dirname,"..","dashboard");
const publicFiles = {
  "/": ["login.html","text/html; charset=utf-8"],
  "/dashboard": ["login.html","text/html; charset=utf-8"],
  "/static/landing.css": ["landing.css","text/css"],
  "/static/login.js": ["login.js","application/javascript"],
  "/static/experience.css": ["experience.css","text/css"],
  "/static/experience.js": ["experience.js","application/javascript"],
  "/static/aiges-emblem-v1.png": ["aiges-emblem-v1.png","image/png"],
  "/static/aiges-favicon-v1.png": ["aiges-favicon-v1.png","image/png"],
  "/icon-192.png": ["aiges-favicon-v1.png","image/png"],
  "/static/plex-ar-400.woff2": ["plex-ar-400.woff2","font/woff2"],
  "/static/plex-ar-600.woff2": ["plex-ar-600.woff2","font/woff2"],
  "/static/plex-ar-700.woff2": ["plex-ar-700.woff2","font/woff2"],
  "/favicon.ico":["favicon.ico","image/x-icon"]
};
const scenes = ["welcome","security","tickets","levels","economy","voice","applications","announcements"];
for (const file of ["aiges-a1-hero-v1.webp","aiges-a1-hero-v2.webp","aiges-portal-v1.webp",...scenes.map(scene=>`aiges-scene-${scene}-v1.webp`)]) publicFiles["/static/"+file] = [file,"image/webp"];
let statusCalls = 0, failStatus = false;
const server = http.createServer((req,res) => {
  const name = new URL(req.url,"http://localhost").pathname;
  if (name === "/api/login/status") {
    statusCalls++;
    if (failStatus) {res.writeHead(503).end();return;}
    res.writeHead(200,{"Content-Type":"application/json"});
    res.end(JSON.stringify({connected:true,database:true,guilds:7,members:284,uptime:125}));return;
  }
  if (!Object.hasOwn(publicFiles,name)){res.writeHead(404).end();return;}
  const [file,type]=publicFiles[name];
  res.writeHead(200,{"Content-Type":type, "Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; connect-src 'self';"});
  res.end(fs.readFileSync(path.join(root,file)));
});

async function noOverflow(page, note) {
  const bounds = await page.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
    missing: [...document.querySelectorAll("a[href^='#']")].map(a=>a.hash).filter(hash=>hash && !document.querySelector(hash))
  }));
  assert.ok(bounds.scroll <= bounds.width + 1,`${note}: horizontal overflow ${bounds.scroll} > ${bounds.width}`);
  assert.deepEqual(bounds.missing, [], `${note}: missing anchor targets`);
}

async function prepareScreenshots(page) {
  // Load all lazy art for a full-page review without changing production loading.
  await page.evaluate(async () => {
    const images = [...document.images];
    for (const img of images) img.loading = "eager";
    await Promise.all(images.map(img=>img.decode()));
  });
}
async function verifyEntrance(browser,url) {
  const output = process.env.LANDING_SCREENSHOTS;
  const context = await browser.newContext({
    viewport:{width:1440,height:900},
    ...(output ? {recordVideo:{dir:output,size:{width:1280,height:800}}} : {})
  });
  const intro = await context.newPage();
  const errors = [];
  intro.on("pageerror",error=>errors.push(String(error)));
  await intro.goto(url,{waitUntil:"domcontentloaded"});
  await intro.locator("#aiges-intro").waitFor({state:"visible"});
  assert.equal(await intro.locator("#intro-title").textContent(),"أهلًا بك في إيجوس");
  assert.equal(await intro.locator("#aiges-intro").evaluate(dialog=>dialog.matches(":modal")),true);
  await intro.waitForTimeout(1800);
  if(output) await intro.screenshot({path:output+"/intro-desktop.png"});
  await intro.locator("#aiges-intro").waitFor({state:"hidden"});
  assert.equal(await intro.locator("body").evaluate(body=>body.classList.contains("intro-open")),false);
  assert.equal(await intro.locator("#main").evaluate(el=>getComputedStyle(el).outlineStyle),"none");
  assert.equal(await intro.evaluate(()=>sessionStorage.getItem("aiges-intro-v1")),"seen");
  await intro.waitForTimeout(850);
  // A reload in this same tab must not force the visitor to watch the intro again.
  const video=intro.video();
  await context.close();
  if(output && video) {
    const videoPath=await video.path();
    fs.renameSync(videoPath,path.join(output,"aiges-intro-desktop.webm"));
  }
  assert.deepEqual(errors,[]);
  const page = await browser.newPage({viewport:{width:1280,height:800}});
  await page.goto(url);
  await page.locator("#intro-skip").click();
  await page.locator("#aiges-intro").waitFor({state:"hidden"});
  await page.reload();
  assert.equal(await page.locator("#aiges-intro").isHidden(),true,"Do not repeat the intro on reload");
  await page.close();
}
async function run() {
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const url = "http://127.0.0.1:" + server.address().port;
  const browser = await chromium.launch({
    headless:true, ...(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {}),
    args:["--no-sandbox","--disable-dev-shm-usage"]
  });
  try {
    await verifyEntrance(browser,url);
    const page = await browser.newPage({viewport:{width:1440,height:900}});
    const errors = [];
    page.on("pageerror",error=>errors.push(String(error)));
    const before = statusCalls;
    await page.goto(url);
    await page.locator("#intro-skip").click();
    await page.locator("#aiges-intro").waitFor({state:"hidden"});
    await page.waitForFunction(()=>document.querySelector("#guilds").textContent==="7");
    await page.evaluate(()=>document.fonts.ready);
    assert.equal(await page.locator("html").getAttribute("dir"),"rtl");
    assert.equal(await page.locator("#members").textContent(),"284");
    assert.equal(await page.locator("#connection").getAttribute("data-ok"),"true");
    assert.equal(await page.locator("a[href='./login']").count() >= 2,true);
    assert.equal(await page.locator("a[href='./invite']").count() >= 2,true);
    assert.equal(await page.locator(".feature-grid article").count(),8);
    assert.equal(await page.locator("[data-demo]").count(),9);
    assert.equal(await page.locator(".scene-image img[loading=lazy]").count(),8);
    await prepareScreenshots(page);
    assert.equal(await page.locator(".hero-art").evaluate(img=>img.naturalWidth),1672);
    assert.equal(await page.locator(".scene-image img").evaluateAll(images=>images.every(img=>img.naturalWidth===506)),true);
    await noOverflow(page,"Arabic desktop");
    if (process.env.LANDING_SCREENSHOTS) {
      await page.waitForTimeout(850);
      await page.screenshot({path:process.env.LANDING_SCREENSHOTS+"/landing-desktop.png",fullPage:true});
    }
    assert.equal(await page.locator("[data-scene]").count(),8);
    await page.locator("#mission-next").click();
    assert.equal(await page.locator("#mission-title").textContent(),"الحماية");
    assert.match(await page.locator("#mission-image").getAttribute("src"),/security/);
    await page.locator("#mission-prev").click();
    assert.equal(await page.locator("#mission-title").textContent(),"الترحيب");
    await page.locator("[data-scene=tickets]").click();
    assert.equal(await page.locator("[data-scene=tickets]").getAttribute("aria-pressed"),"true");
    assert.equal(await page.locator("#mission-title").textContent(),"التذاكر");
    if(process.env.LANDING_SCREENSHOTS) {
      await page.locator("#mission-stage").screenshot({path:process.env.LANDING_SCREENSHOTS+"/mission-tickets.png",animations:"disabled"});
    }
    await page.locator("#mission-try").click();
    assert.equal(await page.locator("button[data-demo=tickets]").getAttribute("aria-pressed"),"true");
    await page.locator("button[data-demo=welcome]").click();
    await page.locator("#motion-toggle").click();
    assert.equal(await page.locator("html").evaluate(el=>el.classList.contains("motion-off")),true);
    await page.locator("#intro-replay").click();
    await page.locator("#aiges-intro").waitFor({state:"visible"});
    await page.keyboard.press("Escape");
    await page.locator("#aiges-intro").waitFor({state:"hidden"});
    assert.equal(await page.locator("#intro-replay").evaluate(el=>document.activeElement===el),true);
    await page.locator("#welcome-message").fill("أهلًا {الاسم} في {السيرفر} <b>test</b>");
    assert.equal(await page.locator("#demo-result-text").textContent(),"أهلًا سارة في AIGES <b>test</b>");
    assert.equal(await page.locator("#demo-result-text b").count(),0);
    await page.locator("[data-welcome-color=silver]").click();
    assert.equal(await page.locator("#demo-card").getAttribute("data-color"),"silver");
    await page.locator("[data-welcome-mode=text]").click();
    assert.equal(await page.locator("#welcome-preview-art").isHidden(),true);
    await page.locator("#welcome-save").click();
    await page.locator("#welcome-message").fill("changed");
    await page.locator("#welcome-undo").click();
    assert.equal(await page.locator("#welcome-message").inputValue(),"أهلًا {الاسم} في {السيرفر} <b>test</b>");
    await page.locator("#demo-action").click();
    assert.equal(await page.locator("#demo-setting-value").textContent(),"متوقفة");
    await page.locator("#demo-reset").click();
    assert.equal(await page.locator("#demo-setting-value").textContent(),"مفعّلة");
    await page.locator("button[data-demo=tickets]").click();
    await page.locator("#demo-action").click();
    assert.equal(await page.locator("#demo-setting-value").textContent(),"مفتوحة");
    await page.locator("#demo-action").click();
    assert.equal(await page.locator("#demo-setting-value").textContent(),"مستلمة");
    await page.locator("#demo-action").click();
    assert.equal(await page.locator("#demo-setting-value").textContent(),"مغلقة");
    await page.locator("button[data-demo=security]").click();
    await page.locator("#demo-action").click();
    assert.equal(await page.locator("#demo-setting-value").textContent(),"تم الرصد");
    await page.locator("button[data-demo=levels]").click();
    for(let i=0;i<4;i++)await page.locator("#demo-action").click();
    assert.equal(await page.locator("#demo-setting-value").textContent(),"100 / 100 XP");
    assert.equal(await page.locator("#demo-action").isDisabled(),true);
    await page.locator("#demo-reset").click();
    assert.equal(await page.locator("#demo-setting-value").textContent(),"40 / 100 XP");
    for(const [name,states] of [
      ["economy",["1,000","1,250"]],
      ["voice",["مفتوح","مقفل","مغلق"]],
      ["applications",["قيد المراجعة","تمت المراجعة","مقبول"]],
      ["announcements",["معاينة","تمت المحاكاة"]]
    ]) {
      await page.locator(`[data-demo-link=${name}]`).click();
      assert.equal(await page.locator("#welcome-editor").isHidden(),true);
      for(const state of states) {
        await page.locator("#demo-action").click();
        assert.equal(await page.locator("#demo-setting-value").textContent(),state);
      }
    }
    await page.locator("[data-story='2']").click();
    assert.match(await page.locator("#story-user").textContent(),/أنشئ قناة/);
    assert.equal(await page.locator("[data-story='2']").getAttribute("aria-pressed"),"true");
    await page.locator("button[data-demo=ai]").click();
    await page.locator("#demo-action").click();
    assert.match(await page.locator("#demo-result-title").textContent(),/الطلب مفهوم/);
    await page.locator("#language").click();
    assert.equal(await page.locator("html").getAttribute("dir"),"ltr");
    assert.equal(await page.locator("html").getAttribute("lang"),"en");
    assert.match(page.url(),/lang=en/);
    assert.equal(await page.locator("#demo-result-title").textContent(),"Request understood");
    assert.equal(await page.locator("#story-user").textContent(),"A1, create an announcements channel.");
    assert.equal(await page.locator("#mission-title").textContent(),"Tickets");
    assert.equal(await page.locator("#motion-label").textContent(),"Enable motion");
    assert.equal(await page.locator("#connection").textContent(),"Bot connected");
    assert.ok(await page.getByText("Your server. Your rules.",{exact:true}).isVisible());
    await page.locator(".faq-grid summary").first().click();
    assert.equal(await page.locator(".faq-grid details").first().getAttribute("open"),"");
    await noOverflow(page,"English desktop");
    assert.equal(statusCalls,before+1,"client-side demo and translation must not call APIs");
    assert.deepEqual(errors,[]);
    await page.close();

    for (const size of [{width:390,height:844},{width:320,height:740},{width:768,height:1024}]) {
      const mobile=await browser.newPage({viewport:size,deviceScaleFactor:1,isMobile:true,hasTouch:true});
      await mobile.goto(url);
      await mobile.locator("#aiges-intro").waitFor({state:"visible"});
      if (size.width===390 && process.env.LANDING_SCREENSHOTS) {
        await mobile.waitForTimeout(1600);
        await mobile.screenshot({path:process.env.LANDING_SCREENSHOTS+"/intro-mobile.png"});
      }
      await mobile.locator("#intro-skip").click();
      await mobile.locator("#aiges-intro").waitFor({state:"hidden"});
      await mobile.waitForFunction(()=>document.querySelector("#guilds").textContent==="7");
      await mobile.evaluate(()=>document.fonts.ready);
      await noOverflow(mobile,`Arabic ${size.width}`);
      if (size.width <= 640) {
        const allVisible = await mobile.locator(".demo-sidebar").evaluate(sidebar=>{
          const bounds = sidebar.getBoundingClientRect();
          return [...sidebar.querySelectorAll("button")].every(button=>{
            const rect=button.getBoundingClientRect();
            return rect.left>=bounds.left-1 && rect.right<=bounds.right+1 && rect.height>=44;
          });
        });
        assert.equal(allVisible,true,"All nine demo choices must fit without horizontal scrolling");
      }
      if (size.width===390 && process.env.LANDING_SCREENSHOTS) {
        await prepareScreenshots(mobile);
        await mobile.waitForTimeout(850);
        await mobile.screenshot({path:process.env.LANDING_SCREENSHOTS+"/landing-mobile.png",fullPage:true});
      }
      await mobile.locator("[data-scene=voice]").click();
      assert.equal(await mobile.locator("#mission-title").textContent(),"الرومات الصوتية");
      await mobile.locator("#mission-try").click();
      assert.equal(await mobile.locator("button[data-demo=voice]").getAttribute("aria-pressed"),"true");
      await mobile.locator("button[data-demo=levels]").click();
      await mobile.locator("#demo-action").click();
      assert.equal(await mobile.locator("#demo-setting-value").textContent(),"55 / 100 XP");
      await mobile.locator("#language").click();
      await noOverflow(mobile,`English ${size.width}`);
      await mobile.close();
    }
    const reduced = await browser.newPage({reducedMotion:"reduce"});
    await reduced.goto(url);
    assert.equal(await reduced.locator("#aiges-intro").isHidden(),true);
    assert.equal(await reduced.locator("#motion-toggle").isDisabled(),true);
    assert.equal(await reduced.locator("html").evaluate(el=>el.classList.contains("motion-off")),true);
    await reduced.close();
    const deep = await browser.newPage();
    await deep.goto(url+"/?lang=en#demo");
    assert.equal(await deep.locator("#aiges-intro").isHidden(),true);
    await deep.close();
    const plain = await browser.newPage({javaScriptEnabled:false});
    await plain.goto(url);
    assert.equal(await plain.locator("#aiges-intro").isHidden(),true);
    assert.equal(await plain.locator("a[href='./login']").first().isVisible(),true);
    assert.equal(await plain.locator("#mission-stage").isHidden(),true);
    await plain.close();
    failStatus=true;
    const offline=await browser.newPage();
    await offline.goto(url+"/?lang=en");
    await offline.waitForFunction(()=>document.querySelector("#connection").textContent==="Connection unknown");
    assert.equal(await offline.locator("#guilds").textContent(),"—");
    assert.equal(await offline.locator("#members").textContent(),"—");
    assert.equal(await offline.locator("html").getAttribute("dir"),"ltr");
    await offline.close();
    console.log("AIGES landing page: cinematic entry, replay/skip, motion settings, chapter selection, responsive layout, bilingual nine demos, public status and offline fallback passed.");
  } finally {await browser.close(); await new Promise(resolve=>server.close(resolve));}
}
run().catch(error=>{console.error(error);server.close();process.exitCode=1;});

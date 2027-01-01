/* AIGES public cinematic experience. No new network APIs or real server writes. */
(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const root = document.documentElement;
  const intro = byId("aiges-intro");
  const hero = byId("hero-world");
  const motion = byId("motion-toggle");
  const stage = byId("mission-stage");
  if (!intro || !hero || !motion || !stage) return;

  const storage = {
    get(key) { try { return sessionStorage.getItem(key); } catch { return null; } },
    set(key, value) { try { sessionStorage.setItem(key, value); } catch { /* private browsing */ } }
  };
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  const pointer = window.matchMedia("(hover: hover) and (pointer: fine)");
  let motionPaused = storage.get("aiges-motion-v1") === "off";
  const still = () => reduced.matches || motionPaused;
  const isEnglish = () => root.lang === "en";
  const put = (id, value) => { byId(id).textContent = value; };
  const tr = (ar,en) => isEnglish() ? en : ar;
  const introDuration = 3400;
  let enterTimer = 0, exitTimer = 0, introOrigin = null;
  let firstVisit = storage.get("aiges-intro-v1") !== "seen" && !location.hash;
  let introRunning = false, heroVisible = true, raf = 0, lastFrame = 0;
  function updateMotion() {
    root.classList.toggle("motion-off",still());
    motion.setAttribute("aria-pressed",String(still()));
    motion.disabled = reduced.matches;
    put("motion-label", reduced.matches ? tr("الحركة مخفّضة بالنظام","System reduced motion") :
      still() ? tr("تشغيل الحركة","Enable motion") : tr("إيقاف الحركة","Pause motion"));
    if (still()) {
      hero.style.setProperty("--hero-x","0px");
      hero.style.setProperty("--hero-y","0px");
      stopParticles();
    } else scheduleParticles();
  }

  function closeIntro(immediate = false) {
    if (!intro.open) return;
    if (intro.dataset.stage === "leaving" && !immediate) return;
    clearTimeout(enterTimer); clearTimeout(exitTimer);
    introRunning = false;
    const complete = () => {
      if (intro.open) intro.close();
      document.body.classList.remove("intro-open");
      intro.removeAttribute("data-stage");
      // Replay returns keyboard focus to its trigger; automatic entry returns to main.
      const focus = introOrigin && introOrigin.isConnected ? introOrigin : byId("main");
      introOrigin = null;
      focus.focus({preventScroll:true});
      scheduleParticles();
    };
    if (immediate || still()) complete();
    else {
      intro.dataset.stage = "leaving";
      exitTimer = setTimeout(complete,560);
    }
  }
  function playIntro(replay = false) {
    if (intro.open || typeof intro.showModal !== "function") return;
    if (!replay && (still() || !firstVisit)) return;
    firstVisit = false;
    storage.set("aiges-intro-v1","seen");
    introOrigin = replay ? byId("intro-replay") : null;
    intro.dataset.stage = "playing";
    try { intro.showModal(); } catch { intro.removeAttribute("data-stage"); return; }
    document.body.classList.add("intro-open");
    introRunning = true;
    // A static preview is available when the visitor deliberately replays with reduced motion.
    byId("intro-skip").focus({preventScroll:true});
    if (!still()) {
      resizeCanvas(introField);
      scheduleParticles();
    }
    enterTimer = setTimeout(() => closeIntro(),introDuration);
  }
  byId("intro-skip").addEventListener("click",() => closeIntro(true));
  byId("intro-enter").addEventListener("click",() => closeIntro());
  byId("intro-replay").addEventListener("click",() => playIntro(true));
  intro.addEventListener("cancel",event => {event.preventDefault();closeIntro(true);});
  intro.addEventListener("close",() => {
    clearTimeout(enterTimer); clearTimeout(exitTimer);
    introRunning = false; document.body.classList.remove("intro-open");
  });
  motion.addEventListener("click",() => {
    if (reduced.matches) return;
    motionPaused = !motionPaused;
    storage.set("aiges-motion-v1",motionPaused ? "off" : "on");
    updateMotion();
  });
  reduced.addEventListener("change",() => {
    updateMotion();
    if (intro.open && reduced.matches) closeIntro(true);
  });

  // Gold embers in separate canvas layers; all drawing stops while offscreen/hidden.
  // No WebGL or dependency on an external animation service.
  function createField(canvas,count) {
    let ctx = null;
    try { ctx = canvas.getContext("2d",{alpha:true}); } catch { /* canvas unavailable */ }
    const particles = Array.from({length:count},() => ({
      x:Math.random(), y:Math.random(), speed: .012 + Math.random()*.045,
      size:.35+Math.random()*1.7, phase:Math.random()*Math.PI*2, alpha:.25+Math.random()*.6
    }));
    return {canvas,ctx,particles,w:0,h:0,dpr:1};
  }
  const introField = createField(byId("intro-particles"),115);
  const heroField = createField(byId("hero-particles"),74);
  function resizeCanvas(field) {
    if (!field.ctx) return;
    const bounds = field.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1,2);
    const width = Math.floor(bounds.width), height = Math.floor(bounds.height);
    if (!width || !height) return;
    if (width === field.w && height === field.h && dpr === field.dpr) return;
    field.w = width;field.h = height;field.dpr = dpr;
    field.canvas.width = Math.round(width*dpr);
    field.canvas.height = Math.round(height*dpr);
    field.ctx.setTransform(dpr,0,0,dpr,0,0);
  }
  function drawField(field,dt,now) {
    if (!field.ctx || !field.w || !field.h) return;
    const {ctx,w,h,particles} = field;
    ctx.clearRect(0,0,w,h);
    for (const p of particles) {
      p.y -= p.speed * dt;
      p.x += Math.sin(now*.00022 + p.phase)*dt*.009;
      if(p.y < -.025) {p.y = 1.025; p.x = Math.random();}
      if(p.x < -.025) p.x = 1.025;
      if(p.x > 1.025) p.x = -.025;
      const alpha = p.alpha*(.5+.5*Math.sin(now*.0011+p.phase)**2);
      const x = p.x*w, y = p.y*h;
      ctx.globalAlpha = alpha*.2;
      ctx.fillStyle = "#edb04c";
      ctx.beginPath();ctx.arc(x,y,p.size*3.2,0,Math.PI*2);ctx.fill();
      ctx.globalAlpha = alpha;
      ctx.fillStyle = "#ffe7ad";
      ctx.beginPath();ctx.arc(x,y,p.size,0,Math.PI*2);ctx.fill();
    }
    ctx.globalAlpha = 1;
  }
  function scheduleParticles() {
    if (raf || still() || document.hidden || (!introRunning && !heroVisible)) return;
    raf = requestAnimationFrame(frame);
  }
  function stopParticles() {
    if(raf) cancelAnimationFrame(raf);
    raf = 0; lastFrame = 0;
    for (const field of [introField,heroField]) if (field.ctx) field.ctx.clearRect(0,0,field.w,field.h);
  }
  function frame(now) {
    raf = 0;
    if (document.hidden || still() || (!introRunning && !heroVisible)) {
      lastFrame = 0; return;
    }
    const dt = lastFrame ? Math.min((now-lastFrame)/1000,.05) : 0;
    lastFrame = now;
    if (introRunning) drawField(introField,dt,now);
    else if (heroVisible && !intro.open) drawField(heroField,dt,now);
    scheduleParticles();
  }
  let resizeObserver;
  if (typeof ResizeObserver === "function") {
    resizeObserver = new ResizeObserver(() => {resizeCanvas(heroField); if (intro.open) resizeCanvas(introField);});
    resizeObserver.observe(heroField.canvas);
    resizeObserver.observe(introField.canvas);
  }
  window.addEventListener("resize",() => {resizeCanvas(heroField);if(intro.open)resizeCanvas(introField);}, {passive:true});
  resizeCanvas(heroField);
  if (typeof IntersectionObserver === "function") {
    const visible = new IntersectionObserver(entries => {
      heroVisible = entries.some(entry => entry.isIntersecting);
      hero.classList.toggle("hero-offscreen",!heroVisible);
      if (heroVisible) {resizeCanvas(heroField);scheduleParticles();}
      else if (!introRunning) stopParticles();
    }, {threshold:0});
    visible.observe(hero);
  }
  document.addEventListener("visibilitychange",() => {
    if (document.hidden) stopParticles();
    else scheduleParticles();
  });

  // The hero shifts subtly with the pointer without an expensive redraw of the image.
  hero.addEventListener("pointermove", event => {
    if (still() || !pointer.matches || event.pointerType === "touch") return;
    const rect = hero.getBoundingClientRect();
    hero.style.setProperty("--hero-x",((event.clientX-rect.left)/rect.width-.5)*22+"px");
    hero.style.setProperty("--hero-y",((event.clientY-rect.top)/rect.height-.5)*16+"px");
  },{passive:true});
  hero.addEventListener("pointerleave",() => {
    hero.style.setProperty("--hero-x","0px");hero.style.setProperty("--hero-y","0px");
  });

  // The reading indicator measures actual scroll progress and does not simulate loading.
  let scrollQueued = false;
  function updateProgress() {
    scrollQueued = false;
    const end = root.scrollHeight-innerHeight;
    const ratio = end>0 ? Math.max(0,Math.min(1,window.scrollY/end)) : 0;
    root.style.setProperty("--scroll-progress", String(ratio));
  }
  window.addEventListener("scroll",() => {
    if (!scrollQueued) {scrollQueued = true;requestAnimationFrame(updateProgress);}
  },{passive:true});

  // Each chapter is a self-contained, bilingual description of an existing system.
  // All values are illustrative, never live Discord events.
  const chapters = [
    {key:"welcome",ar:["الترحيب","حوّل أول ثانية في مجتمعك إلى تجربة تستحق التذكّر.","ينضم عضو جديد","يُخصص إيجوس رسالة الترحيب","تظهر بطاقة العضو في القناة"],en:["Welcome","Make the first second in your community memorable.","A new member joins","AIGES prepares a personalized message","The welcome card appears in the channel"]},
    {key:"security",ar:["الحماية","خلّ الإدارة تعرف وش يصير في السيرفر من خلال تنبيهات الحماية وإعدادات الإشراف.","يتم رصد نشاط غير طبيعي","يظهر تنبيه للمشرفين","تُراجع الحماية وفق إعدادات السيرفر"],en:["Protection","Keep your team informed through protection alerts and moderation controls.","Unusual activity is detected","A moderator alert appears","Protection follows the server configuration"]},
    {key:"tickets",ar:["التذاكر","دعم منظم بدل ضياع الطلبات داخل المحادثات العامة.","يفتح العضو تذكرة","يستلمها أحد أفراد الطاقم","تنتهي المحادثة وتُغلق التذكرة"],en:["Tickets","Organized support instead of requests lost in public chat.","A member opens a ticket","A staff member claims it","The conversation ends and the ticket closes"]},
    {key:"levels",ar:["المستويات والبروفايل","تكافئ المشاركات المؤهلة وتمنح الأعضاء رحلة تقدم خاصة بهم.","يشارك العضو في المجتمع","تزداد خبرته وفق الإعدادات","يظهر تقدمه داخل البروفايل"],en:["Levels & profiles","Reward eligible participation and give members their own progress journey.","A member participates","XP grows according to settings","Progress appears in the profile"]},
    {key:"economy",ar:["الاقتصاد والمتجر","تجربة عملة افتراضية ومقتنيات تضيف طابعًا مميزًا لكل عضو.","يستعرض العضو رصيده","يختار عنصرًا من المتجر","تضاف المقتنيات إلى حسابه"],en:["Economy & store","Virtual currency and collectibles make each member's experience unique.","A member checks their balance","They select a store item","The item is added to their inventory"]},
    {key:"voice",ar:["الرومات الصوتية","أنشئ مساحة صوتية مؤقتة وامنح صاحبها أدوات التحكم.","ينضم العضو إلى غرفة الإنشاء","تُجهز له غرفة مؤقتة","يختار ضبط إمكانية الدخول"],en:["Temporary voice","Create a temporary voice space with owner controls.","A member joins the creation channel","A temporary room is prepared","The owner controls access"]},
    {key:"applications",ar:["مركز التقديمات","رحلة واضحة من تقديم الطلب إلى مراجعته واتخاذ القرار.","يرسل العضو نموذج تقديم","يراجع الطاقم الإجابات","يُقبل الطلب أو يُرفض"],en:["Applications","A clear journey from submission to review and decision.","A member submits a form","Staff review the answers","The application is approved or declined"]},
    {key:"announcements",ar:["الإعلانات","جهّز إعلانًا واضحًا قبل إرساله إلى المجتمع.","تكتب الإدارة الإعلان","تراجع التنسيق والمعاينة","تؤكد النشر حسب الصلاحيات"],en:["Announcements","Prepare a clear announcement before sending it to your community.","Staff draft an announcement","They review its formatting and preview","Publishing follows authorization"]}
  ];
  const selectors = Array.from(document.querySelectorAll("[data-scene]"));
  let chapter = 0;
  const missionImage = byId("mission-image");
  function renderMission(animate) {
    const current = chapters[chapter], words = isEnglish() ? current.en : current.ar;
    put("mission-title",words[0]);put("mission-description",words[1]);
    for(let i=0;i<3;i++)put("mission-step-"+(i+1),words[i+2]);
    put("mission-count",String(chapter+1).padStart(2,"0")+" / "+String(chapters.length).padStart(2,"0"));
    const path = "./static/aiges-scene-"+current.key+"-v1.webp";
    if (missionImage.getAttribute("src") !== path) missionImage.setAttribute("src",path);
    for(const button of selectors) button.setAttribute("aria-pressed",String(button.dataset.scene===current.key));
    byId("mission-prev").setAttribute("aria-label",tr("النظام السابق","Previous system"));
    byId("mission-next").setAttribute("aria-label",tr("النظام التالي","Next system"));
    if (animate && !still()) {
      const body = byId("mission-body");
      body.classList.remove("scene-change");
      void body.offsetWidth;
      body.classList.add("scene-change");
    }
  }
  function selectChapter(key,scroll=false) {
    const index=chapters.findIndex(item=>item.key===key);
    if(index<0)return;
    chapter=index;renderMission(true);
    if(scroll)stage.scrollIntoView({block:"start",behavior:still()?"instant":"smooth"});
  }
  for(const button of selectors) {
    button.disabled = false;
    button.addEventListener("click",() => selectChapter(button.dataset.scene,true));
  }
  byId("mission-prev").addEventListener("click",() => selectChapter(chapters[(chapter+chapters.length-1)%chapters.length].key));
  byId("mission-next").addEventListener("click",() => selectChapter(chapters[(chapter+1)%chapters.length].key));
  byId("mission-try").addEventListener("click",() => {
    const demo = [...document.querySelectorAll("button[data-demo]")].find(button => button.dataset.demo===chapters[chapter].key);
    if (demo) demo.click();
  });
  for (const jump of document.querySelectorAll("[data-scene-jump]")) jump.addEventListener("click",() => selectChapter(jump.dataset.sceneJump));
  stage.hidden = false;
  byId("experience-actions").hidden = false;
  document.body.classList.add("experience-ready");
  renderMission(false);
  // The existing language toggle drives this layer too, with no copied navigation state.
  new MutationObserver(() => {renderMission(false);updateMotion();}).observe(root,{attributes:true,attributeFilter:["lang"]});
  updateMotion();
  updateProgress();
  playIntro();
})();

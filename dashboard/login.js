(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const set = (id, value) => { const el = byId(id); if (el) el.textContent = value; };
  const bilingual = (ar, en) => [ar, en];
  const choose = pair => pair[lang === "en" ? 1 : 0];
  let lang = "ar";
  const initialTitle = document.title;
  const translatable = Array.from(document.querySelectorAll("[data-en]")).map(el => [el, el.textContent, el.dataset.en]);
  const demos = {
    welcome: {
      kicker: bilingual("نظام الترحيب", "Welcome system"),
      title: bilingual("استقبال مميز لكل عضو", "Give every member a warm welcome"),
      description: bilingual("اختر حالة الترحيب وشاهد نتيجة الرسالة في المثال.", "Toggle the welcome feature and see how the sample message changes."),
      setting: bilingual("رسالة الترحيب", "Welcome message"),
      channel: bilingual("الترحيب", "welcome"),
      states: [
        [bilingual("مفعّلة", "Enabled"), bilingual("إيقاف الترحيب", "Disable welcome"), bilingual("انضمت سارة إلى المجتمع.", "Sara joined the community."), bilingual("أهلًا سارة!", "Welcome, Sara!"), bilingual("نورتِ مجتمعنا، نتمنى لك وقتًا رائعًا معنا.", "We're glad you're here. Enjoy your time with us!"), bilingual("✦ الترحيب مفعّل", "✦ Welcome enabled")],
        [bilingual("متوقفة", "Disabled"), bilingual("تفعيل الترحيب", "Enable welcome"), bilingual("انضمت سارة إلى المجتمع.", "Sara joined the community."), bilingual("لا توجد رسالة تلقائية", "No automatic message"), bilingual("العضو ينضم كالمعتاد، لكن لا تُرسل بطاقة ترحيب.", "The member joins as usual, but no automatic welcome card is sent."), bilingual("التجربة: الترحيب متوقف", "Demo: welcome disabled")]
      ]
    },
    tickets: {
      kicker: bilingual("نظام التذاكر", "Ticket system"), title: bilingual("دعم منظم للأعضاء", "Organized member support"),
      description: bilingual("افتح تذكرة تجريبية، ثم استلمها وأغلقها.", "Open, claim and close a sample support ticket."),
      setting: bilingual("حالة التذكرة", "Ticket status"), channel: bilingual("الدعم", "support"),
      states: [
        [bilingual("جاهز", "Ready"), bilingual("فتح تذكرة", "Open ticket"), bilingual("سارة تحتاج مساعدة.", "Sara needs help."), bilingual("كيف نقدر نساعدك؟", "How can we help?"), bilingual("اضغط فتح تذكرة لمعاينة قناة دعم خاصة.", "Open a simulated ticket to preview a private support channel."), bilingual("محاكاة لوحة الدعم", "Support panel demo")],
        [bilingual("مفتوحة", "Open"), bilingual("استلام التذكرة", "Claim ticket"), bilingual("تم إنشاء قناة دعم تجريبية.", "A demo support channel was created."), bilingual("تذكرة سارة", "Sara's ticket"), bilingual("قناة خاصة لصاحبة الطلب وفريق الدعم.", "A private channel for the requester and support staff."), bilingual("✦ بانتظار الاستلام", "✦ Waiting for a claim")],
        [bilingual("مستلمة", "Claimed"), bilingual("إغلاق التذكرة", "Close ticket"), bilingual("المشرف استلم الطلب.", "A moderator claimed the request."), bilingual("فريق الدعم يتابع طلبك", "Support is handling your request"), bilingual("تم تعيين مسؤول لمتابعة التذكرة.", "A staff member has been assigned to the ticket."), bilingual("✓ مستلمة", "✓ Claimed")],
        [bilingual("مغلقة", "Closed"), bilingual("العودة إلى لوحة الدعم", "Back to support panel"), bilingual("أغلق المشرف التذكرة.", "The moderator closed the ticket."), bilingual("تم إغلاق التذكرة", "Ticket closed"), bilingual("انتهت المحادثة التجريبية.", "The simulated support conversation has ended."), bilingual("✓ مغلقة", "✓ Closed")]
      ]
    },
    security: {
      kicker: bilingual("نظام الحماية", "Protection system"), title: bilingual("راقب المخالفات بوضوح", "Respond to suspicious activity"),
      description: bilingual("حاكِ رسائل سبام وشاهد إشعار الحماية التجريبي.", "Simulate spam messages and inspect a sample protection alert."),
      setting: bilingual("رصد السبام", "Spam monitoring"), channel: bilingual("سجل الحماية", "security-log"),
      states: [
        [bilingual("مفعّل", "Enabled"), bilingual("محاكاة سبام", "Simulate spam"), bilingual("لا يوجد حدث تجريبي.", "No simulated event yet."), bilingual("النظام جاهز", "Protection is ready"), bilingual("عند رصد نشاط مخالف يظهر إشعار في السجل وفق إعدادات السيرفر.", "Suspicious activity can produce an alert according to server settings."), bilingual("✦ مراقبة", "✦ Monitoring")],
        [bilingual("تم الرصد", "Detected"), bilingual("مسح المثال", "Clear example"), bilingual("عضو تجريبي كرر الرسائل.", "A sample member sent repeated messages."), bilingual("تنبيه: رسائل متكررة", "Alert: repeated messages"), bilingual("هذا مثال لإشعار الحماية، ولا يتم حظر أو معاقبة أي عضو حقيقي.", "This is a sample alert; no real member is banned or punished."), bilingual("✓ تنبيه تجريبي", "✓ Simulated alert")]
      ]
    },
    levels: {
      kicker: bilingual("نظام المستويات", "Leveling system"), title: bilingual("كل مشاركة لها قيمة", "Make participation count"),
      description: bilingual("أضف خبرة تجريبية وشاهد تقدم العضو.", "Award sample XP and watch the member's progress."),
      setting: bilingual("خبرة سارة", "Sara's XP"), channel: bilingual("المستويات", "levels"),
      states: []
    },
    economy: {
      kicker: bilingual("الاقتصاد والمتجر","Economy & store"), title: bilingual("خصّص بروفايلك","Personalize your profile"), description: bilingual("جرّب شراء خلفية بعملة افتراضية تجريبية.","Try purchasing a background with simulated virtual currency."), setting: bilingual("الرصيد التجريبي","Sample balance"), channel: bilingual("المتجر","store"),
      states: [
        [bilingual("1,250","1,250"), bilingual("شراء خلفية بـ 250","Buy background for 250"), bilingual("سارة تتصفح المتجر.","Sara browses the store."), bilingual("خلفية ذهبية","Golden background"), bilingual("سعر الخلفية 250 من العملة الافتراضية في المثال.","This sample background costs 250 virtual coins."), bilingual("خلفية متاحة","Available")],
        [bilingual("1,000","1,000"), bilingual("إعادة عملية الشراء","Reset purchase"), bilingual("سارة اختارت الخلفية.","Sara selected the background."), bilingual("تم الشراء في المثال","Sample purchase complete"), bilingual("تم خصم 250 وإضافة الخلفية إلى مقتنيات سارة التجريبية.","250 sample coins deducted; the background is in Sara's demo inventory."), bilingual("✓ لا توجد عملية دفع","✓ No payment")],
      ]
    },
    voice: {
      kicker: bilingual("الرومات الصوتية","Voice channels"), title: bilingual("مساحة صوتية خاصة","Create your own voice space"), description: bilingual("حاكِ إنشاء روم مؤقت والتحكم فيه.","Simulate creating and managing a temporary voice channel."), setting: bilingual("حالة الروم","Room status"), channel: bilingual("الصوتيات","voice"),
      states: [
        [bilingual("جاهز","Ready"), bilingual("إنشاء روم","Create room"), bilingual("سارة تريد رومًا خاصًا.","Sara wants a private room."), bilingual("إنشاء روم مؤقت","Create a temporary room"), bilingual("اختر إنشاء روم لمعاينة أدوات التحكم.","Create a sample room to preview its controls."), bilingual("محاكاة","Simulation")],
        [bilingual("مفتوح","Open"), bilingual("قفل الروم","Lock room"), bilingual("تم إنشاء روم سارة التجريبي.","Sara's sample room was created."), bilingual("روم سارة","Sara's room"), bilingual("صاحبة الروم تستطيع إدارة وصول الأعضاء.","The room owner can manage member access."), bilingual("✓ مفتوح","✓ Open")],
        [bilingual("مقفل","Locked"), bilingual("إغلاق الروم","Close room"), bilingual("سارة قفلت رومها.","Sara locked her room."), bilingual("الدخول مقيّد","Access restricted"), bilingual("لا ينضم أعضاء جدد في هذا المثال.","New members cannot join in this example."), bilingual("✓ مقفل","✓ Locked")],
        [bilingual("مغلق","Closed"), bilingual("إعادة التجربة","Restart example"), bilingual("انتهت الجلسة التجريبية.","The sample session ended."), bilingual("انتهى الروم","Room closed"), bilingual("لم تُنشأ أو تُحذف قناة حقيقية.","No real channel was created or deleted."), bilingual("✓ مغلق","✓ Closed")],
      ]
    },
    applications: {
      kicker: bilingual("مركز التقديمات","Applications center"), title: bilingual("من الطلب إلى القرار","From application to decision"), description: bilingual("جرب تقديم طلب للطاقم ثم مراجعته وقبوله.","Submit, review and accept a sample staff application."), setting: bilingual("حالة الطلب","Application status"), channel: bilingual("التقديمات","applications"),
      states: [
        [bilingual("مسودة","Draft"), bilingual("إرسال الطلب","Submit application"), bilingual("سارة تجهز طلب الانضمام للطاقم.","Sara prepares a staff application."), bilingual("طلب انضمام للطاقم","Staff application"), bilingual("هذا الطلب يحتوي بيانات افتراضية فقط.","This application contains sample data only."), bilingual("نموذج تجريبي","Sample form")],
        [bilingual("قيد المراجعة","In review"), bilingual("مراجعة الطلب","Review application"), bilingual("أُرسل الطلب إلى سجل المراجعة التجريبي.","The request was sent to the demo review log."), bilingual("طلب جديد","New application"), bilingual("المشرف يراجع معلومات مقدم الطلب.","A moderator reviews the applicant's information."), bilingual("بانتظار المراجعة","Awaiting review")],
        [bilingual("تمت المراجعة","Reviewed"), bilingual("قبول الطلب","Accept application"), bilingual("راجع المشرف الطلب.","A moderator reviewed the application."), bilingual("الطلب جاهز للقرار","Ready for decision"), bilingual("يمكن قبول الطلب أو رفضه في النظام الحقيقي وفق الصلاحيات.","The real system allows approval or rejection with proper permissions."), bilingual("تمت المراجعة","Reviewed")],
        [bilingual("مقبول","Accepted"), bilingual("إعادة المثال","Reset example"), bilingual("قُبل طلب سارة في المحاكاة.","Sara's sample request was accepted."), bilingual("مبروك يا سارة!","Congratulations, Sara!"), bilingual("لا تُمنح أي رتبة حقيقية في هذا المثال.","No real role is assigned in this example."), bilingual("✓ مقبول","✓ Accepted")],
      ]
    },
    announcements: {
      kicker: bilingual("نظام الإعلانات","Announcements"), title: bilingual("جهّز إعلانك وراجعه","Prepare and review an announcement"), description: bilingual("عاين رسالة إعلانية قبل محاكاة نشرها.","Preview an announcement before simulating publication."), setting: bilingual("حالة الإعلان","Announcement status"), channel: bilingual("الإعلانات","announcements"),
      states: [
        [bilingual("مسودة","Draft"), bilingual("معاينة الإعلان","Preview announcement"), bilingual("الإدارة تجهز إعلانًا جديدًا.","Staff is preparing an announcement."), bilingual("فعالية المجتمع","Community event"), bilingual("استعدوا للقاء أعضاء المجتمع نهاية الأسبوع!","Get ready for a community meetup this weekend!"), bilingual("مسودة محلية","Local draft")],
        [bilingual("معاينة","Preview"), bilingual("محاكاة النشر","Simulate publishing"), bilingual("الإدارة راجعت الرسالة.","Staff reviewed the message."), bilingual("فعالية المجتمع","Community event"), bilingual("استعدوا للقاء أعضاء المجتمع نهاية الأسبوع!","Get ready for a community meetup this weekend!"), bilingual("جاهز للمراجعة","Ready for review")],
        [bilingual("تمت المحاكاة","Simulated"), bilingual("إعادة الإعلان","Reset announcement"), bilingual("تمت محاكاة النشر.","Publishing was simulated."), bilingual("اكتملت المعاينة","Preview complete"), bilingual("لم يُرسل أي إعلان أو رسالة خاصة إلى أعضاء حقيقيين.","No announcement or direct message was sent to real members."), bilingual("✓ نشر تجريبي","✓ Sample publish")],
      ]
    },
    ai: {
      kicker: bilingual("A1 Intelligence", "A1 Intelligence"), title: bilingual("اطلب بلغتك", "Ask in your own words"),
      description: bilingual("جرّب أوامر معدّة مسبقًا. الردود أمثلة ثابتة وليست اتصالًا بنموذج ذكاء اصطناعي.", "Try predefined prompts. Replies are scripted examples, not calls to an AI model."),
      setting: bilingual("الأمر التجريبي", "Sample command"), channel: bilingual("الوكيل الذكي", "ai-assistant"),
      states: [
        [bilingual("مساعدة", "Help"), bilingual("جرّب أمرًا إداريًا", "Try an admin command"), bilingual("يا A1 وش تقدر تسوي؟", "A1, what can you do?"), bilingual("هلا! أنا A1", "Hi! I'm A1"), bilingual("أقدر أساعدك في إدارة مجتمعك ضمن الصلاحيات والأنظمة المتاحة.", "I can help manage your community within available tools and permissions."), bilingual("مثال رد ثابت", "Scripted response")],
        [bilingual("إشراف", "Moderation"), bilingual("جرّب أمر القنوات", "Try a channel command"), bilingual("يا A1 اقفل القناة.", "A1, lock the channel."), bilingual("الطلب مفهوم", "Request understood"), bilingual("في الاستخدام الحقيقي يلزم التحقق من صلاحياتك وصلاحيات البوت قبل تنفيذ الأمر.", "The real agent checks your permissions and the bot's permissions before execution."), bilingual("لم يُنفّذ الأمر", "Not executed")],
        [bilingual("القنوات", "Channels"), bilingual("العودة إلى المساعدة", "Back to help"), bilingual("يا A1 أنشئ قناة للإعلانات.", "A1, create an announcements channel."), bilingual("قناة إعلانات", "Announcements channel"), bilingual("هذا مثال لتفسير الطلب. لم تُنشأ أي قناة لأن التجربة محلية.", "This is an example of understanding the request. No channel was created."), bilingual("لم يُنفّذ الأمر", "Not executed")]
      ]
    }
  };
  const demoState = Object.fromEntries(Object.keys(demos).map(name => [name,0]));
  let selected = "welcome";
  const defaultWelcome = () => ({
    message: {ar:"نورتِ مجتمع {السيرفر} يا {الاسم}، نتمنى لك وقتًا رائعًا معنا.", en:"Welcome to {server}, {name}! Enjoy your time with us."},
    color:"gold", mode:"card"
  });
  const copyWelcome = state => ({message:{...state.message},color:state.color,mode:state.mode});
  let welcome = defaultWelcome(), savedWelcome = copyWelcome(welcome), welcomeFeedback = "default";
  const editor = byId("welcome-message");
  const colors = document.querySelectorAll("[data-welcome-color]");
  const modes = document.querySelectorAll("[data-welcome-mode]");
  function renderWelcome() {
    const active = selected === "welcome";
    const enabled = active && demoState.welcome === 0;
    byId("welcome-editor").hidden = !active;
    byId("welcome-preview-art").hidden = !enabled || welcome.mode !== "card";
    const card = byId("demo-card");
    card.dataset.color = enabled ? welcome.color : "gold";
    card.dataset.mode = enabled ? welcome.mode : "card";
    if (!active) return;
    if (editor.value !== welcome.message[lang]) editor.value = welcome.message[lang];
    for (const button of colors) button.setAttribute("aria-pressed",String(button.dataset.welcomeColor === welcome.color));
    for (const button of modes) button.setAttribute("aria-pressed",String(button.dataset.welcomeMode === welcome.mode));
    const feedback = {
      default:bilingual("التعديلات تبقى داخل هذه الصفحة فقط.","Edits stay in this page only."),
      saved:bilingual("حُفظت نسخة من المثال داخل الصفحة.","Sample saved in this page."),
      undo:bilingual("تمت استعادة النسخة المحفوظة.","Saved sample restored."),
      editing:bilingual("التعديل ظاهر في المعاينة فقط.","Changes appear in the preview only.")
    };
    set("welcome-feedback",choose(feedback[welcomeFeedback]));
    if (enabled) {
      const name = choose(bilingual("سارة","Sara"));
      const text = welcome.message[lang].replace(/\{(?:الاسم|name)\}/g,name).replace(/\{(?:السيرفر|server)\}/g,"AIGES");
      set("demo-result-text", text || choose(bilingual("رسالتك فارغة","Your message is empty")));
    }
  }
  editor.addEventListener("input", () => {
    welcome.message[lang] = editor.value.slice(0,140);
    welcomeFeedback = "editing";
    renderWelcome();
  });
  colors.forEach(button => button.addEventListener("click", () => {
    if (!["gold","silver","green"].includes(button.dataset.welcomeColor)) return;
    welcome.color = button.dataset.welcomeColor; welcomeFeedback = "editing"; renderWelcome();
  }));
  modes.forEach(button => button.addEventListener("click", () => {
    if (!["card","text"].includes(button.dataset.welcomeMode)) return;
    welcome.mode = button.dataset.welcomeMode; welcomeFeedback = "editing"; renderWelcome();
  }));
  byId("welcome-save").addEventListener("click", () => { savedWelcome = copyWelcome(welcome); welcomeFeedback = "saved"; renderWelcome(); });
  byId("welcome-undo").addEventListener("click", () => { welcome = copyWelcome(savedWelcome); welcomeFeedback = "undo"; renderWelcome(); });
  let story = 0;
  function renderStory(replay = false) {
    const sample = demos.ai.states[story];
    set("story-user",choose(sample[2]));
    set("story-result",choose(sample[4]));
    set("story-tag",choose(sample[5]));
    for (const button of document.querySelectorAll("[data-story]")) button.setAttribute("aria-pressed",String(Number(button.dataset.story) === story));
    if (replay) {
      const conversation = byId("story-conversation");
      conversation.classList.remove("replay");
      // Restart a short, finite CSS entrance animation after a direct interaction.
      void conversation.offsetWidth;
      conversation.classList.add("replay");
    }
  }
  document.querySelectorAll("[data-story]").forEach(button => button.addEventListener("click", () => {
    const next = Number(button.dataset.story);
    if (!Number.isInteger(next) || !demos.ai.states[next]) return;
    story = next; renderStory(true);
  }));
  if (typeof IntersectionObserver === "function" && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) if (entry.isIntersecting) {
        entry.target.classList.add("reveal-in");
        observer.unobserve(entry.target);
      }
    },{threshold:.12});
    document.querySelectorAll("[data-reveal]").forEach(element => observer.observe(element));
  }
  const progress = byId("demo-progress");
  const action = byId("demo-action");
  function renderDemo() {
    const demo = demos[selected];
    const i = demoState[selected];
    for (const [id, key] of [["demo-kicker","kicker"],["demo-title","title"],["demo-description","description"],["demo-setting-label","setting"],["demo-channel","channel"]]) set(id, choose(demo[key]));
    if (selected === "levels") {
      const xp = Math.min(100, 40 + i * 15);
      set("demo-setting-value", xp + " / 100 XP");
      set("demo-action", choose(xp >= 100 ? bilingual("اكتملت الخبرة", "XP complete") : bilingual("إضافة 15 XP", "Add 15 XP")));
      set("demo-user-message", choose(bilingual("شاركت سارة في الدردشة.", "Sara participated in chat.")));
      set("demo-result-title", choose(bilingual("تقدم سارة", "Sara's progress")));
      set("demo-result-text", choose(xp >= 100 ? bilingual("وصلت سارة إلى هدف الخبرة في المثال!", "Sara reached the sample XP goal!") : bilingual("يزداد التقدم مع كل مشاركة مؤهلة.", "Progress increases with each eligible participation.")));
      set("demo-tag", xp + " / 100 XP");
      progress.hidden = false;
      // Update only the progress value and its CSS width; never inject HTML.
      byId("demo-progress").setAttribute("aria-valuenow", String(xp));
      byId("demo-progress-fill").style.width = xp + "%";
      action.disabled = xp >= 100;
    } else {
      const s = demo.states[i];
      for (const [n,id] of ["demo-setting-value","demo-action","demo-user-message","demo-result-title","demo-result-text","demo-tag"].entries()) set(id, choose(s[n]));
      progress.hidden = true;
      action.disabled = false;
    }
    renderWelcome();
    for (const button of document.querySelectorAll("[data-demo]")) {
      const active = button.dataset.demo === selected;
      button.classList.toggle("active",active);
      button.setAttribute("aria-pressed", String(active));
    }
  }
  function selectDemo(name) {
    if (!Object.prototype.hasOwnProperty.call(demos,name)) return;
    selected = name;
    renderDemo();
  }
  document.querySelectorAll("[data-demo]").forEach(button => button.addEventListener("click", () => selectDemo(button.dataset.demo)));
  document.querySelectorAll("[data-demo-link]").forEach(link => link.addEventListener("click", () => selectDemo(link.dataset.demoLink)));
  action.addEventListener("click", () => {
    if (selected === "levels") demoState.levels = Math.min(4,demoState.levels + 1);
    else demoState[selected] = (demoState[selected] + 1) % demos[selected].states.length;
    renderDemo();
  });
  byId("demo-reset").addEventListener("click", () => {
    demoState[selected] = 0;
    if (selected === "welcome") {
      welcome = defaultWelcome(); savedWelcome = copyWelcome(welcome); welcomeFeedback = "default";
    }
    renderDemo();
  });

  let busy = false, started = null, lastAttempt = 0, snapshot = null, failure = false, checked = null;
  const fmt = new Intl.NumberFormat("en", {notation:"compact",maximumFractionDigits:1});
  function status(id, ok, message) {
    const el = byId(id);
    if (ok === null) delete el.dataset.ok; else el.dataset.ok = String(ok);
    el.textContent = message;
  }
  function clock() {
    if (!started) { set("uptime","—"); return; }
    const seconds = Math.max(0,Math.floor((Date.now()-started)/1000));
    const pad = n => String(n).padStart(2,"0");
    set("uptime",[Math.floor(seconds/3600),Math.floor(seconds/60)%60,seconds%60].map(pad).join(":"));
  }
  function renderStatus() {
    const connection = snapshot && !failure ? snapshot.connected : null;
    const db = snapshot && !failure ? snapshot.database : null;
    const connMessage = choose(failure ? bilingual("الاتصال غير مؤكد","Connection unknown") : connection === true ? bilingual("البوت متصل","Bot connected") : connection === false ? bilingual("البوت غير متصل","Bot disconnected") : bilingual("جارٍ الفحص","Checking"));
    const dbMessage = choose(failure ? bilingual("تعذّر التحديث","Status unavailable") : db === true ? bilingual("تعملان","Operational") : db === false ? bilingual("تعذّر الاتصال","Unavailable") : bilingual("جارٍ الفحص","Checking"));
    status("connection",connection,connMessage);
    status("connection-detail",connection,connMessage);
    status("systems",db,dbMessage);
    for (const key of ["guilds","members"]) {
      const raw = snapshot && !failure ? snapshot[key] : null;
      const value = typeof raw === "number" && Number.isFinite(raw) && raw >= 0 ? raw : null;
      set(key,value === null ? "—" : value >= 100000 ? fmt.format(value) : value.toLocaleString("en"));
      byId(key).title = value === null ? choose(bilingual("العدد غير متاح حاليًا","Count unavailable")) : value.toLocaleString("en");
    }
    set("last-check",checked ? new Date(checked).toLocaleTimeString(lang === "en" ? "en-GB" : "ar", {hour:"2-digit",minute:"2-digit"}) : "—");
    clock();
  }
  async function refresh(force = false) {
    if (busy || document.hidden || (Date.now()-lastAttempt < (force ? 10000 : 60000))) return;
    busy = true; lastAttempt = Date.now();
    byId("refresh-status").disabled = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(),8000);
    try {
      const response = await fetch("./api/login/status", {cache:"no-store", signal:controller.signal});
      if (!response.ok) throw new Error("status");
      const data = await response.json();
      if (typeof data.connected !== "boolean" || typeof data.database !== "boolean") throw new Error("status");
      snapshot = data; failure = false;
      started = typeof data.uptime === "number" && Number.isFinite(data.uptime) && data.uptime >= 0 ? Date.now()-data.uptime*1000 : null;
    } catch {
      failure = true; started = null;
    } finally {
      checked = Date.now();
      clearTimeout(timeout);
      busy = false;
      renderStatus();
      // Leave a short, visible manual refresh cooldown to avoid rapid polling.
      setTimeout(() => { byId("refresh-status").disabled = false; }, Math.max(0,10000-(Date.now()-lastAttempt)));
    }
  }

  function setLanguage(next, updateUrl) {
    lang = next === "en" ? "en" : "ar";
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "en" ? "ltr" : "rtl";
    for (const [el,ar,en] of translatable) el.textContent = lang === "en" ? en : ar;
    document.title = lang === "en" ? "AIGES | Discord bot and control dashboard" : initialTitle;
    const btn = byId("language");
    btn.textContent = lang === "en" ? "AR" : "EN";
    btn.setAttribute("aria-label",lang === "en" ? "العربية" : "English");
    document.querySelector("nav").setAttribute("aria-label",lang === "en" ? "Navigation" : "التنقل");
    document.querySelector(".demo-sidebar").setAttribute("aria-label",lang === "en" ? "Interactive examples" : "الأمثلة التفاعلية");
    document.querySelector(".live-strip").setAttribute("aria-label",lang === "en" ? "Live statistics" : "إحصائيات التشغيل");
    renderDemo(); renderStory(); renderStatus();
    if (updateUrl) {
      const url = new URL(location.href);
      url.searchParams.set("lang",lang);
      try { history.replaceState(null,"",url.href); } catch { /* Browser may restrict URL replacement. */ }
    }
  }
  byId("language").addEventListener("click", () => setLanguage(lang === "en" ? "ar" : "en",true));
  byId("refresh-status").addEventListener("click", () => refresh(true));
  setLanguage(new URLSearchParams(location.search).get("lang"),false);
  refresh();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { clock(); refresh(); } });
  setInterval(() => refresh(),60000);
  setInterval(() => { if (!document.hidden) clock(); },1000);
})();

/* PRIME P1 Agent V2. One mounted page, one guild, no global draft state. */
(() => {
  "use strict";
  const pages = [
    ["overview", "نظرة عامة", "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z"],
    ["providers", "محرك الذكاء", "M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3"],
    ["personality", "الشخصية", "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M8 14q4 5 8 0M9 9h.1M15 9h.1"],
    ["channels", "القنوات", "M10 3 6 21M18 3l-4 18M3 9h18M3 15h18"],
    ["memory", "الذاكرة", "M4 5q0-3 8-3t8 3v14q0 3-8 3t-8-3z M4 5q0 3 8 3t8-3M4 12q0 3 8 3t8-3"],
    ["tools", "الأدوات", "M14 6a5 5 0 0 0-6 6l-6 6 4 4 6-6a7 7 0 0 0 9-9l-5 5-4-4 4-4z"],
    ["permissions", "الصلاحيات", "M15 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M3 21v-2q0-4 8-4t8 4v2M17 11l2 2 4-5"],
    ["security", "الحماية", "M12 2 3 6v5q1 8 9 11 8-3 9-11V6zM8 12l3 3 5-6"],
    ["jobs", "الأتمتة", "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 7v5l4 2"],
    ["commands", "أوامر مخصصة", "M3 4h18v16H3z M7 9l3 3-3 3m6 0h4"],
    ["build", "بناء السيرفر", "M12 2 2 7l10 5 10-5z M2 12l10 5 10-5M2 17l10 5 10-5"],
    ["integrations", "التكاملات", "M8 12l4-4a5 5 0 1 1 7 7l-3 3M16 12l-4 4a5 5 0 1 1-7-7l3-3"],
    ["media", "الوسائط", "M3 4h18v16H3z M4 18l6-6 4 4 3-3 4 4M15 9h.1"],
    ["diagnostics", "الفحص والإصلاح", "M2 12h5l4-9 4 18 3-9h4"],
    ["actions", "سجل النشاط", "M5 3h14v18H5z M9 8h6M9 12h6M9 16h3"],
    ["playground", "مختبر A1", "M9 3h6M10 3v6L3 20q0 1 2 1h14q2 0 2-1L14 9V3M7 14h10"],
    ["social", "AIGES SOCIAL", "M4 4h16v12H9l-5 4V4z M8 9h8M8 12h5"],
  ];

  const tabs = {
    overview: {overview:"الرئيسية",general:"تشغيل الذكاء"},
    providers: {providers:"المزوّدون",limits:"حدود الطلبات",budget:"ميزانية الاستهلاك"},
    security: {security:"حواجز التنفيذ",moderation:"مراقبة المحتوى"},
    personality: {personality:"أسلوب الحديث",responses:"تنسيق الرد"},
    tools: {tools:"الدليل",skills:"القراءة",writes:"التنفيذ",inventory:"جرد الأوامر"},
    memory: {memory:"الحفظ والسياق",memories:"ذاكرة السيرفر",memberMemory:"ذاكرة الأعضاء"},
    jobs: {jobs:"المهام",schedule:"جدولة جديدة"},
    commands: {commands:"الأوامر",editor:"المحرّر"},
    actions: {actions:"العمليات",audit:"سجل التعديلات"},
  };
  const hints = ["", "المزوّدون وحدود الطلبات", "اللهجة وطول الرد", "قناة الإدارة والنداء", "السياق والحذف",
    "القراءة والتنفيذ والجرد", "الرتب وقيود الوصول", "الموافقة والإيقاف", "المهام والتذكيرات", "الردود والأزرار",
    "مخطط ومعاينة", "خدمات AIGES والتقارير", "الصوت والصور والملفات", "حالة إعدادات السيرفر", "الموافقات والأخطاء", "جرّب الرد قبل نشره"];
  const perms = Object.entries({everyone:"الجميع",manage_messages:"إدارة الرسائل",moderate_members:"الإشراف",
    manage_roles:"إدارة الرتب",manage_channels:"إدارة القنوات",manage_guild:"إدارة السيرفر",administrator:"مسؤول",owner:"المالك"});
  const clone = value => JSON.parse(JSON.stringify(value));
  const different = (a,b) => JSON.stringify(a) !== JSON.stringify(b);
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  }
  function svg(tag, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  }
  function icon(d) {
    const image = svg("svg", {viewBox:"0 0 24 24", "aria-hidden":true, class:"p1-icon"});
    image.append(svg("path",{d}));
    return image;
  }
  function signal() {
    const art = svg("svg", {viewBox:"0 0 500 230", "aria-hidden":true, class:"p1-signal"});
    for (let i=0; i<30; i++) {
      const t = i/29;
      const curve = "M-40 "+(120-50*t)+" C75 "+(285-320*t)+" 120 "+(-120+470*t)+" 240 115 S390 "+(-45+310*t)+" 540 "+(175-110*t);
      art.append(svg("path", {d:curve, fill:"none", stroke:"hsl("+(165+97*t)+" 97% 75%)","stroke-opacity":.8-t*.4}));
    }
    for (let i=0; i<5; i++) art.append(svg("ellipse",{cx:225,cy:115,rx:69+i*6,ry:69,transform:"rotate("+(i*33)+" 225 115)",stroke:"#ccddff","stroke-opacity":.25, fill:"none"}));
    art.append(svg("circle",{cx:225,cy:115,r:56,fill:"#171737",stroke:"#a1aeff"}));
    const logo = svg("text",{x:225,y:130,"text-anchor":"middle",fill:"white","font-size":45,"font-weight":800,"font-family":"system-ui",direction:"ltr"});
    logo.textContent="A1";
    art.append(logo);
    return art;
  }
  function button(label, action, cls, disabled) {
    const b = el("button",cls,label);
    b.type="button";
    b.dataset.action=action;
    b.disabled=Boolean(disabled);
    return b;
  }
  function card(title, description) {
    const box = el("section","p1-card");
    box.append(el("h3","",title));
    if (description) box.append(el("p","p1-help",description));
    return box;
  }
  function controlField(label, input, help) {
    const row = el("label","p1-field");
    const text = el("span","",label);
    if (help) text.append(el("small","p1-help",help));
    row.append(text,input);
    return row;
  }
  function fieldValue(input) {
    if (input.type === "checkbox") return input.checked;
    if (input.multiple) return Array.from(input.selectedOptions, o => o.value);
    if (input.type === "number" || input.type === "range") return input.value === "" ? null : Number(input.value);
    return input.value;
  }
  function mount(host, config) {
    const {request} = config;
    const guildPath = "api/guild/" + encodeURIComponent(config.guildId) + "/ai";
    const state = {page:"overview", disposed:false};
    const forms = {}, results = {};
    const controlConfig = () => state.controlDraft;
    const responseJson = response => response.json();
    const errorText = () => "تعذّر إتمام الطلب. تحقق من الاتصال والصلاحيات.";
    const setToast = (msg,type) => { if (!state.disposed) config.toast(msg,type); };
    const root = el("div","p1-shell");
    root.dir="rtl";
    host.replaceChildren(root);
    function link(dest,label) {
      const b=actionButton(label,()=>navigate(dest));
      b.dataset.destination=dest;
      return b;
    }
    function changed() {
      return state.settings && (different(state.controlDraft,state.controlSnapshot.config) ||
        different(state.general,state.settings) || different(state.skills,state.savedSkills) ||
        different(state.budget,state.analytics.budget.settings));
    }
    const pending = () => changed() || Object.values(forms).some(f => f.changed);
    const guard = () => !state.busy && (!pending() || confirm("توجد تغييرات غير محفوظة. هل تريد المغادرة؟"));
    function unload(e) {
      if (pending() || state.busy) { e.preventDefault(); e.returnValue=""; }
    }
    function reset() {
      state.general=clone(state.settings);
      state.budget=clone(state.analytics.budget.settings);
      state.controlDraft=clone(state.controlSnapshot.config);
      state.skills=clone(state.savedSkills);
      state.error="";
    }
    async function api(method,path,payload) {
      const reply=await request(method,guildPath+path,payload);
      const data=await responseJson(reply);
      if (!reply.ok) throw new Error(reply.status===409 ? "تغيّرت الإعدادات من جلسة أخرى. حدّث الصفحة قبل إعادة المحاولة." :
        data.message || Object.values(data.fields || {}).join(" · ") || errorText());
      return data;
    }
    async function load() {
      state.busy=true;
      root.replaceChildren(card("جارٍ قراءة إعدادات A1…"));
      try {
        const data=await api("GET","/control");
        if (state.disposed) return;
        if (!data.agent?.defaults || !data.settings) throw new Error(errorText());
        Object.assign(state,{settings:data.settings,controlSnapshot:data.control,isGuildOwner:data.is_guild_owner,agent:data.agent,
          controlChannels:data.channels,roles:data.roles,savedSkills:data.skills,analytics:data.analytics,
          providerFallbacks:data.provider_fallbacks,providerEngine:data.provider_engine,memories:data.memories,operations:data.operations,registry:data.action_registry});
        reset();
        render();
      } catch (error) {
        if (state.disposed) return;
        const box=card("تعذّر فتح لوحة A1",error.message);
        box.append(actionButton("إعادة المحاولة",load,true));
        root.replaceChildren(box);
      } finally { state.busy=false; }
    }
    function bind(scope,path,title,help,options={}) {
      const keys=path.split("."), key=keys.pop();
      const group=keys.reduce((item,k)=>item[k],scope);
      const update = () => { options.onedit?.(group[key]); dock(); };
      const original=group[key];
      const row=field(group,key,title,{...options,help,oninput:update});
      // Merely opening a select must not reorder an existing role/channel policy.
      group[key]=original;
      const input=row.lastElementChild;
      if (options.step) input.step=options.step;
      input.dataset.controlPath=path;
      if(options.minValue!=null) {input.min=options.minValue; input.max=options.maxValue;}
      if (scope===controlConfig()) state.visible.add(path);
      return row;
    }
    const setting=(...args)=>bind(controlConfig(),...args);
    const controlToggle=(path,title,_,help)=>setting(path,title,help,{type:"checkbox"});
    const toggle=(path,title,help)=>controlToggle(path,title,null,help);
    const number=(path,title,minValue,maxValue)=>setting(path,title,minValue+" – "+maxValue,{type:"number",minValue,maxValue});
    const multi=choices=>({choices,multiple:true});
    function defaults() {
      const cfg=controlConfig();
      for (const path of state.visible) {
        const keys=path.split("."), key=keys.pop();
        const parent=obj=>keys.reduce((x,k)=>x[k],obj);
        parent(cfg)[key]=clone(parent(state.agent.defaults)[key]);
      }
      if (state.page==="channels") {
        cfg.talk_channel=clone(state.agent.defaults.talk_channel);
        cfg.modes.chat=true;
      }
      if (state.page==="providers") cfg.provider.chat_order=clone(state.agent.defaults.provider.chat_order);
      render();
    }
    async function save() {
      if (state.busy || !changed()) return;
      for (const input of root.querySelectorAll("input,select,textarea")) if (!input.reportValidity()) return;
      const cfg=controlConfig();
      const security_change=["p1_paused","protected_channel_ids","protected_role_ids","instant_owner","instant_role_ids"].some(
        k=>different(cfg.safety[k],state.controlSnapshot.config.safety[k]));
      if (security_change && !confirm("تأكيد تغيير الحماية؟ إيقاف الإجراءات يلغي الطلبات المعلّقة.")) return;
      if (cfg.talk_channel.agent_routing && !cfg.talk_channel.channel_id) return setToast("اختر قناة الإدارة أولًا.","error");
      if (cfg.talk_channel.public_chat_enabled) {
        const talk=cfg.talk_channel;
        if (!talk.agent_routing || !talk.enabled || !talk.public_channel_id) return setToast("فعّل A1 واختر قناة السوالف وقناة الإدارة.","error");
        if (talk.public_channel_id===talk.channel_id) return setToast("اختر قناتين مختلفتين للإدارة والسوالف.","error");
        const selected=[talk.channel_id,talk.public_channel_id];
        if (selected.some(id=>cfg.access.blocked_channels.includes(id) || (cfg.access.allowed_channels.length && !cfg.access.allowed_channels.includes(id)))) return setToast("راجع قيود الوصول: يجب السماح لقناتي الإدارة والسوالف.","error");
      }
      state.busy=true;
      root.inert=true;
      dock();
      try {
        if (different(state.general,state.settings)) {
          const {enabled,system_prompt,allowed_channel_ids,revision}=state.general;
          await api("POST","/settings",{enabled,system_prompt,allowed_channel_ids,revision});
        } else if (different(state.budget,state.analytics.budget.settings)) {
          await api("POST","/analytics/budget",state.budget);
        } else if (different(state.skills,state.savedSkills)) {
          const skill=state.skills.find((s,i)=>different(s,state.savedSkills[i]));
          const {enabled,required_permission,allowed_channels,allowed_roles,rate_limit,revision}=skill;
          await api("POST","/skills/"+encodeURIComponent(skill.key),{revision,
            settings:{enabled,required_permission,allowed_channels,allowed_roles,rate_limit}});
        } else {
          await api("POST","/control",{config:cfg,revision:state.controlSnapshot.revision,security_change});
        }
        if (state.disposed) return;
        setToast("تم حفظ التغييرات.","success");
        await load();
      } catch (e) {state.error=e.message;}
      finally {state.busy=false;root.inert=false;dock();}
    }
    function dock() {
      const bar=root.querySelector(".p1-dock");
      if (!bar) return;
      bar.hidden=!changed();
      const saveBtn=actionButton(state.busy?"جارٍ الحفظ…":"حفظ التغييرات",save,true,state.busy);
      saveBtn.dataset.action="save-control";
      bar.replaceChildren(el("span",state.error?"p1-error":"",""+(state.error||"تغييرات غير محفوظة")),
        actionButton("تراجع",()=>{reset();render();}),saveBtn);
    }

    function agentStatus() {
      if (state.error) return "الحالة غير متاحة";
      if (!state.settings) return "جارٍ التحقق";
      const cfg = state.controlSnapshot.config;
      if (!state.agent.loaded) return "الوحدة غير محمّلة";
      if (!state.settings.enabled) return "الذكاء متوقف";
      if (!cfg.talk_channel.enabled || !cfg.talk_channel.agent_routing || !cfg.talk_channel.channel_id || !cfg.natural_commands.enabled || !["CHAT","ASSISTANT"].includes(cfg.mode) || !cfg.modes[cfg.mode.toLowerCase()]) return "الوكيل غير مفعّل";
      if (cfg.safety.p1_paused) return "الإجراءات متوقفة";
      if (!providers().some(p => p.ready && cfg.agent[p.key])) return "لا يوجد مزوّد متاح";
      if (!cfg.natural_commands.enabled || !cfg.safety.enabled) return "إجراءات محدودة";
      return cfg.safety.dry_run ? "وضع المعاينة" : "الوكيل مفعّل";
    }
    function providers() {
      const paths = state.providerFallbacks;
      return [["groq", "Groq", paths.groq_primary], ["openrouter", "OpenRouter Free", paths.openrouter_free],
        ["cloudflare", "Cloudflare Workers AI", paths.cloudflare], ["gemini", "Gemini", paths.gemini_enabled],
        ["xkiro", "xKiro", paths.xkiro]].map(([key, name, ready]) =>
        ({ key, name, model: state.agent.models[key], ready: ready && Boolean(state.agent.models[key]) }));
    }
    function panelState(id) {
      return forms[id] ||= {};
    }
    function actionButton(label, callback, primary = false, disabled = false) {
      const btn = button(label, "p1", "p1-button p1-button-" + (primary ? "primary" : "secondary"), disabled);
      btn.onclick = callback;
      return btn;
    }
    function field(form, key, label, options = {}) {
      const input = el(options.choices ? "select" : options.rows ? "textarea" : "input", "p1-control-input");
      let value = form[key] ?? options.value ?? "";
      if (options.choices && !options.multiple && value && !options.choices.some(([id])=>id===value)) {
        options.choices=[...options.choices,[value,"القيمة المحفوظة · "+value]];
      }
      if (options.multiple && Array.isArray(value)) {
        const known = new Set(options.choices.map(([id]) => id));
        for (const id of value) if (!known.has(id)) options.choices.push([id,"غير متاح · " + id]);
      }
      if (options.choices) {
        input.multiple = Boolean(options.multiple);
        for (const [id, title] of options.choices) {
          const selected = options.multiple ? value.includes(id) : id === value;
          input.append(new Option(title, id, selected, selected));
        }
      } else if (options.rows) {
        input.rows = options.rows;
        input.value = value;
      } else {
        input.type = options.type || "text";
        if (input.type === "checkbox") input.checked = Boolean(value);
        else input.value = value;
      }
      if (options.max) input.maxLength = options.max;
      input.disabled = Boolean(options.disabled);
      if (options.dir) input.dir = options.dir;
      form[key] = fieldValue(input);
      input.oninput = () => {
        form[key] = fieldValue(input);
        if (options.draft) form.changed = true;
        options.oninput?.();
      };
      input.onchange = () => {
        form[key] = fieldValue(input);
        options.onchange?.();
      };
      return controlField(label, input, options.help);
    }
    const textChannels = () => state.controlChannels.filter(c => c.text_based).map(c => [c.id, "#" + c.name]);
    const roleChoices = (manualOnly=false) => state.roles.filter(r => r.id !== String(config.guildId) && (!manualOnly || !r.managed)).map(r => [r.id, r.name]);
    function channelField(form, id, label = "قناة الطلب") {
      return field(form, "channel", label, {
        choices: [["", "اختر قناة"], ...textChannels()],
        value: state.controlSnapshot.config.talk_channel.channel_id,
        onchange: () => { delete results[id]; render(); },
      });
    }
    async function run(id, endpoint, payload, after) {
      if (results[id]?.busy || state.disposed) return;
      const requestState = { busy: true };
      results[id] = requestState;
      render();
      try {
        const response = await request("POST", guildPath + "/agent/" + endpoint, payload);
        const data = await responseJson(response);
        if (state.disposed || results[id] !== requestState) return;
        if (!response.ok) {
          const fallback = response.status === 429 ? "طلبات كثيرة. انتظر قليلًا قبل المحاولة." : errorText();
          results[id] = { error: data.message || fallback };
        } else {
          results[id] = data;
          if (payload.action === "list") data.loadedAt = Date.now();
          if (after) after(data);
        }
      } catch (_) {
        if (results[id] === requestState) results[id] = { error: errorText() };
      } finally {
        if (!state.disposed) render();
      }
    }
    function outcome(id) {
      const output = el("div", "p1-result");
      output.setAttribute("role", "status");
      const data = results[id];
      if (data?.error) output.classList.add("p1-error");
      output.textContent = data?.busy ? "جارٍ معالجة الطلب…" : data?.error || data?.message || "";
      output.hidden = !output.textContent;
      return output;
    }
    function previewPanel(id) {
      const form = panelState(id);
      const box = card("تجربة رد حقيقي", "تُرسل رسالتك إلى مزوّد مهيّأ بأسلوب مسودة الشخصية. لا تُنشر في Discord ولا تُنفّذ أدوات. تُحتسب ضمن الاستهلاك.");
      box.append(channelField(form, id), field(form, "prompt", "رسالتك", { rows: 3, max: 1200 }),
        actionButton("توليد الرد", () => run(id, "preview", {channel: form.channel, prompt: form.prompt,
          personality: clone(controlConfig().personality)}), true, results[id]?.busy), outcome(id));
      return box;
    }
    function agentPanel(id) {
      const cfg = controlConfig(), form = panelState(id), result = results[id] || {};
      const toggle = (key, title, detail) => controlToggle("agent." + key, title, cfg.agent[key], detail);
      if (id === "providers") {
        const order = cfg.provider.chat_order || state.agent.defaults.provider.chat_order;
        const box = card("ترتيب المزوّدين", "هذا ترتيب تفضيل المحادثة. يختار A1 من المسارات السليمة حسب التأخير والضغط والحصة المتاحة.");
        const engine = state.providerEngine || {}, queue = engine.queue || {};
        box.append(el("p", "p1-help", `الطلبات الجارية ${queue.active ?? "—"} · في الطابور ${queue.queued ?? "—"}`));
        box.append(actionButton("تحديث الإحصاءات", async () => {
          try {
            state.providerEngine = (await api("GET", "/control")).provider_engine;
            if (!state.disposed) render();
          } catch (_) {
            if (!state.disposed) box.append(el("p", "p1-help", "تعذّر تحديث الإحصاءات. حاول مرة ثانية."));
          }
        }));
        if (engine.cloudflare_budget) {
          const budget = engine.cloudflare_budget;
          box.append(el("p", "p1-help", `Cloudflare · تقدير البوت ${budget.neurons} من ${budget.limit} Neurons اليوم بتوقيت UTC. الاستهلاك الفعلي في Cloudflare.`));
        }
        const source = Object.fromEntries(providers().map(provider => [provider.key, provider]));
        order.forEach((key, i) => {
          const {name, ready, model} = source[key];
          const selected = key === "xkiro" ? cfg.provider.xkiro_model : model;
          const route = engine.routes?.[key];
          const stats = key === "xkiro" && route?.model !== selected ? {} : route || {};
          const check = results["probe-" + key + (key === "xkiro" ? selected : "")] || {};
          const quota = key === "xkiro" ? engine.xkiro_budget : null;
          const status = !ready ? "غير متاح في الاستضافة" :
            quota?.cooldown_seconds ? "الحصة متوقفة حتى التجدد" :
              ({cooldown:"متوقف مؤقتًا", probe:"بانتظار إعادة التحقق", available:"متاح"}[stats.health] || "مهيّأ");
          box.append(toggle(key, (i+1) + " · " + name,
            (stats.model || selected || "نموذج غير معتمد") + " · " +
            status +
            (key === "gemini" ? " · قد يترتب على استخدامه رسوم" : "")));
          if (key === "xkiro") {
            const choices = Object.entries(state.agent.xkiro_models || {});
            box.append(setting("provider.xkiro_model", "نموذج xKiro",
              "يتحقق البوت من السعر وإتاحة النموذج لحسابك قبل إرسال طلب المحادثة.", {choices, onchange: render}));
            box.append(el("p", "p1-help", quota?.kind === "actual" ?
              `الحصة الفعلية من xKiro عند آخر قراءة · متبقٍ ${quota.remaining ?? "بلا سقف يومي"} · مستخدم ${quota.used} · ${quota.checked_at}` :
              "الحصة الفعلية غير متاحة الآن. توكنات البوت المعلنة تظهر ضمن إحصاءات الطلبات."));
            const usageKey = "usage-xkiro";
            box.append(actionButton("قراءة حصة xKiro", () => run(usageKey, "provider-usage", {model: selected},
              data => {state.providerEngine=data.providers;}), false, !ready || !!results[usageKey]?.busy));
            if (results[usageKey]?.error) box.append(el("p", "p1-help", results[usageKey].error));
          }
          const move = step => {
            const next = [...order];
            [next[i], next[i + step]] = [next[i + step], next[i]];
            cfg.provider.chat_order = next;
            render();
          };
          box.append(el("p", "p1-help", `نجح ${stats.successful || 0} · فشل ${stats.failed || 0} · نسبة النجاح ${stats.success_percent == null ? "—" : stats.success_percent + "%"} · متوسط ${stats.average_ms ?? "—"} مللي ثانية · جارية ${stats.inflight || 0} · تحويلات ${stats.fallbacks || 0} · توكنات معلنة ${stats.metered_requests ? stats.tokens : "—"}`));
          if (stats.observed_rpm != null) box.append(el("p", "p1-help",
            `آخر دقيقة ${stats.observed_rpm} طلب${stats.rpm_limit ? " من " + stats.rpm_limit : ""} و${stats.observed_tpm} توكن معلن · اليوم ${stats.observed_rpd} طلب من البوت`));
          if (stats.cooldown_seconds) box.append(el("p", "p1-help", `إعادة التحقق بعد نحو ${stats.cooldown_seconds} ث`));
          if (stats.limits && Object.keys(stats.limits).length)
            box.append(el("p", "p1-help", "حدود المزوّد المعلنة · " + Object.entries(stats.limits).map(([label, value]) => label + " " + value).join(" · ")));
          if (stats.errors && Object.keys(stats.errors).length) {
            const reasons = {quota:"الحصة",rate_limit:"حد الطلبات",timeout:"المهلة",connection:"الاتصال",invalid_response:"استجابة غير صالحة"};
            box.append(el("p", "p1-help", "أسباب الفشل · " + Object.entries(stats.errors).map(([reason, count]) => (reasons[reason] || reason) + " " + count).join(" · ")));
          }
          box.append(actionButton("رفع الأولوية", () => move(-1), false, i === 0),
            actionButton("خفض الأولوية", () => move(1), false, i === order.length - 1),
            actionButton(check.busy ? "جارٍ الاختبار…" : "اختبار " + name,
              () => run("probe-" + key + (key === "xkiro" ? selected : ""), "provider-test",
                {provider:key, model:cfg.provider.xkiro_model}, data => {state.providerEngine=data.providers;}),
              false, !ready || !!check.busy || !!quota?.cooldown_seconds));
          if (check.ok || check.error) box.append(el("p", "p1-help", check.error || `اتصل بنجاح خلال ${check.latency_ms} مللي ثانية`));
        });
        box.append(el("p", "p1-help", "إحصاءات المزود منذ تشغيل البوت. حد Cloudflare اليومي المقدّر محفوظ ويُعاد ضبطه عند منتصف الليل UTC."));
        return box;
      }
      if (id === "media") {
        const box = card("تحليل المرفقات", "يشمل مرفقات الرسالة والرد. تتطلب الخطة المستخرجة من صورة والتسجيل الإداري مراجعة مستقلة.");
        const limits = state.agent.media;
        box.append(toggle("images", "الصور والملصقات", "التحليل واستخراج مخطط من صورة واحدة"),
          toggle("files", "الملفات والمستندات", "نصوص وملفات Office وPDF"),
          toggle("audio", "الصوت", "التفريغ ثم مراجعة طلب الإدارة قبل التخطيط"),
          el("p", "p1-help", "يحتاج الصوت وPDF إلى Gemini. الحد " + limits.count + " مرفقات، " +
            limits.each / 1048576 + " MiB للملف و" + limits.total / 1048576 + " MiB إجمالًا."), link("providers", "حالة المزوّدين"));
        return box;
      }
      if (id === "integrations") {
        const box = card("ربط أنظمة إيجوس", "الخيارات تخص A1 فقط. تستعمل التقارير الإعدادات المحفوظة وصلاحياتك الحالية.");
        const grid = el("div", "p1-control-grid");
        grid.append(toggle("tickets", "التذاكر", "التقارير والاستلام والترك والتصعيد ونقل القسم"),
          toggle("applications", "التقديمات", "عرض الطلبات ومراجعتها وتفعيل النماذج وإيقافها"), toggle("store", "المتجر", "المنتجات والمبيعات"),
          toggle("events", "الفعاليات", "العرض والإلغاء للإدارة، والإنشاء وصرف الجائزة للمالك فقط"),
          toggle("economy", "الاقتصاد", "رصيد العضو وترتيب أغنى عشرة أعضاء"));
        box.append(grid, channelField(form, id), field(form, "kind", "تقرير من البوت", {choices: Object.entries(state.agent.reports)}),
          actionButton("عرض التقرير", () => run(id, "report", {...form}), true, result.busy), outcome(id));
        return box;
      }
      if (id === "tools") {
        const box = card("سجل الأدوات", "تتطلب كل عملية اجتياز فحوص Discord وسياسات إيجوس وقت التنفيذ. يعكس العرض المسودة الحالية.");
        for (const t of state.agent.tools) {
          const skill = state.skills.find(s => s.key === t.skill);
          const enabled = skill ? skill.enabled && skill.available : cfg.actions[t.key]?.enabled;
          const row = el("div", "p1-row");
          const copy = el("div");
          copy.append(el("strong", "", t.label), el("p", "p1-help", [t.key, ...t.permissions].join(" · ")));
          row.append(copy, link(t.skill ? "skills" : "writes", (enabled ? "مسموح" : "معطّل") + (t.skill ? " · قراءة" : " · تنفيذ")));
          box.append(row);
        }
        return box;
      }
      if (id === "inventory") {
        const box = card("الأوامر المحمّلة", "السهم بجوار السلاش يحدّد أداة A1 المرتبطة به، وتخضع لصلاحيات الطلب. تظهر الأسماء البديلة والاختصارات مع وجهاتها. تظهر الخدمات المحدودة مع وصف نطاقها.");
        const list = el("div", "p1-result p1-scroll");
        const refresh = () => {
          const rows = result.commands?.filter(r => {
            if (!r.toLowerCase().includes((form.search || "").toLowerCase())) return false;
            if (!form.scope) return true;
            const alias = /^(alias|shortcut) /.test(r);
            if (form.scope === "alias") return alias;
            return !alias && r.includes(" → ") === (form.scope === "linked");
          });
          if (rows) list.textContent = rows.length + " نتيجة\n" + rows.join("\n");
        };
        list.dir = "auto";
        box.append(actionButton("جرد الأوامر", () => run(id, "inventory", {}), true, result.busy), outcome(id),
          field(form, "scope", "نوع الارتباط", {choices: [["", "الكل"], ["linked", "مرتبط بأداة أو خدمة"],
            ["other", "بلا ارتباط مباشر"], ["alias", "الأسماء والاختصارات"]], oninput: refresh}),
          field(form, "search", "بحث في الجرد", { oninput: refresh }), list);
        refresh();
        return box;
      }
      if (id === "context") {
        const box = card("حذف سياقي في قناة", "يمسح محادثتك وطلب التوضيح المعلّق في القناة المحددة فقط. تبقى رسائل Discord.");
        box.append(channelField(form, id), actionButton("حذف سياقي", () => {
          if (confirm("حذف سياقك من هذه القناة نهائيًا؟")) run(id, "forget", {channel: form.channel});
        }, false, result.busy), outcome(id));
        return box;
      }
      if (id === "diagnostics") {
        const box = card("فحص السيرفر", "يراجع القنوات والرتب والتذاكر والترحيب وإعدادات A1. لا يضغط أزرار اللوحات. تتطلب الإصلاحات موافقة منفصلة.");
        const scan = () => run(id, id, {channel: form.channel, action: "scan"});
        box.append(channelField(form, id), actionButton("تشغيل الفحص", scan, true, result.busy), outcome(id));
        if (result.counts) {
          const [channels, roles, tickets] = result.counts;
          box.append(el("p", "", channels + " قناة · " + roles + " رتبة · " + tickets + " تذكرة · " + result.issues.length + " ملاحظة"));
          for (const issue of result.issues) {
            const row = el("article", "p1-item");
            row.append(el("strong", "", issue.level + " · " + issue.title), el("p", "p1-help", issue.detail));
            const choice = {};
            if (issue.welcome) row.append(field(choice, "value", "وجهة الترحيب الجديدة", {choices: [["", "اختر قناة"], ...textChannels()]}));
            if (issue.change) row.append(actionButton("مراجعة الإصلاح", () => {
              const change = issue.welcome ? "نقل الترحيب إلى <#" + choice.value + ">" : issue.change;
              if (issue.welcome && !choice.value) return setToast("حدّد وجهة الترحيب.", "error");
              if (confirm(change + "\nتنفيذ هذا الإصلاح الآن؟")) run(id, id,
                {channel: form.channel, action: "repair", id: issue.id, choice: choice.value},
                data => { setToast(data.message, "success"); scan(); });
            }));
            box.append(row);
          }
        }
        return box;
      }
      return null;
    }
    function operationsPanel(id) {
      const form = panelState(id), data = results[id] || {};
      const isJobs = id === "jobs";
      const box = card(isJobs ? "جدول المهام" : "أوامر السيرفر", isJobs ? "التوقيت UTC+3. يُعاد فحص صلاحيات منشئ المهمة قبل التنفيذ." : "تبدأ الأوامر بنقطة. يُبطل تغيير الأمر أزرار النسخة السابقة.");
      const reload = () => run(id, id, {action: "list"});
      box.append(actionButton("تحديث القائمة", reload, false, data.busy), outcome(id));
      if (!isJobs) box.append(channelField(form, "command-action", "قناة مراجعة الصلاحيات"));
      const rows = data[id];
      if (rows?.length === 0) box.append(el("p", "p1-help", "القائمة فارغة في هذا السيرفر."));
      for (const item of rows || []) {
        const row = el("article", "p1-item");
        const buttons = el("div", "p1-actions");
        const change = (action, label) => actionButton(label, () => {
          if (!confirm(label + " " + (item.name || item.id) + "؟")) return;
          run(id, id, {action, id: item.id, name: item.name, revision: item.revision,
            channel: item.source || form.channel}, response => {setToast(response.message, "success"); reload();});
        });
        if (isJobs) {
          row.append(el("strong", "", item.label + " · " + item.id), el("p", "p1-result", item.description), el("small", "", item.last));
          if (item.state === "active") buttons.append(change("pause", "إيقاف مؤقت"));
          if (["paused", "uncertain"].includes(item.state)) buttons.append(change("resume", "استئناف"));
          if (item.state !== "running") buttons.append(change("cancel", "حذف المهمة"));
        } else {
          row.append(el("strong", "", item.name + (item.enabled ? " · مفعّل" : " · معطّل")), el("p", "p1-result", item.text));
          buttons.append(actionButton("تعديل", () => {
            if (forms.editor?.changed && !confirm("استبدال مسودة الأمر الحالية؟")) return;
            forms.editor = {...clone(item), channel: form.channel};
            delete results.editor;
            navigate("editor");
          }), item.enabled ? change("disable", "تعطيل") : change("enable", "تفعيل"), change("delete", "حذف الأمر"));
        }
        row.append(buttons);
        box.append(row);
      }
      return box;
    }
    function editorPanel() {
      const form = panelState("editor");
      const box = card(form.revision ? "تعديل " + form.name : "أمر جديد", "يحتاج نشر الأمر إلى صلاحية الإدارة. زر القبول اختياري ويمنح رتبة عضوية واحدة فقط.");
      const preview = el("article", "p1-item p1-preview");
      form.replies ??= [];
      const refresh = () => {
        preview.replaceChildren(el("strong", "", form.title || form.name || "معاينة الرد"), el("p", "p1-result", form.text || ""));
        if (/^https:\/\/cdn\.discordapp\.com\/(attachments|icons|banners)\//.test(form.banner || "")) {
          const img = el("img", "");
          img.alt = "معاينة البنر"; img.loading = "lazy"; img.referrerPolicy = "no-referrer";
          img.style.maxWidth = "100%"; img.src = form.banner;
          preview.append(img);
        }
        if (form.button) preview.append(el("span", "p1-chip", form.button + " · " + (state.roles.find(r => r.id === form.role_id)?.name || "اختر رتبة")));
        const response = el("p", "p1-result");
        if (!form.replies.length) return;
        const options = el("div", "p1-actions");
        if (form.reply_mode === "lookup") {
          const query = el("input", "p1-control-input");
          query.placeholder = "اسم الخيار"; query.maxLength = 50;
          options.append(query, actionButton("بحث في الردود", () => {
            const match = form.replies.find(r => r.label.trim().toLowerCase() === query.value.trim().toLowerCase());
            response.textContent = match?.text || "اختر من " + form.replies.map(r => r.label).join("، ");
          }));
        } else if (form.reply_mode === "menu") {
          const select = el("select", "p1-control-input");
          select.setAttribute("aria-label", "معاينة قائمة الردود");
          select.append(new Option("اختر لعرض الرد", ""));
          form.replies.forEach((r, i) => select.append(new Option(r.label || "خيار " + (i+1), String(i))));
          select.onchange = () => { response.textContent = form.replies[select.value]?.text || ""; };
          options.append(select);
        } else {
          form.replies.forEach((reply, i) => options.append(actionButton(reply.label || "خيار " + (i+1),
            () => { response.textContent = reply.text; })));
        }
        preview.append(options, response);
      };
      const input = (key, label, opts) => field(form, key, label, {draft: true, oninput: refresh, ...opts});
      const grid = el("div", "p1-control-grid");
      grid.append(input("name", "اسم الأمر مثل .قوانين", {max: 29, disabled: !!form.revision, dir: "ltr"}),
        input("title", "عنوان الإمبد · اختياري", {max: 120}),
        input("banner", "رابط بنر الإمبد", {max:700, dir:"ltr", help:"صورة من cdn.discordapp.com فقط. قد تنتهي صلاحية رابط المرفق."}),
        input("icon", "أيقونة السيرفر داخل الإمبد", {type: "checkbox"}),
        input("cooldown", "الانتظار لكل عضو بالثواني", {type:"number", value: 0, help:"صفر يعطّل الانتظار الإضافي."}),
        input("button", "نص زر القبول", {max: 50}), input("role_id", "رتبة الزر", {choices: [["", "بدون رتبة"], ...roleChoices()]}),
        input("allowed_channels", "قنوات الاستخدام", {choices: textChannels(), multiple: true, value: [],
          help:"اتركها فارغة لاستخدام قنوات A1 المسموحة. يسري القيد على الأمر وأزراره وقوائمه مع شرط الرتب."}),
        input("allowed_roles", "رتب الاستخدام", {choices: roleChoices(), multiple: true, value: [], help:"اتركها فارغة للسماح لكل من يحق له استخدام A1."}));
      box.append(channelField(form, "editor"), input("text", "الرد", {rows: 4, max: 1500,
        help: "المتغيرات المدعومة هي {user} لاسم العضو، {server} للسيرفر و{id} لمعرّف العضو."}), grid);
      const choices = el("div", "p1-item p1-options");
      choices.append(el("strong", "", "ردود إضافية"), el("p", "p1-help",
        "تظهر الإجابة لمن اختارها داخل القناة فقط. لا تمنح هذه الخيارات رتبًا ولا تنفّذ أوامر."),
        input("reply_mode", "طريقة العرض", {choices: [["buttons","أزرار"],["menu","قائمة منسدلة"],["lookup","نموذج بحث باسم الخيار"]], onchange: refresh}));
      const changed = () => { form.changed = true; refresh(); };
      form.replies.forEach((reply, i) => {
        const row = el("div", "p1-item");
        row.append(field(reply, "label", "اسم الخيار " + (i+1), {max:50, oninput:changed}),
          field(reply, "text", "نص الرد " + (i+1), {rows:3, max:1000, oninput:changed}),
          actionButton("حذف الخيار " + (i+1), () => {
            form.replies.splice(i,1); form.changed = true; render();
          }));
        choices.append(row);
      });
      if (form.replies.length < 4) choices.append(actionButton("إضافة رد", () => {
        form.replies.push({label:"",text:""}); form.changed = true; render();
      }));
      box.append(choices, preview);
      refresh();
      box.append(actionButton("مراجعة ونشر", () => {
        const role = state.roles.find(r => r.id === form.role_id);
        const notice = role ? "\nالزر يمنح رتبة " + role.name + " وقد يفتح قنوات خاصة." : "";
        if (confirm("حفظ " + form.name + "؟" + notice)) run("editor", "commands",
          {...form, role_name: role?.name, action: "save"}, saved => {
            forms.editor = {}; delete results.commands; setToast(saved.message, "success"); navigate("commands");
          });
      }, true, results.editor?.busy), actionButton("مسودة جديدة", () => {
        if (!form.changed || confirm("تجاهل مسودة الأمر؟")) { forms.editor = {}; delete results.editor; render(); }
      }), outcome("editor"));
      return box;
    }
    function schedulePanel() {
      const form = panelState("schedule");
      const box = card("جدولة مهمة", "توقيت الرياض وعدن UTC+3. تُطبّق حدود A1 حتى 30 مهمة نشطة أو معلّقة.");
      const grid = el("div", "p1-control-grid");
      const service = ["ticket_open", "ticket_closed", "application_new"].includes(form.kind);
      const event = form.kind === "join" || service;
      grid.append(channelField(form, "schedule", "قناة التنفيذ"), field(form, "kind", "المهمة", {
        choices: [["post","إعلان"],["remind","تذكير"],["lock","قفل الكتابة للجميع"],["top","ترتيب أعلى خمسة"],["join","عند انضمام عضو جديد"],
          ["ticket_open","عند فتح تذكرة"],["ticket_closed","عند إغلاق تذكرة"],["application_new","عند نشر تقديم للمراجعة"]], onchange: render, draft:true}));
      if (form.kind === "application_new") grid.append(
        field(form, "form_id", "رقم نموذج التقديم", {type:"number", draft:true, help:"اتركه فارغًا لمتابعة كل النماذج."}));
      if (form.kind === "join") grid.append(
        field(form, "age_days", "أقل عمر للحساب بالأيام", {type:"number", draft:true, help:"اختياري، من 1 إلى 9999 يومًا."}),
        field(form, "above", "عدد الأعضاء أكبر من", {type:"number", draft:true, help:"اختياري، اختر حدًا واحدًا لعدد الأعضاء."}),
        field(form, "below", "عدد الأعضاء أقل من", {type:"number", draft:true}));
      if (!event) grid.append(
        field(form, "repeat", "التكرار", {choices: [["once","مرة واحدة"],["daily","يوميًا"],["weekly","أسبوعيًا"]],
          onchange: () => { form.time = ""; render(); }, draft:true}));
      if (!event && form.repeat === "weekly") grid.append(field(form, "day", "اليوم", {choices:
        ["الاثنين","الثلاثاء","الأربعاء","الخميس","الجمعة","السبت","الأحد"].map((day,i) => [String(i),day]), draft:true}));
      if (!event) grid.append(field(form, "time", "الموعد", {type: form.repeat === "once" ? "datetime-local" : "time", draft:true}));
      box.append(grid);
      if (service) box.append(el("p","p1-help","اختر قناة خاصة. يُرسل النص أدناه فقط دون تفاصيل الطلب أو بيانات العضو."));
      const needsText = event || ["post", "remind"].includes(form.kind);
      if (needsText) box.append(field(form, "text", "نص الرسالة دون منشن", {rows: 4, max:1200, draft:true}));
      box.append(actionButton("اعتماد المهمة", () => {
        const when = event ? "" : (form.repeat === "weekly" ? form.day + " " : "") + form.time;
        const summary = Array.from(box.querySelectorAll("select"), s => s.selectedOptions[0]?.text).join(" · ");
        const rules = [["age_days","أقل عمر بالأيام"],["above","العدد أكبر من"],["below","العدد أقل من"]]
          .filter(([key]) => form[key] != null).map(([key,label]) => label + " " + form[key]).join(" · ");
        const scope = service ? (form.kind === "application_new" && form.form_id != null
          ? "نموذج رقم " + form.form_id : "كل الطلبات الجديدة") : (event ? rules || "لكل عضو بشري جديد" : form.time);
        if (confirm("جدولة " + summary + " · " + scope + "؟")) run("schedule", "jobs",
          {...form, repeat:event ? "event" : form.repeat, when, action:"add", text: needsText ? form.text : ""}, saved => {
            forms.schedule = {}; delete results.jobs; setToast(saved.message,"success"); navigate("jobs");
          });
      }, true, results.schedule?.busy), outcome("schedule"));
      return box;
    }
    function builderPanel() {
      const form = panelState("build");
      const items = form.items ||= [["category", "", 0, 0]];
      const box = card("مخطط جديد", "حتى 12 عنصرًا جديدًا. أضف الرتبة والقسم قبل ربط الغرف بهما. لا تُنشأ عناصر حتى تؤكد كل دفعة من داخل Discord.");
      const invalidate = () => {
        form.changed = true;
        delete results.build;
        box.querySelector(".p1-result")?.remove();
        const review = box.querySelector("[data-review]");
        if (review) review.disabled = true;
      };
      box.append(channelField(form, "build", "قناة إرسال طلب المراجعة"));
      box.append(field(form, "template", "طريقة البناء", {choices: [["manual","تحرير يدوي"],["local","طلب عربي محلي"]],
        onchange: () => {invalidate(); render();}, draft:true}));
      const local = form.template === "local";
      if (local) box.append(field(form, "prompt", "وصف الهيكل", {rows:3, max:800, draft:true,
        help:"جرّب «جهز نظام السجن كامل» أو «سوي قسم المسابقات فيه شات ونتائج وروم صوتي نهائي». المعاينة محلية.",
        oninput:invalidate}));
      if (!local) items.forEach((row, i) => {
        const group = el("div", "p1-layout-row");
        const refs = kind => [["0", "بدون"], ...items.slice(0, i).flatMap((r,n) =>
          r[0] === kind ? [[String(n+1), "رقم " + (n+1) + " · " + r[1]]] : [])];
        const draft = {kind: row[0], name: row[1], parent: String(row[2]), role: String(row[3])};
        group.append(field(draft, "kind", "العنصر " + (i+1), {choices: [["category","قسم"],["role","رتبة"],["text","نصية"],["voice","صوتية"]],
          onchange: () => {
            items[i] = [draft.kind, row[1], 0, 0];
            for (const next of items.slice(i+1)) {
              if (next[2] === i+1) next[2] = 0;
              if (next[3] === i+1) next[3] = 0;
            }
            invalidate(); render();
          }}), field(draft, "name", "الاسم", {max:64, oninput: () => {row[1] = draft.name; invalidate();}}));
        if (["text","voice"].includes(row[0])) group.append(field(draft, "parent", "القسم", {choices:refs("category"),
          onchange: () => {row[2] = Number(draft.parent); invalidate();}}));
        if (row[0] !== "role") group.append(field(draft, "role", "رتبة خاصة", {choices:refs("role"),
          onchange: () => {row[3] = Number(draft.role); invalidate();}}));
        box.append(group);
      });
      const buttons = el("div", "p1-actions");
      const make = action => run("build", "build", {channel:form.channel, ...(local ? {layout_prompt:form.prompt} : {items:clone(items)}), action}, data => {
        data.preview = action === "preview";
      });
      if (!local) buttons.append(actionButton("إضافة عنصر", () => {items.push(["text","",0,0]); invalidate(); render();}, false, items.length >= 12),
        actionButton("إزالة الأخير", () => {items.pop(); invalidate(); render();}, false, items.length <= 1));
      buttons.append(actionButton("معاينة المخطط", () => make("preview"), true, results.build?.busy));
      box.append(buttons, outcome("build"));
      if (results.build?.preview) {
        const review = actionButton("إرسال للمراجعة في القناة", () => {
          if (confirm("إرسال طلب مراجعة المخطط إلى القناة المحددة؟")) make("review");
        }, true);
        review.dataset.review = "1";
        box.append(review);
      }
      return box;
    }


    function overview() {
      const wrap=el("div","p1-home");
      const hero=el("section","p1-hero");
      const copy=el("div"), actions=el("div","p1-actions");
      const status=agentStatus();
      copy.append(el("span","p1-chip"+(status==="الوكيل مفعّل"?" active":""),status),el("h2","","وكيل AIGES"),
        el("p","","اضبط كيف يتحدّث A1، وأين يستجيب، وما يمكنه تنفيذه."));
      const start=link("general","إعداد التشغيل");
      start.classList.add("p1-button-primary");
      actions.append(start,link("social","AIGES SOCIAL"),link("playground","تجربة الوكيل"));
      copy.append(actions);
      hero.append(signal(),copy);
      const stats=el("div","p1-metrics");
      const totals=state.analytics?.totals;
      for (const [key,label] of Object.entries({requests:"إجمالي الطلبات",successful:"ناجحة",failed:"فاشلة",tokens:"الرموز المستهلكة"})) {
        const metric=el("div"), val=totals?.[key];
        metric.append(el("small","p1-help",label),el("b","",val==null?"—":Number(val).toLocaleString("en-US")));
        stats.append(metric);
      }
      const head=el("div","p1-row");
      head.append(el("h3","","آخر 30 يومًا"),actionButton("تحديث",load));
      wrap.append(hero,head,stats);
      if (!totals) wrap.append(el("p","p1-help","لا تتوفر إحصائيات حاليًا."));
      for (const [title,start,end] of [["تجربة الأعضاء",1,5],["التحكم والأمان",5,9],["أدوات السيرفر",9,13],["الفحص والتجربة",13,16]]) {
        const tiles=el("div","p1-tiles");
        pages.slice(start,end).forEach(([id,name,path],i)=>{
          const b=link(id,"");
          const text=el("span");
          text.append(el("strong","",name),el("small","p1-help",hints[start+i]));
          b.append(icon(path),text);
          tiles.append(b);
        });
        wrap.append(el("h3","",title),tiles);
      }
      return wrap;
    }
    const socialTabs = [["setup","قنوات التفاعل"],["style","الشخصية"],["behavior","سلوك التفاعل"],
      ["memory","الذاكرة"],["monitor","النشاط"],["lab","مختبر SOCIAL"]];
    const socialTabsInfo = {
      setup:"اختر قناة واحدة للسوالف. الإدارة تبقى في قناتها فقط.",
      style:"أسلوب مستقل عن شخصية وكيل الإدارة.",
      behavior:"حدد متى يشارك إيجوس وكيف يتعامل مع المحادثة.",
      memory:"ذاكرة عامة معزولة؛ لا تسترجع محادثات الإدارة.",
      monitor:"مؤشرات فعلية من رسائل SOCIAL منذ بدء عملية البوت.",
      lab:"جرّب مسودة الشخصية بمزوّد الذكاء دون إرسال رسالة إلى Discord."
    };
    function socialChannelName(id) {
      return state.controlChannels.find(c=>c.id===id)?.name || "غير محددة";
    }
    function socialRange(key,label,help) {
      const value=el("output","social-value",String(controlConfig().social[key])+"%");
      const item=setting("social."+key,label,help,{type:"range",minValue:0,maxValue:100,
        onedit:v=>{value.textContent=v+"%";}});
      item.firstElementChild.append(value);
      return item;
    }
    function socialMetrics(container,data) {
      if (!container) return;
      if (!data?.metrics) {
        container.replaceChildren(el("p","p1-help",data?.error||"اضغط تحديث لقراءة مؤشرات البوت."));
        return;
      }
      const m=data.metrics, memory=data.memory;
      const metrics=el("div","social-metrics");
      const values=[["رسائل معالجة",m.seen],["ردود ناجحة",m.replied],["صمت ذكي",m.skipped],
        ["قيد المعالجة",m.active],["متوسط الاستجابة",m.avg_ms==null?"—":(m.avg_ms/1000).toFixed(2)+"s"],
        ["أخطاء",m.errors],["رموز أبلغ عنها المزوّد",m.metered?m.tokens:"—"],["طلبات الذكاء",m.requests],["سوالف محفوظة",memory?.turns??"—"],["أعضاء في الذاكرة",memory?.members??"—"]];
      values.forEach(([label,val])=>{
        const tile=el("div","social-metric");
        tile.append(el("small","",label),el("strong","",String(val)));metrics.append(tile);
      });
      const activity=el("div","social-activity"), total=Math.max(1,m.replied+m.skipped+m.errors);
      const bar=el("div","social-bar");
      for (const [name,count] of [["replied",m.replied],["skipped",m.skipped],["error",m.errors]]) {
        const seg=el("span",name);seg.style.flexBasis=(count/total*100)+"%";bar.append(seg);
      }
      activity.append(el("strong","","توزيع نتائج التفاعل"),bar,
        el("p","p1-help","ذهب: ردود · رمادي: لم يرد · أحمر: أخطاء. عدادات النشاط مؤقتة؛ الرموز للأجوبة التي أفاد المزوّد بتكلفتها فقط؛ والذاكرة محفوظة حسب المدة."));
      container.replaceChildren(metrics,activity,el("small","p1-help","آخر تحديث: "+new Date().toLocaleTimeString("ar")));
    }
    let socialPollBusy=false, socialLastStats=null;
    async function pollSocial() {
      if (state.disposed || state.page!=="social" || state.socialTab!=="monitor" || socialPollBusy || document.hidden) return;
      socialPollBusy=true;
      try { socialLastStats=await api("POST","/agent/social",{action:"stats"}); }
      catch(e) { socialLastStats={error:e.message}; }
      finally { socialPollBusy=false; if (!state.disposed) socialMetrics(root.querySelector("[data-social-metrics]"),socialLastStats); }
    }
    function socialPanel() {
      const cfg=controlConfig(), talk=cfg.talk_channel;
      const selected=state.socialTab||"setup";
      const wrap=el("div","social-workspace");
      const hero=el("section","social-hero"), copy=el("div","social-copy"), emblem=el("div","social-emblem");
      const img=el("img");img.src="static/aiges-emblem-v1.png";img.alt="شعار إيجوس";emblem.append(img);
      const saved=state.controlSnapshot.config;
      const live=state.agent.loaded && state.settings.enabled && saved.talk_channel.public_chat_enabled
        && saved.talk_channel.enabled && saved.talk_channel.agent_routing && saved.natural_commands.enabled
        && saved.modes[saved.mode.toLowerCase()];
      copy.append(el("span","social-status"+(live?" live":""),live?"السوالف مفعّلة":"السوالف متوقفة"),
        el("h2","","AIGES SOCIAL"),el("p","","ذكاء اجتماعي خفيف، بذاكرة وشخصية مستقلة عن الإدارة."),
        el("div","social-rooms","السوالف: #"+socialChannelName(talk.public_channel_id)+"  •  الإدارة: #"+socialChannelName(talk.channel_id)));
      hero.append(copy,emblem);wrap.append(hero);
      const tabs=el("nav","social-tabs");tabs.setAttribute("aria-label","أقسام AIGES SOCIAL");
      socialTabs.forEach(([id,label])=>{
        const b=actionButton(label,()=>{state.socialTab=id;render();if(id==="monitor")pollSocial();});
        if(id===selected)b.setAttribute("aria-current","page");tabs.append(b);
      });
      wrap.append(tabs);
      const box=card(socialTabs.find(([id])=>id===selected)[1],socialTabsInfo[selected]);
      box.classList.add("social-card");
      const grid=el("div","p1-control-grid social-grid");
      const channels=state.controlChannels.filter(c=>c.type==="TextChannel").map(c=>[c.id,"#"+c.name]);
      if(selected==="setup") {
        grid.append(setting("talk_channel.agent_routing","تشغيل وكيل A1","",{type:"checkbox",
          onedit:v=>{talk.enabled=v;if(!v)talk.public_chat_enabled=false;render();}}),
          setting("talk_channel.channel_id","قناة الإدارة","",{choices:[["","اختر القناة"],...channels]}),
          setting("talk_channel.public_chat_enabled","تشغيل SOCIAL وحصر القنوات","إذا فُعّل، يصمت A1 خارج القناتين.",{type:"checkbox"}),
          setting("talk_channel.public_channel_id","قناة السوالف العامة","",{choices:[["","اختر القناة"],...channels]}));
        box.append(grid,el("p","social-note","يحترم SOCIAL صلاحيات Discord وقوائم الوصول وحدود الطلبات. لا توجد أدوات إدارة في قناة السوالف."),link("permissions","قيود الوصول"));
      }
      if(selected==="style") {
        grid.append(setting("social.style","الشخصية","",{choices:[["friendly","ودية وعفوية"],["playful","مرحة"],["formal","رسمية وهادئة"],["adaptive","متكيفة"]]}),
          socialRange("length","طول الرد","بين 120 و600 حرف"),socialRange("humor","روح المزاح","بدون مزاح عند الموضوع الجدي"),
          socialRange("emoji","الإيموجي","مدى استخدام الرموز التعبيرية"),toggle("social.mood","فهم سياق الجو العام","يتعامل مع المزح أو الكلام الجدي من نص الرسالة فقط."));
        grid.append(setting("social.public_persona","برومبت الشخصية الاجتماعية","نص مستقل للسوالف فقط: لا تضع فيه أسرار الإدارة أو مفاتيح API.",{rows:6,max:4000}));
        box.append(grid);
        const sample=el("div","social-chat-demo");
        sample.append(el("small","p1-help","تجربة حقيقية متاحة في المختبر"),el("p","","العضو: وش علومك اليوم؟"),
          actionButton("جرّب شخصيتك",()=>{state.socialTab="lab";render();},true));box.append(sample);
      }
      if(selected==="behavior") {
        grid.append(setting("social.attention","أسلوب المشاركة","المشاركة الذكية تتجنب ردود الأعضاء على بعضهم.",{choices:[["smart","صمت ذكي وتفاعل تلقائي"],["all","الرد على كل رسالة ممكنة"],["addressed","النداء المباشر فقط"]]}),
          socialRange("initiative","مستوى المبادرة","يؤثر على الرسائل العادية في الوضع الذكي، ولا يمنع الأسئلة الموجهة."),
          number("social.room_cooldown","الفاصل بين الردود التلقائية (ثانية)",1,60),
          number("social.member_cooldown","فاصل ردود العضو (ثانية)",1,120),
          toggle("social.anti_spam","منع تكرار الردود"),toggle("social.typing","إظهار مؤشر الكتابة في Discord"));
        box.append(grid,el("p","social-note","المحرك يدمج دفعات الرسائل القصيرة ويحدّ من الطلبات المتزامنة. لا يرسل رسائل عشوائية من تلقاء نفسه."));
      }
      if(selected==="memory") {
        grid.append(toggle("social.memory","سياق العضو المحفوظ"),toggle("social.long_memory","استرجاع مقتطفات السوالف السابقة"),
          toggle("social.shared_context","فهم الرسائل العامة الأخيرة"),toggle("social.personalization","تفضيلات العضو المتاحة"),
          toggle("social.identity_memory","حفظ الاسم المعلن في قناة السوالف"),number("social.group_depth","عمق سياق المجموعة",1,24),
          number("context.max_messages","عدد رسائل السياق",0,30),number("retention.conversation_days","الاحتفاظ بالأيام",0,365));
        box.append(grid,el("p","social-note","تُعرض بيانات حسابك أنت فقط. عند إيقاف الحفظ لا تُحذف السجلات القديمة فورًا؛ استخدم الحذف أو مدة الاحتفاظ."),link("memberMemory","إدارة تفضيلاتي وذاكرتي العامة"));
        const identityForm=panelState("social-identity"), identityId="social-identity";
        box.append(field(identityForm,"name","بحث عن اسم معلن في القناة",{max:40}),
          actionButton("بحث",()=>run(identityId,"social",{action:"identity_lookup",name:identityForm.name})),
          actionButton("اسمي الاجتماعي",()=>run(identityId,"social",{action:"identity_self"})),
          actionButton("حذف اسمي الاجتماعي",()=>{if(confirm("حذف اسمك الاجتماعي؟"))run(identityId,"social",{action:"identity_clear",confirm:true});}),
          outcome(identityId));
        const mid="social-memory", data=results[mid];
        box.append(actionButton("عرض سوالفي المحفوظة",()=>run(mid,"social",{action:"memory"}),false,data?.busy),
          actionButton("حذف سياق سوالفي في القناة",()=>{if(confirm("حذف محادثات SOCIAL الخاصة بحسابك في القناة المحددة؟ لن تُحذف رسائل Discord أو ذاكرة الإدارة."))run(mid,"social",{action:"forget",confirm:true});},false,data?.busy),outcome(mid));
        if(data?.turns?.length) {
          const list=el("div","p1-scroll social-turns");
          for(const turn of data.turns) {const row=el("div","social-turn");row.append(el("small","p1-help",turn.role==="assistant"?"A1":"أنت"),el("p","",turn.content));list.append(row);}
          box.append(list);
        }
      }
      if(selected==="monitor") {
        const metrics=el("div","social-monitor");metrics.dataset.socialMetrics="true";
        socialMetrics(metrics,socialLastStats);
        box.append(actionButton("تحديث الآن",pollSocial),metrics);
        if(!socialLastStats) queueMicrotask(pollSocial);
        box.append(link("limits","حدود الطلبات"),link("providers","المزودون والاستهلاك"));
      }
      if(selected==="lab") {
        const form=panelState("social-lab"), id="social-lab";
        const bubble=el("div","social-chat-demo");
        bubble.append(el("small","p1-help","رسالة تجريبية"),field(form,"prompt","ماذا تريد أن تقول لإيجوس؟",{rows:3,max:1200,value:"وش علومك اليوم؟"}),
          actionButton("سيناريو عدة أعضاء",()=>{form.prompt="محاكاة: عضو أ قال اسمي أمير. عضو ب قال اسمي يوسف. يوسف يسأل: مين أمير؟ أجب اعتمادًا على المحاكاة فقط.";render();}),
          actionButton("توليد رد حقيقي",()=>run(id,"social",{action:"preview",prompt:form.prompt,style:clone(cfg.social)}),true,results[id]?.busy));
        if(results[id]?.busy)bubble.classList.add("processing");
        bubble.append(outcome(id));
        if(results[id]?.latency_ms!=null)bubble.append(el("small","p1-help","زمن الاختبار: "+(results[id].latency_ms/1000).toFixed(2)+" ثانية"));
        box.append(bubble,el("p","p1-help","يلزم حفظ قناة الإدارة أو السوالف أولًا وتشغيل الذكاء. التجربة تُحتسب ضمن الاستهلاك، ولا تستخدم ذاكرة الأعضاء."));
      }
      if(state.visible.size)box.append(actionButton("استعادة افتراضيات هذا القسم",defaults));
      wrap.append(box);
      return wrap;
    }
    function policyPage(id) {
      const cfg=controlConfig();
      const group=card(...({
        general:["تشغيل A1","يلزم أيضًا تفعيل الوكيل وتحديد قناة الإدارة من صفحة القنوات."],
        personality:["شخصية الوكيل","جرّب المسودة قبل الحفظ. تُطبّق تعليمات السيرفر ضمن سياسات الحماية."],
        responses:["إخراج الردود","خيارات رسائل Discord في القنوات المسموحة."],
        channels:["قنوات A1","قناة الإدارة للأوامر. عند تفعيل السوالف العامة يقتصر رد A1 على القناتين فقط، حتى عند المنشن."],
        memory:["سياق المحادثة","السياق منفصل بحسب السيرفر والقناة والعضو. تقليل مدة الاحتفاظ قد يحذف بيانات عند التنظيف."],
        permissions:["الوصول إلى A1","القائمة الفارغة لا تضيف قيدًا. الحظر له الأولوية وتبقى صلاحيات Discord مطلوبة."],
        moderation:["مراقبة المحتوى","خيار مستقل عن نداء A1. تُرسل رسائل القنوات المختارة إلى المزوّد للتصنيف عند تفعيله. لا تُنفّذ عقوبة تلقائية."],
        budget:["ميزانية الاستهلاك","التكلفة تقديرية حسب السعر المُدخل وعدد الرموز المسجّلة. لا تمثّل فاتورة المزوّد."],
        security:["حواجز التنفيذ","الإيقاف الطارئ يوقف الإجراءات ويلغي طلبات الموافقة المعلّقة."],
        limits:["حدود الطلبات","عدد الطلبات المسموح بها خلال النافذة بالثواني، لكل فئة على حدة."],
      })[id]);
      const grid=el("div","p1-control-grid");
      if (id==="general") {
        group.append(bind(state.general,"enabled","تشغيل الذكاء لهذا السيرفر","يتطلب تفعيل مسار A1.",{type:"checkbox"}),
          bind(state.general,"system_prompt","تعليمات السيرفر","لا تضع مفاتيح أو بيانات خاصة هنا.",{rows:5}),link("channels","قنوات الاستجابة"));
      }
      if (id==="channels") {
        const channels=state.controlChannels.filter(c=>c.type==="TextChannel").map(c=>[c.id,"#"+c.name]);
        group.append(setting("talk_channel.agent_routing","تفعيل وكيل A1 V2","إيقافه يوقف الاستجابة في جميع القنوات.",{
          type:"checkbox",onedit:v=>{cfg.talk_channel.enabled=v;if(!v)cfg.talk_channel.public_chat_enabled=false;render();}}),
          setting("talk_channel.channel_id","قناة الإدارة","قناة نصية يحق لك وللبوت الوصول إليها.",{choices:[["","اختر القناة"],...channels]}),
          setting("talk_channel.public_chat_enabled","تفعيل السوالف العامة وحصر القنوات","بدون منشن، ردود قصيرة، ولا تُنفّذ أوامر إدارية من قناة السوالف. بقية القنوات صامتة.",{type:"checkbox"}),
          setting("talk_channel.public_channel_id","قناة السوالف العامة","قناة نصية مختلفة عن الإدارة. تُستخدم الرسائل العامة الأخيرة وسياق كل عضو وفق إعدادات الاحتفاظ؛ لا تُسترجع ذاكرة الإدارة، وتبقى قيود الوصول والرتب سارية.",{choices:[["","اختر القناة"],...channels]}),
          toggle("natural_commands.enabled","استقبال الطلبات الطبيعية","يشمل محادثات الوكيل وطلبات الإدارة."),
          setting("mode","نمط الاستجابة","يُفعّل نمط المحادثة المحدد.",{choices:[["CHAT","محادثة"],["ASSISTANT","مساعد"]],onedit:v=>{cfg.modes[v.toLowerCase()]=true;}}),
          toggle("activation.command","أوامر ‎/ask و‎/ask_ai"),toggle("activation.mention","منشن البوت"),toggle("activation.reply","الرد على رسالة البوت"),
          toggle("activation.wake_word","النداء بالاسم أو الاختصار"),link("permissions","قيود القنوات والرتب"),link("social","إعدادات AIGES SOCIAL"));
        if (!cfg.talk_channel.agent_routing && cfg.talk_channel.enabled) {
          group.append(el("p","p1-help","يوجد إعداد قناة سابق محفوظ. يتطلب الانتقال إلى A1 اختيار التفعيل صراحةً."));
        }
      }
      if (id==="personality") {
        grid.append(setting("personality.arabic_dialect","اللهجة","مثل حضرمية أو سعودية",{max:40}),
          setting("personality.tone","النبرة","وصف مختصر لطريقة الحديث",{max:80}),
          setting("personality.language","اللغة","auto لاختيار لغة العضو",{max:30}),
          setting("personality.response_length","طول الرد","",{choices:[["short","قصير"],["medium","متوسط"],["long","مفصّل"]]}));
        for (const [key,label] of Object.entries({formality:"الرسمية",humor:"المزاح",friendliness:"الودّ",directness:"المباشرة",emoji_usage:"الرموز التعبيرية",seriousness:"الجدية"}))
          grid.append(number("personality."+key,label,0,100));
        group.append(grid,setting("personality.custom_instructions","تعليمات الشخصية","حتى 1000 حرف",{rows:3,max:1000}));
      }
      if (id==="responses") grid.append(number("response.maximum_length","أقصى طول بالحروف",100,3500),
        number("response.auto_delete_seconds","حذف الرد بعد ثوانٍ، 0 للإبقاء",0,86400),
        toggle("response.reply_behavior","ربط الرد بالرسالة"),toggle("response.embed_behavior","بطاقات Discord"),
        toggle("response.emoji","الرموز التعبيرية"),toggle("response.markdown","تنسيق Markdown"));
      if (id==="memory") grid.append(number("context.max_messages","رسائل السياق",0,30),
        number("retention.conversation_days","أيام الاحتفاظ بالمحادثة",0,365),
        toggle("memory.user_memory_enabled","ذاكرة الأعضاء"),toggle("memory.server_memory_enabled","ذاكرة السيرفر"),
        toggle("context.include_reply_context","تضمين سياق الرد"),toggle("memory.enabled","تشغيل الذاكرة"),
        toggle("memory.creation_enabled","السماح بالحفظ"),toggle("memory.retrieval_enabled","استرجاع الذكريات"));
      if (id==="permissions") grid.append(setting("access.minimum_permission","أدنى صلاحية","",{choices:perms}),
        setting("access.allowed_roles","الرتب المسموحة","",multi(roleChoices())),setting("access.blocked_roles","الرتب المحظورة","",multi(roleChoices())),
        setting("access.allowed_channels","القنوات المسموحة","",multi(textChannels())),setting("access.blocked_channels","القنوات المحظورة","",multi(textChannels())));
      if (id==="security" && state.isGuildOwner) grid.append(
        toggle("safety.instant_owner","تنفيذ فوري للمالك","للطلبات النصية الصريحة أحادية الإجراء. منشن الجميع يبقى خاضعًا للمراجعة."),
        setting("safety.instant_role_ids","رتب التنفيذ الفوري","حتى 25 رتبة. يشمل الحظر والطرد والتايم أوت وإعادة التسمية وقفل القناة وفتحها ومنشن عضو، مع فحص صلاحيات الأمر. اتركها فارغة لإلزام الرتب بالمراجعة.",multi(roleChoices(true))));
      if (id==="security") grid.append(toggle("safety.p1_paused","إيقاف الإجراءات فور الحفظ"),toggle("safety.enabled","السماح بتنفيذ الإجراءات"),
        toggle("safety.dry_run","المعاينة دون تنفيذ"),el("p","p1-help","المراجعة مطلوبة افتراضيًا. المعاينة تمنع التنفيذ حتى للمالك."),
        number("safety.max_action_count","خطوات الطلب",1,5),setting("safety.protected_role_ids","رتب محمية","",multi(roleChoices())),
        setting("safety.protected_channel_ids","قنوات محمية","",multi(state.controlChannels.map(c=>[c.id,c.name]))));
      if (id==="moderation") {
        const categories=Object.entries({spam:"إغراق",harassment:"مضايقة",suspicious_behavior:"سلوك مريب",
          prohibited_content:"محتوى محظور",repeated_violations:"مخالفات متكررة"});
        grid.append(setting("moderation.mode","سياسة المراقبة","تتطلب التنبيهات قناة مخصّصة.",{choices:[
          ["OFF","متوقفة"],["LOG_ONLY","تسجيل فقط"],["ALERT","تنبيه"],["RECOMMEND","توصية"],["AUTO_WITH_CONFIRMATION","مراجعة بشرية"]]}),
          setting("moderation.alert_channel_id","قناة تنبيه المشرفين","اختر قناة خاصة بالإدارة.",{choices:[["","بدون"],...textChannels()]}),
          setting("moderation.channel_ids","القنوات الخاضعة للفحص","",multi(textChannels())),
          setting("moderation.categories","فئات المخالفات","",multi(categories)),
          setting("moderation.confidence_threshold","حد الثقة","بين 0.5 و1",{type:"number",minValue:.5,maxValue:1,step:.01}),
          toggle("moderation.log_findings","تسجيل النتائج"),
          setting("moderation.auto_action_policy","إجراء المراجعة البشرية","يتطلب تفعيل أداة المهلة والموافقة.",{choices:[["NONE","بدون"],["TIMEOUT_MEMBER","مهلة للعضو"]]}),
          number("moderation.timeout_minutes","المهلة بالدقائق",1,10080));
      }
      if (id==="budget") {
        const used=state.analytics.budget;
        group.append(el("p","p1-result","هذا الشهر · "+used.monthly_tokens+" رمز · التكلفة المقدّرة "+used.estimated_cost_usd+" دولار · المتبقي "+used.remaining_usd+" دولار"));
        const money=(key,label,min,max,step=1)=>bind(state.budget,key,label,"",{type:"number",minValue:min,maxValue:max,step});
        grid.append(money("monthly_limit_usd","الحد الشهري بالدولار",1,100000,"any"),
          money("cost_per_million_tokens","تكلفة مليون رمز بالدولار",0,10000,"any"),
          money("request_spike_count","تنبيه عند بلوغ عدد الطلبات",1,100000),
          money("request_spike_window_minutes","نافذة الطلبات بالدقائق",1,1440),
          money("provider_failure_count","عدد أخطاء المزوّد للتنبيه",1,1000),
          money("failure_window_minutes","نافذة الأخطاء بالدقائق",1,1440),
          bind(state.budget,"alerts_enabled","تفعيل تنبيهات الاستهلاك","",{type:"checkbox"}));
      }
      if (id==="limits") for (const [key,title] of Object.entries({user:"العضو",role:"الرتبة",channel:"القناة",guild:"السيرفر",action:"الإجراء",dangerous_action:"الإجراء الحساس"}))
        grid.append(number("rate_limits."+key+".limit","طلبات "+title,1,10000),number("rate_limits."+key+".window_seconds","نافذة "+title,1,86400));
      if (grid.children.length&&!grid.parentNode) group.append(grid);
      if (state.visible.size) group.append(actionButton("استعادة افتراضيات هذه الصفحة",defaults));
      return group;
    }
    function toolsPage(read) {
      const items=read?state.skills:state.registry;
      const form=panelState(state.page);
      const key=item=>read?item.key:item.id;
      const item=items.find(s=>key(s)===form.selected)||items[0];
      const box=card(read?"أذونات القراءة":"سياسة الإجراء","اختر أداة واحدة واحفظ إعداداتها قبل الانتقال.");
      if (!item) return box;
      const fieldFor=(path,...args)=>read?bind(item,path,...args):setting("actions."+item.id+"."+path,...args);
      const picker=field(form,"selected","الأداة",{choices:items.map(i=>[key(i),i.name||key(i)]),onchange:()=>{
        if (changed()&&!confirm("تجاهل تغييرات الأداة الحالية؟")) form.selected=key(item);
        else reset();
        render();
      }});
      box.append(picker,el("p","p1-help",item.description),fieldFor("enabled","تفعيل الأداة",read&&!item.available?"غير متاحة في التشغيل الحالي":"",{type:"checkbox"}),
        fieldFor("allowed_channels","القنوات المسموحة","",multi(textChannels())),fieldFor("allowed_roles","الرتب المسموحة","",multi(roleChoices())));
      if (read) box.append(fieldFor("required_permission","الصلاحية","",{choices:perms}),
        fieldFor("rate_limit.limit","عدد الطلبات","",{type:"number"}),fieldFor("rate_limit.window_seconds","المدة بالثواني","",{type:"number"}));
      else box.append(fieldFor("minimum_role_id","الحد الأدنى للرتبة","",{choices:[["","بدون"],...roleChoices()]}),
        el("p","p1-help","تتطلب إجراءات A1 الموافقة داخل Discord."));
      return box;
    }
    async function fetchMemberMemory(payload) {
      if (state.busy || state.disposed) return;
      state.busy=true;
      root.inert=true;
      try {
        state.memberMemory=await api(payload?"POST":"GET","/member-memory",payload);
        forms.memberMemory=clone(state.memberMemory.profile);
        state.memberMemoryError="";
        if (payload) setToast(payload.action==="forget"?"تم حذف ذاكرتك الشخصية.":"تم حفظ تفضيلاتك.","success");
      } catch (e) {
        state.memberMemoryError=e.message;
        setToast(e.message,"error");
      } finally {
        state.busy=false;
        root.inert=false;
        if (!state.disposed) render();
      }
    }
    function memberMemoryPanel() {
      const box=card("مركز ذاكرة الأعضاء","إحصائيات إجمالية لهذا السيرفر. لا تعرض اللوحة أسماء الأعضاء أو تفضيلاتهم الخاصة.");
      const data=state.memberMemory;
      const draft=panelState("memberMemory");
      box.append(actionButton("تحديث",()=>{
        if (!draft.changed || confirm("تجاهل التغييرات غير المحفوظة؟")) fetchMemberMemory();
      }));
      if (state.memberMemoryError) box.append(el("p","p1-error",state.memberMemoryError));
      if (!data) {
        box.append(el("p","p1-help","لم تُحمّل بيانات الذاكرة بعد."));
        return box;
      }
      const counts=el("div","p1-control-grid");
      for (const [key,label] of [["profiles","ملفات الأعضاء"],["named","أسماء مفضلة"],["interested","ملفات بها اهتمامات"],["shared_names","أسماء متاحة للآخرين"]]) {
        const item=el("article","p1-item");
        item.append(el("small","p1-help",label),el("strong","",String(data.stats[key]||0)));
        counts.append(item);
      }
      box.append(counts,el("h3","","ذاكرتي الشخصية"),el("p","p1-help","هذه تفضيلات حسابك أنت فقط. يمكنك أيضاً تعديلها من خلال الحديث مع A1 في Discord."));
      if (!data.can_save) box.append(el("p","p1-help","حفظ ذاكرة الأعضاء متوقف حالياً. يظل حذف بياناتك متاحاً."));
      const grid=el("div","p1-control-grid");
      const opts={draft:true,disabled:!data.can_save};
      const choices=(items)=>[["","افتراضي"],...items];
      grid.append(
        field(draft,"preferred_name","الاسم المفضل",{...opts,max:40}),
        field(draft,"preferred_name_public","السماح للأعضاء بالسؤال عن اسمي المفضل",{...opts,type:"checkbox"}),
        field(draft,"response_length","طول الرد",{...opts,choices:choices([["short","مختصر"],["long","مفصل"]])}),
        field(draft,"tone_preference","أسلوب الحديث",{...opts,choices:choices([["serious","بدون طقطقة"],["playful","مزاح خفيف"]])}),
        field(draft,"arabic_dialect","اللهجة",{...opts,choices:choices(data.dialect_options.map(x=>[x,x]))}),
        field(draft,"language","اللغة",{...opts,choices:choices([["Arabic","العربية"],["English","English"]])})
      );
      // Native selects produce strings; convert only at the API boundary.
      draft.emoji_usage=String(draft.emoji_usage??-1);
      grid.append(field(draft,"emoji_usage","الإيموجي",{...opts,choices:[["-1","افتراضي"],["0","بدون إيموجي"],["35","باعتدال"]]}));
      const interestList=el("div","p1-control-grid");
      for (const interest of data.interest_options) {
        const check=el("input","");
        check.type="checkbox";
        check.checked=draft.interests.includes(interest);
        check.disabled=!data.can_save;
        check.onchange=()=>{
          if (check.checked && draft.interests.length>=10) {
            check.checked=false; setToast("يمكنك اختيار 10 اهتمامات فقط.","error");return;
          }
          draft.interests=check.checked?[...draft.interests,interest]:draft.interests.filter(x=>x!==interest);
          draft.changed=true;
        };
        interestList.append(controlField(interest,check));
      }
      box.append(grid,el("h3","","اهتماماتي"),interestList);
      box.append(actionButton("حفظ تفضيلاتي",()=>{
        const {changed:unused,...profile}=draft;
        profile.emoji_usage=Number(profile.emoji_usage);
        if (!profile.preferred_name.trim()) profile.preferred_name_public=false;
        fetchMemberMemory({action:"save",profile,revision:data.revision});
      },true,!data.can_save));
      box.append(actionButton("حذف ذاكرتي الشخصية",()=>{
        if (confirm("سيُحذف ملفك وتفضيلاتك وذكرياتك الخاصة وسياق المحادثة المحفوظ في هذا السيرفر. هل أنت متأكد؟"))
          fetchMemberMemory({action:"forget",confirm:true});
      }));
      return box;
    }
    function memoryList() {
      const box=card("الذكريات المحفوظة","الذكريات الجديدة مشتركة على مستوى السيرفر. الحذف نهائي.");
      const draft=panelState("memories");
      async function change(path,payload) {
        if (state.busy) return;
        state.busy=true;
        root.inert=true;
        try {
          await api("POST","/memories"+path,payload);
          if (!path) forms.memories={};
          setToast("تم تحديث الذاكرة.","success");
          if (!state.disposed) await load();
        } catch (e) {setToast(e.message,"error");}
        finally {state.busy=false;root.inert=false;}
      }
      box.append(field(draft,"content","معلومة جديدة",{rows:3,draft:true,max:1000}),
        actionButton("حفظ في ذاكرة السيرفر",()=>change("",{content:draft.content,scope:"SERVER"}),true));
      for (const entry of state.memories) {
        const row=el("article","p1-item");
        row.append(el("small","p1-help",entry.scope),el("p","",entry.content),actionButton("حذف",()=>{
          if (confirm("حذف هذه المعلومة من "+entry.scope+"؟")) change("/"+entry.id+"/delete",{});
        }));
        box.append(row);
      }
      return box;
    }
    function history(audit) {
      const box=card(audit?"تغييرات الإعدادات":"طلبات التنفيذ","الموافقات تتم داخل Discord.");
      box.append(actionButton("تحديث",()=>audit?fetchAudit():load()));
      const list=audit?state.events:state.operations;
      if (!list?.length) box.append(el("p","p1-help",audit&&state.auditStatus||"لا توجد سجلات."));
      for (const item of list||[]) {
        const row=el("article","p1-item");
        row.append(el("strong","",item.action||item.skill||"A1"),el("small","p1-help",[item.created_at,item.status,item.confirmation].filter(Boolean).join(" · ")),
          el("p","",item.detail||item.request||""),el("p","",item.execution_result),el("p","p1-error",item.error));
        box.append(row);
      }
      return box;
    }
    async function fetchAudit() {
      state.events=null;
      state.auditStatus="جارٍ تحميل السجل…";
      render();
      try {state.events=(await api("GET","/audit")).events;state.auditStatus="";}
      catch(e) {state.auditStatus=e.message;}
      if (state.page==="audit") render();
    }
    function navigate(id) {
      if (state.busy || state.disposed) return;
      if (changed()) {
        if (!confirm("تجاهل تغييرات الإعدادات غير المحفوظة؟")) {render();return;}
        reset();
      }
      if (state.page==="memberMemory" && id!=="memberMemory" && forms.memberMemory?.changed) {
        if (!confirm("تجاهل تغييرات ذاكرتك غير المحفوظة؟")) return;
        forms.memberMemory=clone(state.memberMemory.profile);
      }
      state.page=id;
      if (id==="memberMemory" && !forms.memberMemory?.changed) fetchMemberMemory();
      else if (["commands","jobs"].includes(id) && !results[id]?.busy && Date.now()-(results[id]?.loadedAt||0)>10000)
        run(id,id,{action:"list"});
      else if (id==="audit") fetchAudit();
      else render();
      if (root.getBoundingClientRect().top<0) root.scrollIntoView({block:"start"});
    }
    function render() {
      if (state.disposed) return;
      state.visible=new Set();
      const id=state.page;
      const [parent,title,path]=pages.find(([k])=>k===id || Object.hasOwn(tabs[k]||{},id));
      root.dataset.destination=id;
      const head=el("header","p1-head");
      const brand=link("overview","A1 Agent");
      brand.prepend(icon(pages[0][2]));
      const select=el("select","p1-picker");
      select.setAttribute("aria-label","صفحات الوكيل");
      pages.forEach(([k,name])=>select.append(new Option(name,k,false,k===parent)));
      select.onchange=()=>navigate(select.value);
      head.append(brand,select);
      const main=el("div","p1-content");
      if (id!=="overview" && id!=="social") {
        const heading=el("h2","",title);
        heading.prepend(icon(path));
        main.append(heading);
        if (tabs[parent]) {
          const bar=el("nav","p1-tabs");
          for (const [key,label] of Object.entries(tabs[parent])) {
            const tab=link(key,label);
            if (id===key) tab.setAttribute("aria-current","page");
            bar.append(tab);
          }
          main.append(bar);
        }
      }
      const widgets={overview,social:socialPanel,commands:()=>operationsPanel(id),jobs:()=>operationsPanel(id),editor:editorPanel,
        schedule:schedulePanel,build:builderPanel,skills:()=>toolsPage(true),writes:()=>toolsPage(false),memories:memoryList,memberMemory:memberMemoryPanel,
        actions:()=>history(false),audit:()=>history(true),playground:()=>previewPanel(id)};
      main.append(widgets[id]?.()||agentPanel(id)||policyPage(id));
      if (id==="memory") main.append(agentPanel("context"));
      if (id==="permissions" && controlConfig().access.legacy_allowlist_conflict)
        main.prepend(el("p","p1-error","تعارض في قوائم الوصول المحفوظة. يظل الوصول محظورًا حتى تحدّد قائمة قنوات مسموحة وتحفظها."));
      if (id==="personality") main.append(previewPanel(id));
      if (["providers","media","integrations"].includes(id)) main.append(actionButton("استعادة افتراضيات هذه الصفحة",defaults));
      const bar=el("div","p1-dock");
      bar.setAttribute("role","status");
      root.replaceChildren(head,main,bar);
      dock();
    }
    config.guardNavigation(guard);
    window.addEventListener("beforeunload",unload);
    load();
    const socialTimer=setInterval(pollSocial,10000);
    return ()=>{
      clearInterval(socialTimer);
      state.disposed=true;
      config.guardNavigation(null);
      window.removeEventListener("beforeunload",unload);
      root.remove();
    };
  }
  window.PrimeP1Agent=Object.freeze({mount});
})();

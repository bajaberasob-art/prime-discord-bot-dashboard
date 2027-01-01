(() => {
  "use strict";
  const drafts = new Map();
  window.addEventListener("beforeunload", e => {
    if (drafts.size) { e.preventDefault(); e.returnValue = ""; }
  });
  window.aigonMarket = ({el, api, writeApi, guild, channels, roles}) => {
    const root = el("section", {class:"ag-market", dir:"rtl"});
    const url = "api/guild/" + guild.id + "/economy/market";
    let data, current = "1", multi = false, selected = new Set(["1"]), mode = "colors";
    let dirty = false, busy = false;
    const box = (cls, ...content) => el("div", {class:"ag-" + cls}, ...content);
    const btn = (text, onClick, cls="") => el("button", {type:"button", class:"ag-btn " + cls, text, onClick});
    const label = (text, child) => el("label", {}, el("span", {text}), child);
    const option = (value, text) => el("option", {value, text});
    const status = el("span", {role:"status"});
    const save = btn("حفظ الإعدادات", () => submit("save"), "ag-primary");
    const publish = btn("حفظ ونشر اللوحة", () => submit("publish"), "ag-primary");
    const channel = el("select", {}, option("", "اختر قناة النشر"), channels.map(c => option(c.id, "# " + c.name)));
    const priority = el("select", {}, option("", "ترتيب يدوي (بدون رفع تلقائي)"),
      roles.filter(r => String(r.id) !== String(guild.id)).map(r => option(r.id, r.name)));
    priority.onchange = () => {
      data.color_anchor = priority.value.startsWith("legacy:") ? priority.value.slice(7) : "";
      data.color_ceiling = data.color_anchor ? "" : priority.value;
      mark();
    };
    const applyPriority = btn("حفظ وتطبيق ترتيب الألوان الحالية", () => submit("save"));
    const repairId = el("input", {type:"text", dir:"ltr", placeholder:"رابط اللوحة أو معرّف الرسالة"});
    const repair = btn("إصلاح / اعتماد اللوحة", () => submit("repair"));
    const check = btn("فحص اللوحة", checkPanel);
    const stage = box("stage"), badge = box("badge"), editor = box("editor"), board = box("board");
    const notice = (text, error=false) => {
      status.textContent = text;
      status.classList.toggle("ag-error", error);
    };
    const mark = () => {
      dirty = true;
      drafts.set(guild.id, data);
      save.disabled = false;
      notice("تعديلات غير محفوظة");
    };
    const name = key => data?.items?.[key]?.name || (key === "personal" ? "رتبة شخصية" : key.startsWith("r")
      ? (roles.find(r => "r" + r.id === key)?.name || "رتبة غير متاحة") : "اللون " + key);
    const rule = () => ({price:0,level:0,track:"text",waive:false,enabled:true});
    const swatches = new Map();
    const hexFor = key => data.items[key].hex || data.colors[Number(key)-1];
    function reflect() {
      for (const [key, tile] of swatches) {
        tile.setAttribute("aria-pressed", String(selected.has(key)));
        tile.classList.toggle("ag-off", !data.items[key].enabled);
        const item = data.items[key];
        tile.title = name(key) + (data.color_names?.[key] ? " · " + data.color_names[key] : "") + " · " + (item.enabled ? item.price + " AG · LV " + item.level : "متوقف");
      }
    }
    function edit() {
      reflect();
      editor.replaceChildren();
      if (!selected.size) { editor.append("حدّد المنتجات لتعديل شروطها."); return; }
      const keys = [...selected];
      const entry = data.items[current];
      const same = field => keys.every(k => data.items[k][field] === entry[field]);
      const change = (field, value) => {
        for (const key of keys) {
          const r = data.items[key];
          r[field] = value;
          if (field === 'price' && r.sale_price > value) r.sale_price = value;
          if (!r.price || !r.level) r.waive = false;
        }
        reflect();
        mark();
        sync();
      };
      const number = (field, max) => {
        const n = el("input", {type:"number", inputmode:"numeric", min:0, max, step:1,
          placeholder:"متفاوت", value:same(field) ? (entry[field] ?? 0) : ""});
        n.oninput = () => {
          if (!n.value || !n.validity.valid) return;
          change(field, n.valueAsNumber);
        };
        n.onchange = () => {
          if (!n.value || !n.validity.valid) {
            n.value = same(field) ? (entry[field] ?? 0) : "";
            notice("اختر عددًا صحيحًا من صفر إلى " + max, true);
          }
        };
        return n;
      };
      const price = number("price", 1000000000), level = number("level", 10000);
      const track = el("select", {}, option("text","كتابي"), option("voice","صوتي"), option("either","أعلى المستويين"));
      track.value = same("track") ? entry.track : "";
      track.onchange = () => change("track", track.value);
      const toggle = field => {
        const c = el("input", {type:"checkbox",checked:entry[field]});
        c.indeterminate = !same(field);
        c.onchange = () => change(field,c.checked);
        return c;
      };
      const waive = toggle("waive"), enabled = toggle("enabled");
      const accessRole = mode === "colors" ? el("select", {}, option("", "جميع الأعضاء"),
        roles.map(role => option(role.id, role.name))) : null;
      if (accessRole) {
        accessRole.value = same("requires_role") ? (entry.requires_role || "") : "";
        if (!same("requires_role")) accessRole.selectedIndex = -1;
        accessRole.onchange = () => change("requires_role", accessRole.value);
      }
      const days = mode === "roles" ? number("days", 365) : null;
      const automatic = mode === "roles" ? toggle("auto") : null;
      const hint = box("hint");
      function sync() {
        waive.disabled = keys.some(k => !data.items[k].level || !data.items[k].price);
        if (automatic) {
          automatic.disabled = !!entry.days || !entry.level || (!!entry.price && !entry.waive);
          if (automatic.disabled) entry.auto = automatic.checked = false;
        }
        waive.checked = entry.waive;
        waive.indeterminate = !same("waive");
        hint.textContent = keys.length > 1 ? "أي حقل تعدّله هنا يطبّق على المحدد فقط." :
          !entry.enabled ? "لن يقبل المتجر طلبات لهذا المنتج." :
          (entry.price ? entry.price.toLocaleString() + " AG" : "مجانًا") +
          (entry.level ? (entry.waive ? " أو مجانًا من المستوى " : " بعد بلوغ المستوى ") + entry.level : " من أول يوم");
      }
      sync();
      const head = box("item-title", el("strong", {text:keys.length > 1 ? keys.length + " ألوان محددة" : name(current)}), label("متاح",enabled));
      if (mode === "colors" && keys.length === 1) {
        const color = hexFor(current);
        const dot = el("i");
        const secondary = entry.secondary_hex;
        dot.style.background = secondary ? `linear-gradient(115deg, ${color}, ${secondary})` : color;
        head.prepend(dot);
        head.querySelector("strong").append(el("small",{text:secondary ? color + " → " + secondary : color,dir:"ltr"}));
        head.querySelector("strong").append(el("small",{text:data.color_names?.[current] ?
          "اسم الرتبة: " + data.color_names[current] : "يظهر اسم الرتبة بعد الحفظ"}));
      }
      editor.append(head, box("form", label("السعر بالآيغون · AG",price), label("المستوى المطلوب",level)),
        label("نوع المستوى",track), label("اسمح بالشراء المبكر وأعفِ المؤهل من السعر",waive),
        ...(accessRole ? [label("رتبة الوصول للون",accessRole)] : []),
        ...(days ? [label("المدة بالأيام · صفر للدائمة",days)] : []),
        ...(automatic ? [label("منح الرتبة تلقائيًا عند بلوغ المستوى مجانًا",automatic)] : []),
        hint, el("small",{text:"صفر للسعر المجاني أو لإلغاء شرط المستوى. يحتفظ العضو بما اقتناه."}));
      if (keys.length === 1) {
        const productName = el("input",{type:"text",maxlength:60,value:entry.name || "",placeholder:name(current)});
        productName.oninput = () => change("name",productName.value);
        editor.append(label("اسم العرض (اختياري)",productName));
      }
      const rarity = el("select",{},option("common","عادي"),option("rare","نادر"),option("legendary","أسطوري"));
      rarity.value = entry.rarity || "common";
      rarity.onchange = () => change("rarity",rarity.value);
      const sale = number("sale_price",1000000000);
      sale.value = entry.sale_price ?? entry.price;
      sale.oninput = () => {
        if (!sale.value || !sale.validity.valid || keys.some(k=>sale.valueAsNumber > data.items[k].price)) {
          notice("سعر العرض يجب ألا يتجاوز السعر الأصلي.",true); return;
        }
        change("sale_price",sale.valueAsNumber);
      };
      const expiry = el("input",{type:"datetime-local"});
      if (entry.sale_until) {
        const dt = new Date(entry.sale_until*1000);
        expiry.value = new Date(dt.getTime()-dt.getTimezoneOffset()*60000).toISOString().slice(0,16);
      }
      expiry.onchange = () => {
        if (expiry.value && (!Number.isFinite(new Date(expiry.value).getTime()) || new Date(expiry.value).getFullYear()>2099)) {
          notice("تاريخ غير صالح.",true); return;
        }
        for (const k of keys) if (data.items[k].sale_price == null) data.items[k].sale_price=data.items[k].price;
        change("sale_until",expiry.value ? Math.floor(new Date(expiry.value).getTime()/1000) : 0);
      };
      const coupon = el("input",{type:"text",maxlength:32,value:entry.coupon || "",placeholder:"PRIME10",dir:"ltr"});
      coupon.oninput = () => {
        if (!/^[A-Za-z0-9_-]{0,32}$/.test(coupon.value)) return notice("استخدم حروفًا وأرقامًا إنجليزية.",true);
        change("coupon",coupon.value);
      };
      editor.append(el("h3",{text:"التصنيف والعروض والمخزون"}),
        box("form",label("الندرة",rarity),label("الكمية · صفر = غير محدودة",number("stock",1000000))),
        box("form",label("سعر العرض",sale),label("انتهاء العرض · وقت جهازك",expiry)),
        box("form",label("كود الخصم",coupon),label("نسبة خصم الكوبون %",number("coupon_percent",100))),
        box("form",label("عدد المنتجات المدفوعة المختلفة للولاء · صفر للتعطيل",number("loyalty_after",10000)),label("خصم الولاء %",number("loyalty_percent",100))),
        el("small",{text:"امسح تاريخ الانتهاء لإلغاء العرض. الكوبون يطبق على السعر الحالي بعد العرض. المخزون يحتسب عمليات الشراء غير المستردة."}));
      if (mode === "colors") {
        const bundle = el("input",{type:"text",maxlength:40,value:entry.bundle || "",placeholder:"مجموعة الذهب"});
        bundle.oninput = () => change("bundle",bundle.value.trim());
        editor.append(box("form",label("اسم الباقة · نفس الاسم لعدة ألوان",bundle),label("خصم الباقة %",number("bundle_percent",100))));
      }
      if (mode === "roles") editor.append(btn("إزالة من المعروض", () => {
        delete data.items[current]; mark(); selectTab("roles");
      }));
    }
    const orderStates = {reserved:"المبلغ محجوز",sending:"قيد التسليم",complete:"مكتمل",refunded:"ملغى"};
    const orderFilter = el("select", {}, option("all","كل العمليات"), option("pending","قيد المعالجة"),
      option("complete","المكتملة"), option("refunded","الملغاة"));
    let historyRequest = 0;
    function showHistory() {
      const results = box("orders");
      results.setAttribute("aria-live", "polite");
      const refresh = btn("تحديث السجل", fetchOrders);
      board.append(el("h3", {text:"آخر 50 عملية حسب الفلتر"}),
        box("tools",label("حالة العملية",orderFilter),refresh),results);
      orderFilter.onchange = fetchOrders;

      async function fetchOrders() {
        const requestId = ++historyRequest;
        refresh.disabled = true;
        results.textContent = "جارٍ تحميل العمليات…";
        try {
          const response = await api(url + "/orders?status=" + orderFilter.value, {cache:"no-store"});
          if (!response.ok) throw Error();
          const {orders} = await response.json();
          if (historyRequest !== requestId || !results.isConnected) return;
          if (!orders.length) { results.textContent = "لا توجد عمليات بهذه الحالة."; return; }
          results.replaceChildren(...orders.map(order => {
            const cost = order.cost.toLocaleString() + " AG";
            const amount = order.cost === 0 ? "بدون خصم"
              : order.state === "refunded" ? "مسترد · " + cost
              : order.state === "complete" ? "مدفوع · " + cost : "محجوز · " + cost;
            const product = order.product.startsWith("r")
              ? (order.role_name || name(order.product)) : name(order.product);
            return box("order", box("order-main", el("strong",{text:product}),
              el("span",{text:order.member_name || "عضو " + order.buyer}),
              ...(order.days ? [el("small",{text:order.days + " يومًا"})] : []),
              ...(order.payer ? [el("small",{text:"هدية من العضو " + order.payer})] : []),
              el("small",{text:"عملية " + order.id}),
              el("small",{text:new Date(order.created * 1000).toLocaleString("ar")})),
              box("order-meta", el("strong",{text:orderStates[order.state]}), el("span",{text:amount})));
          }));
        } catch {
          if (historyRequest === requestId) results.textContent = "تعذّر تحميل العمليات. جرّب تحديث السجل.";
        } finally {
          if (historyRequest === requestId) refresh.disabled = false;
        }
      }
      fetchOrders();
    }
    async function showTreasury() {
      const content = box("orders", "جارٍ تحميل الخزينة…");
      board.append(content);
      try {
        const response = await api(url + "/treasury", {cache:"no-store"});
        if (!response.ok) throw Error();
        const summary = await response.json();
        const missions = summary.missions.map(mission => box("order",
          box("order-main", el("strong",{text:"مستوى " + (mission.track === "text" ? "كتابي " : "صوتي ") + mission.level}),
            el("small",{text:"مهمة " + mission.id})),
          el("strong",{text:mission.reward.toLocaleString() + " AG"})));
        content.replaceChildren(el("h3",{text:"رصيد الخزينة · " + summary.balance.toLocaleString() + " AG"}),
          btn("تحديث الرصيد والمهام", () => selectTab("treasury")),
          el("h3",{text:"المهام النشطة"}), ...(missions.length ? missions : ["لا توجد مهام نشطة."]));
      } catch {
        content.replaceChildren("تعذّر تحميل الخزينة.", btn("إعادة المحاولة", () => selectTab("treasury")));
      }
    }
    async function showAnalytics() {
      const target=box("orders","جارٍ تحميل الإحصائيات…");
      board.append(target);
      try {
        const response=await api(url+"/analytics",{cache:"no-store"});
        if(!response.ok) throw Error();
        const info=await response.json();
        const completed=info.totals.find(x=>x.state==="complete") || {orders:0,amount:0};
        const returned=info.totals.find(x=>x.state==="refunded") || {orders:0,amount:0};
        target.replaceChildren(el("h3",{text:"إحصائيات المتجر"}),
          box("order",el("strong",{text:"إجمالي العمليات المكتملة"}),el("span",{text:completed.orders.toLocaleString()})),
          box("order",el("strong",{text:"إجمالي المدفوعات المكتملة"}),el("span",{text:completed.amount.toLocaleString()+" AG"})),
          box("order",el("strong",{text:"المبالغ المستردة"}),el("span",{text:returned.amount.toLocaleString()+" AG"})),
          el("h3",{text:"الأكثر اقتناءً حسب عدد المشترين"}),
          ...info.top.map(x=>box("order",el("strong",{text:data.items[x.product]?.name || name(x.product)}),el("span",{text:x.buyers+" عضو · "+x.amount.toLocaleString()+" AG"}))),
          el("h3",{text:"سجل تعديلات الإدارة"}),
          ...info.audit.map(x=>box("order",el("strong",{text:"نسخة "+x.revision+" · "+({save:"حفظ",publish:"نشر / اعتماد",stop:"إيقاف"}[x.action] || x.action)}),
            el("small",{text:x.editor+" · "+new Date(x.created*1000).toLocaleString("ar")}))),
          btn("تحديث الإحصائيات",()=>selectTab("analytics")));
      } catch {target.replaceChildren("تعذّر تحميل الإحصائيات.",btn("إعادة المحاولة",()=>selectTab("analytics")));}
    }
    function selectTab(tab) {
      mode = tab; multi = false; swatches.clear(); board.replaceChildren();
      for (const b of nav.children) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
      const history = tab === "orders" || tab === "treasury" || tab === "analytics";
      board.parentElement.classList.toggle("ag-history", history);
      editor.hidden = history;
      if (tab === "orders") { showHistory(); return; }
      if (tab === "treasury") { showTreasury(); return; }
      if (tab === "analytics") { showAnalytics(); return; }
      if (tab === "colors") {
        current = "1"; selected = new Set([current]);
        const group = btn("تحديد عدة ألوان", () => {
          multi = !multi; selected = multi ? new Set() : new Set([current]);
          group.textContent = multi ? "تحديد فردي" : "تحديد عدة ألوان"; edit();
        });
        const all = btn("تحديد الكل", () => {
          multi = true; group.textContent = "تحديد فردي"; selected = new Set(swatches.keys()); edit();
        });
        const grid = box("grid");
        const colorKeys = Object.keys(data.items).filter(key => /^\d+$/.test(key)).sort((a,b) => Number(a)-Number(b));
        colorKeys.forEach(key => {
          const hex = hexFor(key);
          const tile = btn(key, () => {
            if (!multi) selected.clear();
            if (selected.has(key)) selected.delete(key); else selected.add(key);
            current = selected.has(key) ? key : [...selected][0] || key;
            edit();
          });
          tile.setAttribute("aria-label",name(key));
          tile.style.backgroundColor = hex;
          const secondary = data.items[key].secondary_hex;
          if (secondary) tile.style.backgroundImage = `linear-gradient(115deg, ${hex}, ${secondary})`;
          const linear = hex.match(/[a-f\d]{2}/gi).map(v => ((parseInt(v,16)/255+.055)/1.055)**2.4);
          tile.style.color = linear.reduce((a,v,j) => a+v*[.2126,.7152,.0722][j],0) > .19 ? "#090a0e" : "white";
          swatches.set(key,tile); grid.append(tile);
        });
        const number = el("input", {type:"number", min:91, max:999, step:1, inputmode:"numeric", placeholder:"91"});
        const color = el("input", {type:"color", value:"#c493e5"});
        const gradient = el("input", {type:"checkbox"});
        const second = el("input", {type:"color", value:"#3f66ed"});
        const secondField = label("اللون الثاني", second);
        secondField.hidden = true;
        const sample = box("gradient-sample", el("strong", {text:"AIGES", dir:"ltr"}));
        function previewStyle() {
          secondField.hidden = !gradient.checked;
          sample.firstChild.style.backgroundImage = gradient.checked
            ? `linear-gradient(105deg, ${color.value}, ${second.value})`
            : `linear-gradient(${color.value}, ${color.value})`;
        }
        for (const input of [color,second,gradient]) input.addEventListener("input", previewStyle);
        previewStyle();
        const preset = (title, primary, secondary) => btn(title, () => {
          gradient.checked = true;
          color.value = primary;
          second.value = secondary;
          previewStyle();
        });
        const presets = box("tools", preset("ذهبي وعنبري", "#FFF0A0", "#BD6D21"),
          preset("فيروزي وأزرق", "#65F4D0", "#5080FF"), preset("وردي وبنفسجي", "#FF96D8", "#9460FF"));
        const add = btn("إضافة لون خاص", () => {
          const key = String(number.valueAsNumber);
          if (!number.value || !number.validity.valid || data.items[key] || colorKeys.length >= 130) {
            notice("أدخل رقمًا غير مستخدم من 91 إلى 999. الحد 40 لونًا خاصًا.", true);
            return;
          }
          if (gradient.checked && color.value === second.value) {
            notice("اختر درجتين مختلفتين للتدرّج.", true);
            return;
          }
          data.items[key] = {...rule(), hex:color.value.toUpperCase(),
            ...(gradient.checked ? {secondary_hex:second.value.toUpperCase()} : {})};
          mark();
          selectTab("colors");
          current = key;
          selected = new Set([key]);
          edit();
        });
        const custom = el("details", {class:"ag-custom-colors"}, el("summary", {text:"إضافة لون خاص"}),
          box("tools", label("رقم اللون", number), label("اللون الأساسي", color),
            label("تدرّج لونين", gradient), secondField, add),
          sample, presets,
          !data.gradients ? el("small",{class:"ag-hint",text:"سيرفرك يحتاج ميزة ألوان الرتب المحسّنة في Discord قبل نشر التدرّج. تقدر تحفظه الآن."}) : null,
          el("small", {text:"الرقم ودرجته ثابتان بعد الحفظ. يظهر اللون للأعضاء المؤهلين في قائمة الألوان الإضافية."}));
        board.append(box("tools",group,all),grid,custom);
      } else if (tab === "roles") {
        const keys = Object.keys(data.items).filter(k=>k.startsWith("r"));
        const choose = el("select",{},option("","اختر رتبة تجميلية"),roles.filter(r=>!data.items["r"+r.id]).map(r=>option(r.id,r.name)));
        board.append(el("h3",{text:"رتب السيرفر"}),el("p",{text:"اختر رتبًا مستقلة بلا صلاحيات أو أذونات خاصة بالقنوات، تحت رتبة البوت. لا تضف رتبًا تستخدمها أنظمة الإدارة."}),
          box("tools",choose,btn("إضافة",()=>{
            if (!choose.value || keys.length >= 25) return notice("اختر رتبة. الحد 25 رتبة.",true);
            const key = "r" + choose.value;
            data.items[key] = rule(); current = key; mark(); selectTab("roles");
          })));
        current = keys.includes(current) ? current : keys[0];
        keys.forEach(k=>{
          const b = btn(name(k),()=>{current = k; selected = new Set([k]); edit();});
          board.append(b); swatches.set(k,b);
        });
        selected = new Set(current ? [current] : []);
      } else {
        current = "personal"; selected = new Set([current]);
        data.items.personal ??= {...rule(),enabled:false};
        board.append(el("h3",{text:"رتبة باسم العضو ولونه"}), el("p",{text:"العضو يختار اسمًا غير مستخدم ورقم لون من اللوحة. ينشئ البوت رتبة تجميلية واحدة له عند الاستلام. لا تمنح الرتبة أي صلاحيات."}));
      }
      edit();
    }
    const nav = box("nav");
    for (const [key,title] of [["colors","الألوان"],["roles","الرتب"],["personal","الرتبة الشخصية"],["orders","سجل العمليات"],["treasury","الخزينة والمهام"],["analytics","الإحصائيات"]]) {
      const b = btn(title,()=>selectTab(key)); b.dataset.mode = key; nav.append(b);
    }
    const stop = btn("إيقاف اللوحة",()=>submit("stop"));
    function summary() {
      badge.replaceChildren(data.message ? el("a", {href:"https://discord.com/channels/"+guild.id+"/"+data.channel+"/"+data.message, target:"_blank",rel:"noopener",text:"فتح اللوحة المعتمدة ↗"}) : "غير منشورة");
      stop.hidden = !data.message;
      repair.textContent = data.revision ? "إصلاح / اعتماد اللوحة" : "استعادة واعتماد اللوحة";
      channel.value = data.channel;
      const ceiling = data.color_ceiling || "";
      const anchor = data.color_anchor || "";
      if (ceiling && !Array.from(priority.options).some(o => o.value === ceiling)) {
        priority.append(option(ceiling, "الحد الأعلى غير موجود — اختر بديلًا"));
      }
      if (anchor && !Array.from(priority.options).some(o => o.value === "legacy:" + anchor)) {
        const role = roles.find(r => String(r.id) === anchor);
        priority.append(option("legacy:" + anchor, "الإعداد السابق: فوق " + (role?.name || "رتبة غير موجودة")));
      }
      priority.value = ceiling || (anchor ? "legacy:" + anchor : "");
      save.disabled = !dirty;
    }
    async function submit(action) {
      if (busy) return;
      if (action === "repair" && !data.revision) action = "recover";
      const adopting = action === "repair" || action === "recover";
      if (action === "publish" && !channel.value) return notice("اختر قناة للنشر أولًا.",true);
      if (["stop","repair"].includes(action) && dirty) return notice("احفظ التعديلات أو تجاهلها أولًا.",true);
      let repairChannel = channel.value, repairMessage = repairId.value.trim();
      if (adopting && repairMessage) {
        const link = /^https:\/\/discord\.com\/channels\/(\d+)\/(\d+)\/(\d+)\/?$/.exec(repairMessage);
        if (link) {
          if (link[1] !== String(guild.id)) return notice("الرابط لسيرفر مختلف.",true);
          repairChannel = link[2]; repairMessage = link[3];
        }
        if (!repairChannel || !/^\d{15,20}$/.test(repairMessage)) return notice("اختر قناة وأدخل رابطًا أو معرّف رسالة صحيحًا.",true);
      }
      if (adopting && !repairMessage && !data.message) return notice("أدخل رابط لوحة AIGON الموجودة أو انشر لوحة جديدة.",true);
      const confirmCatalog = !data.revision && ["save","publish","recover"].includes(action);
      if (confirmCatalog) {
        if (!confirm("لا يوجد كتالوج محفوظ. إذا توفرت نسخة احتياطية، استعدها أولًا. وإلا راجع كل الأسعار والشروط هنا: الأرقام الافتراضية مجانية. هل تؤكد اعتماد الأسعار الحالية؟ لن يتغير رصيد أو سجل مشتريات أو رتب الأعضاء بهذه العملية.")) return;
      } else if (action !== "save" && !confirm(action === "stop" ? "إيقاف اللوحة مع حفظ المقتنيات؟" : action === "repair" ?
        "اعتماد اللوحة المحددة وإعادة أزرارها دون تغيير الأسعار أو المقتنيات؟" :
        data.message && data.channel === channel.value ? "تحديث لوحة المتجر في القناة نفسها؟" :
        "نشر لوحة المتجر في " + channel.selectedOptions[0].textContent + "؟")) return;
      busy = true; stage.inert = true; notice("جارٍ الحفظ…");
      try {
        const response = await writeApi(url,{action,revision:data.revision,items:data.items,color_anchor:data.color_anchor || "",color_ceiling:data.color_ceiling || "",
          channel:adopting ? repairChannel : channel.value,
          ...(adopting && repairMessage ? {message:repairMessage} : {}),
          ...(confirmCatalog ? {confirm_catalog:true} : {})});
        const result = await response.json();
        if (!response.ok) throw Error(result.message || "تعذّر حفظ اللوحة.");
        Object.assign(data,result);
        dirty = false; drafts.delete(guild.id);
        summary(); selectTab(mode);
        if (adopting) repairId.value = "";
        const published = result.reused ? "تم تحديث اللوحة الحالية على نفس الرابط" : "تم نشر اللوحة وتفعيل أزرارها";
        notice(result.warning || ({save:result.color_sync ? `حُفظ الحد الأعلى وتم التحقق من ترتيب ${result.color_sync.count} رتبة لون` : "حُفظت الإعدادات",publish:published,repair:"تم اعتماد اللوحة وتفعيل أزرارها",recover:"تم حفظ الكتالوج المعتمد واستعادة اللوحة القديمة",stop:"أُوقفت اللوحة"})[action], !!result.warning || result.panel_ready === false);
      } catch (e) { notice(e.message || "خطأ في الاتصال",true); }
      finally { busy = false; stage.inert = false; }
    }
    async function checkPanel() {
      if (busy) return;
      busy = true;
      check.disabled = true;
      notice("جارٍ التحقق من اللوحة في Discord…");
      try {
        const response = await api(url + "/panel-status", {cache:"no-store"});
        const result = await response.json();
        if (!response.ok) throw Error(result.message || "تعذّر فحص اللوحة.");
        notice(result.message, result.state !== "active");
      } catch (e) { notice(e.message || "تعذّر فحص اللوحة.", true); }
      finally { busy = false; check.disabled = false; }
    }
    async function load() {
      root.replaceChildren("جارٍ تحميل المتجر…");
      try {
        const response = await api(url,{cache:"no-store"});
        if (response.status === 403) { root.replaceChildren("إدارة الرتب والأسعار والنشر متاحة لمالك السيرفر."); return; }
        if (!response.ok) throw Error();
        const fresh = await response.json();
        data = drafts.get(guild.id) || fresh;
        dirty = drafts.has(guild.id);
        const discard = btn("إعادة التحميل",()=>{
          if (!dirty || confirm("تجاهل التعديلات غير المحفوظة؟")) { drafts.delete(guild.id); load(); }
        });
        stage.replaceChildren(box("hero", el("img",{src:"static/aigon.webp",alt:"",width:86,height:86}),
          box("heading",el("small",{text:"AIGES  /  AIGON",dir:"ltr"}),el("h2",{text:"متجر الألوان والرتب"})),badge),
          nav, box("body",board,editor),
          box("publish", label("الحد الأعلى لرتب الألوان (أسفل الرتبة المختارة)", priority), applyPriority,
            el("small",{text:"اختر الرتبة التي تريد أن تتجمع الألوان مباشرة تحتها وفوق الرتب العادية. يمكن اختيار رتبة فوق الإدارة أو الدعم، حتى أعلى رتبة للبوت. الألوان بلا صلاحيات إضافية، لكن رفعها قد يؤثر على قدرة الإدارة على الإشراف على الأعضاء بسبب تسلسل رتب Discord. الحفظ يطبّق على الألوان الحالية والجديدة."})),
          box("publish", el("a",{href:"static/aigon-colors.png",target:"_blank",rel:"noopener",text:"معاينة صورة الألوان ↗"}),
            label("قناة اللوحة",channel),publish,stop),
          box("publish", check, label("استعادة لوحة موجودة (اختياري)", repairId), repair,
            el("small",{text:"الصق رابط لوحة AIGON القديمة لاعتمادها. إذا فقدت الإعدادات ولم تتوفر نسخة احتياطية، راجع الأسعار هنا ثم اضغط استعادة واعتماد اللوحة."})),
          el("small",{text:"ترتيب الرتب في Discord يحدد اللون الظاهر. الحفظ يحدّث الشروط فورًا. النشر يثبت معرّف اللوحة قبل ظهور الأزرار."}));
        root.replaceChildren(stage,box("footer",status,discard,save));
        summary(); selectTab("colors");
        notice(dirty ? "تعديلات غير محفوظة" : data.revision ? "الإعدادات جاهزة" :
          "الكتالوج غير محفوظ. استعد نسخة احتياطية إن توفرت، أو راجع الأسعار والشروط ثم اعتمد اللوحة القديمة أو انشر جديدة.", !dirty && !data.revision);
      } catch { root.replaceChildren("تعذّر تحميل المتجر.",btn("حاول مجددًا",load)); }
    }
    const observer = new IntersectionObserver(entries=>{
      if (entries.some(e=>e.isIntersecting)) { observer.disconnect(); load(); }
    });
    observer.observe(root);
    return root;
  };
})();


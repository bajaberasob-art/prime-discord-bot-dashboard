(() => {
  "use strict";
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    n.className = cls || "";
    if (text != null) n.textContent = text;
    return n;
  };
  const events = {
    join: "انضمام عضو",
    text: "ترقية كتابية",
    voice: "ترقية صوتية",
    daily: "موعد يومي",
    weekly: "موعد أسبوعي",
    raid: "انضمامات خلال دقيقة",
    sla: "تذاكر تنتظر أكثر من ساعة",
    project: "اكتمال مشروع",
  };
  const actions = {
    post: "رسالة",
    points: "نقاط للعضو",
    digest: "نشرة الألعاب",
    advice: "توصية للإدارة",
    tournament: "بطولة وتسجيل",
  };
  const labels = {
    enabled: "تفعيل المجتمع وأمر .برايم",
    dual: "اعتماد تعديلات الاستوديو والأوامر الجماعية بمسؤول ثانٍ",
    world: "المشاركة في كأس السيرفرات وإظهار رقم السيرفر",
    channel: "قناة النشر",
    staff: "قناة إدارة خاصة",
    greeting: "تحية P1",
    edition: "اسم الإصدار",
    price: "سعر النسخة",
    stock: "الحد الأقصى للنسخ",
    reward: "نقاط لكل درجة عند الاستلام (0–10)",
    project: "اسم المشروع",
    goal: "هدف التمويل",
    question: "الألغاز (افصل المراحل بعلامة |)",
    answer: "الإجابات بنفس الترتيب والفاصل",
    rules: "قواعد الأتمتة",
    responses: "الردود",
    aliases: "مرادفات P1",
  };
  const tabs = [
    "البداية",
    "الأتمتة",
    "P1 والأوامر",
    "الموسم والسوق",
    "الفريق والقضايا",
    "مختبر النشاط",
    "المراجعة",
  ];
  const stamp = (n) => new Date(n * 1000).toLocaleString("ar-YE");
  window.PrimeStudio = async (
    host,
    { guildId, api, writeApi, readJson, navigate, views },
  ) => {
    const url = "api/guild/" + guildId + "/community-os";
    let data,
      cfg,
      tab = 0,
      busy = false;
    const msg = el("div", "os-msg");
    msg.role = "status";
    const say = (t) => {
      msg.textContent = t;
      msg.scrollIntoView({ block: "nearest" });
    };
    const button = (t, f, active = false) => {
      const b = el("button", active ? "os-active" : "", t);
      b.type = "button";
      b.onclick = async () => {
        if (busy) return;
        try {
          await f();
        } catch (e) {
          say(e.message);
        }
      };
      return b;
    };
    const field = (parent, obj, key, label, options, type) => {
      const box = el("label", "os-field", label || labels[key]),
        input = el(options ? "select" : type === "area" ? "textarea" : "input");
      if (options)
        for (const [id, name] of Object.entries(options))
          input.add(new Option(name, id));
      if (!options && type !== "area")
        input.type =
          type ||
          (typeof obj[key] === "number"
            ? "number"
            : typeof obj[key] === "boolean"
              ? "checkbox"
              : "text");
      if (input.type === "checkbox") input.checked = obj[key];
      else input.value = obj[key] ?? "";
      input.oninput = () => {
        obj[key] =
          input.type === "checkbox"
            ? input.checked
            : input.type === "number"
              ? Number(input.value)
              : input.value;
      };
      box.append(input);
      parent.append(box);
      return input;
    };
    const post = async (op, values = {}) => {
      busy = true;
      try {
        const res = await writeApi(url, { op, ...values }),
          body = await readJson(res, {});
        if (!res.ok) throw Error(body.error || "تعذر إتمام العملية");
        return body.result;
      } finally {
        busy = false;
      }
    };
    const alertsKey = "prime-alerts-" + guildId;
    let previousAlerts = "";
    async function poll() {
      if (!host.isConnected) return;
      try {
        if (
          localStorage.getItem(alertsKey) === "yes" &&
          window.Notification?.permission === "granted"
        ) {
          const res = await api("api/guild/" + guildId + "/control-center", {
            cache: "no-store",
          });
          if (res.ok) {
            const info = await readJson(res, {});
            const summary = (info.alerts || [])
              .map((a) => a.label + " • " + a.count)
              .join(" | ");
            if (
              summary &&
              summary !== previousAlerts &&
              host.isConnected &&
              localStorage.getItem(alertsKey) === "yes"
            ) {
              const registration =
                await navigator.serviceWorker?.getRegistration();
              if (registration)
                await registration.showNotification("PRIME • تنبيهات الإدارة", {
                  body: summary,
                  tag: alertsKey,
                });
            }
            previousAlerts = summary;
          }
        }
      } catch {
      } finally {
        if (host.isConnected) setTimeout(poll, 120000);
      }
    }
    const load = async () => {
      host.textContent = "جارٍ جلب الإعدادات…";
      const response = await api(url, { cache: "no-store" });
      if (!response.ok) throw Error("تعذر فتح الاستوديو. يلزم وصول إداري.");
      data = await readJson(response, {});
      cfg = structuredClone(data.config);
      render();
    };
    const channels = () =>
      Object.fromEntries([
        ["", "اختر القناة"],
        ...data.channels.map((x) => [x.id, "# " + x.name]),
      ]);
    const roles = () =>
      Object.fromEntries([
        ["", "الجميع"],
        ...data.roles.map((x) => [x.id, x.name]),
      ]);
    function render() {
      const title = el("header", "os-head");
      title.append(
        el("strong", "", "استوديو برايم"),
        el(
          "span",
          "",
          (data.config.enabled ? "نشط" : "متوقف") +
            " · نسخة " +
            data.config.revision,
        ),
      );
      const nav = el("nav", "os-row");
      tabs.forEach((name, i) =>
        nav.append(
          button(
            name,
            () => {
              tab = i;
              render();
            },
            tab === i,
          ),
        ),
      );
      const content = el("div", "os-content");
      msg.textContent = "";
      host.replaceChildren(title, nav, msg, content);
      function card(title, hint) {
        const box = el("section", "os-card");
        box.append(el("h3", "", title));
        if (hint) box.append(el("p", "", hint));
        const body = el("div", "os-grid");
        box.append(body);
        content.append(box);
        return body;
      }
      const line = (box, text) => box.append(el("div", "os-line", text));
      const options = (box, keys) => keys.forEach((k) => field(box, cfg, k));
      const diff = (from, to) =>
        Object.keys(labels)
          .filter((k) => JSON.stringify(from[k]) !== JSON.stringify(to[k]))
          .map((k) => labels[k] + " ← " + JSON.stringify(to[k]))
          .join("\n") || "لا توجد تغييرات";
      if (tab === 0) {
        const base = card(
          "تشغيل المجتمع",
          "بعد النشر اكتب .برايم في السيرفر. تظهر النتائج لصاحب الطلب داخل القناة. الموافقة الثنائية تشمل massban وmasskick وmassmute وroleall وremoveroleall وmassrole عند تشغيل المجتمع.",
        );
        options(base, ["enabled", "dual", "world"]);
        if (window.Notification && navigator.serviceWorker)
          base.append(
            button(
              localStorage.getItem(alertsKey) === "yes"
                ? "إيقاف التنبيهات"
                : "تنبيهات أثناء فتح الاستوديو",
              async () => {
                if (localStorage.getItem(alertsKey) === "yes")
                  localStorage.removeItem(alertsKey);
                else if ((await Notification.requestPermission()) === "granted")
                  localStorage.setItem(alertsKey, "yes");
                else return say("الإشعارات غير مسموحة في المتصفح");
                render();
              },
            ),
          );
        field(base, cfg, "channel", null, channels());
        field(base, cfg, "staff", null, channels());
        if (data.draft)
          base.append(
            button("فتح مسودتي", () => {
              cfg = structuredClone(data.draft);
              render();
              say("تم فتح النسخة المحفوظة. راجع التغييرات قبل النشر.");
            }),
          );
        const search = card(
          "انتقال سريع",
          "ابحث عن الأقسام أو اضغط بحث في السيرفر للألعاب والأوامر المهيأة والأعضاء والتذاكر والسجل المالي والمنتجات. تفتح النتائج القسم المعني. احفظ المسودة قبل المغادرة.",
        );
        const q = field(search, { q: "" }, "q", "بحث"),
          out = el("div", "os-row os-wide");
        search.append(
          button("بحث في السيرفر", async () => {
            const matches = await post("search", { q: q.value });
            out.replaceChildren();
            if (!matches.length) line(out, "لا توجد نتائج ظاهرة لك");
            matches.forEach((m) =>
              out.append(button(m.label, () => navigate(m.view))),
            );
          }),
          out,
        );
        q.oninput = () => {
          const query = q.value.trim().toLowerCase();
          out.replaceChildren();
          for (const [k, v] of Object.entries(views))
            if (query && (v.label + v.hint).toLowerCase().includes(query))
              out.append(button(v.label, () => navigate(k)));
          for (const [k, v] of Object.entries(labels))
            if (query && v.toLowerCase().includes(query))
              out.append(
                button(v, () => {
                  tab =
                    k === "rules"
                      ? 1
                      : ["greeting", "responses", "aliases"].includes(k)
                        ? 2
                        : [
                              "enabled",
                              "dual",
                              "world",
                              "staff",
                              "channel",
                            ].includes(k)
                          ? 0
                          : 3;
                  render();
                }),
              );
        };
        const home = card(
          "مؤشراتك",
          "رتّب البطاقات بالسحب أو بزر التقديم. يُحفظ الترتيب في هذا المتصفح.",
        );
        const widgets = {
          team: "ترتيب الفرق\n" + data.team,
          total: "أرصدة المحافظ والبنوك\n" + data.stats.total,
          staff:
            "دوام نشط\n" +
            Object.values(data.shifts).filter((x) => x.active).length,
          rules: "القواعد المنشورة\n" + data.config.rules.length,
        };
        const key = "prime-os-home-" + guildId;
        let order = Object.keys(widgets);
        try {
          const saved = JSON.parse(localStorage.getItem(key));
          if (
            Array.isArray(saved) &&
            saved.slice().sort().join() === order.slice().sort().join()
          )
            order = saved;
        } catch {}
        const move = (from, to) => {
          if (!order.includes(from)) return;
          order.splice(to, 0, order.splice(order.indexOf(from), 1)[0]);
          localStorage.setItem(key, JSON.stringify(order));
          render();
        };
        order.forEach((k, i) => {
          const w = el("div", "os-widget", widgets[k]);
          w.draggable = true;
          w.ondragstart = (e) => e.dataTransfer.setData("text/plain", k);
          w.ondragover = (e) => e.preventDefault();
          w.ondrop = (e) => {
            e.preventDefault();
            move(e.dataTransfer.getData("text/plain"), i);
          };
          if (i) w.append(button("تقديم", () => move(k, i - 1)));
          home.append(w);
        });
      }
      if (tab === 1) {
        const templates = card(
          "قوالب جاهزة",
          "المواعيد بتوقيت عدن. عند الترقية ينطبق الحد على المستوى الجديد، ويدفع النظام مكافأة واحدة لكل مستوى ونوع.",
        );
        const add = (event, action, text, threshold = 1) => {
          cfg.rules.push({
            event,
            action,
            text,
            threshold,
            role: "",
            hour: 21,
            day: 3,
            amount: 16,
          });
          render();
        };
        [
          [
            "رحلة الترحيب",
            "join",
            "post",
            "أهلاً {member}، افتح الدليل وابدأ باختيار اهتمامك.",
          ],
          ["مكافأة مستوى", "text", "points", "ترقية", 5],
          ["بطولة الخميس", "weekly", "tournament", "بطولة الخميس"],
          ["إذاعة الجمعة", "weekly", "digest", "هذا أسبوعنا"],
          ["توصية يومية", "daily", "advice", "ملخص المجتمع"],
          ["تنبيه تذاكر", "sla", "post", "تذاكر متأخرة • {value}"],
          [
            "إنذار انضمام",
            "raid",
            "post",
            "انضم {value} خلال دقيقة، راجع الحماية",
            8,
          ],
          ["مشروع مكتمل", "project", "post", "حققنا الهدف • {value}"],
        ].forEach(([name, ...args]) =>
          templates.append(
            button(name, () => {
              add(...args);
              if (name === "إذاعة الجمعة") {
                cfg.rules.at(-1).day = 4;
                render();
              }
            }),
          ),
        );
        cfg.rules.forEach((r, i) => {
          const b = card("قاعدة " + (i + 1));
          field(b, r, "event", "عندما", events).onchange = render;
          field(b, r, "action", "الإجراء", actions).onchange = render;
          if (["daily", "weekly"].includes(r.event))
            field(b, r, "hour", "الساعة 0–23");
          if (r.event === "weekly")
            field(b, r, "day", "اليوم", [
              "الإثنين",
              "الثلاثاء",
              "الأربعاء",
              "الخميس",
              "الجمعة",
              "السبت",
              "الأحد",
            ]);
          if (["text", "voice", "raid", "sla"].includes(r.event))
            field(b, r, "threshold", "الحد الأدنى");
          if (["join", "text", "voice"].includes(r.event))
            field(b, r, "role", "الرتبة المطلوبة", roles());
          if (["points", "tournament"].includes(r.action))
            field(
              b,
              r,
              "amount",
              r.action === "points" ? "النقاط" : "عدد المقاعد",
            );
          const text = field(b, r, "text", "المحتوى أو العنوان");
          const preview = el("div", "os-preview");
          const paint = () =>
            (preview.textContent =
              "PRIME  •  الآن\n" +
              r.text
                .replaceAll("{member}", "@عضو")
                .replaceAll("{value}", "20"));
          text.addEventListener("input", paint);
          paint();
          b.append(
            preview,
            button("حذف القاعدة", () => {
              cfg.rules.splice(i, 1);
              render();
            }),
          );
        });
        const b = card("محاكاة بلا تنفيذ"),
          sim = {
            event: "join",
            role: "",
            value: 20,
            when: new Date(Date.now() + 10800000).toISOString().slice(0, 16),
          };
        field(b, sim, "event", "الحدث", events);
        field(b, sim, "value", "القيمة");
        field(b, sim, "role", "الرتبة", roles());
        field(b, sim, "when", "الوقت", null, "datetime-local");
        b.append(
          button("اختبار المسودة", async () => {
            const res = await post("simulate", { config: cfg, ...sim });
            say(
              res.map((r) => actions[r.action] + " · " + r.text).join("\n") ||
                "لم تنطبق أي قاعدة",
            );
          }),
        );
        const share = card(
            "مشاركة القواعد",
            "الاستيراد يغيّر المسودة فقط. راجع القنوات والرتب قبل النشر.",
          ),
          bundle = { code: "" };
        const area = field(share, bundle, "code", "حزمة JSON", null, "area");
        share.append(
          button("تصدير", () => {
            area.value = JSON.stringify(cfg.rules);
            area.select();
          }),
          button("استيراد", async () => {
            const rules = JSON.parse(area.value);
            await post("simulate", { ...sim, config: { ...cfg, rules } });
            cfg.rules = rules;
            render();
          }),
        );
      }
      if (tab === 2) {
        const b = card(
          "لغة P1",
          "كل سطر مرادف معتمد مثل هجد=timeout. يحتفظ P1 بفحوص الصلاحيات والتأكيد.",
        );
        field(b, cfg, "greeting");
        field(b, cfg, "aliases", null, null, "area");
        const replies = card(
          "أوامر محلية",
          "يكتب العضو P1 ثم اسم الأمر. أمثلة مدمجة • وش فاتني، جهز نموذج إدارة، افتح بطولة الجمعة.",
        );
        replies.append(
          button("إضافة رد", () => {
            cfg.responses.push({ name: "", text: "" });
            render();
          }),
        );
        cfg.responses.forEach((r, i) => {
          const row = card("رد " + (i + 1));
          field(row, r, "name", "العبارة");
          field(row, r, "text", "الرد");
          row.append(
            button("إزالة", () => {
              cfg.responses.splice(i, 1);
              render();
            }),
          );
        });
        const k = card(
            "اعتماد حل من تذكرة",
            "حرّر الحل يدوياً واحذف الأسماء والبيانات الخاصة. ينشر هذا الزر المعرفة مباشرة.",
          ),
          article = { title: "", text: "", approved: false };
        const title = field(k, article, "title", "العنوان");
        const solution = field(k, article, "text", "الحل", null, "area");
        const approved = field(
          k,
          article,
          "approved",
          "راجعت النص وأسمح بنشره",
        );
        const suggestions = el("div", "os-wide os-row");
        k.append(
          button("اقتراح من التذاكر المتكررة", async () => {
            const items = await post("solutions");
            suggestions.replaceChildren();
            if (!items.length)
              line(suggestions, "لا توجد تذاكر متكررة بسبب إغلاق مفصل");
            for (const item of items)
              suggestions.append(
                button(item.title + " × " + item.count, () => {
                  title.value = article.title = item.title;
                  solution.value = article.text = item.text;
                  approved.checked = article.approved = false;
                }),
              );
          }),
          suggestions,
        );
        k.append(
          button("إضافة للمعرفة", async () =>
            say(await post("knowledge", article)),
          ),
        );
      }
      if (tab === 3) {
        options(
          card(
            "الموسم والتحديات",
            "درجة لكل يوم نشاط ولكل مباراة مصنّفة ولكل فوز، حتى 50. تضاف الأوسمة عند الاستلام.",
          ),
          ["reward", "question", "answer"],
        );
        options(
          card(
            "المقتنيات والمشروع",
            "كل اسم إصدار له ترقيم مستمر. تغيير اسم المشروع يبدأ رصيداً مستقلاً. المساهمات تخصم فوراً من المحفظة.",
          ),
          ["edition", "price", "stock", "project", "goal"],
        );
        const market = card(
          "حركة المحفظة خلال أسبوع",
          "إجمالي الأرصدة " + data.stats.total,
        );
        line(
          market,
          data.stats.growth == null
            ? "تظهر مقارنة المعروض النقدي بعد أسبوع من القياس"
            : "تغيّر المعروض النقدي " +
                data.stats.growth +
                "% • " +
                (data.stats.growth > 15
                  ? "راجع مصادر المنح وحدود المكافآت"
                  : "راقب حجم التداول إلى جانب الأرصدة"),
        );
        const large = card("أكبر خمس حركات مسجلة");
        (data.stats.largest || []).forEach((row) =>
          line(
            large,
            row.action + " · " + row.amount + " نقطة · " + row.created_at,
          ),
        );
        data.stats.ledger.forEach((r) =>
          line(market, r.action + " • " + r.n + " عملية • صافي " + r.net),
        );
        const sales = card("سجل المقتنيات");
        Object.values(data.transfers).forEach(([id, a, b, op]) =>
          line(sales, op + " #" + id + " · " + a + " ← " + b),
        );
        const cup = card(
          "كأس الشهر بين السيرفرات",
          "انتصارات اللعب العالمي بين السيرفرات المشاركة",
        );
        data.world.forEach((r) => line(cup, r.server + " • " + r.wins));
      }
      if (tab === 4) {
        const staff = card(
          "المناوبات والأداء",
          "تسجيل الدوام داخل .برايم. متوسط أول رد بالدقائق للتذاكر التي أغلقها المسؤول خلال 30 يوماً.",
        );
        Object.entries(data.shifts).forEach(([k, v]) =>
          line(
            staff,
            k +
              " · " +
              (v.active
                ? "حاضر منذ " + stamp(v.start)
                : v.leave > Date.now() / 1000
                  ? "إجازة حتى " + stamp(v.leave)
                  : "خارج الدوام"),
          ),
        );
        data.stats.staff.forEach((v) =>
          line(
            staff,
            v.agent +
              " · " +
              v.closed +
              " تذكرة · " +
              (v.minutes ?? "—") +
              " د · تقييم " +
              (v.rating ?? "—"),
          ),
        );
        const b = card(
            "ملف العضو ومحاكاة الوصول",
            "لمسؤولي Discord. التقدير يشمل الرؤية والكتابة وسياسة الأمر فقط.",
          ),
          x = { uid: "", command: "profile", channel: "", text: "" };
        field(b, x, "uid", "معرف العضو");
        field(b, x, "command", "اسم الأمر");
        field(b, x, "channel", "القناة", channels());
        field(b, x, "text", "ملاحظة داخلية");
        const out = el("div", "os-wide");
        for (const [op, name] of [
          ["inspect", "فحص"],
          ["note", "حفظ ملاحظة"],
        ])
          b.append(
            button(name, async () => {
              const v = await post(op, x);
              out.replaceChildren();
              line(
                out,
                v.member +
                  " · رؤية " +
                  (v.view ? "نعم" : "لا") +
                  " · كتابة " +
                  (v.send ? "نعم" : "لا") +
                  " · " +
                  v.command,
              );
              for (const row of [...v.reports, ...v.warnings, ...v.case])
                line(out, Object.values(row).join(" • "));
            }),
          );
        b.append(out);
      }
      if (tab === 5) {
        const b = card(
            "تجربة أسبوعية",
            "يقارن نشاط الخبرة في الأيام السبعة السابقة بما تراكم منذ البدء حتى أسبوع. النتائج لا تثبت السببية.",
          ),
          x = { label: "" };
        if (data.experiment) {
          line(b, data.experiment.label + " • " + stamp(data.experiment.start));
          data.experiment.results.forEach((r) =>
            line(
              b,
              (r.period === "after" ? "بعد" : "قبل") +
                " • " +
                r.people +
                " أعضاء • " +
                r.xp +
                " XP",
            ),
          );
        }
        field(b, x, "label", "التغيير محل القياس");
        b.append(
          button("بدء قياس جديد", async () => {
            if (confirm("استبدال القياس الحالي؟")) {
              await post("experiment", x);
              await load();
            }
          }),
        );
        const logs = card("تنفيذ الأتمتة");
        Object.entries(data.delivery).forEach(([k, v]) =>
          line(logs, k + " · " + v),
        );
      }
      if (tab === 6) {
        const b = card("تغييرات النسخة الحالية");
        line(b, diff(data.config, cfg));
        if (data.pending) {
          const p = card("بانتظار الاعتماد • " + data.pending.actor);
          line(p, diff(data.config, data.pending.config));
          p.append(
            button("اعتماد", async () => {
              await post("approve", { config: data.pending.config });
              await load();
            }),
            button("إلغاء الطلب", async () => {
              await post("reject");
              await load();
            }),
          );
        }
        const log = card(
          "الإصدارات السابقة",
          "استرجاع يعيد إعدادات الاستوديو قبل التعديل. لا يعكس تحويلات أو رسائل.",
        );
        Object.entries(data.history)
          .reverse()
          .forEach(([id, r]) =>
            log.append(
              button(
                "استرجاع ما قبل " + id + " · " + r.actor + " · " + stamp(r.at),
                async () => {
                  if (confirm("استرجاع الإعدادات؟")) {
                    await post("restore", {
                      id,
                      revision: data.config.revision,
                    });
                    await load();
                  }
                },
              ),
            ),
          );
      }
      const bar = el("footer", "os-row");
      bar.append(
        button("حفظ مسودة", async () => {
          await post("draft", { config: cfg });
          data.draft = structuredClone(cfg);
          say("حُفظت مسودتك");
        }),
        button(
          tab === 6 ? "نشر التعديلات" : "مراجعة ونشر",
          async () => {
            if (tab !== 6) {
              tab = 6;
              render();
              host.scrollIntoView();
              return;
            }
            const result = await post("publish", { config: cfg });
            await load();
            say(result === "pending" ? "بانتظار اعتماد مسؤول آخر" : "تم النشر");
          },
          true,
        ),
      );
      host.append(bar);
    }
    try {
      await load();
      poll();
    } catch (e) {
      host.textContent = e.message;
    }
  };
})();

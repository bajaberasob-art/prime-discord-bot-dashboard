(() => {
  "use strict";
  const make = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = String(text);
    return node;
  };
  const number = value => Number(value || 0).toLocaleString("ar");
  async function mount(host, { guildId, api, writeApi, readJson, toast }) {
    let disposed = false, saving = false;
    const base = "api/guild/" + encodeURIComponent(String(guildId)) + "/reputation";
    const root = make("section", "prime-reputation");
    const head = make("header", "prime-reputation-head");
    head.append(make("span", "prime-reputation-eyebrow", "PRIME • MEMBER TRUST"),
      make("h1", "", "سمعة الأعضاء"),
      make("p", "", "نظام نقاط واضح وموثق؛ كل تعديل مرتبط بسبب ومشرف، ولا تُمنح النقاط تلقائياً بناءً على حجم الرسائل."));
    const refresh = make("button", "prime-reputation-refresh", "تحديث القائمة");
    refresh.type = "button";
    head.append(refresh);
    const form = make("form", "prime-reputation-form");
    const title = make("h2", "", "إضافة أو خصم نقاط");
    const user = make("input", ""); user.type = "text"; user.inputMode = "numeric"; user.placeholder = "Discord User ID"; user.required = true; user.maxLength = 22; user.autocomplete = "off";
    const delta = make("input", ""); delta.type = "number"; delta.min = "-1000"; delta.max = "1000"; delta.step = "1"; delta.placeholder = "مثال: 10 أو -5"; delta.required = true;
    const reason = make("textarea", ""); reason.rows = 3; reason.maxLength = 300; reason.placeholder = "سبب واضح للتعديل (4 إلى 300 حرف)"; reason.required = true;
    const submit = make("button", "prime-reputation-submit", "حفظ التعديل"); submit.type = "submit";
    const field = (label, control) => { const wrap = make("label", "prime-reputation-field"); wrap.append(make("span", "", label), control); return wrap; };
    form.append(title, field("معرّف العضو", user), field("قيمة التعديل (+ أو -)", delta), field("السبب", reason), submit);
    const list = make("div", "prime-reputation-list");
    const notice = make("p", "prime-reputation-notice", "كل عملية تحفظ في سجل مستقل، ويمنع مفتاح العملية تكرار احتسابها عند إعادة الإرسال.");
    root.append(head, form, notice, list);
    host.replaceChildren(root);
    const load = async () => {
      refresh.disabled = true;
      try {
        const response = await api(base, { cache: "no-store" });
        const data = await readJson(response, {});
        if (!response.ok) throw new Error(data.error || "load_failed");
        if (disposed) return;
        list.replaceChildren();
        const rows = Array.isArray(data.leaderboard) ? data.leaderboard : [];
        const table = make("div", "prime-reputation-table");
        const header = make("div", "prime-reputation-row prime-reputation-table-head");
        header.append(make("span", "", "الترتيب"), make("span", "", "العضو"), make("span", "", "النقاط"));
        table.append(header);
        if (!rows.length) table.append(make("p", "prime-reputation-empty", "لا توجد نقاط سمعة مسجلة بعد."));
        rows.forEach((row, index) => {
          const line = make("button", "prime-reputation-row");
          line.type = "button";
          line.append(make("span", "prime-reputation-rank", "#" + number(index + 1)),
            make("span", "prime-reputation-user", row.user_id),
            make("strong", Number(row.score) < 0 ? "is-negative" : "is-positive", number(row.score)));
          line.addEventListener("click", async () => {
            try {
              const response = await api(base + "/" + encodeURIComponent(String(row.user_id)), { cache: "no-store" });
              const detail = await readJson(response, {});
              if (!response.ok) throw new Error("detail_failed");
              const history = detail.reputation?.history || [];
              const summary = history.slice(0, 5).map(item => (item.delta > 0 ? "+" : "") + item.delta + " — " + item.reason).join("\n");
              toast("سمعة العضو: " + number(detail.reputation?.score) + (summary ? "\n" + summary : "\nلا يوجد سجل تعديلات."), "info", 7000);
            } catch (_) { toast("تعذر تحميل سجل العضو."); }
          });
          table.append(line);
        });
        list.append(table);
      } catch (_) {
        if (!disposed) list.replaceChildren(make("p", "prime-reputation-error", "تعذر تحميل قائمة السمعة. قد لا تملك صلاحية إدارة السيرفر."));
      } finally { if (!disposed) refresh.disabled = false; }
    };
    refresh.addEventListener("click", load);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (saving) return;
      saving = true; submit.disabled = true; submit.textContent = "جارٍ الحفظ…";
      try {
        const idempotencyKey = (window.crypto?.randomUUID?.() || ("rep-" + Date.now() + "-" + Math.random().toString(36).slice(2))).replace(/[^A-Za-z0-9._:-]/g, "").slice(0, 100);
        const response = await writeApi(base, { user_id: user.value.trim(), delta: Number(delta.value), reason: reason.value.trim(), idempotency_key: idempotencyKey });
        const data = await readJson(response, {});
        if (!response.ok) throw new Error(data.fields?._ || data.error || "تعذر حفظ التعديل");
        user.value = ""; delta.value = ""; reason.value = "";
        toast(data.event?.duplicate ? "العملية سبق احتسابها؛ لم تتكرر النقاط." : "تم حفظ تعديل السمعة وتسجيل سببه.", "success");
        await load();
      } catch (error) { toast(error.message || "تعذر حفظ تعديل السمعة."); }
      finally { saving = false; submit.disabled = false; submit.textContent = "حفظ التعديل"; }
    });
    await load();
    return () => { disposed = true; };
  }
  window.PrimeMemberReputation = { mount };
})();
(() => {
  "use strict";
  const make = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = String(text);
    return node;
  };
  const number = (value) => Number(value || 0).toLocaleString("ar");
  async function mount(host, { guildId, api, readJson }) {
    let disposed = false;
    const abort = new AbortController();
    const panel = make("section", "prime-control-center");
    const heading = make("div", "prime-control-heading");
    heading.append(make("div", "prime-control-eyebrow", "PRIME • OPERATIONS"), make("h1", "", "مركز الإدارة الموحد"),
      make("p", "", "ملخص تشغيلي يجمع أنظمة PRIME الحالية دون استبدالها أو إنشاء قواعد بيانات موازية."));
    const refresh = make("button", "prime-control-refresh", "تحديث البيانات");
    refresh.type = "button";
    heading.append(refresh);
    const grid = make("div", "prime-control-grid");
    const activity = make("div", "prime-control-activity");
    panel.append(heading, grid, activity);
    host.replaceChildren(panel);
    const card = (label, value, detail) => {
      const item = make("article", "prime-control-card");
      item.append(make("span", "prime-control-label", label), make("strong", "prime-control-value", value), make("small", "prime-control-detail", detail));
      return item;
    };
    const load = async () => {
      refresh.disabled = true;
      refresh.textContent = "جارٍ التحديث…";
      grid.replaceChildren(make("p", "prime-control-loading", "يتم جمع بيانات الأنظمة…"));
      try {
        const response = await api("api/guild/" + encodeURIComponent(String(guildId)) + "/control-center", { cache: "no-store", signal: abort.signal });
        const data = await readJson(response, {});
        if (!response.ok) throw new Error(data.error || "تعذر تحميل مركز الإدارة");
        if (disposed) return;
        const tickets = data.tickets || {}, apps = data.applications || {}, reports = data.reports || {}, knowledge = data.knowledge || {}, guild = data.guild || {};
        grid.replaceChildren(
          card("أعضاء السيرفر", number(guild.members), number(guild.channels) + " قناة • " + number(guild.roles) + " رتبة"),
          card("التذاكر المفتوحة", number(tickets.active), number(tickets.total) + " تذكرة مسجلة"),
          card("طلبات تنتظر المراجعة", number((apps.pending || 0) + (apps.reviewing || 0)), number(apps.approved) + " مقبول • " + number(apps.rejected) + " مرفوض"),
          card("البلاغات المفتوحة", number(reports.open), "بلاغات خاصة تنتظر فريق الإدارة"),
          card("مصادر قاعدة المعرفة", number(knowledge.enabled), number(knowledge.total) + " مصدر محفوظ"),
          card("متوسط تقييم التذاكر", tickets.average_rating == null ? "—" : Number(tickets.average_rating).toFixed(2) + " / 5", "تقييمات الأعضاء"),
          card("تحذيرات حديثة", number((data.warnings || {}).recent), "آخر سجلات التحذير"),
          card("استجابة PRIME", data.runtime?.latency_ms == null ? "—" : number(data.runtime.latency_ms) + " ms", "اتصال البوت"),
        );
        activity.replaceChildren(make("h2", "", "آخر النشاطات"));
        const lists = [
          ["بلاغات حديثة", reports.recent || [], item => "بلاغ #" + item.id + " • العضو " + item.target_id + " • " + item.reason],
          ["تحذيرات حديثة", data.warnings?.items || [], item => "تحذير للعضو " + (item.user_id || item.member_id || "—") + " • " + (item.reason || "بدون سبب")],
        ];
        lists.forEach(([title, rows, format]) => {
          const section = make("section", "prime-control-list");
          section.append(make("h3", "", title));
          if (!rows.length) section.append(make("p", "prime-control-empty", "لا توجد سجلات حديثة."));
          rows.slice(0, 5).forEach(item => section.append(make("p", "prime-control-row", format(item))));
          activity.append(section);
        });
      } catch (error) {
        if (!disposed && error.name !== "AbortError") {
          grid.replaceChildren(make("p", "prime-control-error", "تعذر تحميل بعض بيانات مركز الإدارة. تحقق من صلاحياتك ثم أعد المحاولة."));
        }
      } finally {
        if (!disposed) {
          refresh.disabled = false;
          refresh.textContent = "تحديث البيانات";
        }
      }
    };
    refresh.addEventListener("click", load);
    await load();
    return () => { disposed = true; abort.abort(); };
  }
  window.PrimeAdminCenter = { mount };
})();
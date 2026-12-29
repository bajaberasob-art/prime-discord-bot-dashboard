(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const fmt = new Intl.NumberFormat("en", {notation:"compact",maximumFractionDigits:1});
  let busy = false;
  let started = null;

  function status(id, ok, message) {
    byId(id).dataset.ok = String(ok);
    byId(id).textContent = message;
  }
  function clock() {
    if (started === null) {
      byId("uptime").textContent = "—";
      return;
    }
    const s = Math.floor((performance.now() - started) / 1000);
    const pad = n => String(n).padStart(2, "0");
    byId("uptime").textContent = [Math.floor(s/3600), Math.floor(s/60)%60, s%60].map(pad).join(":");
  }
  async function refresh() {
    if (busy || document.hidden) return;
    busy = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch("./api/login/status", {cache:"no-store", signal:controller.signal});
      if (!response.ok) throw new Error("status");
      const data = await response.json();
      status("connection", data.connected, data.connected ? "البوت متصل" : "البوت غير متصل");
      status("systems", data.database, data.database ? "اللوحة وقاعدة البيانات تعملان" : "تعذّر الاتصال بقاعدة البيانات");
      for (const key of ["guilds", "members"]) {
        const value = data[key];
        byId(key).textContent = value == null ? "—" : value >= 100000 ? fmt.format(value) : value.toLocaleString("en");
        byId(key).title = value == null ? "العدد غير متاح حاليًا" : value.toLocaleString("en");
      }
      started = performance.now() - data.uptime * 1000;
    } catch {
      status("connection", false, "الاتصال غير مؤكد");
      status("systems", false, "تعذّر تحديث الحالة");
      byId("guilds").textContent = byId("members").textContent = "—";
      byId("guilds").title = byId("members").title = "";
      started = null;
    } finally {
      clearTimeout(timeout);
      clock();
      busy = false;
    }
  }
  refresh();
  document.addEventListener("visibilitychange", refresh);
  setInterval(refresh, 30000);
  setInterval(() => { if (!document.hidden) clock(); }, 1000);
})();

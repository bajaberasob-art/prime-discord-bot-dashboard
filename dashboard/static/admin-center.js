(() => {
  "use strict";
  const make = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = String(text);
    return node;
  };
  const number = (value) => Number(value || 0).toLocaleString("ar");
  async function mount(host, { guildId, api, writeApi, readJson, toast }) {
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
    const staffPanel = make("section", "prime-control-staff");
    const templatesPanel = make("section", "prime-control-templates");
    panel.append(heading, grid, activity, staffPanel, templatesPanel);
    host.replaceChildren(panel);
    const card = (label, value, detail) => {
      const item = make("article", "prime-control-card");
      item.append(make("span", "prime-control-label", label), make("strong", "prime-control-value", value), make("small", "prime-control-detail", detail));
      return item;
    };
    const renderTemplates = (items, revision) => {
      templatesPanel.replaceChildren(make("h2", "", "قوالب إعدادات بين السيرفرات"));
      templatesPanel.append(make("p", "prime-control-disclaimer", "القوالب تنقل الإعدادات العامة فقط؛ لا تنقل معرفات القنوات والرتب أو كلمات المرور أو بيانات الأعضاء والتذاكر."));
      const form = make("form", "prime-control-template-form");
      const name = make("input", ""); name.type = "text"; name.maxLength = 80; name.required = true; name.placeholder = "اسم القالب";
      const description = make("input", ""); description.type = "text"; description.maxLength = 300; description.placeholder = "وصف مختصر (اختياري)";
      const sharedLabel = make("label", "prime-control-template-share");
      const shared = make("input", ""); shared.type = "checkbox";
      sharedLabel.append(shared, make("span", "", "مشاركة القالب مع مديري السيرفرات الآخرين"));
      const submit = make("button", "prime-control-refresh", "حفظ إعدادات هذا السيرفر كقالب"); submit.type = "submit";
      form.append(name, description, sharedLabel, submit);
      form.addEventListener("submit", async event => {
        event.preventDefault(); submit.disabled = true;
        try {
          const response = await writeApi("api/guild/" + encodeURIComponent(String(guildId)) + "/templates", {
            name: name.value.trim(), description: description.value.trim(), shared: shared.checked,
          });
          const result = await readJson(response, {});
          if (!response.ok) throw new Error(result.fields?._ || result.error || "تعذر حفظ القالب");
          toast?.("تم حفظ قالب الإعدادات.", "success");
          name.value = ""; description.value = ""; shared.checked = false;
          await load();
        } catch (error) { toast?.(error.message || "تعذر حفظ القالب."); }
        finally { submit.disabled = false; }
      });
      templatesPanel.append(form);
      if (!items.length) templatesPanel.append(make("p", "prime-control-empty", "لا توجد قوالب متاحة. أنشئ قالباً من إعدادات السيرفر الحالي."));
      items.forEach(item => {
        const row = make("article", "prime-control-template-row");
        const copy = make("div", "");
        copy.append(make("strong", "", item.name), make("small", "", (item.shared ? "مشترك" : "خاص") + " • " + (item.description || "بدون وصف")));
        const actions = make("div", "prime-control-template-actions");
        const apply = make("button", "prime-control-refresh", "تطبيق"); apply.type = "button";
        apply.addEventListener("click", async () => {
          if (!confirm("سيتم تطبيق الإعدادات العامة للقالب على السيرفر الحالي. لا يمكن التراجع تلقائياً. هل تريد المتابعة؟")) return;
          apply.disabled = true;
          try {
            const response = await writeApi("api/guild/" + encodeURIComponent(String(guildId)) + "/templates/" + item.id + "/apply", { revision });
            const result = await readJson(response, {});
            if (response.status === 409) throw new Error("تغيرت إعدادات السيرفر. حدّث مركز الإدارة ثم أعد المحاولة.");
            if (!response.ok) throw new Error(result.fields?._ || result.error || "تعذر تطبيق القالب");
            toast?.("تم تطبيق " + (result.applied || []).length + " إعداداً. راجع القنوات والرتب يدوياً.", "success");
            await load();
          } catch (error) { toast?.(error.message || "تعذر تطبيق القالب."); }
          finally { apply.disabled = false; }
        });
        actions.append(apply);
        if (Number(item.created_by) > 0) {
          const remove = make("button", "prime-control-template-delete", "حذف");
          remove.type = "button";
          remove.addEventListener("click", async () => {
            if (!confirm("حذف هذا القالب نهائياً؟")) return;
            remove.disabled = true;
            try {
              const response = await writeApi("api/guild/" + encodeURIComponent(String(guildId)) + "/templates/" + item.id, null, { method: "DELETE" });
              if (!response.ok) throw new Error("تعذر حذف القالب");
              await load();
            } catch (error) { toast?.(error.message || "تعذر حذف القالب."); }
            finally { remove.disabled = false; }
          });
          actions.append(remove);
        }
        row.append(copy, actions); templatesPanel.append(row);
      });
    };
    const renderTemplates = (items, revision) => {
      templatesPanel.replaceChildren(make("h2", "", "قوالب إعدادات بين السيرفرات"));
      templatesPanel.append(make("p", "prime-control-disclaimer", "القوالب تنقل الإعدادات العامة فقط؛ لا تنقل معرفات القنوات والرتب أو كلمات المرور أو بيانات الأعضاء والتذاكر."));
      const form = make("form", "prime-control-template-form");
      const name = make("input", ""); name.type = "text"; name.maxLength = 80; name.required = true; name.placeholder = "اسم القالب";
      const description = make("input", ""); description.type = "text"; description.maxLength = 300; description.placeholder = "وصف مختصر (اختياري)";
      const sharedLabel = make("label", "prime-control-template-share");
      const shared = make("input", ""); shared.type = "checkbox";
      sharedLabel.append(shared, make("span", "", "مشاركة القالب مع مديري السيرفرات الآخرين"));
      const submit = make("button", "prime-control-refresh", "حفظ إعدادات هذا السيرفر كقالب"); submit.type = "submit";
      form.append(name, description, sharedLabel, submit);
      form.addEventListener("submit", async event => {
        event.preventDefault(); submit.disabled = true;
        try {
          const response = await writeApi("api/guild/" + encodeURIComponent(String(guildId)) + "/templates", {
            name: name.value.trim(), description: description.value.trim(), shared: shared.checked,
          });
          const result = await readJson(response, {});
          if (!response.ok) throw new Error(result.fields?._ || result.error || "تعذر حفظ القالب");
          toast?.("تم حفظ قالب الإعدادات.", "success");
          name.value = ""; description.value = ""; shared.checked = false;
          await load();
        } catch (error) { toast?.(error.message || "تعذر حفظ القالب."); }
        finally { submit.disabled = false; }
      });
      templatesPanel.append(form);
      if (!items.length) templatesPanel.append(make("p", "prime-control-empty", "لا توجد قوالب متاحة. أنشئ قالباً من إعدادات السيرفر الحالي."));
      items.forEach(item => {
        const row = make("article", "prime-control-template-row");
        const copy = make("div", "");
        copy.append(make("strong", "", item.name), make("small", "", (item.shared ? "مشترك" : "خاص") + " • " + (item.description || "بدون وصف")));
        const apply = make("button", "prime-control-refresh", "تطبيق"); apply.type = "button";
        apply.addEventListener("click", async () => {
          if (!confirm("سيتم تطبيق الإعدادات العامة للقالب على السيرفر الحالي. لا يمكن التراجع تلقائياً. هل تريد المتابعة؟")) return;
          apply.disabled = true;
          try {
            const response = await writeApi("api/guild/" + encodeURIComponent(String(guildId)) + "/templates/" + item.id + "/apply", { revision });
            const result = await readJson(response, {});
            if (response.status === 409) throw new Error("تغيرت إعدادات السيرفر. حدّث مركز الإدارة ثم أعد المحاولة.");
            if (!response.ok) throw new Error(result.fields?._ || result.error || "تعذر تطبيق القالب");
            toast?.("تم تطبيق " + (result.applied || []).length + " إعداداً. راجع القنوات والرتب يدوياً.", "success");
            await load();
          } catch (error) { toast?.(error.message || "تعذر تطبيق القالب."); }
          finally { apply.disabled = false; }
        });
        row.append(copy, apply); templatesPanel.append(row);
      });
    };
    const load = async () => {
      refresh.disabled = true;
      refresh.textContent = "جارٍ التحديث…";
      grid.replaceChildren(make("p", "prime-control-loading", "يتم جمع بيانات الأنظمة…"));
      try {
        const [response, templatesResponse] = await Promise.all([
          api("api/guild/" + encodeURIComponent(String(guildId)) + "/control-center", { cache: "no-store", signal: abort.signal }),
          api("api/guild/" + encodeURIComponent(String(guildId)) + "/templates", { cache: "no-store", signal: abort.signal }),
        ]);
        const data = await readJson(response, {});
        const templatesData = templatesResponse.ok ? await readJson(templatesResponse, {}) : { templates: [] };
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
        staffPanel.replaceChildren(make("h2", "", "مؤشرات فريق الدعم"));
        staffPanel.append(make("p", "prime-control-disclaimer", "هذه مؤشرات تشغيلية للمراجعة البشرية وليست اتهامات أو قرارات آلية."));
        const staffRows = Array.isArray(tickets.staff) ? tickets.staff : [];
        if (!staffRows.length) staffPanel.append(make("p", "prime-control-empty", "لا توجد بيانات أداء كافية بعد."));
        staffRows.slice(0, 8).forEach(item => {
          const line = make("div", "prime-control-staff-row");
          const who = item.staff_id || item.user_id || item.id || "عضو";
          const count = item.resolved ?? item.closed_tickets ?? item.tickets_closed ?? item.count ?? item.total ?? 0;
          const rating = item.average_rating ?? item.avg_rating ?? item.rating;
          line.append(make("strong", "", "عضو " + who),
            make("span", "", number(count) + " تذكرة مغلقة"),
            make("span", "", rating == null ? "لا يوجد تقييم" : "تقييم " + Number(rating).toFixed(2) + " / 5"));
          if (count >= 5 && rating != null && Number(rating) < 3) {
            line.append(make("em", "prime-control-review-flag", "يستحق مراجعة التقييمات"));
          }
          staffPanel.append(line);
        });
        renderTemplates(templatesData.templates || [], data.settings_revision);
        staffPanel.replaceChildren(make("h2", "", "مؤشرات فريق الدعم"));
        staffPanel.append(make("p", "prime-control-disclaimer", "هذه مؤشرات تشغيلية للمراجعة البشرية وليست اتهامات أو قرارات آلية."));
        const staffRows = Array.isArray(tickets.staff) ? tickets.staff : [];
        if (!staffRows.length) staffPanel.append(make("p", "prime-control-empty", "لا توجد بيانات أداء كافية بعد."));
        staffRows.slice(0, 8).forEach(item => {
          const line = make("div", "prime-control-staff-row");
          const who = item.staff_id || item.user_id || item.id || "عضو";
          const count = item.closed_tickets ?? item.tickets_closed ?? item.count ?? item.total ?? 0;
          const rating = item.average_rating ?? item.avg_rating ?? item.rating;
          line.append(make("strong", "", "عضو " + who),
            make("span", "", number(count) + " تذكرة"),
            make("span", "", rating == null ? "لا يوجد تقييم" : "تقييم " + Number(rating).toFixed(2) + " / 5"));
          staffPanel.append(line);
        });
        renderTemplates(templatesData.templates || [], data.settings_revision);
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
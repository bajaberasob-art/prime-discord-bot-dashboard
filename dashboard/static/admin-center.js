(() => {
  "use strict";
  const make = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = String(text);
    return node;
  };
  const number = value => Number(value || 0).toLocaleString("ar");

  function mount(host, { guildId, api, writeApi, readJson, toast }) {
    let disposed = false;
    const abort = new AbortController();
    const base = "api/guild/" + encodeURIComponent(String(guildId));
    const panel = make("section", "prime-control-center");
    const heading = make("div", "prime-control-heading");
    heading.append(
      make("div", "prime-control-eyebrow", "PRIME • OPERATIONS"),
      make("h1", "", "مركز الإدارة الموحد"),
      make("p", "", "ملخص تشغيلي يجمع أنظمة PRIME الحالية دون استبدالها أو إنشاء قواعد بيانات موازية."),
    );
    const refresh = make("button", "prime-control-refresh", "تحديث البيانات");
    refresh.type = "button";
    const slaLabel = make("label", "prime-control-disclaimer", "مهلة أول رد ");
    const slaSelect = make("select", "");
    [15, 30, 60, 120, 240].forEach(minutes => {
      const option = make("option", "", minutes + " دقيقة");
      option.value = String(minutes);
      slaSelect.append(option);
    });
    slaSelect.value = "60";
    slaLabel.append(slaSelect);
    heading.append(slaLabel, refresh);
    const health = make("p", "prime-control-disclaimer");
    const alertsPanel = make("section", "prime-control-staff");
    const exportButton = make("button", "prime-control-refresh", "تصدير ملخص تشغيلي");
    exportButton.type = "button"; exportButton.disabled = true;
    heading.append(exportButton);
    let snapshot = null;
    exportButton.addEventListener("click", () => {
      if (!snapshot || disposed) return;
      const blob = new Blob([JSON.stringify(snapshot, null, 2)], {type: "application/json"});
      const url = URL.createObjectURL(blob);
      const link = make("a", "");
      link.href = url; link.download = "prime-operations-" + String(guildId) + ".json";
      link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    const grid = make("div", "prime-control-grid");
    const activity = make("div", "prime-control-activity");
    const staffPanel = make("section", "prime-control-staff");
    const automationPanel = make("section", "prime-control-templates");
    const templatesPanel = make("section", "prime-control-templates");
    panel.append(heading, health, alertsPanel, grid, activity, staffPanel, automationPanel, templatesPanel);
    host.replaceChildren(panel);

    const card = (label, value, detail) => {
      const item = make("article", "prime-control-card");
      item.append(
        make("span", "prime-control-label", label),
        make("strong", "prime-control-value", value),
        make("small", "prime-control-detail", detail),
      );
      return item;
    };

    const renderTemplates = (items, revision, canManage) => {
      templatesPanel.replaceChildren(
        make("h2", "", "قوالب إعدادات بين السيرفرات"),
        make("p", "prime-control-disclaimer", "القوالب تنقل الإعدادات العامة فقط؛ لا تنقل معرفات القنوات والرتب أو كلمات المرور أو بيانات الأعضاء والتذاكر."),
      );
      if (canManage) {
        const form = make("form", "prime-control-template-form");
        const name = make("input", "");
        name.type = "text"; name.maxLength = 80; name.required = true; name.placeholder = "اسم القالب";
        const description = make("input", "");
        description.type = "text"; description.maxLength = 300; description.placeholder = "وصف مختصر (اختياري)";
        const sharedLabel = make("label", "prime-control-template-share");
        const shared = make("input", "");
        shared.type = "checkbox";
        sharedLabel.append(shared, make("span", "", "مشاركة القالب مع مديري السيرفرات الآخرين"));
        const submit = make("button", "prime-control-refresh", "حفظ إعدادات هذا السيرفر كقالب");
        submit.type = "submit";
        form.append(name, description, sharedLabel, submit);
        form.addEventListener("submit", async event => {
          event.preventDefault();
          submit.disabled = true;
          try {
            const response = await writeApi(base + "/templates", {
              name: name.value.trim(),
              description: description.value.trim(),
              shared: shared.checked,
            });
            const result = await readJson(response, {});
            if (!response.ok) throw new Error(result.fields?._ || result.error || "تعذر حفظ القالب");
            toast?.("تم حفظ قالب الإعدادات.", "success");
            name.value = ""; description.value = ""; shared.checked = false;
            await load();
          } catch (error) {
            toast?.(error.message || "تعذر حفظ القالب.");
          } finally {
            submit.disabled = false;
          }
        });
        templatesPanel.append(form);
      } else {
        templatesPanel.append(make("p", "prime-control-disclaimer", "وضع العرض فقط: تحتاج رتبة إدارة لتطبيق القوالب أو إنشاء قالب جديد."));
      }
      if (!items.length) {
        templatesPanel.append(make("p", "prime-control-empty", "لا توجد قوالب متاحة. أنشئ قالباً من إعدادات السيرفر الحالي."));
      }
      items.forEach(item => {
        const row = make("article", "prime-control-template-row");
        const copy = make("div", "");
        copy.append(
          make("strong", "", item.name),
          make("small", "", (item.shared ? "مشترك" : "خاص") + " • " + (item.description || "بدون وصف")),
        );
        row.append(copy);
        if (canManage) {
          const apply = make("button", "prime-control-refresh", "تطبيق");
          apply.type = "button";
          apply.addEventListener("click", async () => {
            if (!confirm("سيتم تطبيق الإعدادات العامة للقالب على السيرفر الحالي. لا يمكن التراجع تلقائياً. هل تريد المتابعة؟")) return;
            apply.disabled = true;
            try {
              const response = await writeApi(base + "/templates/" + item.id + "/apply", { revision });
              const result = await readJson(response, {});
              if (response.status === 409) throw new Error("تغيرت إعدادات السيرفر. حدّث مركز الإدارة ثم أعد المحاولة.");
              if (!response.ok) throw new Error(result.fields?._ || result.error || "تعذر تطبيق القالب");
              toast?.("تم تطبيق " + (result.applied || []).length + " إعداداً. راجع القنوات والرتب يدوياً.", "success");
              await load();
            } catch (error) {
              toast?.(error.message || "تعذر تطبيق القالب.");
            } finally {
              apply.disabled = false;
            }
          });
          row.append(apply);
        }
        templatesPanel.append(row);
      });
    };
    const renderAutomation = async canManage => {
      automationPanel.replaceChildren();
      if (!canManage) return;
      automationPanel.append(make("h2", "", "أتمتة الإدارة"));
      try {
        const response = await api(base + "/operations-config", {cache:"no-store", signal:abort.signal});
        if (!response.ok) throw new Error("تعذر تحميل إعدادات الأتمتة");
        const data = await readJson(response, {});
        if (disposed) return;
        const config = data.config;
        const form = make("form", "prime-control-template-form");
        const enabled = make("input", ""); enabled.type = "checkbox"; enabled.checked = Boolean(config.enabled);
        const toggle = make("label", ""); toggle.append(enabled, make("span", "", "تشغيل التنبيهات والتقارير"));
        const field = (label, values, selected) => {
          const wrapper = make("label", "", label);
          const select = make("select", "");
          values.forEach(([value, title]) => { const option = make("option", "", title); option.value = String(value); select.append(option); });
          select.value = String(selected); wrapper.append(select); form.append(wrapper); return select;
        };
        form.append(toggle);
        const channel = field("قناة الإدارة الخاصة", [["0","اختر قناة"], ...(data.channels || []).map(ch => [ch.id,ch.name])], config.channel_id);
        const sla = field("مهلة أول رد", [15,30,60,120,240].map(n=>[n,n+" دقيقة"]),config.sla_minutes);
        const alert = field("الفاصل بين التنبيهات", [30,60,120,240,1440].map(n=>[n,n+" دقيقة"]),config.alert_minutes);
        const report = field("دورية التقرير", [[24,"يومي"],[168,"أسبوعي"]],config.report_hours);
        const submit = make("button", "prime-control-refresh", "حفظ إعدادات الأتمتة"); submit.type="submit"; form.append(submit);
        form.addEventListener("submit", async event => {
          event.preventDefault(); submit.disabled=true;
          try {
            const res = await writeApi(base+"/operations-config",{enabled:enabled.checked,channel_id:channel.value,sla_minutes:Number(sla.value),alert_minutes:Number(alert.value),report_hours:Number(report.value)});
            if (!res.ok) throw new Error("تعذر الحفظ. اختر قناة خاصة يستطيع البوت الإرسال إليها.");
            toast?.("تم حفظ إعدادات الأتمتة","success");
          } catch(error) { toast?.(error.message); } finally { submit.disabled=false; }
        });
        automationPanel.append(form);
      } catch(error) { if (!disposed) automationPanel.append(make("p","",error.message)); }
    };
    const load = async () => {
      if (refresh.disabled || disposed) return;
      refresh.disabled = true;
      slaSelect.disabled = true;
      snapshot = null; exportButton.disabled = true;
      refresh.textContent = "جارٍ التحديث…";
      grid.replaceChildren(make("p", "prime-control-loading", "يتم جمع بيانات الأنظمة…"));
      try {
        const [response, templatesResponse] = await Promise.all([
          api(base + "/control-center?sla_minutes=" + encodeURIComponent(slaSelect.value), { cache: "no-store", signal: abort.signal }),
          api(base + "/templates", { cache: "no-store", signal: abort.signal }),
        ]);
        const data = await readJson(response, {});
        const templatesData = templatesResponse.ok ? await readJson(templatesResponse, {}) : { templates: [] };
        if (!response.ok) throw new Error(data.error || "تعذر تحميل مركز الإدارة");
        if (disposed) return;
        const unavailable = data.unavailable_components || [];
        health.textContent = unavailable.length
          ? "تنبيه: بعض الأنظمة لم تستجب (" + unavailable.join("، ") + "). الأرقام الخاصة بها غير مؤكدة."
          : "تم تحديث البيانات • مهلة SLA للعرض فقط ولا تغيّر إعدادات السيرفر.";
        const tickets = data.tickets || {};
        const apps = data.applications || {};
        const reports = data.reports || {};
        const knowledge = data.knowledge || {};
        const sla = data.ticket_sla || {};
        const guild = data.guild || {};
        alertsPanel.replaceChildren(make("h2", "", "التنبيهات التشغيلية"));
        const alerts = Array.isArray(data.alerts) ? data.alerts : [];
        if (!alerts.length) alertsPanel.append(make("p", "", "لا توجد تنبيهات ضمن البيانات المتاحة."));
        alerts.forEach(item => alertsPanel.append(make("p", "prime-control-row", item.label + " • " + number(item.count))));
        snapshot = {generated_at: data.generated_at, guild_id: String(guildId), unavailable_components: unavailable, alerts, tickets: {active: tickets.active, total: tickets.total, average_rating: tickets.average_rating, average_response_seconds: tickets.average_response_seconds}, applications: {pending: apps.pending, reviewing: apps.reviewing, approved: apps.approved, rejected: apps.rejected}, sla: {threshold_minutes: sla.threshold_minutes, overdue_count: sla.overdue_count}, knowledge: {total: knowledge.total, enabled: knowledge.enabled}};
        exportButton.disabled = false;
        const avgResponse = Number(tickets.average_response_seconds || 0);
        grid.replaceChildren(
          card("أعضاء السيرفر", number(guild.members), number(guild.channels) + " قناة • " + number(guild.roles) + " رتبة"),
          card("التذاكر المفتوحة", number(tickets.active), number(tickets.total) + " تذكرة مسجلة"),
          card("طلبات تنتظر المراجعة", number((apps.pending || 0) + (apps.reviewing || 0)), number(apps.approved) + " مقبول • " + number(apps.rejected) + " مرفوض"),
          card("البلاغات المفتوحة", number(reports.open), "بلاغات خاصة تنتظر فريق الإدارة"),
          card("مصادر قاعدة المعرفة", number(knowledge.enabled), number(knowledge.total) + " مصدر محفوظ"),
          card("متوسط تقييم التذاكر", tickets.average_rating == null ? "—" : Number(tickets.average_rating).toFixed(2) + " / 5", "تقييمات الأعضاء"),
          card("متوسط أول رد", avgResponse ? Math.round(avgResponse / 60).toLocaleString("ar") + " دقيقة" : "—", "من بيانات التذاكر المسجلة"),
          card("تذاكر تجاوزت SLA", number(sla.overdue_count), "بانتظار أول رد لأكثر من " + number(sla.threshold_minutes || 60) + " دقيقة"),
          card("استجابة PRIME", data.runtime?.latency_ms == null ? "—" : number(data.runtime.latency_ms) + " ms", "اتصال البوت"),
        );
        activity.replaceChildren(make("h2", "", "آخر النشاطات"));
        const lists = [
          ["بلاغات حديثة", reports.recent || [], item => "بلاغ #" + item.id + " • العضو " + item.target_id + " • " + item.reason],
          ["تحذيرات حديثة", data.warnings?.items || [], item => "تحذير للعضو " + (item.user_id || item.member_id || "—") + " • " + (item.reason || "بدون سبب")],
          ["تذاكر تنتظر أول رد", sla.items || [], item => "تذكرة #" + item.id + " • " + (item.priority || "normal") + " • " + (item.subject || "بدون عنوان")],
        ];
        lists.forEach(([title, rows, format]) => {
          const section = make("section", "prime-control-list");
          section.append(make("h3", "", title));
          if (!rows.length) section.append(make("p", "prime-control-empty", "لا توجد سجلات حديثة."));
          rows.slice(0, title === "تذاكر تنتظر أول رد" ? 10 : 5).forEach(item => section.append(make("p", "prime-control-row", format(item))));
          activity.append(section);
        });
        staffPanel.replaceChildren(
          make("h2", "", "مؤشرات فريق الدعم"),
          make("p", "prime-control-disclaimer", "هذه مؤشرات تشغيلية للمراجعة البشرية وليست اتهامات أو قرارات آلية."),
        );
        const staffRows = Array.isArray(tickets.staff) ? tickets.staff : [];
        if (!staffRows.length) staffPanel.append(make("p", "prime-control-empty", "لا توجد بيانات أداء كافية بعد."));
        staffRows.slice(0, 8).forEach(item => {
          const line = make("div", "prime-control-staff-row");
          const who = item.staff_id || item.user_id || item.id || "عضو";
          const count = item.resolved ?? item.closed_tickets ?? item.tickets_closed ?? item.count ?? item.total ?? 0;
          const rating = item.average_rating ?? item.avg_rating ?? item.rating;
          line.append(
            make("strong", "", "عضو " + who),
            make("span", "", number(count) + " تذكرة مغلقة"),
            make("span", "", rating == null ? "لا يوجد تقييم" : "تقييم " + Number(rating).toFixed(2) + " / 5"),
          );
          if (count >= 5 && rating != null && Number(rating) < 3) {
            line.append(make("em", "prime-control-review-flag", "يستحق مراجعة التقييمات"));
          }
          staffPanel.append(line);
        });
        await renderAutomation(Boolean(data.can_manage_templates));
        renderTemplates(templatesData.templates || [], data.settings_revision, Boolean(data.can_manage_templates));
      } catch (error) {
        if (!disposed && error.name !== "AbortError") {
          grid.replaceChildren(make("p", "prime-control-error", "تعذر تحميل بعض بيانات مركز الإدارة. تحقق من صلاحياتك ثم أعد المحاولة."));
        }
      } finally {
        if (!disposed) {
          refresh.disabled = false;
          slaSelect.disabled = false;
          refresh.textContent = "تحديث البيانات";
        }
      }
    };
    refresh.addEventListener("click", load);
    slaSelect.addEventListener("change", load);
    void load();
    return () => { disposed = true; abort.abort(); };
  }
  window.PrimeAdminCenter = { mount };
})();

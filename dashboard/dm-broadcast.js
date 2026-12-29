(function () {
  "use strict";

  function el(tag, options = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(options)) {
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key in node) node[key] = value;
      else node.setAttribute(key, value);
    }
    node.append(...children.filter(child => child != null));
    return node;
  }

  function field(label, input) {
    return el("label", { class: "as-field" }, el("span", { text: label }), input);
  }

  function card(title, ...children) {
    return el("section", { class: "as-card" }, el("h3", { text: title }), ...children);
  }

  function button(text, submit = false) {
    return el("button", { class: submit ? "btn primary" : "btn", type: submit ? "submit" : "button", text });
  }

  function audience() {
    const mode = el("select", {},
      el("option", { value: "all", text: "كل المشتركين" }),
      el("option", { value: "selected", text: "أعضاء محددون من المشتركين" }),
    );
    const ids = el("textarea", { rows: 2, dir: "ltr", placeholder: "123456789012345678" });
    const idField = field("معرّفات الأعضاء، افصل بينها بمسافة أو فاصلة", ids);
    const sync = () => { idField.hidden = mode.value !== "selected"; };
    mode.addEventListener("change", sync);
    sync();
    return {
      fields: [field("المستلمون", mode), idField],
      value() {
        if (mode.value === "all") return null;
        const values = [...new Set(ids.value.trim().split(/[\s,،]+/).filter(Boolean))];
        if (!values.length || values.some(id => !/^[0-9]{15,19}$/.test(id))) {
          throw new Error("أدخل معرّفات أعضاء ديسكورد صحيحة.");
        }
        return values;
      },
      set(values) {
        mode.value = values ? "selected" : "all";
        ids.value = (values || []).join("\n");
        sync();
      },
    };
  }

  function mount(host, config) {
    const base = `api/guild/${config.guildId}/dm-broadcast`;
    const title = el("input", { required: true, maxLength: 120 });
    const body = el("textarea", { required: true, maxLength: 4000, rows: 6 });
    const manualAudience = audience();
    const source = el("select");
    const sourceNotice = el("p", { class: "as-muted", hidden: true,
      text: "القناة تعمل بإعدادها السابق. احفظ قناة المصدر لتفعيل التحويل لكل أعضاء السيرفر." });
    const inviteChannel = el("select", { required: true });
    const status = el("p", { class: "as-muted", role: "status" });
    const subscriberCount = el("strong", { text: "جارٍ تحميل المشتركين…" });
    const history = el("div", { class: "dm-history" });
    const previewTitle = el("strong", { text: "عنوان الإعلان" });
    const previewBody = el("p", { text: "نص الإعلان" });
    const send = button("جدولة الإرسال بالخاص", true);
    const save = button("حفظ قناة المصدر", true);
    const publish = button("نشر لوحة الاشتراك", true);
    const refresh = button("تحديث السجل");
    const publicBroadcast = button("نشر إعلان في قناة");
    publicBroadcast.addEventListener("click", () => config.navigate("broadcast"));
    let active = true;
    let loaded = false;
    let busy = false;
    let refreshing = false;
    let request = null;

    title.addEventListener("input", () => { previewTitle.textContent = title.value || "عنوان الإعلان"; });
    body.addEventListener("input", () => { previewBody.textContent = body.value || "نص الإعلان"; });
    const manualForm = el("form", { class: "dm-form" },
      field("عنوان الإعلان", title), field("الرسالة", body), ...manualAudience.fields, send);
    const sourceForm = el("form", { class: "dm-form" },
      field("قناة مصدر الإعلان", source),
      el("p", { class: "as-muted", text: "كل رسالة جديدة يكتبها أدمن هنا يبدأ إرسالها بالخاص لأعضاء السيرفر تلقائيًا. الأعضاء اللي أوقفوا الإعلانات يُستثنون." }),
      sourceNotice,
      save);
    const inviteForm = el("form", { class: "dm-form" },
      field("قناة لوحة الاشتراك", inviteChannel), publish);
    host.replaceChildren(el("section", { class: "announcement-space dm-broadcast", dir: "rtl" },
      el("header", { class: "as-head" },
        el("h2", { text: "البث بالخاص" }),
        el("p", { text: "حوّل رسائل قناة إلى أعضاء السيرفر بالخاص، أو أرسل إعلانًا يدويًا للمشتركين." }),
        publicBroadcast,
      ),
      el("section", { class: "as-status" }, subscriberCount, status),
      el("div", { class: "as-cols dm-columns" },
        card("إرسال يدوي للمشتركين", manualForm),
        card("المعاينة", el("div", { class: "as-bubble dm-preview" }, previewTitle, previewBody)),
      ),
      el("div", { class: "as-cols dm-columns" },
        card("التحويل من قناة", sourceForm),
        card("اشتراك الأعضاء", inviteForm),
      ),
      card("سجل الحملات", refresh, history),
    ));

    function controls() {
      for (const item of [send, save, publish]) item.disabled = !loaded || busy;
      refresh.disabled = refreshing || busy;
    }

    function options(select, channels, placeholder) {
      const value = select.value;
      select.replaceChildren(el("option", { value: "", text: placeholder }),
        ...channels.map(channel => el("option", { value: channel.id, text: `#${channel.name}` })));
      select.value = [...select.options].some(item => item.value === value) ? value : "";
    }

    function showHistory(campaigns) {
      const labels = {
        pending: "بانتظار الإرسال", sent: "أُرسلت", blocked: "رفض ديسكورد التسليم",
        skipped: "تُخطّيت", failed: "فشلت", uncertain: "التسليم غير مؤكد", cancelled: "أُلغيت",
      };
      history.replaceChildren(...campaigns.map(campaign => {
        const counts = Object.entries(labels).filter(([key]) => campaign[key]);
        const cancel = button("أوقف الإرسال المتبقي");
        cancel.addEventListener("click", () => perform(async () => {
          const result = await write(`/${campaign.id}/cancel`, {});
          status.textContent = `أُلغي ${result.cancelled} إرسال من الطابور.`;
        }));
        return el("article", { class: "as-bubble" },
          el("strong", { text: campaign.title }),
          el("small", { class: "as-muted", text: campaign.created_at }),
          el("div", { class: "as-chips" },
            ...counts.map(([key, label]) => el("span", { class: "as-chip", text: `${label} ${campaign[key]}` })),
            !campaign.total ? el("span", { class: "as-muted", text: "لا يوجد مستلمون لهذه الحملة." }) : null,
          ),
          campaign.pending ? cancel : null,
        );
      }));
      if (!campaigns.length) history.append(el("p", { class: "as-muted", text: "ما فيه حملات بعد." }));
    }

    async function load(updateSettings = false) {
      if (!active || refreshing) return;
      refreshing = true;
      controls();
      try {
        const response = await config.api(base);
        const data = await config.readJson(response, {});
        if (!response.ok) throw new Error(response.status === 403 ? "هذه الصفحة للأدمن فقط." : "تعذر تحميل البث بالخاص.");
        if (!active) return;
        subscriberCount.textContent = `المشتركون ${data.subscribers}`;
        if (!loaded || updateSettings) {
          options(source, data.channels, "إيقاف التحويل");
          options(inviteChannel, data.channels, "اختر قناة");
          source.value = data.source.channel_id;
          if (source.selectedIndex < 0) source.value = "";
          sourceNotice.hidden = !data.source.channel_id || data.source.all_members;
        }
        showHistory(data.campaigns);
        loaded = true;
      } catch (error) {
        if (active) status.textContent = error.message || "تعذر الاتصال بالخدمة.";
      } finally {
        refreshing = false;
        if (active) controls();
      }
    }

    async function write(path, payload) {
      const response = await config.writeApi(base + path, payload);
      const data = await config.readJson(response, {});
      if (!response.ok) throw new Error(data.message || "تعذر إكمال الطلب.");
      return data;
    }

    async function perform(action, updateSettings = false) {
      if (!loaded || busy) return;
      busy = true;
      controls();
      try {
        await action();
        await load(updateSettings);
      } catch (error) {
        if (active) status.textContent = error.message || "تعذر الاتصال بالخدمة.";
      } finally {
        busy = false;
        if (active) controls();
      }
    }

    manualForm.addEventListener("submit", event => {
      event.preventDefault();
      perform(async () => {
        const draft = { title: title.value.trim(), body: body.value.trim(), recipient_ids: manualAudience.value() };
        if (!draft.title || !draft.body) throw new Error("اكتب عنوان الإعلان ونصه.");
        if (!window.confirm("هل تريد جدولة هذا الإعلان لإرساله بالخاص للمشتركين في المجموعة المحددة؟")) return;
        const fingerprint = JSON.stringify(draft);
        if (request?.fingerprint !== fingerprint) request = { fingerprint, id: crypto.randomUUID() };
        const result = await write("/send", { ...draft, request_id: request.id });
        status.textContent = `أُضيف الإعلان رقم ${result.campaign_id} إلى السجل. تابع نتيجة التسليم أدناه.`;
        request = null;
        body.value = "";
        previewBody.textContent = "نص الإعلان";
      });
    });
    sourceForm.addEventListener("submit", event => {
      event.preventDefault();
      perform(async () => {
        await write("/source", {
          channel_id: source.value || null,
          audience: "all_members",
        });
        status.textContent = source.value ? "حُفظت قناة المصدر." : "توقّف تحويل الرسائل الجديدة.";
      }, true);
    });
    inviteForm.addEventListener("submit", event => {
      event.preventDefault();
      perform(async () => {
        const result = await write("/invitation", { channel_id: inviteChannel.value });
        status.replaceChildren(el("a", { href: result.url, target: "_blank", rel: "noopener", text: "افتح لوحة الاشتراك المنشورة" }));
      });
    });
    refresh.addEventListener("click", () => load());
    load();
    const poll = setInterval(() => { if (!busy) load(); }, 10000);
    return () => { active = false; clearInterval(poll); };
  }

  window.PrimeDMBroadcast = { mount };
})();

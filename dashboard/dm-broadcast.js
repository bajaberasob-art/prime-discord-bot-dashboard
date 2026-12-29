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
    const colors = { gold: "#d8b565", blue: "#5865f2", green: "#2ecc71", red: "#e74c3c" };
    const color = el("select", {}, ...Object.entries({gold: "ذهبي", blue: "أزرق", green: "أخضر", red: "أحمر"}).map(([value, text]) => el("option", {value, text})));
    const imageUrl = el("input", {type: "url", maxLength: 512, dir: "ltr", placeholder: "https://..."});
    const charCount = el("small", {class: "as-muted", text: "0 / 4000"});
    const workerState = el("small", {class: "as-muted", text: "جارٍ فحص الاتصال…"});
    const source = el("select");
    const sourceNotice = el("p", { class: "as-muted", hidden: true,
      text: "القناة تعمل بإعدادها السابق. احفظ قناة المصدر لتفعيل التحويل لكل أعضاء السيرفر." });
    const inviteChannel = el("select", { required: true });
    const status = el("p", { class: "as-muted", role: "status" });
    const subscriberCount = el("strong", { text: "جارٍ تحميل المشتركين…" });
    const history = el("div", { class: "dm-history" });
    const previewTitle = el("strong", { text: "عنوان الإعلان" });
    const previewBody = el("div", { class: "dm-preview-body", text: "نص الإعلان" });
    const previewServer = el("strong", {text: "السيرفر"});
    const previewIcon = el("img", {class: "dm-server-icon", hidden: true, alt: ""});
    const previewImage = el("img", {class: "dm-preview-image", hidden: true, alt: "صورة الإعلان", referrerPolicy: "no-referrer"});
    const preview = el("div", {class: "dm-preview"},
      el("div", {class: "dm-preview-author"}, previewIcon, previewServer),
      previewTitle, previewBody, previewImage,
      el("small", {class: "dm-preview-footer", text: "AIGES | إعلان رسمي من إدارة السيرفر • اليوم"}));
    const send = button("إرسال للمشتركين", true);
    const testSend = button("إرسال تجريبي لنفسي");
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

    function safeImage(value) {
      try {
        const url = new URL(value);
        return url.protocol === "https:" && !url.username && !url.password ? url.href : "";
      } catch (_) { return ""; }
    }
    function inlineText(value) {
      // Preview only common Discord formatting; never interpret arbitrary HTML.
      return value.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g).filter(Boolean).map(part => {
        if (part.startsWith("**") && part.endsWith("**")) return el("strong", {text: part.slice(2, -2)});
        if (part.startsWith("*") && part.endsWith("*")) return el("em", {text: part.slice(1, -1)});
        if (part.startsWith("`") && part.endsWith("`")) return el("code", {text: part.slice(1, -1)});
        return document.createTextNode(part);
      });
    }
    function updatePreview() {
      previewTitle.textContent = title.value || "عنوان الإعلان";
      charCount.textContent = `${body.value.length} / 4000`;
      previewBody.replaceChildren(...(body.value || "نص الإعلان").split("\n").map(line => {
        const heading = /^(#{1,3})\s+(.+)$/.exec(line);
        if (heading) return el("div", {class: "dm-preview-heading"}, ...inlineText(heading[2]));
        return el("div", {}, ...inlineText(line.replace(/^[-*]\s+/, "• ")));
      }));
      preview.style.borderLeftColor = colors[color.value] || colors.gold;
      const url = safeImage(imageUrl.value.trim());
      if (url && previewImage.getAttribute("src") !== url) previewImage.src = url;
      if (!url) previewImage.removeAttribute("src");
      previewImage.hidden = !url;
    }
    previewImage.addEventListener("error", () => { previewImage.hidden = true; });
    for (const input of [title, body, color, imageUrl]) {
      input.addEventListener("input", updatePreview);
      input.addEventListener("change", updatePreview);
    }
    function format(label, before, after = "") {
      const control = button(label);
      control.addEventListener("click", () => {
        const start = body.selectionStart, end = body.selectionEnd;
        const selection = body.value.slice(start, end) || "النص";
        if (body.value.length - (end - start) + before.length + selection.length + after.length > 4000) return;
        body.setRangeText(before + selection + after, start, end, "select");
        body.focus();
        updatePreview();
      });
      return control;
    }
    const toolbar = el("div", {class: "as-row dm-format"},
      format("عريض", "**", "**"), format("مائل", "*", "*"), format("عنوان", "## "),
      format("قائمة", "- "), format("كود", "`", "`"));
    const manualForm = el("form", { class: "dm-form" },
      field("عنوان الإعلان", title), toolbar, field("الرسالة", body), charCount,
      field("لون الإعلان", color), field("رابط صورة اختياري (HTTPS)", imageUrl),
      ...manualAudience.fields,
      el("p", {class: "as-muted", text: "الإرسال العام للمشتركين فقط. جرّب الرسالة لنفسك قبل إرسالها للجميع."}),
      el("div", {class: "as-row dm-send-actions"}, send, testSend));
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
      el("section", { class: "as-status" }, subscriberCount, workerState, status),
      el("div", { class: "as-cols dm-columns" },
        card("إرسال يدوي للمشتركين", manualForm),
        card("معاينة رسالة الخاص", preview),
      ),
      el("div", { class: "as-cols dm-columns" },
        card("التحويل من قناة", sourceForm),
        card("اشتراك الأعضاء", inviteForm),
      ),
      card("سجل الحملات", refresh, history),
    ));

    function controls() {
      for (const item of [send, testSend, save, publish]) item.disabled = !loaded || busy;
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
        if (!response.ok) throw new Error(data.message || (response.status === 403 ? "هذه الصفحة للأدمن فقط." : response.status === 503 ? "خدمة البث بالخاص غير متاحة." : "تعذر تحميل البث بالخاص."));
        if (!active) return;
        subscriberCount.textContent = `المشتركون: ${data.subscribers}`;
        workerState.textContent = data.worker_ready ? "● عامل الإرسال متصل" : "● عامل الإرسال غير جاهز — تابع حالة الطابور";
        previewServer.textContent = data.server_name || "السيرفر";
        if (data.server_icon) { previewIcon.src = data.server_icon; previewIcon.hidden = false; }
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
      if (!response.ok) throw new Error(data.message || (response.status === 403 ? "لا تملك صلاحية الإرسال." : response.status === 503 ? "خدمة البث غير متاحة حالياً." : "تعذر إكمال الطلب."));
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

    function submitAnnouncement(testOnly) {
      perform(async () => {
        const draft = {
          title: title.value.trim(), body: body.value.trim(),
          recipient_ids: testOnly ? null : manualAudience.value(),
          test_only: testOnly,
          appearance: {color: color.value, image_url: imageUrl.value.trim()},
        };
        if (!draft.title || !draft.body) throw new Error("اكتب عنوان الإعلان ونصه.");
        if (draft.appearance.image_url && !safeImage(draft.appearance.image_url)) throw new Error("أدخل رابط صورة HTTPS صالحًا.");
        if (!window.confirm(testOnly ? "إرسال نسخة تجريبية إلى حسابك فقط؟" : "جدولة الإعلان للمستلمين المشتركين المحددين؟")) return;
        const fingerprint = JSON.stringify(draft);
        if (request?.fingerprint !== fingerprint) request = { fingerprint, id: crypto.randomUUID() };
        const result = await write("/send", { ...draft, request_id: request.id });
        status.textContent = `الحملة #${result.campaign_id}: ${result.total} مستلم مؤهل · ${result.pending} في الطابور · ${result.sent} أُرسلت. راقب السجل.`;
        request = null;
        // Keep the draft so admins can test and adjust it before the real send.
      });
    }
    manualForm.addEventListener("submit", event => {
      event.preventDefault();
      submitAnnouncement(false);
    });
    testSend.addEventListener("click", () => submitAnnouncement(true));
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

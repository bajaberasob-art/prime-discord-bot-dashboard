(() => {
  "use strict";

  const el = (tag, attrs = {}, ...children) => {
    const node = document.createElement(tag);
    Object.entries(attrs).forEach(([key, value]) => {
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2).toLowerCase(), value);
      else if (value !== false && value != null) node.setAttribute(key, value === true ? "" : String(value));
    });
    children.flat().forEach((child) => {
      if (child == null || child === false) return;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    });
    return node;
  };

  const STATUS_LABELS = {
    pending: "بانتظار المراجعة",
    reviewing: "قيد المراجعة",
    approved: "مقبول",
    rejected: "مرفوض",
  };

  function mount(host, options) {
    const { guildId, api, writeApi, readJson, toast } = options;
    let channels = [], roles = [], resourceError = false, canCreateRole = false;
    let disposed = false;
    let loading = false;
    let loaded = false;
    let forms = [];
    let applications = [];
    let insights = null;
    let status = "pending";
    let saving = false;
    let questionWrap = null;
    let questionCounter = null;
    let questionDraft = [
      { key: "q1", label: "لماذا ترغب بالانضمام؟", style: "paragraph", required: true },
      { key: "q2", label: "ما خبرتك السابقة؟", style: "paragraph", required: true },
    ];
    let questionSequence = 3;
    let editingFormId = null;
    let formEditor = {};
    let activePage = "overview";
    let showPage = () => {};

    const roleNames = new Map(roles.map((role) => [String(role.id), role.name]));
    const channelNames = new Map(channels.map((channel) => [String(channel.id), channel.name]));
    const channelOptions = (privateOnly = false) => channels.filter(item => item.usable && (!privateOnly || item.private)).map(item => el("option", {value:item.id, text:(item.category ? item.category + " / " : "") + "#" + item.name}));
    const endpoint = "api/guild/" + encodeURIComponent(guildId) + "/applications";

    const field = (label, control, hint = "") => el(
      "label",
      { class: "prime-app-field" },
      el("span", { class: "prime-app-field-label", text: label }),
      control,
      hint ? el("small", { class: "prime-app-hint", text: hint }) : null,
    );

    const textInput = (placeholder, attrs = {}) => el("input", {
      class: "prime-app-input",
      type: "text",
      placeholder,
      ...attrs,
    });

    const actionButton = (label, variant, onClick, attrs = {}) => el(
      "button",
      { class: "prime-app-button " + (variant || ""), type: "button", onClick, ...attrs },
      label,
    );

    function renderQuestionRows() {
      if (!questionWrap) return;
      questionWrap.replaceChildren();
      if (questionCounter) questionCounter.textContent = questionDraft.length + "/25 سؤالاً";
      questionDraft.forEach((question, index) => {
        question.key = question.key || ("q" + questionSequence++);
        const title = el("strong", { class: "prime-app-question-index", text: "السؤال " + (index + 1) });
        const labelInput = textInput("اكتب السؤال هنا", { maxlength: "45", value: question.label });
        labelInput.addEventListener("input", () => { question.label = labelInput.value; });
        const placeholderInput = textInput("نص مساعد يظهر للعضو (اختياري)", {
          maxlength: "100", value: question.placeholder || "",
        });
        placeholderInput.addEventListener("input", () => { question.placeholder = placeholderInput.value; });
        const style = el("select", { class: "prime-app-select", "aria-label": "نوع الإجابة" },
          el("option", { value: "paragraph", text: "إجابة طويلة" }),
          el("option", { value: "short", text: "إجابة قصيرة" }),
          el("option", { value: "choice", text: "اختيار من قائمة" }),
          el("option", { value: "yes_no", text: "نعم / لا" }),
          el("option", { value: "attachment_url", text: "رابط مرفق" }),
        );
        style.value = question.style;
        const optionsInput = textInput("الخيارات مفصولة بـ ; مثال: مبتدئ; متوسط; محترف", {
          maxlength: "800", value: (question.options || []).join("; "),
        });
        optionsInput.hidden = question.style !== "choice";
        optionsInput.addEventListener("input", () => {
          question.options = optionsInput.value.split(";").map((item) => item.trim()).filter(Boolean).slice(0, 10);
        });
        style.addEventListener("change", () => {
          question.style = style.value;
          optionsInput.hidden = style.value !== "choice";
          if (style.value !== "choice") question.options = [];
        });
        const dependency = el("select", { class: "prime-app-select", "aria-label": "شرط ظهور السؤال" },
          el("option", { value: "", text: "يظهر دائماً" }),
          ...questionDraft.slice(0, index).map((parent) =>
            el("option", { value: parent.key, text: "إذا أجاب: " + parent.label.slice(0, 35) })
          ),
        );
        dependency.value = question.depends_on || "";
        const dependencyValue = textInput("الإجابة التي تُظهر هذا السؤال (مثال: نعم)", {
          maxlength: "100", value: question.depends_value || "",
        });
        dependencyValue.hidden = !dependency.value;
        dependency.addEventListener("change", () => {
          question.depends_on = dependency.value || null;
          dependencyValue.hidden = !dependency.value;
          if (!dependency.value) {
            question.depends_value = "";
            dependencyValue.value = "";
          }
        });
        dependencyValue.addEventListener("input", () => { question.depends_value = dependencyValue.value; });
        const required = el("input", { type: "checkbox", checked: question.required });
        required.addEventListener("change", () => { question.required = required.checked; });
        const remove = actionButton("حذف", "quiet danger", () => {
          const removedKey = question.key;
          questionDraft.splice(index, 1);
          questionDraft.forEach((item) => {
            if (item.depends_on === removedKey) {
              item.depends_on = null;
              item.depends_value = "";
            }
          });
          renderQuestionRows();
        }, { disabled: questionDraft.length <= 1 });
        questionWrap.append(el("div", { class: "prime-app-question-row" },
          el("div", { class: "prime-app-question-head" }, title, remove),
          labelInput,
          placeholderInput,
          el("div", { class: "prime-app-question-options" },
            style,
            optionsInput,
            field("شرط ظهور السؤال", dependency),
            dependencyValue,
            el("label", { class: "prime-app-check" }, required, "إجابة إلزامية"),
          ),
        ));
      });
    }

    function metric(label, value) {
      return el("div", { class: "prime-app-metric" },
        el("span", { text: label }),
        el("strong", { text: value }),
      );
    }

    function buildFormCard(form) {
      const channelName = channelNames.get(String(form.review_channel_id)) || String(form.review_channel_id);
      const roleName = form.accepted_role_id
        ? roleNames.get(String(form.accepted_role_id)) || String(form.accepted_role_id)
        : "بدون رتبة تلقائية";
      return el("article", { class: "prime-app-card" },
        el("div", { class: "prime-app-card-head" },
          el("div", {},
            el("span", { class: "prime-app-kicker", text: "خدمة رقم " + form.id }),
            el("h3", { text: (form.service?.icon || "📋") + " " + form.name }),
          ),
          el("span", { class: "prime-app-status " + (form.enabled ? "enabled" : "disabled"), text: form.enabled ? "مفعّل" : "متوقف" }),
        ),
        form.description ? el("p", { class: "prime-app-description", text: form.description }) : null,
        el("p", { text: "نوع الخدمة: " + ({application:"طلب خدمة",role_sale:"بيع رتبة",personal_role:"رتبة شخصية"}[form.service?.kind] || "طلب خدمة") }),
        el("p", { text: "التصنيف: " + (form.service?.category || "عام") + " · الترتيب: " + (form.service?.position ?? 0) }),
        form.service?.conditions ? el("p", { text: form.service.conditions }) : null,
        el("div", { class: "prime-app-meta" },
          el("span", { text: (form.questions?.length || 0) + " أسئلة" }),
          el("span", { text: "قناة المراجعة: #" + channelName }),
          el("span", { text: "رتبة القبول: " + roleName }),
          el("span", { text: "منع إعادة التقديم: " + form.cooldown_hours + " ساعة" }),
        ),
        el("div", { class: "prime-app-actions" },
          actionButton("تعديل النموذج", "secondary", () => editForm(form)),
          actionButton(form.enabled ? "إيقاف النموذج" : "تفعيل النموذج", "secondary", () => toggleForm(form)),
        ),
      );
    }

    function editForm(form) {
      if (!formEditor.name || !formEditor.submit) return;
      editingFormId = Number(form.id);
      questionDraft = (form.questions || []).map((question, index) => ({
        ...question,
        key: question.key || ("q" + (index + 1)),
        label: String(question.label || ""),
        placeholder: String(question.placeholder || ""),
        options: Array.isArray(question.options) ? [...question.options] : [],
        depends_on: question.depends_on || null,
        depends_value: String(question.depends_value || ""),
      }));
      if (!questionDraft.length) {
        questionDraft = [{ key: "q1", label: "", style: "paragraph", required: true }];
      }
      questionSequence = questionDraft.length + 1;
      formEditor.name.value = form.name || "";
      formEditor.description.value = form.description || "";
      formEditor.channel.value = String(form.review_channel_id || "");
      formEditor.kind.value = form.service?.kind || "application";
      formEditor.updateKind(false);
      formEditor.role.value = form.accepted_role_id ? String(form.accepted_role_id) : "";
      formEditor.cooldown.value = String(form.cooldown_hours ?? 72);
      formEditor.icon.value = form.service?.icon || "📋";
      formEditor.category.value = form.service?.category || "عام";
      formEditor.conditions.value = form.service?.conditions || "";
      formEditor.position.value = String(form.service?.position ?? 0);
      const payment = form.service?.payment || {};
      formEditor.method.value = payment.method || "free";
      formEditor.amount.value = payment.amount || "";
      formEditor.currency.value = payment.currency || "";
      formEditor.instructions.value = payment.instructions || "";
      formEditor.paymentUrl.value = payment.url || "";
      formEditor.loadNotifications(form.service?.notifications || {});
      formEditor.featured.checked = Boolean(form.service?.featured);
      formEditor.availability.value = form.service?.availability || "open";
      formEditor.hours.value = form.service?.hours || "";
      formEditor.sla.value = String(form.service?.sla_hours || 0);
      formEditor.capacity.value = String(form.service?.capacity || 0);
      formEditor.banner.value = form.service?.banner || "";
      formEditor.approvalsRequired.value = String(form.service?.approvals_required || 1);
      formEditor.durationDays.value = String(form.service?.duration_days || 0);
      const reviewRoles = new Set(form.service?.reviewer_roles || []);
      for (const option of formEditor.reviewerRoles.options) option.selected=reviewRoles.has(option.value);
      formEditor.notifyMember.checked=form.service?.notify_member!==false;
      formEditor.autoAssign.checked=Boolean(form.service?.auto_assign);
      formEditor.setAutomation(form.service?.approval_actions);
      formEditor.loadTicketCategories(form.service?.ticket_category || "");
      const promotion = form.service?.promotion || {};
      formEditor.discount.value = String(promotion.percent || 0);
      formEditor.coupon.value = promotion.code || "";
      formEditor.offerEnd.value = promotion.ends_at ? new Date(promotion.ends_at).toISOString().slice(0,16) : "";
      formEditor.method.dispatchEvent(new Event("change"));
      formEditor.updatePreview();
      renderQuestionRows();
      formEditor.submit.textContent = "حفظ تعديلات النموذج";
      formEditor.builder?.querySelector("h2")?.replaceChildren(document.createTextNode("تعديل نموذج التقديم"));
      showPage("editor");
      formEditor.builder?.scrollIntoView({ behavior: "smooth", block: "start" });
      formEditor.name.focus();
    }

    function buildApplicationCard(application) {
      const answers = (application.questions || []).map((question) => el(
        "div",
        { class: "prime-app-answer" },
        el("strong", { text: question.label }),
        el("p", { text: application.answers?.[question.key] || "—" }),
      ));
      const card = el("article", { class: "prime-app-card prime-app-submission" },
        el("div", { class: "prime-app-card-head" },
          el("div", {},
            el("span", { class: "prime-app-kicker", text: "APPLICATION #" + application.id + " · " + application.form_name }),
            el("h3", { text: application.username || "عضو " + application.user_id }),
          ),
          el("span", { class: "prime-app-status " + application.status, text: application.cancelled_at ? "ملغى من العضو" : STATUS_LABELS[application.status] || application.status }),
        ),
        el("div", { class: "prime-app-meta" },
          el("span", { text: "Discord ID: " + application.user_id }),
          el("span", { text: "تاريخ التقديم: " + (application.created_at || "—") }),
          application.assigned_reviewer_id ? el("span", { text: "المراجع المعين: " + application.assigned_reviewer_id }) : null,
          application.reviewed_by ? el("span", { text: "المراجع: " + application.reviewed_by }) : null,
        ),
        application.payment_reference ? el("div", { class: "prime-app-answer" }, el("strong", { text: "دفع خارجي: " + application.payment.amount + " " + application.payment.currency }), el("p", { text: "مرجع العملية: " + application.payment_reference }), el("p", { text: application.payment_confirmed_by ? "تم التحقق يدوياً" : "بانتظار التحقق" })) : null,
        el("div", { class: "prime-app-answers" }, ...answers),
      );
      if (application.appeal_status === "pending") {
        card.append(el("p",{text:"اعتراض العضو: "+application.appeal_reason}));
        for(const [action,label] of [["appeal_reopen","قبول الاعتراض وإعادة فتح الطلب"],["appeal_deny","رفض الاعتراض"]]) card.append(actionButton(label,"secondary",async()=>{if(!confirm(label+"؟"))return;const response=await writeApi(endpoint+"/"+application.id+"/action",{action});if(!response.ok)return toast("تعذر معالجة الاعتراض","warn");await refresh(true);}));
      }
      if (application.automation_steps?.length) card.append(el("div",{class:"prime-app-card"},el("strong",{text:"نتائج أتمتة القبول"}),...application.automation_steps.map(step=>el("p",{text:({announce:"إعلان القبول",operations:"سجل العمليات",dm:"الرسالة الخاصة",ticket:"التذكرة",rating:"طلب تقييم الخدمة"}[step.kind]||step.kind)+" · "+({pending:"بانتظار التنفيذ",waiting:"قيد التنفيذ",retrying:"إعادة محاولة الإرسال",done:"اكتمل",skipped:"تم التخطي",failed:"فشل",uncertain:"نتيجة غير مؤكدة"}[step.status]||step.status)}))));
      if (application.role_expires_at) {
        card.append(el("p",{text:"انتهاء الاشتراك: "+application.role_expires_at+" UTC · "+application.role_expiry_status}));
        if(application.role_expiry_status==="failed") card.append(actionButton("إعادة محاولة إنهاء الاشتراك","secondary",async()=>{const result=await writeApi(endpoint+"/"+application.id+"/action",{action:"retry_expiry"});if(!result.ok)return toast("تعذرت إعادة المحاولة","warn");await refresh(true);}));
      }
      if (application.ticket_action_status && application.ticket_action_status !== "disabled") {
        card.append(el("p", {text:"فتح التذكرة: "+application.ticket_action_status+(application.ticket_action_id?" #"+application.ticket_action_id:"")}));
        if (application.ticket_action_status === "failed") card.append(actionButton("إعادة محاولة فتح التذكرة","secondary",async()=>{const result=await writeApi(endpoint+"/"+application.id+"/action",{action:"retry_ticket"});if(!result.ok)return toast("تعذرت إعادة المحاولة","warn");await refresh(true);}));
      }
      if (application.approvals_required > 1) card.append(el("p", { text: "الموافقات: " + (application.approval_count || 0) + "/" + application.approvals_required }));
      if (application.status === "pending") card.append(actionButton("استلام الطلب","secondary",async()=>{const response=await writeApi(endpoint+"/"+application.id+"/action",{action:"claim"});if(!response.ok)return toast("الطلب مستلم بالفعل أو لا تملك الصلاحية","warn");await refresh(true);}));
      if (application.status === "pending" || application.status === "reviewing") {
        const aiReview = el("div", { class: "prime-app-ai-review", role: "status" });
        card.append(el("div", { class: "prime-app-actions" },
          actionButton("مساعدة PRIME AI", "secondary", () => assistApplication(application, aiReview)),
          application.payment_reference && !application.payment_confirmed_by ? actionButton("تأكيد استلام الدفع", "secondary", async () => {
            if (!confirm("هل تحققت فعلياً من استلام المبلغ خارج PRIME؟")) return;
            const response = await writeApi(endpoint + "/" + application.id + "/action", { action: "confirm_payment" });
            if (!response.ok) return toast("تعذر تأكيد الدفع", "warn");
            await refresh(true);
          }) : null,
          actionButton("قبول الطلب", "success", () => reviewApplication(application, "approve"), { disabled: Boolean((application.payment_reference && !application.payment_confirmed_by) || application.latest_message_kind === "request") }),
          actionButton("رفض الطلب", "danger", () => reviewApplication(application, "reject")),
        ), aiReview);
      }

      if (application.status === "rejected" && application.payment_confirmed_by && !application.refunded_at) {
        const reference = textInput("مرجع الاسترداد الخارجي", { maxlength: "200" });
        card.append(reference, actionButton("تسجيل استرداد خارجي مكتمل", "secondary", async () => {
          if (!reference.value.trim() || !confirm("هل أعدت المبلغ فعلياً خارج PRIME؟")) return;
          const response = await writeApi(endpoint + "/" + application.id + "/action", { action: "record_refund", reference: reference.value.trim() });
          if (!response.ok) return toast("تعذر تسجيل الاسترداد", "warn");
          await refresh(true);
        }));
      }
      if (application.refunded_at) card.append(el("p", { text: "تم تسجيل استرداد خارجي: " + application.refunded_at }));
      if (application.status === "pending") {
        const priority = el("select", { class: "prime-app-select" }, ...["عادية", "عاجلة", "إدارة عليا"].map((text, value) => el("option", { value, text })));
        priority.value = String(application.priority || 0);
        card.append(field("أولوية الطلب", priority), actionButton("حفظ الأولوية", "secondary", async () => {
          const response = await writeApi(endpoint + "/" + application.id + "/action", { action: "priority", priority: Number(priority.value) });
          if (!response.ok) return toast("تعذر تعديل الأولوية", "warn");
          await refresh(true);
        }));
        const info = el("textarea", { class: "prime-app-input", maxlength: "500", placeholder: "رسالة عامة يراها صاحب الطلب فقط" });
        const requestInfo = actionButton("طلب معلومات إضافية", "secondary", async () => {
          if (!info.value.trim()) return toast("اكتب المعلومات المطلوبة");
          try {
            const response = await writeApi(endpoint + "/" + application.id + "/action", { action: "request_info", message: info.value.trim() });
            if (!response.ok) return toast("تعذر إرسال الرسالة؛ قد يوجد طلب معلومات مفتوح", "warn");
            await refresh(true);
          } catch (_) { toast("تعذر إرسال الرسالة", "warn"); }
        }, { disabled: application.latest_message_kind === "request" });
        card.append(info, requestInfo);
      }
      const workflow = el("details", { class: "prime-app-workflow" },
        el("summary", { text: "التقييم والمقابلات وسجل الإجراءات" }),
      );
      const scoreSelect = el("select", { class: "prime-app-select", "aria-label": "تقييم المتقدم" },
        ...[1, 2, 3, 4, 5].map((value) => el("option", { value, text: value + " / 5" })),
      );
      const scoreFeedback = textInput("ملاحظات داخلية للمراجع (اختياري)", { maxlength: "1000" });
      const scoreSave = actionButton("حفظ التقييم", "secondary", async () => {
        try {
          const response = await writeApi(endpoint + "/" + application.id + "/score", {
            score: Number(scoreSelect.value), feedback: scoreFeedback.value,
          });
          const data = await readJson(response, {});
          if (!response.ok) return toast("تعذر حفظ التقييم", "warn");
          toast("تم حفظ تقييمك", "success");
          loadWorkflow();
        } catch (_) { toast("تعذر حفظ التقييم", "warn"); }
      });
      const reviewerId = textInput("Discord ID للمراجع", { inputmode: "numeric", maxlength: "22" });
      const assign = actionButton("تعيين المراجع", "secondary", async () => {
        try {
          const response = await writeApi(endpoint + "/" + application.id + "/reviewer", { reviewer_id: reviewerId.value.trim() });
          if (!response.ok) return toast("تعذر تعيين المراجع؛ تحقق من ID وصلاحياته", "warn");
          toast("تم تعيين المراجع", "success");
          loadWorkflow();
        } catch (_) { toast("تعذر تعيين المراجع", "warn"); }
      });
      const interviewAt = el("input", { class: "prime-app-input", type: "datetime-local" });
      const interviewLocation = textInput("مكان المقابلة أو رابطها", { maxlength: "200" });
      const interviewNotes = textInput("تعليمات المقابلة (اختياري)", { maxlength: "1000" });
      const schedule = actionButton("جدولة المقابلة", "secondary", async () => {
        if (!interviewAt.value) return toast("حدد موعد المقابلة أولاً", "warn");
        try {
          const response = await writeApi(endpoint + "/" + application.id + "/interviews", {
            scheduled_at: new Date(interviewAt.value).toISOString(),
            location: interviewLocation.value,
            notes: interviewNotes.value,
          });
          if (!response.ok) return toast("تعذرت جدولة المقابلة", "warn");
          toast("تمت جدولة المقابلة", "success");
          interviewAt.value = "";
          loadWorkflow();
        } catch (_) { toast("تعذرت جدولة المقابلة", "warn"); }
      });
      const workflowBody = el("div", { class: "prime-app-workflow-body" });
      const workflowHistory = el("div", { class: "prime-app-workflow-history", text: "جارٍ تحميل سجل الطلب…" });
      if (application.status === "pending" || application.status === "reviewing") {
        workflowBody.append(
          el("div", { class: "prime-app-workflow-controls" },
            field("تقييم المتقدم", scoreSelect),
            field("ملاحظات التقييم", scoreFeedback),
            scoreSave,
            field("تعيين المراجع", reviewerId),
            assign,
          ),
          el("div", { class: "prime-app-workflow-controls" },
            field("موعد المقابلة", interviewAt),
            field("المكان / الرابط", interviewLocation),
            field("ملاحظات المقابلة", interviewNotes),
            schedule,
          ),
        );
      }
      workflowBody.append(workflowHistory);
      workflow.append(workflowBody);
      card.append(workflow);

      async function loadWorkflow() {
        try {
          const response = await api(endpoint + "/" + application.id + "/workflow", { cache: "no-store" });
          const data = await readJson(response, {});
          if (!response.ok) throw new Error("workflow");
          const history = workflowHistory;
          history.replaceChildren();
          const scores = Array.isArray(data.scores) ? data.scores : [];
          const interviews = Array.isArray(data.interviews) ? data.interviews : [];
          const audit = Array.isArray(data.audit) ? data.audit : [];
          const messages = Array.isArray(data.messages) ? data.messages : [];
          messages.forEach(item => history.append(el("p", { text: (item.kind === "request" ? "رسالة الإدارة: " : "رد العضو: ") + item.body })));
          history.append(el("strong", { text: "المراجع المعيّن: " + (data.assigned_reviewer_id || "غير معيّن") }));
          history.append(el("strong", { text: "التقييمات: " + scores.length + " • المقابلات: " + interviews.length }));
          scores.forEach((item) => history.append(el("p", { text: "المراجع " + item.reviewer_id + " — " + item.score + "/5" + (item.feedback ? " — " + item.feedback : "") })));
          interviews.forEach((item) => {
            const row = el("div", { class: "prime-app-interview-row" },
              el("p", { text: "مقابلة #" + item.id + " — " + item.scheduled_at + " — " + (item.location || "بدون موقع") + " — " + item.status }),
            );
            if (item.status === "scheduled" && (application.status === "pending" || application.status === "reviewing")) {
              const updateInterview = async (nextStatus) => {
                try {
                  const result = await writeApi(endpoint + "/interviews/" + item.id + "/status", { status: nextStatus });
                  if (!result.ok) return toast("تعذر تحديث حالة المقابلة", "warn");
                  toast(nextStatus === "completed" ? "تم إنهاء المقابلة" : "تم إلغاء المقابلة", "success");
                  loadWorkflow();
                } catch (_) { toast("تعذر تحديث حالة المقابلة", "warn"); }
              };
              row.append(
                actionButton("اكتملت", "quiet", () => updateInterview("completed")),
                actionButton("إلغاء", "quiet danger", () => updateInterview("cancelled")),
              );
            }
            history.append(row);
          });
          audit.slice(0, 10).forEach((item) => history.append(el("small", { text: item.action + " • " + item.actor_id + " • " + item.created_at })));
        } catch (_) {
          const history = workflowBody.querySelector(".prime-app-workflow-history");
          if (history) history.textContent = "تعذر تحميل سجل الإجراءات حالياً.";
        }
      }
      loadWorkflow();
      return card;
    }

    function render() {
      if (disposed) return;
      host.replaceChildren();
      host.dir = "rtl";
      const intro = el("header", { class: "prime-app-intro" },
        el("div", { class: "prime-app-kicker", text: "PRIME • إدارة الخدمات" }),
        el("h1", { text: "مركز خدمات برايم" }),
        el("p", { text: "مكان واحد لإنشاء الخدمات ونشرها في ديسكورد ومتابعة طلبات الأعضاء. اختر القسم الذي تحتاجه." }),
      );
      if (loading && !loaded) {
        host.append(intro, el("div", { class: "prime-app-empty", text: "جارٍ تحميل نماذج وطلبات السيرفر…" }));
        return;
      }

      const counts = insights?.counts || {};
      const metrics = el("div", { class: "prime-app-metrics" },
        metric("النماذج", forms.length),
        metric("طلبات معلقة", counts.pending ?? applications.filter((item) => item.status === "pending").length),
        metric("قيد المراجعة", counts.reviewing ?? applications.filter((item) => item.status === "reviewing").length),
        metric("إجمالي الطلبات", insights?.total ?? applications.length),
        metric("نسبة القبول", insights?.approval_rate == null ? "—" : insights.approval_rate + "%"),
        metric("رضا الأعضاء", insights?.services?.average_rating == null ? "—" : Number(insights.services.average_rating).toFixed(1) + "/5"),
        metric("متوسط المراجعة (دقيقة)", insights?.services?.average_minutes == null ? "—" : Math.round(insights.services.average_minutes)),
        metric("طلبات متأخرة", insights?.services?.overdue || 0),
        ...Object.entries(insights?.services?.payments || {}).map(([currency, totals]) => metric("مدفوعات مؤكدة / مستردة " + currency, totals.confirmed + " / " + totals.refunded)),
      );

      const deliveryPanel = el("details", { class: "prime-app-panel" }, el("summary", { text: "سجل إرسال الإشعارات وإعادة المحاولة" }));
      const deliveryList = el("div", { class: "prime-app-list" });
      async function loadDeliveries() {
        try {
          const response = await api(endpoint + "/deliveries", { cache: "no-store" });
          const data = await readJson(response, {});
          if (!response.ok) throw Error("deliveries");
          deliveryList.replaceChildren(...(data.deliveries || []).map(item => el("div", { class: "prime-app-card" },
            el("p", { text: "#" + item.application_id + " · " + item.event + " · " + item.status + " · " + item.attempts + " محاولة" }),
            item.error ? el("small", { text: item.error }) : null,
            item.status === "retry" ? actionButton("إعادة المحاولة", "secondary", async () => {
              const result = await writeApi(endpoint + "/deliveries/" + item.id + "/retry", {});
              if (!result.ok) return toast("تعذر إعادة المحاولة", "warn");
              await loadDeliveries();
            }) : null)));
        } catch (_) { deliveryList.textContent = "تعذر تحميل سجل الإرسال"; }
      }
      deliveryPanel.append(actionButton("تحديث السجل", "secondary", loadDeliveries), deliveryList);
      deliveryPanel.addEventListener("toggle", () => { if (deliveryPanel.open) loadDeliveries(); });
      const name = textInput("مثال: التقديم للإدارة", { maxlength: "80", required: true });
      name.id = "prime-app-form-name";
      const description = el("textarea", {
        class: "prime-app-textarea",
        rows: "2",
        maxlength: "1000",
        placeholder: "اشرح للمتقدم هدف هذا النموذج وشروطه…",
      });
      const kind = el("select", { class: "prime-app-select" }, ...[["application","نموذج أو طلب خدمة"],["role_sale","بيع رتبة جاهزة"],["personal_role","طلب رتبة شخصية"]].map(([value,text])=>el("option",{value,text})));
      const channel = el("select", { class: "prime-app-select", required: true },
        el("option", { value: "", text: "اختر قناة المراجعة الخاصة" }),
        ...channelOptions(true),
      );
      const role = el("select", { class: "prime-app-select" },
        el("option", { value: "", text: "لا تمنح رتبة تلقائياً" }),
        ...roles.filter(item=>item.assignable).map((item) => el("option", { value: item.id, text: item.name })),
      );
      const cooldown = el("input", {
        class: "prime-app-input",
        type: "number",
        min: "0",
        max: "720",
        value: "72",
      });
      const icon = el("select", { class: "prime-app-select" }, ...["📋", "👥", "🤝", "🛡️", "🎫", "⭐", "🛒", "💬", "🎮"].map(value => el("option", { value, text: value })));
      const category = textInput("تصنيف الخدمة", { maxlength: "50", value: "عام" });
      const conditions = el("textarea", { class: "prime-app-input", maxlength: "500", placeholder: "شروط الخدمة" });
      const position = el("input", { class: "prime-app-input", type: "number", min: "0", max: "10000", value: "0" });
      const method = el("select", { class: "prime-app-select" }, ...[["free", "مجانية"], ["manual", "تحويل خارجي يدوي"], ["external_link", "رابط دفع خارجي"]].map(([value, text]) => el("option", { value, text })));
      const amount = textInput("مثال: 25.50", { inputmode: "decimal", maxlength: "12" });
      const currency = textInput("SAR / USD / YER", { maxlength: "3" });
      const instructions = el("textarea", { class: "prime-app-input", maxlength: "500" });
      const paymentUrl = textInput("https://", { maxlength: "500", type: "url" });
      const featured = el("input", { type: "checkbox" });
      const availability = el("select", { class: "prime-app-select" }, el("option", { value: "open", text: "متاحة" }), el("option", { value: "paused", text: "متوقفة مؤقتاً" }));
      const hours = textInput("مثال: يومياً 4–10 مساءً", { maxlength: "100" });
      const sla = el("input", { type: "number", min: "0", max: "720", value: "0", class: "prime-app-input" });
      const capacity = el("input", { type: "number", min: "0", max: "100000", value: "0", class: "prime-app-input" });
      const banner = textInput("رابط بانر الخدمة HTTPS", { maxlength: "500" });
      const reviewerRoles=el("select",{multiple:true,size:"5",class:"prime-app-select"},...roles.map(item=>el("option",{value:item.id,text:item.name})));
      const notifyMember=el("input",{type:"checkbox",checked:true});
      const autoAssign=el("input",{type:"checkbox"});
      const automationLabels={announce:"إعلان القبول",operations:"سجل العمليات",dm:"إشعار العضو في الخاص",ticket:"فتح تذكرة"};
      let automationOrder=Object.keys(automationLabels);
      let draggedAction=null;
      const automationList=el("div",{class:"prime-app-list","aria-live":"polite"});
      const automationAdd=el("select",{class:"prime-app-select","aria-label":"إضافة إجراء"});
      function renderAutomation(){
        automationList.replaceChildren(...automationOrder.map((kind,index)=>{
          const move=offset=>{const target=index+offset;if(target<0||target>=automationOrder.length)return;[automationOrder[index],automationOrder[target]]=[automationOrder[target],automationOrder[index]];renderAutomation();};
          const card=el("div",{class:"prime-app-card",draggable:"true",style:"cursor:grab"},el("strong",{text:(index+1)+". "+automationLabels[kind]}),el("div",{class:"prime-app-actions"},actionButton("↑","quiet",()=>move(-1),{disabled:index===0}),actionButton("↓","quiet",()=>move(1),{disabled:index===automationOrder.length-1}),actionButton("إزالة","danger",()=>{automationOrder=automationOrder.filter(item=>item!==kind);renderAutomation();})));
          card.addEventListener("dragstart",event=>{draggedAction=kind;event.dataTransfer.setData("text/plain",kind);});
          card.addEventListener("dragover",event=>event.preventDefault());
          card.addEventListener("drop",event=>{event.preventDefault();if(!automationOrder.includes(draggedAction)||draggedAction===kind)return;automationOrder=automationOrder.filter(item=>item!==draggedAction);automationOrder.splice(automationOrder.indexOf(kind),0,draggedAction);draggedAction=null;renderAutomation();});
          card.addEventListener("dragend",()=>{draggedAction=null;});return card;
        }));
        automationAdd.replaceChildren(el("option",{value:"",text:"اختر إجراءً"}),...Object.entries(automationLabels).filter(([kind])=>!automationOrder.includes(kind)).map(([value,text])=>el("option",{value,text})));
      }
      function setAutomation(order){automationOrder=Array.isArray(order)?order.filter(kind=>Object.hasOwn(automationLabels,kind)):Object.keys(automationLabels);renderAutomation();}
      renderAutomation();
      const automationPanel=el("div",{class:"prime-app-panel"},el("h3",{text:"محرر إجراءات القبول"}),el("p",{text:"التحقق من الدفع والموافقات ومنح الرتبة تسبق هذه الإجراءات. اسحب البطاقات أو استخدم الأسهم. الإجراءات الاختيارية تعتمد على إعدادات القنوات والتذاكر. الفشل يظهر في الطلب ولا يلغي القرار."}),automationList,automationAdd,actionButton("إضافة إجراء","secondary",()=>{if(automationAdd.value&&!automationOrder.includes(automationAdd.value)){automationOrder.push(automationAdd.value);renderAutomation();}}));
      const durationDays = el("input", {type:"number",min:"0",max:"3650",value:"0",class:"prime-app-input"});
      const approvalsRequired = el("input", { type: "number", min: "1", max: "5", value: "1", class: "prime-app-input" });
      const ticketCategory = el("select", { class: "prime-app-select" }, el("option", {value:"",text:"بدون تذكرة"}));
      async function loadTicketCategories(selected = "") {
        try {
          const response = await api(endpoint + "/ticket-categories", {cache:"no-store"});
          const data = await readJson(response, {});
          if (!response.ok) throw Error("ticket categories");
          const categories = data.categories || [];
          ticketCategory.replaceChildren(el("option", {value:"",text:"بدون تذكرة"}), ...categories.map(item => el("option",{value:item.key,text:item.label})));
          if (selected && !categories.some(item=>item.key===selected)) ticketCategory.append(el("option",{value:selected,text:selected+" (غير متاح)"}));
          ticketCategory.value=selected;
        } catch (_) { if (selected) { ticketCategory.append(el("option",{value:selected,text:selected})); ticketCategory.value=selected; } }
      }
      loadTicketCategories();
      const discount = el("input", {type:"number",min:"0",max:"90",value:"0",class:"prime-app-input"});
      const coupon = textInput("رمز الخصم (فارغ = عرض للجميع)", {maxlength:"30"});
      const offerEnd = el("input", {type:"datetime-local",class:"prime-app-input"});
      const eventDefaults = {
        customer_rating: ["رضا العملاء", "★ تقييم تجربة الخدمة", "الخدمة: {service} · {score}/5", "#E6B84E"],
        dm_rating: ["طلب تقييم الخدمة بالخاص", "كيف كانت تجربتك؟", "نشكرك على استخدام {service}.\nاختر من 1 إلى 5 نجوم لتقييم الطلب #{request_id}.", "#E6B84E"],
        dm_approved: ["رسالة قبول خاصة", "✦ تم قبول طلبك", "تهانينا! تم قبول طلبك في {service}.", "#2ECC71"],
        dm_rejected: ["رسالة رفض خاصة", "نتيجة طلبك", "لم يتم قبول طلبك في {service}.", "#E74C3C"],
        score: ["التقييم", "⭐ تقييم جديد", "تم تقييم الطلب #{request_id} · {service}\nالتقييم: {score}/5", "#F5B942"],
        approved: ["المقبولون", "✦ تم قبول الطلب", "تهانينا {member}! تم قبول طلبك في {service}.\nرقم الطلب: #{request_id}", "#2ECC71"],
        rejected: ["المرفوضون", "✦ نتيجة الطلب", "لم يتم قبول طلب {member} في {service}.\nرقم الطلب: #{request_id}", "#E74C3C"],
        operations: ["العمليات", "PRIME • سجل العمليات", "العملية: {event}\nالخدمة: {service}\nالطلب: #{request_id}", "#5865F2"],
      };
      const eventEditors = {};
      const eventPanel = el("div", { class: "prime-app-panel" },
        el("h3", { text: "قنوات الإشعارات وتصميم Embed" }),
        el("p", { text: "حدد قناة مستقلة لكل حدث. لا تظهر إلا القنوات الصالحة للبوت؛ التقييم والرفض والعمليات خاصة. صورة السيرفر تظهر تلقائياً عند عدم اختيار صورة مصغرة. طلب التقييم يُرسل بعد إجراءات القبول إذا كان إرسال الخاص مفعّلاً. المتغيرات: {member} {service} {request_id} {event} {score}" }),
      );
      Object.entries(eventDefaults).forEach(([key, defaults]) => {
        const channel = el("select", { class: "prime-app-select" },
          el("option", { value: "", text: "لا ترسل إشعاراً" }),
          ...channelOptions(["score","operations","rejected","customer_rating"].includes(key)),
        );
        const title = textInput("عنوان الرسالة", { maxlength: "200" });
        const description = el("textarea", { class: "prime-app-textarea", maxlength: "2000", rows: "4" });
        const color = el("input", { type: "color", value: defaults[3] });
        const footer = textInput("تذييل الرسالة", { maxlength: "200" });
        const thumbnail = textInput("رابط الصورة المصغرة HTTPS أو صورة مرفوعة", { maxlength: "500" });
        const image = textInput("رابط صورة البانر HTTPS أو صورة مرفوعة", { maxlength: "500" });
        const uploadControl = (target) => {
          const input=el("input",{type:"file",accept:"image/png,image/jpeg,image/webp,image/gif",class:"prime-app-input"});
          const upload=actionButton("رفع صورة / GIF","secondary",async()=>{
            const file=input.files?.[0];
            if(!file||file.size>4*1024*1024)return toast("اختر صورة حتى 4MB","warn");
            upload.disabled=true;
            try { const data=new FormData();data.append("file",file,file.name);const response=await writeApi(endpoint+"/media",data);const result=await readJson(response,{});if(!response.ok||!result.asset)return toast("تعذر رفع الصورة","warn");target.value=result.asset;update();toast("تم رفع الصورة وحفظها","success"); }
            catch(_){toast("تعذر رفع الصورة","warn");}finally{upload.disabled=false;}
          });
          return el("div",{},input,upload);
        };
        const preview = el("div", { class: "prime-app-card", "aria-live": "polite" });
        const fieldRows = el("textarea", { class: "prime-app-textarea", rows: "3", placeholder: "عنوان | قيمة | inline (اختياري) — سطر لكل حقل" });
        const controls = { channel_id: channel, title, description, color, footer, thumbnail, image };
        const readFields = () => fieldRows.value.split("\n").filter(line => line.trim()).map(line => { const [name, value, inline] = line.split("|").map(part => part.trim()); return {name, value, inline: inline === "inline"}; });
        const update = () => {
          const example = text => text.replace(/\{(member|service|request_id|event|score)\}/g, (_, token) => ({member: "@Member", service: name.value || "خدمة برايم", request_id: "123", event: defaults[0], score: "5"})[token]);
          preview.style.borderInlineStart = "4px solid " + color.value;
          const previewImage = (value, width) => /^prime-asset:[0-9a-f]{64}$/.test(value) ? el("img", {src:endpoint+"/media/"+value.slice(12),alt:"صورة مرفوعة",style:"max-width:"+width+";max-height:220px;object-fit:contain"}) : null;
          preview.replaceChildren(...[el("strong", { text: example(title.value) }), previewImage(thumbnail.value,"80px"), el("p", { text: example(description.value), style: "white-space:pre-wrap" }), ...readFields().map(item=>el("p",{text:example(item.name||"")+": "+example(item.value||"")})), previewImage(image.value,"100%"), el("small", { text: example(footer.value) })].filter(Boolean));
        };
        Object.values(controls).forEach(control => control.addEventListener("input", update));
        fieldRows.addEventListener("input",update);
        name.addEventListener("input", update);
        eventEditors[key] = { controls, update, readFields, fieldRows };
        eventPanel.append(el("details", { class: "prime-app-workflow" }, el("summary", { text: defaults[0] }),
          key.startsWith("dm_") ? null : field("قناة الإرسال", channel), field("العنوان", title), field("الوصف", description),
          field("اللون", color), field("التذييل", footer), field("الصورة المصغرة (فارغ = صورة السيرفر)", thumbnail), uploadControl(thumbnail), field("البانر", image), uploadControl(image), field("حقول إضافية (حتى 8)", fieldRows), preview,
          actionButton("إرسال تجربة إلى الخاص", "secondary", async () => {
            try {
              const config = {...Object.fromEntries(Object.entries(controls).map(([field, control]) => [field, control.value])), fields: readFields()};
              const response = await writeApi(endpoint + "/embed-test", {kind: key, config});
              toast(response.ok ? "تم إرسال المعاينة إلى الخاص" : "تعذر إرسال المعاينة", response.ok ? "success" : "warn");
            } catch (_) { toast("تعذر إرسال المعاينة", "warn"); }
          })));
      });
      const loadNotifications = (settings = {}) => {
        Object.entries(eventEditors).forEach(([key, editor]) => {
          const defaults = eventDefaults[key];
          const values = { channel_id: "", title: defaults[1], description: defaults[2], color: defaults[3], footer: "PRIME • Community Services", thumbnail: "", image: "", ...settings[key] };
          Object.entries(editor.controls).forEach(([field, control]) => { control.value = values[field] || ""; });
          editor.fieldRows.value = (values.fields || []).map(item => item.name + " | " + item.value + (item.inline ? " | inline" : "")).join("\n");
          editor.update();
        });
      };
      const readNotifications = () => Object.fromEntries(Object.entries(eventEditors).map(([key, editor]) => [key, {...Object.fromEntries(Object.entries(editor.controls).map(([field, control]) => [field, control.value])), fields: editor.readFields()}]));
      loadNotifications();
      questionWrap = el("div", { id: "prime-app-questions", class: "prime-app-question-list" });
      questionCounter = el("span", { class: "prime-app-counter", text: questionDraft.length + "/25 سؤالاً" });
      const addQuestion = actionButton("إضافة سؤال", "secondary", () => {
        if (questionDraft.length >= 25) return toast("الحد الأقصى 25 سؤالاً لكل نموذج");
        questionDraft.push({ key: "q" + questionSequence++, label: "", style: "paragraph", required: true });
        renderQuestionRows();
      });
      const createButton = actionButton(
        saving ? "جارٍ الحفظ…" : (editingFormId ? "حفظ تعديلات النموذج" : "إنشاء نموذج التقديم"),
        "primary",
        async () => {
        if (saving) return;
        const questions = questionDraft.map((item) => ({
          key: item.key,
          label: item.label.trim(),
          style: item.style,
          required: Boolean(item.required),
          max_length: Number(item.max_length) || (item.style === "paragraph" ? 1000 : item.style === "attachment_url" ? 500 : 200),
          placeholder: String(item.placeholder || "").trim().slice(0, 100),
          options: item.style === "choice" ? (item.options || []) : [],
          depends_on: item.depends_on || null,
          depends_value: item.depends_on ? String(item.depends_value || "").trim() : "",
        }));
        if (!name.value.trim()) { name.closest("details").open = true; name.focus(); return toast("اكتب اسم الخدمة"); }
        if (!channel.value) { channel.closest("details").open = true; channel.focus(); return toast("اختر قناة استقبال الطلبات"); }
        if (kind.value === "role_sale" && !role.value) { role.closest("details").open = true; role.focus(); return toast("اختر رتبة للبيع أو أنشئ رتبة جديدة"); }
        if (questions.some((item) => !item.label)) return toast("أكمل نصوص الأسئلة أولاً");
        if (questions.some((item) => item.style === "choice" && (item.options.length < 2 || item.options.length > 10))) return toast("كل سؤال اختيار يحتاج خيارين إلى عشرة خيارات");
        if (questions.some((item) => item.depends_on && !item.depends_value)) return toast("أكمل إجابة شرط الظهور لكل سؤال مشروط");
        if (Number(cooldown.value) < 0 || Number(cooldown.value) > 720) return toast("مدة الانتظار يجب أن تكون بين 0 و720 ساعة");
        saving = true;
        createButton.disabled = true;
        createButton.textContent = "جارٍ الحفظ…";
        const payload = {
          name: name.value.trim(),
          description: description.value.trim(),
          review_channel_id: channel.value,
          accepted_role_id: role.value || null,
          cooldown_hours: Number(cooldown.value),
          questions,
          service: { kind: kind.value, icon: icon.value, category: category.value, conditions: conditions.value, position: Number(position.value), promotion: {percent:Number(discount.value),code:coupon.value,ends_at:offerEnd.value?new Date(offerEnd.value+"Z").toISOString():""}, approval_actions:automationOrder.slice(), auto_assign:autoAssign.checked, reviewer_roles:Array.from(reviewerRoles.selectedOptions).map(option=>option.value), notify_member:notifyMember.checked, duration_days: Number(durationDays.value), ticket_category: ticketCategory.value, approvals_required: Number(approvalsRequired.value), featured: featured.checked, availability: availability.value, hours: hours.value, sla_hours: Number(sla.value), capacity: Number(capacity.value), banner: banner.value, notifications: readNotifications(), payment: { method: method.value, amount: amount.value, currency: currency.value, instructions: instructions.value, url: paymentUrl.value } },
        };
        try {
          const target = editingFormId
            ? endpoint + "/forms/" + editingFormId + "/update"
            : endpoint + "/forms";
          const response = await writeApi(target, payload);
          const data = await readJson(response, {});
          if (!response.ok) {
            toast(data.fields ? Object.values(data.fields)[0] : "تعذر إنشاء النموذج", "warn");
            return;
          }
          toast(
            editingFormId
              ? "تم تحديث النموذج مع الحفاظ على إجابات الطلبات السابقة"
              : "تم إنشاء نموذج التقديم",
            "success",
          );
          name.value = "";
          description.value = "";
          channel.value = "";
          role.value = "";
          cooldown.value = "72";
          editingFormId = null;
          activePage = "services";
          questionDraft = [
            { key: "q1", label: "لماذا ترغب بالانضمام؟", style: "paragraph", required: true },
            { key: "q2", label: "ما خبرتك السابقة؟", style: "paragraph", required: true },
          ];
          questionSequence = 3;
          renderQuestionRows();
          saving = false;
          await refresh(true);
        } catch (error) {
          toast("تعذر الاتصال أثناء إنشاء النموذج", "warn");
        } finally {
          saving = false;
          createButton.disabled = false;
          createButton.textContent = editingFormId ? "حفظ تعديلات النموذج" : "إنشاء نموذج التقديم";
        }
      });

      renderQuestionRows();
      const preview = el("div", { class: "prime-app-card", "aria-live": "polite" });
      const updatePreview = () => {
        preview.replaceChildren(...[
          el("span", { class: "prime-app-kicker", text: "معاينة بطاقة الخدمة" }),
          el("h3", { text: icon.value + " " + (name.value || "اسم الخدمة") }),
          el("p", { text: category.value || "عام" }),
          el("p", { text: description.value || "وصف الخدمة" }),
          conditions.value ? el("p", { text: "الشروط: " + conditions.value }) : null,
          el("strong", { text: method.value === "free" ? "مجانية" : (amount.value || "—") + " " + currency.value.toUpperCase() }),
        ].filter(Boolean));
      };
      [icon, name, category, description, conditions, method, amount, currency].forEach(control => {
        control.addEventListener("input", updatePreview);
        control.addEventListener("change", updatePreview);
      });
      updatePreview();
      const editorSection = (title, hint, open, ...children) => el("details", { class: "prime-app-editor-section", open },
        el("summary", {}, el("strong", { text: title }), el("small", { text: hint })),
        el("div", { class: "prime-app-editor-body" }, ...children),
      );
      const paymentFields = el("div", { class: "prime-app-form-grid" },
        field("السعر", amount), field("العملة (مثل SAR)", currency),
        field("تعليمات الدفع", instructions), field("رابط الدفع الخارجي", paymentUrl),
        field("نسبة الخصم %", discount), field("رمز الكوبون", coupon), field("انتهاء العرض (UTC)", offerEnd),
      );
      const updatePaymentVisibility = () => {
        paymentFields.hidden = method.value === "free";
        paymentUrl.closest("label").hidden = method.value !== "external_link";
      };
      method.addEventListener("change", updatePaymentVisibility);
      updatePaymentVisibility();
      const roleName = textInput("اسم الرتبة الجديدة", {maxlength:"60"});
      const roleColor = el("input", {type:"color",value:"#5865f2"});
      const createRole = actionButton("إنشاء رتبة في ديسكورد", "secondary", async () => {
        if (!roleName.value.trim()) return toast("اكتب اسم الرتبة", "warn");
        if (!confirm("إنشاء رتبة تجميلية جديدة في السيرفر؟ لن تمنح لأي عضو الآن.")) return;
        createRole.disabled = true;
        try {
          const response = await writeApi(endpoint + "/roles", {name:roleName.value.trim(), color:roleColor.value});
          const data = await readJson(response,{});
          if (!response.ok || !data.role) return toast(Object.values(data.fields||{})[0] || "تعذر إنشاء الرتبة؛ تحقق من صلاحيات البوت","warn");
          roles.push(data.role); roleNames.set(data.role.id,data.role.name);
          updateKind(false); role.value = data.role.id;
          roleName.value = ""; toast("تم إنشاء الرتبة واختيارها للخدمة","success");
        } catch (_) { toast("تعذر الاتصال أثناء إنشاء الرتبة","warn"); }
        finally { createRole.disabled = false; }
      }, {disabled:!canCreateRole});
      const roleDelivery = el("div", {class:"prime-app-editor-body"},
        field("الرتبة التي يحصل عليها العضو", role, "للبيع تظهر الرتب الآمنة التي يستطيع البوت منحها فقط."),
        el("details",{class:"prime-app-editor-section"},el("summary",{text:"إنشاء رتبة جديدة (اختياري)"}),
          el("div",{class:"prime-app-editor-body"},field("اسم الرتبة",roleName),field("اللون",roleColor),createRole)),
      );
      const personalHint = el("p",{class:"prime-app-description",text:"يختار العضو اسم رتبته ولونها. بعد موافقة المراجع والتحقق من الدفع إن كانت مدفوعة، ينشئ PRIME رتبة تجميلية خاصة به بلا صلاحيات إدارية."});
      const updateKind = (addQuestions = false) => {
        const previous = role.value;
        role.replaceChildren(el("option",{value:"",text:kind.value==="role_sale"?"اختر رتبة للبيع":"بدون رتبة تلقائية"}),
          ...roles.filter(item=>item.assignable && (kind.value!=="role_sale" || item.sale_safe)).map(item=>el("option",{value:item.id,text:item.name})));
        role.value = kind.value==="personal_role" ? "" : previous;
        roleDelivery.hidden = kind.value==="personal_role";
        personalHint.hidden = kind.value!=="personal_role";
        durationDays.closest("label").hidden = kind.value==="personal_role";
        if (kind.value==="personal_role") {
          durationDays.value="0";
          if (addQuestions) {
            const required = [
              {key:"personal_role_name",label:"اسم الرتبة المطلوبة",style:"short",required:true,max_length:60,placeholder:"مثال: Abdullah"},
              {key:"personal_role_color",label:"لون الرتبة (HEX)",style:"short",required:true,max_length:7,placeholder:"#5865F2"},
            ];
            questionDraft = [...required,...questionDraft.filter(q=>!required.some(item=>item.key===q.key))].slice(0,25);
            renderQuestionRows();
          }
        } else if (addQuestions && kind.value==="role_sale" && !editingFormId && questionDraft.length===2 && questionDraft[0].key==="q1" && questionDraft[0].label==="لماذا ترغب بالانضمام؟" && questionDraft[1].label==="ما خبرتك السابقة؟") {
          questionDraft = [{key:"q1",label:"ملاحظات إضافية (اختياري)",style:"paragraph",required:false,max_length:500}];
          questionSequence=2; renderQuestionRows();
        }
      };
      kind.addEventListener("change",()=>{
        updateKind(true);
        if(kind.value==="role_sale" && method.value==="free"){method.value="manual";method.dispatchEvent(new Event("change"));}
      });
      const resetEditor = () => {
        if (saving || !confirm("بدء خدمة جديدة؟ ستُفقد التعديلات التي لم تحفظها.")) return;
        editingFormId = null;
        questionDraft = [{ key: "q1", label: "", style: "paragraph", required: true }];
        questionSequence = 2;
        activePage = "editor";
        render();
      };
      const builder = el("section", { class: "prime-app-panel prime-app-form-editor" },
        el("div", { class: "prime-app-panel-head" },
          el("div", {}, el("span", { class: "prime-app-kicker", text: "محرر الخدمة" }), el("h2", { text: editingFormId ? "تعديل نموذج التقديم" : "إنشاء خدمة جديدة" })),
          actionButton("بدء خدمة جديدة", "secondary", resetEditor),
        ),
        el("p", { class: "prime-app-description", text: "ابدأ بالمعلومات والأسئلة وقناة المراجعة. افتح الأقسام الاختيارية إذا احتجت إلى الدفع أو التخصيص." }),
        editorSection("١ · معلومات الخدمة", "ما الذي سيظهر للعضو؟", true,
          field("نوع الخدمة", kind, "حدد نوع الخدمة أولاً حتى تظهر خياراتها المناسبة."), personalHint, roleDelivery,
          field("اسم الخدمة", name), field("وصف الخدمة", description),
          el("div", { class: "prime-app-form-grid" }, field("أيقونة الخدمة", icon), field("تصنيف الخدمة", category)),
          field("الشروط (اختياري)", conditions),
          el("div", { class: "prime-app-form-grid" }, field("ترتيب العرض (الأصغر أولاً)", position), field("خدمة مميزة", featured)),
          field("رابط بانر الخدمة (اختياري)", banner), preview,
        ),
        editorSection("٢ · أسئلة التقديم", "المعلومات التي تطلبها من العضو", true,
          el("div", { class: "prime-app-section-line" },
            el("div", {}, el("p", { text: "أضف من سؤال إلى 25 سؤالاً. تظهر للأعضاء على خطوات." }), questionCounter), addQuestion),
          questionWrap,
        ),
        editorSection("٣ · استقبال الطلبات والمراجعة", "حدد أين تصل الطلبات ومن يراجعها", true,
          field("قناة استقبال الطلبات (مطلوبة)", channel, "اختر قناة خاصة بفريق المراجعة."),
          field("رتب المراجعين (اختياري)", reviewerRoles, "يمكن اختيار عدة رتب. دون اختيار، يتولى الإدارة المراجعة."),
          field("التوزيع التلقائي على المراجعين", autoAssign, "يختار المراجع المؤهل صاحب أقل عدد من الطلبات النشطة."),
          field("عدد الموافقات المطلوبة", approvalsRequired),
          field("مدة انتظار إعادة التقديم (ساعة)", cooldown, "من 0 إلى 720 ساعة"),
        ),
        editorSection("٤ · الدفع والعروض", "اختياري — الخدمة مجانية افتراضياً", false,
          field("طريقة الدفع", method), paymentFields,
        ),
        editorSection("٥ · ما بعد القبول", "الرتب والتذاكر والإجراءات التلقائية", false,
          field("مدة الاشتراك بالأيام (0 = دائم)", durationDays, "استخدم رتبة مخصصة للاشتراك. الرتب الموجودة مسبقاً لا تُسحب."),
          field("فتح تذكرة بعد القبول", ticketCategory), field("إرسال نتيجة الطلب إلى الخاص", notifyMember),
          automationPanel,
        ),
        editorSection("٦ · قنوات الإشعارات وتصميم الرسائل", "خصص القبول والرفض والتقييم وسجل العمليات", false, eventPanel),
        editorSection("٧ · التوفر والحدود", "اختياري — التحكم في أوقات الخدمة وسعتها", false,
          field("حالة التوفر", availability), field("ساعات العمل", hours),
          field("هدف المراجعة بالساعات (0 بلا حد)", sla), field("السعة (0 بلا حد)", capacity),
        ),
        el("div", { class: "prime-app-save-bar" }, el("small", { text: "تأكد من الاسم والأسئلة وقناة المراجعة قبل الحفظ." }), createButton),
      );

      updateKind(false);
      formEditor = { kind, updateKind, name, description, channel, role, cooldown, icon, category, conditions, position, method, amount, currency, instructions, paymentUrl, featured, availability, hours, sla, capacity, banner, discount, coupon, offerEnd, durationDays, reviewerRoles, notifyMember, autoAssign, setAutomation, approvalsRequired, loadTicketCategories, loadNotifications, updatePreview, submit: createButton, builder };

      const formList = el("div", { class: "prime-app-list" },
        ...(forms.length ? forms.map(buildFormCard) : [el("div", { class: "prime-app-empty", text: "لم تنشئ أي نموذج بعد." })]),
      );
      const serviceSearch = textInput("ابحث عن خدمة أو تصنيف");
      serviceSearch.addEventListener("input", () => {
        const query = serviceSearch.value.trim().toLowerCase();
        const matches = forms.filter(form => [form.name, form.description, form.service?.category].join(" ").toLowerCase().includes(query));
        formList.replaceChildren(...matches.map(buildFormCard));
      });
      const publishChannel = el("select", { class: "prime-app-select", "aria-label": "قناة نشر مركز الخدمات" },
        el("option", { value: "", text: "اختر قناة النشر" }),
        ...channelOptions(),
      );
      const panelMessage = el("select",{class:"prime-app-select","aria-label":"رسالة اللوحة"},el("option",{value:"",text:"إنشاء رسالة جديدة"}));
      const panelTitle = textInput("عنوان اللوحة",{maxlength:"256",value:"مركز خدمات برايم"});
      const panelDescription = el("textarea",{class:"prime-app-textarea",rows:"5",maxlength:"4096",text:"تصفح خدمات السيرفر، اختر ما يناسبك، ثم تابع حالة طلبك من زر طلباتي."});
      const panelColor = el("input",{type:"color",value:"#5865f2"});
      const panelPreview = el("div",{class:"prime-app-card","aria-live":"polite"});
      const panelResult = el("div",{"aria-live":"polite"});
      const refreshPanelPreview = () => {
        panelPreview.style.borderInlineStart = "4px solid " + panelColor.value;
        panelPreview.replaceChildren(el("span",{class:"prime-app-kicker",text:"معاينة رسالة ديسكورد"}),el("strong",{text:panelTitle.value||"مركز خدمات برايم"}),el("p",{text:panelDescription.value,style:"white-space:pre-wrap"}),el("span",{class:"prime-app-button secondary",text:"تصفح الخدمات وتقديم طلب"}));
      };
      [panelTitle,panelDescription,panelColor].forEach(item=>item.addEventListener("input",refreshPanelPreview));
      refreshPanelPreview();
      let panelMessages = new Map();
      panelMessage.addEventListener("change",()=>{
        const item=panelMessages.get(panelMessage.value);
        if(!item)return;
        panelTitle.value=item.title;panelDescription.value=item.description||"";panelColor.value=item.color||"#5865f2";refreshPanelPreview();
      });
      const loadPanelMessages = async () => {
        const selectedChannel = publishChannel.value;
        panelMessages = new Map();
        panelMessage.replaceChildren(el("option",{value:"",text:"إنشاء رسالة جديدة"}));
        if (!selectedChannel) return;
        try {
          const response = await api(endpoint+"/panel-messages?channel_id="+encodeURIComponent(selectedChannel),{cache:"no-store"});
          const data = await readJson(response,{});
          if (publishChannel.value!==selectedChannel) return;
          if (!response.ok) return toast("تعذر قراءة رسائل اللوحة؛ يمكنك نشر رسالة جديدة","warn");
          for (const item of data.messages||[]) { panelMessages.set(item.id,item); panelMessage.append(el("option",{value:item.id,text:item.title+" · "+item.id})); }
        } catch (_) { if(publishChannel.value===selectedChannel) toast("تعذر تحميل الرسائل","warn"); }
      };
      publishChannel.addEventListener("change",loadPanelMessages);
      const publishPanel = actionButton("نشر أو تحديث اللوحة", "primary", async () => {
        if (!publishChannel.value) return toast("اختر قناة النشر");
        if (!confirm(panelMessage.value?"تحديث رسالة مركز الخدمات المحددة؟":"نشر رسالة مركز الخدمات في القناة المحددة؟")) return;
        publishPanel.disabled = true;
        try {
          const response = await writeApi(endpoint + "/panel", { channel_id: publishChannel.value, message_id:panelMessage.value||null, title:panelTitle.value, description:panelDescription.value, color:panelColor.value });
          const data = await readJson(response,{});
          if (!response.ok) return toast("تعذر النشر أو التحديث؛ تحقق من صلاحيات القناة والرسالة", "warn");
          panelResult.replaceChildren(el("p",{text:"تم حفظ لوحة الخدمات بنجاح"}));
          if (data.url && /^https:\/\/discord\.com\/channels\/[0-9]+\/[0-9]+\/[0-9]+$/.test(data.url)) panelResult.append(el("a",{href:data.url,target:"_blank",rel:"noopener noreferrer",text:"فتح الرسالة في ديسكورد"}));
          await loadPanelMessages(); panelMessage.value=data.message_id||"";
          toast("تم حفظ لوحة الخدمات", "success");
        } catch (_) { toast("تعذر نشر اللوحة", "warn"); }
        finally { publishPanel.disabled = false; }
      });
      const importFile = el("input", {type:"file",accept:".json,application/json",class:"prime-app-input"});
      const importResults = el("div",{class:"prime-app-list","aria-live":"polite"});
      const importButton = actionButton("استيراد نسخة احتياطية (معطلة افتراضياً)","secondary",async()=>{
        const file=importFile.files?.[0];
        if(!file||file.size>2*1024*1024)return toast("اختر ملف JSON حتى 2MB","warn");
        let backup;
        try{backup=JSON.parse(await file.text());}catch(_){return toast("ملف غير صالح","warn");}
        if(backup.version!==1||!Array.isArray(backup.forms)||backup.forms.length>100)return toast("نسخة غير مدعومة","warn");
        if(!confirm("استيراد "+backup.forms.length+" خدمة كخدمات جديدة معطلة؟ ستُراجع القنوات والرتب في السيرفر الحالي."))return;
        importButton.disabled=true;
        importResults.replaceChildren();
        try{
          for(const form of backup.forms){
            try{
              if(!form||typeof form!=="object")throw Error("invalid");
              const payload={name:form.name,description:form.description,review_channel_id:form.review_channel_id,accepted_role_id:form.accepted_role_id,cooldown_hours:form.cooldown_hours,questions:form.questions,service:form.service,enabled:false};
              const response=await writeApi(endpoint+"/forms",payload);
              const data=await readJson(response,{});
              importResults.append(el("p",{text:String(form.name||"خدمة")+" — "+(response.ok?"تم الاستيراد":Object.values(data.fields||{})[0]||"تعذر الاستيراد")}));
            }catch(_){importResults.append(el("p",{text:"تعذر استيراد أحد النماذج"}));}
          }
          toast("اكتمل الاستيراد؛ راجع النتائج قبل تحديث الصفحة","success");
        }finally{importButton.disabled=false;}
      });
      const formPanel = el("section", { class: "prime-app-panel" },
        el("div", { class: "prime-app-panel-head" },
          el("div", {}, el("span", { class: "prime-app-kicker", text: "كتالوج الخدمات" }), el("h2", { text: "الخدمات الحالية" })),
          actionButton("تحديث", "quiet", () => refresh(true)),
          actionButton("نسخة احتياطية JSON", "secondary", () => {
            const data = forms.map(({name, description, review_channel_id, accepted_role_id, cooldown_hours, questions, service, enabled}) => ({name, description, review_channel_id, accepted_role_id, cooldown_hours, questions, service, enabled}));
            const url = URL.createObjectURL(new Blob([JSON.stringify({version: 1, forms: data}, null, 2)], {type: "application/json"}));
            const link = el("a", {href: url, download: "prime-services-" + guildId + ".json"});
            document.body.append(link); link.click(); link.remove(); URL.revokeObjectURL(url);
          }),
        ),
        el("div", { class: "prime-app-actions" }, actionButton("إنشاء خدمة", "primary", () => showPage("editor"))),
        el("div", { class: "prime-app-editor-body" }, serviceSearch, formList),
        editorSection("نشر لوحة الخدمات في ديسكورد", "اختر القناة التي سيصل الأعضاء من خلالها إلى المركز", false, field("قناة النشر", publishChannel), field("الرسالة",panelMessage,"اختر رسالة لوحة سابقة من آخر 100 رسالة أو أنشئ رسالة جديدة."),field("عنوان اللوحة",panelTitle),field("نص اللوحة",panelDescription),field("لون اللوحة",panelColor),panelPreview,publishPanel,panelResult),
        editorSection("استيراد نسخة احتياطية", "الخدمات المستوردة تكون معطلة حتى تراجعها", false, importFile, importButton, importResults),
      );

      const filter = el("select", { class: "prime-app-select prime-app-filter", "aria-label": "فلترة الطلبات" },
        el("option", { value: "pending", text: "بانتظار المراجعة" }),
        el("option", { value: "reviewing", text: "قيد المراجعة" }),
        el("option", { value: "approved", text: "مقبولة" }),
        el("option", { value: "rejected", text: "مرفوضة" }),
        el("option", { value: "all", text: "كل الطلبات" }),
      );
      filter.value = status;
      filter.addEventListener("change", async () => {
        status = filter.value;
        await refresh(true);
      });
      const exportButton = actionButton("تصدير CSV", "secondary", exportCsv);
      const queue = el("div", { class: "prime-app-list" },
        ...(applications.length ? applications.map(buildApplicationCard) : [el("div", { class: "prime-app-empty", text: "لا توجد طلبات في هذه القائمة." })]),
      );
      const queuePanel = el("section", { class: "prime-app-panel prime-app-queue-panel" },
        el("div", { class: "prime-app-panel-head" },
          el("div", {}, el("span", { class: "prime-app-kicker", text: "المراجعة" }), el("h2", { text: "طلبات الأعضاء" })),
          el("div", { class: "prime-app-toolbar" }, filter, exportButton),
        ),
        queue,
      );

      const blacklist = el("details", { class: "prime-app-panel" }, el("summary", { text: "قائمة منع استخدام الخدمات" }));
      const blockUser = textInput("معرّف عضو Discord", { maxlength: "20" });
      const blockReason = textInput("سبب المنع (خاص بالإدارة)", { maxlength: "500" });
      const blockList = el("div", { class: "prime-app-list" });
      async function loadBlocks() {
        const result = await api(endpoint + "/blacklist", {cache: "no-store"});
        const data = await readJson(result, {});
        if (!result.ok) return toast("تعذر تحميل قائمة المنع", "warn");
        blockList.replaceChildren(...(data.members || []).map(item => el("div", {class:"prime-app-card"}, el("p",{text:item.user_id + " · " + item.reason}), actionButton("إلغاء المنع", "secondary", async () => { const response = await writeApi(endpoint + "/blacklist", {user_id:item.user_id, blocked:false}); if (!response.ok) return toast("تعذر إلغاء المنع","warn"); await loadBlocks(); }))));
      }
      blacklist.append(blockUser, blockReason, actionButton("منع العضو", "danger", async () => {
        if (!confirm("منع العضو من تقديم طلبات جديدة؟")) return;
        const response = await writeApi(endpoint + "/blacklist", {user_id:blockUser.value.trim(),reason:blockReason.value,blocked:true});
        if (!response.ok) return toast("تعذر منع العضو","warn");
        await loadBlocks();
      }), blockList);
      blacklist.addEventListener("toggle", () => { if (blacklist.open) loadBlocks().catch(() => toast("تعذر تحميل قائمة المنع","warn")); });
      const settingsAudit=el("details",{class:"prime-app-panel"},el("summary",{text:"سجل تغييرات إعدادات الخدمات"}));
      const auditList=el("div",{class:"prime-app-list"});
      async function loadSettingsAudit(){
        try{const response=await api(endpoint+"/settings-audit",{cache:"no-store"});const data=await readJson(response,{});if(!response.ok)throw Error("audit");
          auditList.replaceChildren(...(data.events||[]).map(item=>{const before=item.before||{},after=item.after||{};const keys=[...new Set([...Object.keys(before),...Object.keys(after)])].filter(key=>JSON.stringify(before[key])!==JSON.stringify(after[key]));return el("details",{class:"prime-app-card"},el("summary",{text:"#"+item.form_id+" · "+item.action+" · "+item.created_at+" UTC · "+(item.actor_id||"غير محدد")}),...keys.map(key=>el("div",{},el("strong",{text:key}),el("pre",{text:"قبل: "+JSON.stringify(before[key]??null,null,2)+"\nبعد: "+JSON.stringify(after[key]??null,null,2),style:"white-space:pre-wrap;overflow-wrap:anywhere"}))));}));
        }catch(_){auditList.textContent="تعذر تحميل السجل أو لا تملك الصلاحية";}
      }
      settingsAudit.append(actionButton("تحديث السجل","secondary",loadSettingsAudit),auditList);
      settingsAudit.addEventListener("toggle",()=>{if(settingsAudit.open)loadSettingsAudit();});
      const overview = el("section", { class: "prime-app-overview" }, metrics,
        el("div", { class: "prime-app-panel" },
          el("h2", { text: "كيف تبدأ؟" }),
          el("p", { class: "prime-app-description", text: "١. أنشئ خدمة وحدد الأسئلة وقناة المراجعة. ٢. احفظ الخدمة وانشر لوحة ديسكورد من قسم الخدمات. ٣. راجع الطلبات الواردة من قسم الطلبات." }),
          el("div", { class: "prime-app-actions" },
            actionButton("إنشاء خدمة", "primary", () => showPage("editor")),
            actionButton("مراجعة الطلبات", "secondary", () => showPage("requests")),
          ),
        ),
      );
      const settings = el("section", { class: "prime-app-overview" }, deliveryPanel, blacklist, settingsAudit);
      const pages = [
        ["overview", "نظرة عامة", overview],
        ["services", "الخدمات والنشر", formPanel],
        ["editor", "محرر الخدمة", builder],
        ["requests", "طلبات الأعضاء", queuePanel],
        ["settings", "السجلات والرقابة", settings],
      ];
      const nav = el("nav", { class: "prime-app-page-nav", "aria-label": "أقسام مركز الخدمات" });
      const buttons = new Map();
      showPage = (key) => {
        if (!pages.some(([id]) => id === key)) return;
        activePage = key;
        pages.forEach(([id, , panel]) => {
          panel.hidden = id !== key;
          buttons.get(id).setAttribute("aria-pressed", String(id === key));
        });
      };
      pages.forEach(([id, title]) => {
        const button = actionButton(title, "secondary", () => showPage(id));
        buttons.set(id, button);
        nav.append(button);
      });
      host.append(intro);
      if (resourceError) host.append( el("div",{class:"prime-app-empty",text:"تعذر جلب القنوات والرتب من ديسكورد. تأكد من صلاحياتك واتصال البوت."},actionButton("إعادة المحاولة","secondary",()=>refresh(true))));
      host.append(nav, ...pages.map(([, , panel]) => panel));
      showPage(activePage);
    }

    async function refresh(force = false) {
      if (disposed || loading || (loaded && !force)) return;
      loading = true;
      if (!loaded) render();
      try {
        const responses = await Promise.all([
          api(endpoint + "/forms", { cache: "no-store" }),
          api(endpoint + "?status=" + encodeURIComponent(status), { cache: "no-store" }),
          api(endpoint + "/insights", { cache: "no-store" }),
          api(endpoint + "/resources", { cache: "no-store" }).catch(()=>null),
        ]);
        const data = await Promise.all(responses.map((response) => response ? readJson(response, {}) : {}));
        resourceError = !responses[3]?.ok;
        channels = resourceError ? [] : (data[3].channels || []);
        roles = resourceError ? [] : (data[3].roles || []);
        canCreateRole = !resourceError && Boolean(data[3].can_create_role);
        channelNames.clear(); roleNames.clear();
        channels.forEach(item=>channelNames.set(item.id,item.name)); roles.forEach(item=>roleNames.set(item.id,item.name));
        if (!responses[0].ok || !responses[1].ok) throw new Error("applications_load_failed");
        forms = Array.isArray(data[0].forms) ? data[0].forms : [];
        applications = Array.isArray(data[1].applications) ? data[1].applications : [];
        insights = responses[2].ok ? data[2] : null;
        loaded = true;
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر تحميل إدارة التقديمات", "warn");
      } finally {
        loading = false;
        if (!disposed) render();
      }
    }

    async function toggleForm(form) {
      const enabled = !form.enabled;
      try {
        const response = await writeApi(endpoint + "/forms/" + form.id + "/toggle", { enabled });
        if (!response.ok) return toast("تعذر تغيير حالة النموذج", "warn");
        toast(enabled ? "تم تفعيل النموذج" : "تم إيقاف النموذج", "success");
        await refresh(true);
      } catch (error) {
        toast("تعذر تحديث النموذج", "warn");
      }
    }

    async function assistApplication(application, target) {
      if (!confirm("سيتم إرسال نص الأسئلة والإجابات فقط إلى مزود PRIME AI المهيأ لتحليلها. لن يُرسل معرّف المتقدم، ولن يتخذ الذكاء الاصطناعي قرار قبول أو رفض. هل تريد المتابعة؟")) return;
      target.textContent = "جارٍ إعداد تحليل مساعد…";
      target.classList.add("is-loading");
      try {
        const response = await writeApi(endpoint + "/" + application.id + "/assist", {});
        const data = await readJson(response, {});
        if (!response.ok) {
          const messages = {
            ai_session_unavailable: "جلسة الذكاء الاصطناعي غير متاحة حالياً.",
            ai_review_assistance_unavailable: "تعذر إنشاء التحليل. تحقق من إعدادات PRIME AI.",
            application_already_decided: "هذا الطلب حُسم بالفعل.",
          };
          throw new Error(messages[data.error] || "تعذر إنشاء المساعدة.");
        }
        target.replaceChildren(
          el("strong", { text: "تحليل PRIME AI — مساعدة للمراجع فقط" }),
          el("p", { text: data.assistant_review || "لا يوجد تحليل متاح." }),
          el("small", { text: data.disclaimer || "القرار النهائي للمراجع البشري." }),
        );
      } catch (error) {
        target.textContent = error.message || "تعذر إنشاء المساعدة.";
      } finally {
        target.classList.remove("is-loading");
      }
    }

    async function reviewApplication(application, action) {
      const approving = action === "approve";
      const message = approving
        ? "تأكيد قبول طلب " + application.username + "؟ قد يمنح ذلك العضو رتبة تلقائية."
        : "تأكيد رفض طلب " + application.username + "؟";
      if (!confirm(message)) return;
      try {
        const response = await writeApi(endpoint + "/" + application.id + "/action", { action });
        const data = await readJson(response, {});
        if (!response.ok) return toast(data.error === "application_already_reviewed_or_claimed" ? "الطلب قيد المراجعة أو تم اتخاذ قرار بشأنه" : "تعذر تحديث الطلب", "warn");
        toast(data.awaiting_approvals ? "تم تسجيل الموافقة "+data.count+"/"+data.required : approving ? "تم قبول الطلب" : "تم رفض الطلب", "success");
        await refresh(true);
      } catch (error) {
        toast("تعذر تنفيذ قرار الطلب", "warn");
      }
    }

    async function exportCsv() {
      try {
        const response = await api(endpoint + "/export?status=" + encodeURIComponent(status), { cache: "no-store" });
        if (!response.ok) return toast("تعذر تصدير الطلبات", "warn");
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const link = el("a", { href: url, download: "prime-applications-" + guildId + "-" + status + ".csv" });
        document.body.append(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
        toast("تم تجهيز ملف CSV", "success");
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر تنزيل ملف الطلبات", "warn");
      }
    }

    render();
    refresh();
    return () => {
      disposed = true;
      host.replaceChildren();
    };
  }

  window.PrimeCommunityApplications = { mount };
})();

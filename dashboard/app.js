(() => {
  "use strict";
  // DOM helpers
  const $ = (s, p = document) => p.querySelector(s);
  const urlMountPrefix = location.pathname === "/api" || location.pathname.startsWith("/api/") ? "/api" : "";
  const PUBLIC_SLUG_RE = /^(?=.{3,40}$)[a-z0-9]+(?:-[a-z0-9]+)*$/;
  const el = (tag, props = {}, ...children) => {
    const n = document.createElement(tag);
    Object.entries(props).forEach(([k, v]) => {
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2).toLowerCase(), v);
      else if (v !== false && v != null) n.setAttribute(k, v === true ? "" : v);
    });
    children
      .flat()
      .forEach((c) => {
        if (c == null || c === false) return;
        n.append(c instanceof Node ? c : document.createTextNode(c));
      });
    return n;
  };
  // Carry an open session across the retirement of the standalone conversation page.
  if (sessionStorage.getItem("dashboard-view") === "talk") sessionStorage.setItem("dashboard-view", "ai");
  // State
  const state = {
    session: null,
    guild: null,
    meta: null,
    incidents: [],
    actions: [],
    stats: null,
    whitelist: [],
    lockdown: false,
    protectedChannels: [],
    incidentTimer: null,
    baseline: null,
    draft: null,
    revision: null,
    updated: null,
    onboarding: null,
    commandStudio: { commands: [], roles: [], channels: [] },
    commandRegistry: { categories: [], commands: [], policies: {}, byKey: {} },
    autoResponses: [],
    autoResponderMeta: { roles: [], emojis: [], members: [] },
    commandSearch: "",
    commandCogFilter: "all",
    commandStatusFilter: "all",
    commandRoleFilter: "all",
    commandTab: "commands",
    commandCollapsedGroups: {},
    selectedCommandIds: [],
    commandSimulatorText: "",
    commandDetail: null,
    tickets: {
      active: [],
      archive: [],
      kpis: [],
      canned: [],
    },
    ticketTab: sessionStorage.getItem("ticket-tab") || "overview",
    ticketPanels: [],
    ticketRatings: [],
    ticketAnalytics: { overview: {}, priorities: [], ratings: [], staff: [], activity: [] },
    ticketBlacklist: [],
    ticketSettings: null,
    ticketPermissions: {},
    gaming: [],
    arcadeTab: sessionStorage.getItem("prime-arcade-tab") || "overview",
    arcadeFilters: {query:"",family:"all",expanded:"",studio:"",studioTab:"visual",ai:""},
    gameSessions: [],
    arcadeRooms: [],
    arcadeSettings: [],
    arcadeStudio: [],
    arcadeAI: [],
    arcadeRanked: {season:"",rows:[]},
    arcadeMissions: {},
    arcadeParty: {},
    arcadeGeo: {},
    arcadePartyGames: [],
    arcadePartyRank: [],
    arcadeShop: [],
    arcadeWorldEnabled: false,
    arcadeBrackets: [],
    arcadeLeaderboard: [],
    clanOps: {
      applications: [],
      roster: [],
      scrims: [],
      dropdown: { config: {}, categories: [] },
    },
    communityApplicationsCleanup: null,
    broadcast: {
      history: [],
      draft: {
        mode: "embed",
        channel_id: "",
        mention_type: "none",
        content: "",
        title: "",
        description: "",
        color: "#6366F1",
        thumbnail_url: "",
        image_url: "",
        footer: "AIGES TEAM Official",
      },
    },
    economy: { wealth: [], settings: null, multipliers: {} },
    subscriptionDashboard: {
      data: null,
      loading: false,
      error: "",
      guildId: null,
      tab: sessionStorage.getItem("subscription-tab") || "overview",
      query: "",
      status: "all",
    },
    logRouting: { channels: {} },
    ticketSearch: "",
    ticketStatusFilter: "all",
    ticketConfig: {
      embed_title: "مركز الدعم والتذاكر",
      embed_description: "اختر التصنيف الأقرب لطلبك لفتح قناة خاصة مع فريق الدعم.",
       embed_color: 0x6366F1,
      footer_text: "Help Desk • اختر تصنيفاً لبدء المحادثة",
      channel_id: null,
      message_id: null,
    },
    ticketDropdown: {
      config: {
        embed_title: "مركز الدعم والتذاكر",
        embed_description: "اختر التصنيف الأقرب لطلبك لفتح قناة خاصة مع فريق الدعم.",
         embed_color: "#6366F1",
        footer_text: "Help Desk • اختر تصنيفاً لبدء المحادثة",
        channel_id: null,
        message_id: null,
      },
      categories: [],
    },
    ticketCategories: [
      { key: "general", label: "الدعم العام", description: "للاستفسارات العامة، الاقتراحات، أو المشاكل التقنية", emoji: "D", support_role_ids: [], senior_role_ids: [] },
      { key: "girls-verification", label: "توثيق البنات", description: "يتم توثيقك وتمييزك عن باقي الأعضاء", emoji: "V", support_role_ids: [], senior_role_ids: [] },
      { key: "rewards", label: "المكافآت والجوائز", description: "لاستلام جوائز المسابقات الخاصة بAIGES", emoji: "R", support_role_ids: [], senior_role_ids: [] },
      { key: "content-creators", label: "برنامج صناع المحتوى", description: "للحصول على رتبة صانع محتوى ومزايا خاصة", emoji: "C", support_role_ids: [], senior_role_ids: [] },
      { key: "clan-application", label: "التقديم للكلان", description: "طلبات الانضمام إلى الكلان", emoji: "A", support_role_ids: [], senior_role_ids: [] },
    ],
    selfRoleBuilder: null,
    onboardingPreviewTimer: null,
    onboardingTab: "welcome",
    onboardingTesting: null,
    fields: {},
    saving: false,
    online: navigator.onLine,
    failures: 0,
    source: null,
    newer: false,
    activeView: sessionStorage.getItem("dashboard-view") || "overview",
    aiControlCleanup: null,
    themeTokens: null,
    themeSaved: null,
    themeDraft: null,
    themeDirty: false,
    themeSaving: false,
    themeError: "",
    drawerOpen: false,
    overviewRange: sessionStorage.getItem("overview-range") || "7d",
    overviewHeatMode: "written",
    analytics: null,
    analyticsRange: sessionStorage.getItem("analytics-range") || "7d",
    analyticsHeatMode: "written",
    analyticsLoading: false,
  };
  // Public lookup maps keep Discord snowflakes out of labels while preserving
  // the string IDs used by every existing API form and handler.
  window.guildChannels = Object.create(null);
  window.guildRoles = Object.create(null);
  let deferredInstallPrompt = null;
  let installBanner = null;

  function mobileInstallContext() {
    const standalone = window.matchMedia?.("(display-mode: standalone)")?.matches
      || window.navigator.standalone === true;
    const mobile = window.matchMedia?.("(max-width: 768px)")?.matches
      || /Android|iPhone|iPad|iPod/i.test(window.navigator.userAgent || "");
    return mobile && !standalone;
  }

  function showInstallBanner() {
    if (!deferredInstallPrompt || !mobileInstallContext() || installBanner) return;
    installBanner = el(
      "aside",
      { class: "pwa-install-pill", id: "pwa-install-banner", role: "status" },
      el("span", { text: "إضافة اختصار AIGES للشاشة الرئيسية (اختياري)" }),
      el("button", {
        class: "pwa-install-action",
        type: "button",
        text: "إضافة",
        onClick: async () => {
          const prompt = deferredInstallPrompt;
          deferredInstallPrompt = null;
          installBanner?.remove();
          installBanner = null;
          if (!prompt) return;
          try {
            await prompt.prompt();
            await prompt.userChoice;
          } catch {
            // Installation is optional; browser rejection must not affect the dashboard.
          }
        },
      }),
      el("button", {
        class: "pwa-install-dismiss",
        type: "button",
        "aria-label": "إخفاء رسالة التثبيت",
        text: "×",
        onClick: () => {
          installBanner?.remove();
          installBanner = null;
        },
      }),
    );
    document.body.append(installBanner);
  }

  function setupPwa() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("sw.js", { scope: "./", updateViaCache: "none" }).catch(() => {
        // The dashboard remains fully functional when a browser blocks SWs.
      });
    }
    addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      deferredInstallPrompt = event;
      showInstallBanner();
    });
    addEventListener("appinstalled", () => {
      deferredInstallPrompt = null;
      installBanner?.remove();
      installBanner = null;
    });
  }
  const keys = [
    "prefix",
    "anti_nuke",
    "anti_alt_days",
    "captcha_enabled",
    "captcha_role_id",
    "management_role_ids",
    "auto_role_id",
    "leave_channel_id",
    "member_auto_role_id",
    "bot_auto_role_id",
    "verified_role_id",
    "unverified_role_id",
    "rules_channel_id",
    "welcome_dm_enabled",
    "welcome_channel_id",
    "leave_channel_id",
    "welcome_message",
    "leave_message",
    "welcome_embed_enabled",
    "welcome_embed_color",
    "welcome_embed_title",
    "welcome_embed_description",
    "welcome_embed_image_url",
    "welcome_embed_sticker_id",
    "welcome_embed_footer",
    "welcome_embed_show_avatar",
    "log_channel_id",
    "anti_spam_enabled",
    "anti_link_enabled",
    "anti_invites",
    "anti_links",
    "anti_spam",
    "anti_mass_mention",
    "anti_spam_max_messages",
    "anti_spam_time_window_seconds",
    "anti_spam_action",
    "anti_spam_timeout_duration_minutes",
    "anti_spam_ignored_role_ids",
    "anti_spam_ignored_channel_ids",
    "anti_mention_max_per_message",
    "anti_mention_target_enabled",
    "anti_mention_target_max_repeats",
    "anti_mention_target_time_window_seconds",
    "anti_mention_action",
    "anti_mention_timeout_duration_minutes",
    "anti_mention_ignored_role_ids",
    "anti_mention_ignored_channel_ids",
    "banned_words_list",
    "economy_tax",
    "daily_amount",
  ];
  const onboardingKeys = [
    "welcome_channel_id",
    "leave_channel_id",
    "welcome_enabled",
    "leave_enabled",
    "welcome_message",
    "welcome_dm_message",
    "leave_message",
    "welcome_dm_enabled",
    "welcome_embed_enabled",
    "welcome_embed_color",
    "welcome_embed_title",
    "welcome_embed_description",
    "welcome_embed_image_url",
    "welcome_embed_sticker_id",
    "welcome_embed_footer",
    "welcome_embed_show_avatar",
    "welcome_generated_image_enabled",
    "welcome_canvas_config",
    "leave_embed_enabled",
    "leave_embed_color",
    "leave_embed_title",
    "leave_embed_description",
    "leave_embed_image_url",
    "leave_embed_footer",
    "leave_embed_show_avatar",
    "welcome_dm_embed_enabled",
    "welcome_dm_embed_color",
    "welcome_dm_embed_title",
    "welcome_dm_embed_description",
    "welcome_dm_embed_image_url",
    "welcome_dm_embed_footer",
    "welcome_dm_embed_show_avatar",
    "auto_role_id",
    "member_auto_role_id",
    "bot_auto_role_id",
    "verified_role_id",
    "unverified_role_id",
    "rules_channel_id",
  ];
  const settingsKeys = keys.filter((key) => !onboardingKeys.includes(key));
  const clone = (x) => JSON.parse(JSON.stringify(x));
  const sameValue = (a, b) =>
    a === b ||
    (a != null &&
      b != null &&
      typeof a === "object" &&
      typeof b === "object" &&
      JSON.stringify(a) === JSON.stringify(b));
  const changes = () =>
    !state.baseline || !state.draft
      ? {}
      : Object.fromEntries(
          settingsKeys
            .filter((k) => !sameValue(state.baseline[k], state.draft[k]))
            .map((k) => [k, state.draft[k]]),
        );
  const onboardingChanges = () =>
    !state.baseline || !state.draft
      ? {}
      : Object.fromEntries(
          onboardingKeys
            .filter((k) => !sameValue(state.baseline[k], state.draft[k]))
            .map((k) => [k, state.draft[k]]),
        );
  const dirty = () => Object.keys(changes()).length > 0;
  const onboardingDirty = () => Object.keys(onboardingChanges()).length > 0;
  // اعتماد نسخة أحدث من الخادم مع الإبقاء على تعديلات المستخدم فقط (لا على القيم القديمة غير المعدّلة)
  function adopt(snapshot, keepLocal = true) {
    const local = keepLocal ? { ...changes(), ...onboardingChanges() } : {};
    state.baseline = clone(snapshot.settings);
    state.revision = snapshot.revision;
    state.updated = snapshot.updated_at;
    state.draft = { ...clone(snapshot.settings), ...local };
    state.newer = keepLocal && Object.keys(local).length > 0;
  }
  const redirect = () => location.assign("login");
  const app = $("#app");
  // Decorative effects only. Keep data, focus and event targets on the original controls.
  const motion = (() => {
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)") ?? { matches: true };
    const fine = window.matchMedia?.("(hover: hover) and (pointer: fine)") ?? { matches: false };
    const enabled = () => !reduced.matches && !!Element.prototype.animate;
    const cards = ".overview-pro-kpi, .overview-pro-card, .dashboard-bento-card, .overview-metric, .overview-panel, .card, .prime-ai-card, .command-metric, .ticket-next-metric, .theme-preset";
    const stats = ".overview-live-counter, .overview-metric > strong, .dashboard-bento-stat > strong, .command-metric > strong, .ticket-next-metric > strong, .subscription-stat-card > strong";
    let observer, previous = new Map(), lastScope, lightFrame;
    function count(node, from, to, formatted) {
      const start = performance.now();
      const final = node.textContent;
      // Never replace the actual value used by the dashboard or screen readers.
      function tick(now) {
        const t = Math.min(1, Math.max(0, (now - start) / 440));
        if (t === 1 || !node.isConnected || reduced.matches || node.textContent !== final) {
          delete node.dataset.primeCount;
          return;
        }
        const value = Math.round(to + (from - to) * (1 - t) ** 3);
        node.dataset.primeCount = formatted ? value.toLocaleString("en-US") : String(value);
        requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    }
    function page(main, entering) {
      observer?.disconnect();
      const scope = [state.guild?.id, state.activeView].join("/");
      if (scope !== lastScope) previous.clear();
      lastScope = scope;
      const next = new Map();
      main.querySelectorAll(stats).forEach((node, i) => {
        const raw = node.dataset.counterValue ?? node.textContent;
        if (!/^(0|[1-9]\d{0,8})$/.test(raw)) return;
        const value = Number(raw);
        const key = i + ":" + (node.previousElementSibling || node.nextElementSibling)?.textContent;
        const old = previous.get(key) ?? 0;
        next.set(key, value);
        if (enabled() && old !== value) count(node, old, value, node.dataset.counterValue != null);
      });
      previous = next;
      if (!enabled() || !entering || !window.IntersectionObserver) return;
      observer = new IntersectionObserver((entries, watch) => {
        let order = 0;
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          watch.unobserve(entry.target);
          if (!enabled() || entry.target.matches(":focus-within")) continue;
          entry.target.animate([{ opacity: .62, translate: "0 9px" }, { opacity: 1, translate: "0 0" }],
            { duration: 290, delay: Math.min(order++, 5) * 36, fill: "backwards", easing: "ease-out" });
        }
      }, { rootMargin: "0px 0px 18px" });
      main.querySelectorAll(cards).forEach(node => {
        if (!node.parentElement.closest(cards)) observer.observe(node);
      });
    }
    function marker(view) {
      if (!enabled()) return;
      const current = $(".workspace-nav .nav-item.active");
      const target = Array.from(document.querySelectorAll(".workspace-nav [data-nav-view]"))
        .find(item => item.dataset.navView === view);
      if (!current || !target || current === target) return;
      const y = current.getBoundingClientRect().top - target.getBoundingClientRect().top;
      target.style.setProperty("--prime-slide", y + "px");
    }
    function wave(event, theme = false) {
      if (!enabled()) return;
      const button = event.target.closest("button:enabled");
      if (!button) return;
      const rect = button.getBoundingClientRect();
      const x = event.detail || event.type === "pointerdown" ? event.clientX : rect.left + rect.width / 2;
      const y = event.detail || event.type === "pointerdown" ? event.clientY : rect.top + rect.height / 2;
      const effect = el("span", { class: "prime-wave", "aria-hidden": "true" });
      const size = theme ? Math.hypot(innerWidth, innerHeight) : Math.hypot(rect.width, rect.height);
      Object.assign(effect.style, theme ? { inset: "0", background: "var(--blue)" } : {
        left: rect.left + "px", top: rect.top + "px", width: rect.width + "px", height: rect.height + "px",
        borderRadius: getComputedStyle(button).borderRadius, background: "var(--text)"
      });
      const center = (theme ? x : x - rect.left) + "px " + (theme ? y : y - rect.top) + "px";
      document.body.append(effect);
      const animation = effect.animate([
        { clipPath: "circle(0px at " + center + ")", opacity: theme ? .34 : .19 },
        { clipPath: "circle(" + size + "px at " + center + ")", opacity: 0 }
      ], { duration: theme ? 540 : 360, easing: "ease-out" });
      animation.onfinish = animation.oncancel = () => effect.remove();
    }
    document.addEventListener("pointerdown", event => {
      if (event.button === 0 && event.isPrimary && event.target.closest("#app button, .dock button, .modal button")) wave(event);
    }, { passive: true });
    function themeChange(event, theme) {
      if (!event || !enabled() || !document.startViewTransition) {
        applyDashboardTheme(theme);
        if (event) wave(event, true);
        return;
      }
      const root = document.documentElement;
      const box = event.currentTarget.getBoundingClientRect();
      const x = event.detail ? event.clientX : box.left + box.width / 2;
      const y = event.detail ? event.clientY : box.top + box.height / 2;
      root.style.setProperty("--prime-origin", x + "px " + y + "px");
      // Only the palette is deferred. Never replay a stale selection after a rapid click.
      document.startViewTransition(() => {
        applyDashboardTheme(state.themeDirty ? state.themeDraft : state.themeSaved);
      });
    }
    document.addEventListener("pointermove", event => {
      if (!fine.matches || !enabled() || event.pointerType !== "mouse" || lightFrame) return;
      const card = event.target.closest(cards);
      if (!card) return;
      lightFrame = requestAnimationFrame(() => {
        lightFrame = 0;
        const rect = card.getBoundingClientRect();
        card.style.setProperty("--light-x", event.clientX - rect.left + "px");
        card.style.setProperty("--light-y", event.clientY - rect.top + "px");
      });
    }, { passive: true });
    function saved() {
      const dock = $(".dock");
      if (!dock || dock.classList.contains("show")) return;
      dock.classList.add("prime-saved");
      setTimeout(() => dock.classList.remove("prime-saved"), 1450);
    }
    return { page, marker, saved, themeChange };
  })();
  // API and feedback
  function toast(message, type = "error", life = 4000) {
    recordWorkspaceNotice(message, type);
    const old = $(".toast");
    if (old) old.remove();
    const t = el("div", {
      class: `toast ${type}`,
      role: "status",
      text: type === "success" ? String(message).replace(/^✅\s*/, "") : message,
    });
    if (life > 0) {
      t.dataset.timed = "true";
      t.style.setProperty("--life", life + "ms");
    }
    document.body.append(t);
    if (life) setTimeout(() => t.remove(), life);
  }
  async function api(url, opts = {}) {
    const r = await fetch(url, opts);
    if (r.status === 401) {
      redirect();
      throw Error("unauth");
    }
    return r;
  }
  async function readJson(response, fallback = {}) {
    if (!response) return fallback;
    const contentType = response.headers?.get("content-type") || "";
    if (!contentType.toLowerCase().includes("application/json")) return fallback;
    // Read JSON error bodies too. Hiding them made API validation failures
    // appear as generic save failures in production.
    try {
      return await response.json();
    } catch (_) {
      return fallback;
    }
  }
  async function optionalJson(url, fallback = {}) {
    try {
      return await readJson(await api(url), fallback);
    } catch (error) {
      if (error.message === "unauth") throw error;
      return fallback;
    }
  }
  async function refreshSession() {
    const r = await api("api/me", { cache: "no-store" });
    const data = await readJson(r, {});
    if (!data.auth || !data.session) return false;
    state.session = data.session;
    return true;
  }
  async function writeApi(url, body, retry = true, method = "POST") {
    try {
      const multipart = body instanceof FormData;
      const options = {
        method,
        headers: {
          ...(multipart ? {} : {"Content-Type": "application/json"}),
          "X-CSRF-Token": state.session.csrf,
        },
        body: multipart ? body : JSON.stringify(body),
      };
      let response = await api(url, options);
      if (response.status === 403 && retry) {
        const data = await readJson(response.clone(), {});
        if (data.error === "csrf" && await refreshSession()) {
          options.headers["X-CSRF-Token"] = state.session.csrf;
          response = await api(url, options);
        }
      }
      return response;
    } catch (error) {
      if (error.message !== "unauth") {
        toast("تعذر الاتصال بالخادم. تحقق من الاتصال وحاول مجدداً", "warn");
      }
      throw error;
    }
  }
  function primeAIRequest(method, url, body) {
    if (method === "GET") return api(url, { cache: "no-store" });
    if (["POST", "PUT", "DELETE"].includes(method)) return writeApi(url, body || {}, true, method);
    return Promise.reject(new Error("unsupported_method"));
  }
  const THEME_PRESET_SOURCES = [
    ["prime-blue", "أزرق AIGES", "primary", "secondary"],
    ["indigo", "نيلي", "secondary", "accent"],
    ["sky", "سماوي", "accent", "chart2"],
    ["emerald", "زمردي", "chart2", "chart3"],
    ["amber", "عنبر", "chart3", "chart4"],
    ["rose", "وردي", "chart4", "chart5"],
    ["violet", "بنفسجي", "chart5", "destructive"],
    ["crimson", "قرمزي", "destructive", "primary"],
    ["ice-blue", "أزرق جليدي", "foreground", "accent"],
    ["muted-silver", "فضي", "mutedForeground", "foreground"],
    ["blue-amber", "أزرق وعنبر", "primary", "chart3"],
    ["indigo-emerald", "نيلي وزمردي", "secondary", "chart2"],
    ["sky-violet", "سماوي وبنفسجي", "accent", "chart5"],
    ["emerald-rose", "زمردي ووردي", "chart2", "chart4"],
    ["amber-indigo", "عنبر ونيلي", "chart3", "secondary"],
    ["rose-sky", "وردي وسماوي", "chart4", "accent"],
    ["violet-blue", "بنفسجي وأزرق", "chart5", "primary"],
    ["crimson-amber", "قرمزي وعنبر", "destructive", "chart3"],
    ["ice-indigo", "جليدي ونيلي", "foreground", "secondary"],
    ["silver-violet", "فضي وبنفسجي", "mutedForeground", "chart5"],
  ];
  const THEME_COLOR_FIELDS = [
    ["primary", "لون التمييز والأزرار"],
    ["secondary", "اللون الثانوي"],
    ["background", "خلفية اللوحة"],
    ["surface", "البطاقات والأسطح"],
    ["surfaceAlt", "السطح الثانوي"],
    ["text", "النص"],
    ["muted", "النص الثانوي"],
    ["border", "الحدود"],
  ];
  function themeTokenValue(mode, role) {
    return state.themeTokens?.color?.[mode]?.[role]?.$value || "";
  }
  function buildDashboardTheme(mode, primary, secondary, preset = "custom", buttonStyle = "solid") {
    return {
      preset,
      primary,
      secondary,
      background: themeTokenValue(mode, "background"),
      surface: themeTokenValue(mode, "card"),
      surfaceAlt: themeTokenValue(mode, "popover"),
      text: themeTokenValue(mode, "foreground"),
      muted: themeTokenValue(mode, "mutedForeground"),
      border: themeTokenValue(mode, "border"),
      buttonStyle,
    };
  }
  const signatureThemes = [
    {
      label: "Royal Gold", preset: "aiges-gold", primary: "#d4af37", secondary: "#f5d78e",
      background: "#080808", surface: "#121212", surfaceAlt: "#1d1d1c",
      text: "#f5f2eb", muted: "#a3a3a3", border: "#302a18",
    },
    {
      label: "Obsidian", preset: "aiges-obsidian", primary: "#c2a873", secondary: "#e2d6bf",
      background: "#000000", surface: "#090909", surfaceAlt: "#161513",
      text: "#f8f7f3", muted: "#aeaaa0", border: "#302d28",
    },
    {
      label: "Platinum", preset: "aiges-platinum", primary: "#ccd4df", secondary: "#99acc6",
      background: "#080a0d", surface: "#11151b", surfaceAlt: "#1e242e",
      text: "#f5f8fc", muted: "#adb8c9", border: "#333c49",
    },
    {
      label: "Ivory", preset: "aiges-ivory", primary: "#805510", secondary: "#9a671b",
      background: "#f6f2e9", surface: "#fffdfa", surfaceAlt: "#efe7d7",
      text: "#261f14", muted: "#695e4f", border: "#d8cbb4",
    },
    {
      label: "Midnight", preset: "aiges-midnight", primary: "#f1c772", secondary: "#90b4e0",
      background: "#060d1b", surface: "#101c30", surfaceAlt: "#192b44",
      text: "#f4f6fb", muted: "#a6b7d1", border: "#304260",
    },
  ].map(({label, ...colors}) => ({
    id: colors.preset, label, theme: {...colors, buttonStyle: "solid"},
  }));
  function systemDashboardTheme() {
    return {...signatureThemes[0].theme};
  }
  function tokenFontStack(name) {
    return (state.themeTokens?.typography?.fontFamily?.[name]?.$value || [])
      .map((family) => /^[a-z-]+$/i.test(family) ? family : `"${String(family).replaceAll('"', "")}"`)
      .join(", ");
  }
  function applyDashboardFoundationTokens() {
    const root = document.documentElement;
    const sans = tokenFontStack("sans");
    const mono = tokenFontStack("mono");
    const radius = state.themeTokens?.radius?.base?.$value;
    const spacing = state.themeTokens?.spacing?.base?.$value;
    if (!sans || !mono || !radius || !spacing) throw Error("theme_tokens_invalid");
    root.style.setProperty("--prime-font-sans", sans);
    root.style.setProperty("--prime-font-mono", mono);
    root.style.setProperty("--prime-radius-base", radius);
    root.style.setProperty("--prime-spacing-base", spacing);
  }
  function dashboardThemePresets() {
    const presets = THEME_PRESET_SOURCES.map(([id, label, primaryRole, secondaryRole]) => {
      const theme = buildDashboardTheme(
        "dark",
        themeTokenValue("dark", primaryRole),
        themeTokenValue("dark", secondaryRole),
        id,
      );
      return { id, label, theme };
    });
    return [...signatureThemes, ...presets];
  }
  function applyDashboardTheme(theme) {
    theme = theme || systemDashboardTheme();
    const root = document.documentElement;
    root.dataset.aigesPalette = theme.preset;
    root.classList.toggle("aiges-gold", theme.preset === "aiges-gold");
    const mapped = {
      "--bg": theme.background,
      "--surface": theme.surface,
      "--surface-2": theme.surfaceAlt,
      "--line": theme.border,
      "--text": theme.text,
      "--muted": theme.muted,
      "--blue": theme.primary,
      "--blurple": theme.secondary,
      "--overview-ink": theme.text,
      "--overview-muted": theme.muted,
      "--overview-panel": theme.surface,
      "--overview-panel-raised": theme.surfaceAlt,
      "--overview-border": theme.border,
      "--overview-blue": theme.primary,
      "--overview-cyan": theme.secondary,
      "--prime-bg-base": theme.background,
      "--prime-bg-surface": theme.surface,
      "--prime-bg-card": theme.surface,
      "--prime-indigo": theme.primary,
      "--prime-purple": theme.secondary,
      "--prime-border": theme.border,
      "--theme-action-foreground": themeActionForeground(theme.primary),
    };
    root.classList.add("dashboard-theme-enabled");
    root.dataset.dashboardButtonStyle = theme.buttonStyle;
    Object.entries(mapped).forEach(([name, value]) => root.style.setProperty(name, value));
  }
  function themeActionForeground(background) {
    const dark = themeTokenValue("dark", "background");
    const light = themeTokenValue("light", "primaryForeground");
    const toLuminance = (hex) => {
      const channels = hex.match(/[0-9a-f]{2}/gi)?.map((part) => parseInt(part, 16) / 255) || [];
      if (channels.length !== 3) return 0;
      const linear = channels.map((value) => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
      return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
    };
    const bg = toLuminance(background);
    const darkL = toLuminance(dark), lightL = toLuminance(light);
    const contrast = (luminance) => (Math.max(bg, luminance) + 0.05) / (Math.min(bg, luminance) + 0.05);
    return contrast(darkL) >= contrast(lightL) ? dark : light;
  }
  async function loadDashboardTheme() {
    const [tokensResponse, themeResponse] = await Promise.all([
      api("api/design-system/tokens", { cache: "no-store" }),
      api("api/user/theme", { cache: "no-store" }),
    ]);
    const [tokens, saved] = await Promise.all([
      readJson(tokensResponse, {}),
      readJson(themeResponse, {}),
    ]);
    const sans = tokens.typography?.fontFamily?.sans?.$value;
    const mono = tokens.typography?.fontFamily?.mono?.$value;
    if (
      !tokensResponse.ok || !tokens.color?.dark || !tokens.color?.light || !themeResponse.ok
      || !Array.isArray(sans) || !sans.length
      || !Array.isArray(mono) || !mono.length
      || typeof tokens.radius?.base?.$value !== "string"
      || typeof tokens.spacing?.base?.$value !== "string"
    ) {
      throw Error("theme_load_failed");
    }
    state.themeTokens = tokens;
    applyDashboardFoundationTokens();
    state.themeSaved = saved.theme && typeof saved.theme === "object" ? saved.theme : null;
    state.themeDraft = state.themeSaved ? clone(state.themeSaved) : null;
    state.themeDirty = false;
    applyDashboardTheme(state.themeSaved);
  }
  // Shared components
  function avatar(src, name) {
    const a = el("div", { class: "avatar" });
    if (src) {
      const im = el("img", { src, alt: "" });
      im.onerror = () => {
        im.remove();
        a.textContent = (name || "?").slice(0, 1);
      };
      a.append(im);
    } else a.textContent = (name || "?").slice(0, 1);
    return a;
  }
  function guildIcon(g) {
    const i = el("span", { class: "guild-icon" });
    if (g.icon) {
      const im = el("img", { src: g.icon, alt: "" });
      im.onerror = () => {
        im.remove();
        i.textContent = g.name.slice(0, 1);
      };
      i.append(im);
    } else i.textContent = g.name.slice(0, 1);
    return i;
  }
  function header() {
    const h = el("header", { class: "topbar" }),
      inr = el("div", { class: "topbar-inner" });
    inr.append(
      el(
        "button",
        {
          class: "menu-toggle",
          type: "button",
          "aria-label": "فتح قائمة الأقسام",
          "aria-expanded": String(state.drawerOpen),
          onClick: () => toggleDrawer(),
        },
        el("span", { text: "☰" }),
      ),
      el(
        "div",
        { class: "brand" },
        pc3BrandImage(),
        el("strong", { "data-pc3-brand-name":"", text: pc3ReadBrand().name || "AIGES | TEAM" }),
        el("i", { text: "تطوير abood2026" }),
      ),
      el("div", { class: "head-grow" }),
    );
    const picker = el("div", { class: "server-picker" }),
      btn = el("button", {
        class: "picker-button",
        "aria-expanded": "false",
        type: "button",
      });
    const setBtn = () => {
      btn.replaceChildren(
        el(
          "span",
          { class: "guild-value" },
          guildIcon(state.guild),
          el("span", { class: "ell", text: state.guild.name }),
        ),
        el("span", { text: "⌄" }),
      );
    };
    setBtn();
    const menu = el("div", { class: "popover", hidden: true });
    state.session.guilds.forEach((g) => {
      if (g.bot_present === false) {
        if (g.invite_url && state.session.bot_identity_matches_client === true) {
          menu.append(
            el(
              "a",
              {
                class: "option",
                href: g.invite_url,
                target: "_blank",
                rel: "noopener noreferrer",
              },
              guildIcon(g),
              el("span", { class: "ell", text: g.name }),
              el("small", { text: "إضافة AIGES" }),
            ),
          );
        }
        return;
      }
      const o = el(
        "button",
        { class: "option", type: "button", onClick: () => chooseGuild(g.id) },
        guildIcon(g),
        el("span", { class: "ell", text: g.name }),
      );
      menu.append(o);
    });
    btn.onclick = () => {
      const open = menu.hidden;
      menu.hidden = !open;
      btn.setAttribute("aria-expanded", String(open));
    };
    picker.append(btn, menu);
    const ping = el("div", { class: "ping", id: "ping" });
    inr.append(
      picker,
      ping,
      el(
        "div",
        { class: "user" },
        avatar(state.session.avatar, state.session.username),
        el("span", { text: state.session.username }),
        el("a", { class: "logout", href: "logout", text: "خروج" }),
      ),
    );
    h.append(inr);
    return h;
  }
  const viewLabels = {
    overview: { label: "نظرة عامة", icon: "⌂", hint: "مركز القيادة" },
    studio: { label: "استوديو إيجوس", icon: "✧", hint: "AIGES Studio" },
    controlCenter: { label: "مركز الإدارة", icon: "▦", hint: "AIGES Control Center" },
    reputation: { label: "سمعة الأعضاء", icon: "✧", hint: "Member Reputation" },
    tickets: { label: "التذاكر", icon: "▣", hint: "Help Desk" },
    gaming: { label: "مركز الألعاب", icon: "◉", hint: "AIGES ARCADE" },
    subscriptions: { label: "الاشتراكات", icon: "◈", hint: "Subscription Control" },
    clan: { label: "الكلان والتنافس", icon: "♛", hint: "Clan Ops" },
    broadcast: { label: "استوديو البث", icon: "✦", hint: "Broadcast Studio" },
    dmBroadcast: { label: "البث بالخاص", icon: "✉", hint: "Discord DMs" },
    announcements: { label: "📢 المساحة الإعلانية", icon: "📢", hint: "Auto Reactions" },
    interactiveInfo: { label: "لوحة الأزرار التفاعلية", icon: "▣", hint: "Ephemeral Info Panel" },
    tempVoice: { label: "الرومات المؤقتة", icon: "◉", hint: "Temporary Voice" },
    commands: { label: "الأوامر والأتمتة", icon: "⌘", hint: "Commands" },
    onboarding: { label: "الترحيب والأدوار", icon: "✦", hint: "Onboarding" },
    security: { label: "الحماية", icon: "◈", hint: "Security" },
    moderation: { label: "المراقبة", icon: "⚔", hint: "Moderation" },
    analytics: { label: "السجلات", icon: "◉", hint: "Analytics" },
    leveling: { label: "المستويات", icon: "✦", hint: "Levels" },
    economy: { label: "الاقتصاد", icon: "◌", hint: "Economy" },
    community: { label: "المجتمع", icon: "◎", hint: "Community" },
    applications: { label: "التقديمات", icon: "▤", hint: "Applications" },
    ai: { label: "الذكاء الاصطناعي", icon: "✧", hint: "A1 Agent" },
    appearance: { label: "المظهر الشخصي", icon: "◐", hint: "Personal Theme" },
    settings: { label: "الإعدادات", icon: "⚙", hint: "Configuration" },
    backup: { label: "النسخ الاحتياطي", icon: "⤓", hint: "Guild Backup & Restore" },
    system: { label: "النظام", icon: "⌁", hint: "Runtime" },
  };
  // PRIME CONTROL 3.0: stable routes organized by task, not implementation.
  const workspaceGroups = [
    { id: "home", label: "الرئيسية", views: ["overview"] },
    { id: "management", label: "الإدارة والحماية", views: ["controlCenter", "studio", "moderation", "security", "reputation"] },
    { id: "automation", label: "الأوامر والتفاعل", views: ["commands", "interactiveInfo", "broadcast", "dmBroadcast", "announcements"] },
    { id: "community", label: "الخدمات والمجتمع", views: ["tickets", "applications", "onboarding", "tempVoice", "community"] },
    { id: "play", label: "الترفيه والاقتصاد", views: ["gaming", "clan", "economy", "subscriptions"] },
    { id: "identity", label: "الهوية والتصميم", views: ["leveling", "appearance"] },
    { id: "ai", label: "A1 Agent", views: ["ai"] },
    { id: "system", label: "النظام والإعدادات", views: ["analytics", "settings", "backup", "system"] },
  ];
  const favoriteKey = () => "prime-control-v3-favorites:" + (state.session?.id || state.session?.user_id || state.session?.username || "local");
  function favoriteViews() {
    try {
      const saved = JSON.parse(localStorage.getItem(favoriteKey()) || "[]");
      return Array.isArray(saved) ? [...new Set(saved.filter(view => Object.hasOwn(viewLabels, view)))].slice(0, 8) : [];
    } catch { return []; }
  }
  function toggleFavorite(view) {
    if (!Object.hasOwn(viewLabels, view)) return;
    const current = favoriteViews();
    if (!current.includes(view) && current.length >= 8) {
      toast("يمكن تثبيت ثمانية أقسام كحد أقصى.", "warn");
      return;
    }
    try {
      localStorage.setItem(favoriteKey(), JSON.stringify(current.includes(view) ? current.filter(item => item !== view) : [...current, view]));
    } catch {
      toast("تعذر حفظ المفضلة في هذا المتصفح.", "warn");
      return;
    }
    refreshFavoriteViews();
    const quickAccess = document.querySelector(".pc3-quick-access");
    if (quickAccess) quickAccess.replaceWith(overviewQuickAccess());
  }
  function refreshFavoriteViews() {
    const favorites = favoriteViews();
    document.querySelectorAll(".pc3-favorites-list").forEach(host => {
      host.replaceChildren(...(favorites.length ? favorites.map(navButton) : [el("small", { class: "pc3-favorites-empty", text: "ثبّت قسمًا من أدوات إضافية." })]));
    });
    document.querySelectorAll("[data-pc3-favorite]").forEach(button => {
      const pinned = favorites.includes(button.dataset.pc3Favorite);
      button.setAttribute("aria-pressed", String(pinned));
      button.textContent = pinned ? "★ مثبت" : "☆ تثبيت";
    });
  }
  // PRIME CONTROL 3.1: personal navigation preferences, no guild settings writes.
  const pc31DefaultQuick = ["overview", "tickets", "commands"];
  const pc31NavKey = suffix => pc3LayoutKey()+":nav:"+suffix;
  function pc31ReadViews(raw, limit, fallback = []) {
    try {
      const list = JSON.parse(raw || "null");
      return Array.isArray(list) ? [...new Set(list.filter(v => typeof v === "string" && Object.hasOwn(viewLabels, v)))].slice(0,limit) : [...fallback];
    } catch { return [...fallback]; }
  }
  function pc31QuickViews() {
    try {
      const items=pc31ReadViews(localStorage.getItem(pc31NavKey("quick")),3,pc31DefaultQuick);
      return [...items,...pc31DefaultQuick.filter(v=>!items.includes(v))].slice(0,3);
    } catch { return [...pc31DefaultQuick]; }
  }
  function pc31RecentViews() {
    try { return pc31ReadViews(sessionStorage.getItem(pc31NavKey("recent")),4); }
    catch { return []; }
  }
  function pc31RememberView(view) {
    try { sessionStorage.setItem(pc31NavKey("recent"),JSON.stringify([view,...pc31RecentViews().filter(v=>v!==view)].slice(0,4))); } catch {}
  }
  function pc31RefreshRecent() {
    const recent=pc31RecentViews().filter(v=>v!==state.activeView).slice(0,3);
    document.querySelectorAll(".pc31-recent-list").forEach(host=>{
      host.replaceChildren(...recent.map(navButton));
      if(host.parentElement)host.parentElement.hidden=!recent.length;
    });
  }
  function pc31RecentNavigation() {
    const recent=pc31RecentViews().filter(v=>v!==state.activeView).slice(0,3);
    return el("section",{class:"pc31-recent",hidden:!recent.length},el("h3",{text:"مؤخراً"}),el("div",{class:"pc31-recent-list"},...recent.map(navButton)));
  }
  function pc31RailCollapsed() {
    try { return localStorage.getItem(pc31NavKey("rail"))==="1"; }catch{return false;}
  }
  function pc31SetRail(collapsed) {
    app.classList.toggle("pc31-rail",collapsed);
    try{localStorage.setItem(pc31NavKey("rail"),collapsed?"1":"0");}catch{}
    document.querySelectorAll("[data-pc31-rail]").forEach(b=>{b.setAttribute("aria-pressed",String(collapsed));b.title=collapsed?"توسيع القائمة":"تصغير القائمة";});
  }
  function pc31CustomizeNav() {
    closeNavigationOverlays();
    let fav=[...favoriteViews()];
    const quick=pc31QuickViews();
    const selects=quick.map((v,i)=>{
      const s=el("select",{"aria-label":"الاختصار "+(i+1)},...Object.entries(viewLabels).map(([key,meta])=>el("option",{value:key,text:meta.label})));
      s.value=v;return s;
    });
    const favHost=el("div",{class:"pc3-layout-list"});
    const draw=()=>favHost.replaceChildren(...fav.map((v,i)=>el("div",{class:"pc3-layout-row"},el("strong",{text:viewLabels[v].label}),...[-1,1].map(step=>el("button",{class:"pc3-tool-button",type:"button",disabled:i+step<0||i+step>=fav.length,text:step<0?"↑":"↓","aria-label":viewLabels[v].label+(step<0?" لأعلى":" لأسفل"),onClick:()=>{[fav[i],fav[i+step]]=[fav[i+step],fav[i]];draw();}})))));
    draw();
    const status=el("p",{class:"hint",role:"status",text:"تفضيلاتك محلية لهذا الحساب والسيرفر."});
    pc3Dialog("تخصيص التنقل",el("div",{class:"pc3-layout-list"},
      el("h3",{text:"اختصارات الجوال الثلاثة"}),...selects.map((s,i)=>el("label",{class:"pc31-nav-field"},el("span",{text:"الاختصار "+(i+1)}),s)),
      el("h3",{text:"ترتيب المفضلة"}),favHost,status,
      el("div",{class:"pc3-layout-row"},
        el("button",{class:"pc3-tool-button",type:"button",text:"الاختصارات الافتراضية",onClick:()=>selects.forEach((s,i)=>s.value=pc31DefaultQuick[i])}),
        el("button",{class:"pc3-tool-button",type:"button",text:"حفظ",onClick:()=>{
          const next=selects.map(s=>s.value);
          if(new Set(next).size!==3){status.textContent="اختر ثلاثة أقسام مختلفة.";return;}
          try{localStorage.setItem(pc31NavKey("quick"),JSON.stringify(next));localStorage.setItem(favoriteKey(),JSON.stringify(fav));}
          catch{status.textContent="تعذر حفظ التفضيلات.";return;}
          $(".pc3-detail-dialog")?.close();
          $(".mobile-nav-wrap")?.replaceWith(mobileNav());
          const dock=$(".pc3-save-dock");if(dock)pc3ObserveSaveDock(dock);
          refreshFavoriteViews();pc31RefreshRecent();
          const access=$(".pc3-quick-access");if(access)access.replaceWith(overviewQuickAccess());
          toast("تم حفظ ترتيب التنقل","success");
        }})
      )));
  }
  function pc31NavTools(mobile=false) {
    return el("div",{class:"pc31-nav-tools"},
      el("button",{class:"pc3-tool-button pc31-nav-search",type:"button",title:"بحث الأقسام",onClick:()=>{closeNavigationOverlays();openCommandPalette();}},el("span",{text:"⌕","aria-hidden":"true"}),el("span",{class:"pc31-tool-label",text:"بحث الأقسام"})),
      el("button",{class:"pc3-tool-button pc31-nav-customize",type:"button",title:"تخصيص التنقل",onClick:pc31CustomizeNav},navGlyph("settings","⚙"),el("span",{class:"pc31-tool-label",text:"تخصيص"})),
      mobile?el("button",{class:"pc3-tool-button",type:"button",text:"إغلاق",onClick:closeMobileMoreMenus}):null);
  }
  function groupedNavigation(excluded = []) {
    return workspaceGroups.map(group => {
      const views = group.views.filter(view => !excluded.includes(view));
      const store = group.id === "identity" ? profileStoreAdminLink() : null;
      if (!views.length && !store) return null;
      return el("details", { class: "pc3-nav-group", "data-pc3-group": group.id, open: views.includes(state.activeView) || group.id === "home" },
        el("summary", {title:group.label,"aria-label":group.label,onClick:ev=>{
          if(app.classList.contains("pc31-rail") && ev.currentTarget.closest(".workspace-nav") && !isMobileWorkspace()){
            ev.preventDefault();pc31SetRail(false);ev.currentTarget.parentElement.open=true;
          }
        }}, navGlyph(group.views[0],"•"),el("span", { class:"pc31-group-label",text: group.label }),el("span",{class:"pc31-group-count",text:String(views.length+(store?1:0))}), el("span", { class: "pc3-chevron", text: "⌄", "aria-hidden": "true" })),
        el("div", { class: "pc3-nav-group-items" }, ...views.map(navButton), store),
      );
    }).filter(Boolean);
  }
  function favoriteNavigation() {
    const favorites = favoriteViews();
    return el("section", { class: "pc3-favorites" },
      el("h3", { text: "المفضلة" }),
      el("div", { class: "pc3-favorites-list" }, ...(favorites.length ? favorites.map(navButton) : [el("small", { class: "pc3-favorites-empty", text: "ثبّت قسمًا من أدوات إضافية." })])),
    );
  }
  // Personal presentation controls never write guild settings.
  const presentationKey = () => "prime-control-v3-density:" + (state.session?.id || state.session?.user_id || state.session?.username || "local");
  function workspaceDensity() {
    try { return localStorage.getItem(presentationKey()) === "compact" ? "compact" : "comfortable"; }
    catch { return "comfortable"; }
  }
  function syncWorkspaceDensity() {
    const compact = workspaceDensity() === "compact";
    app.classList.toggle("pc3-compact", compact);
    document.querySelectorAll("[data-pc3-density]").forEach(button => {
      button.textContent = compact ? "عرض مريح" : "عرض مدمج";
      button.setAttribute("aria-pressed", String(compact));
    });
  }
  function toggleWorkspaceDensity() {
    try { localStorage.setItem(presentationKey(), workspaceDensity() === "compact" ? "comfortable" : "compact"); }
    catch { toast("تعذر حفظ تفضيل العرض.", "warn"); return; }
    syncWorkspaceDensity();
  }
  // Notifications are the actual feedback from this browser session, not
  // fabricated server events or a persistent server-wide audit log.
  const workspaceNotices = new Map();
  function currentNotices() {
    return workspaceNotices.get(String(state.guild?.id || "")) || [];
  }
  function recordWorkspaceNotice(message, type) {
    if (!state.guild?.id) return;
    const key = String(state.guild.id);
    const entries = currentNotices();
    const text = String(message ?? "").replace(/^✅\s*/, "").slice(0, 350);
    if (!text) return;
    const previous = entries[0];
    if (previous?.text === text && previous?.type === type && Date.now() - previous.at < 1500) return;
    workspaceNotices.set(key, [{ text, type, at: Date.now(), unread: true }, ...entries].slice(0, 40));
    syncWorkspaceNotices();
  }
  function syncWorkspaceNotices() {
    const count = currentNotices().filter(item => item.unread).length;
    document.querySelectorAll("[data-pc3-notices]").forEach(button => {
      button.textContent = count ? `الإشعارات (${count})` : "الإشعارات";
    });
  }
  function openWorkspaceNotices() {
    $(".command-palette-back")?.close();
    $(".pc3-notice-dialog")?.close();
    const dialog = el("dialog", { class: "pc3-notice-dialog", "aria-label": "إشعارات الجلسة" });
    const list = el("div", { class: "pc3-notice-list" });
    const show = () => {
      const entries = currentNotices();
      list.replaceChildren(...(entries.length ? entries.map(item =>
        el("article", { class: "pc3-notice-item", "data-tone": ["success", "warn", "error", "info"].includes(item.type) ? item.type : "info" },
          el("span", { class: "pc3-notice-dot", "aria-hidden": "true" }),
          el("div", {}, el("strong", { text: item.text }), el("small", { text: new Date(item.at).toLocaleTimeString("ar", { hour: "2-digit", minute: "2-digit" }) })),
        )
      ) : [el("p", { class: "pc3-notice-empty", text: "لا توجد إشعارات في هذه الجلسة." })]));
      entries.forEach(item => { item.unread = false; });
      syncWorkspaceNotices();
    };
    dialog.append(
      el("header", { class: "pc3-notice-head" }, el("h2", { text: "إشعارات الجلسة" }), el("button", { type: "button", class: "pc3-tool-button", text: "إغلاق", onClick: () => dialog.close() })),
      el("p", { class: "pc3-notice-hint", text: "آخر نتائج العمليات والتنبيهات في هذا المتصفح، للسيرفر الحالي فقط." }),
      list,
      el("footer", {}, el("button", { type: "button", class: "pc3-tool-button", text: "مسح الإشعارات", onClick: () => { workspaceNotices.delete(String(state.guild?.id || "")); show(); } })),
    );
    dialog.addEventListener("close", () => dialog.remove(), { once: true });
    document.body.append(dialog);
    show();
    dialog.showModal();
  }
  // Personal presentation only; no server settings or credentials in storage.
  const pc3LayoutDefaults = ["summary","quick","kpis","primary","secondary","insights","channels"];
  const pc3LayoutKey = () => "prime-control-layout:" + (state.session?.id || state.session?.user_id || state.session?.username || "local") + ":" + (state.guild?.id || "");
  function pc3Layout() {
    let value;
    try { value = JSON.parse(localStorage.getItem(pc3LayoutKey()) || "{}"); } catch {}
    const order = Array.isArray(value?.order) ? [...new Set(value.order.filter(k => pc3LayoutDefaults.includes(k)))] : [];
    return {order: [...order,...pc3LayoutDefaults.filter(k => !order.includes(k))], hidden: Array.isArray(value?.hidden) ? value.hidden.filter(k => pc3LayoutDefaults.includes(k)) : []};
  }
  // Personal brand is local to this browser/account/guild; never fetch arbitrary image URLs.
  const pc3BrandKey = () => pc3LayoutKey()+":brand";
  function pc3ReadBrand() {
    try {
      const value=JSON.parse(localStorage.getItem(pc3BrandKey())||"{}");
      return {name:typeof value?.name==="string"?value.name.slice(0,40):"",logo:typeof value?.logo==="string"&&value.logo.length<180000&&/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(value.logo)?value.logo:""};
    } catch { return {name:"",logo:""}; }
  }
  function pc3SyncBrand() {
    const brand=pc3ReadBrand();
    document.querySelectorAll("[data-pc3-brand-name]").forEach(n=>n.textContent=brand.name||"AIGES | TEAM");
    document.querySelectorAll("[data-pc3-brand-logo]").forEach(n=>{n.hidden=!brand.logo;if(brand.logo)n.src=brand.logo;else n.removeAttribute("src");});
  }
  function pc3BrandImage() {
    const logo=pc3ReadBrand().logo;
    return el("img",{class:"pc3-brand-logo","data-pc3-brand-logo":"",alt:"",hidden:!logo,src:logo||null});
  }
  function pc3EditBrand() {
    const brand=pc3ReadBrand(), key=pc3BrandKey();
    let logo=brand.logo, pending=false;
    const name=el("input",{type:"text",maxlength:"40",value:brand.name,placeholder:"AIGES | TEAM","aria-label":"اسم اللوحة"});
    const image=el("img",{class:"pc3-brand-preview",alt:"معاينة الشعار",hidden:!logo,src:logo||null});
    const status=el("p",{role:"status",class:"hint",text:"PNG أو JPEG أو WebP، بحد أقصى 2 ميغابايت. يحفظ على هذا المتصفح فقط."});
    const file=el("input",{type:"file",accept:"image/png,image/jpeg,image/webp","aria-label":"رفع شعار"});
    const apply=el("button",{class:"pc3-tool-button",type:"button",text:"حفظ الهوية",onClick:()=>{
      if(pending||key!==pc3BrandKey())return;
      try{localStorage.setItem(key,JSON.stringify({name:name.value.trim().slice(0,40),logo}));}
      catch{status.textContent="تعذر حفظ الهوية في المتصفح.";return;}
      pc3SyncBrand(); image.closest("dialog")?.close();toast("تم حفظ الهوية الشخصية","success");
    }});
    file.addEventListener("change",async()=>{
      const selected=file.files?.[0];if(!selected||pending)return;
      if(!["image/png","image/jpeg","image/webp"].includes(selected.type)||selected.size>2*1024*1024){status.textContent="اختر صورة مدعومة لا تتجاوز 2 ميغابايت.";return;}
      pending=true;apply.disabled=true;file.disabled=true;let url;
      try{
        url=URL.createObjectURL(selected);
        const img=new Image();img.src=url;await img.decode();
        if(!img.naturalWidth||!img.naturalHeight||img.naturalWidth*img.naturalHeight>16000000)throw Error("size");
        const canvas=document.createElement("canvas");canvas.width=128;canvas.height=128;
        const factor=Math.min(128/img.naturalWidth,128/img.naturalHeight),w=img.naturalWidth*factor,h=img.naturalHeight*factor;
        canvas.getContext("2d").drawImage(img,(128-w)/2,(128-h)/2,w,h);
        const nextLogo=canvas.toDataURL("image/png");if(nextLogo.length>=180000)throw Error("size");logo=nextLogo;
        image.src=logo;image.hidden=false;status.textContent="الشعار جاهز للحفظ.";
      }catch{status.textContent="تعذر قراءة الصورة. جرّب صورة أصغر.";}
      finally{if(url)URL.revokeObjectURL(url);pending=false;apply.disabled=false;file.disabled=false;}
    });
    pc3Dialog("تخصيص هوية الداشبورد",el("div",{class:"pc3-layout-list"},image,
      el("label",{},el("span",{text:"اسم اللوحة"}),name),file,status,
      el("div",{class:"pc3-layout-row"},el("button",{class:"pc3-tool-button",type:"button",text:"استعادة الافتراضي",onClick:()=>{if(pending)return;logo="";name.value="";image.hidden=true;image.removeAttribute("src");}}),apply)));
  }
  function pc3Dialog(title, content) {
    const dialog = el("dialog", {class:"pc3-notice-dialog pc3-detail-dialog pc3-side-dialog", "aria-label":title},
      el("header",{class:"pc3-notice-head"},el("h2",{text:title}),el("button",{type:"button",class:"pc3-tool-button",text:"إغلاق",onClick:()=>dialog.close()})),content);
    dialog.addEventListener("close",()=>dialog.remove(),{once:true});
    document.body.append(dialog); dialog.showModal();
  }
  function pc3CustomizeOverview() {
    let layout = pc3Layout();
    const labels = {summary:"ملخص التحليلات",quick:"الوصول السريع",kpis:"المؤشرات",primary:"الصحة والنشاط",secondary:"آخر العمليات",insights:"تحليل القنوات",channels:"القنوات"};
    const host = el("div",{class:"pc3-layout-list"});
    function draw() {
      host.replaceChildren(...layout.order.map((key,i)=>el("div",{class:"pc3-layout-row"},
        el("label",{},el("input",{type:"checkbox",checked:!layout.hidden.includes(key),onChange:e=>{layout.hidden=layout.hidden.filter(k=>k!==key);if(!e.target.checked)layout.hidden.push(key);}}),labels[key]),
        ...[-1,1].map(step=>el("button",{type:"button",class:"pc3-tool-button",disabled:i+step<0||i+step>=layout.order.length,text:step<0?"↑":"↓","aria-label":labels[key]+(step<0?" إلى الأعلى":" إلى الأسفل"),onClick:()=>{[layout.order[i],layout.order[i+step]]=[layout.order[i+step],layout.order[i]];draw();}})))));
    }
    draw();
    pc3Dialog("تخصيص مركز القيادة",el("div",{},host,el("div",{class:"pc3-layout-row"},
      el("button",{type:"button",class:"pc3-tool-button",text:"استعادة الترتيب",onClick:()=>{layout={order:[...pc3LayoutDefaults],hidden:[]};draw();}}),
      el("button",{type:"button",class:"pc3-tool-button",text:"تطبيق",onClick:()=>{try{localStorage.setItem(pc3LayoutKey(),JSON.stringify(layout));}catch{toast("تعذر حفظ ترتيب العرض","warn");return;}$(".pc3-detail-dialog")?.close();if(state.activeView==="overview")renderPage();}}))));
  }
  function pc3ArrangeOverview() {
    const section = $(".overview-pro-view");
    if (!section) return;
    const layout = pc3Layout();
    const selectors = [".analytics-summary-strip",".pc3-quick-access",".overview-pro-kpis",".overview-grid-primary",".overview-grid-secondary",".analytics-grid-bottom"];
    // Use direct children only and keep chart nodes intact.
    const nodes = new Map();
    selectors.forEach((selector,i)=>{const node=section.querySelector(":scope > "+selector);if(node)nodes.set(pc3LayoutDefaults[i],node);});
    const last=section.querySelector(":scope > .overview-channels-card");
    if(last && ![...nodes.values()].includes(last) && !last.matches(".overview-command-center,.overview-brand-lockup"))nodes.set("channels",last);
    layout.order.forEach(key=>{const node=nodes.get(key);if(node){node.hidden=layout.hidden.includes(key);section.append(node);}});
  }
  function pc3CompareDraft() {
    const pending={...changes(),...onboardingChanges()};
    const format=value=>typeof value==="object"?JSON.stringify(value):String(value??"—");
    pc3Dialog("مراجعة التعديلات قبل الحفظ",el("div",{class:"pc3-layout-list"},
      ...Object.keys(pending).map(key=>el("article",{class:"pc3-compare-row"},el("strong",{text:key}),el("small",{text:"قبل: "+format(state.baseline[key])}),el("span",{text:"بعد: "+format(pending[key])}))),
      !Object.keys(pending).length?el("p",{text:"لا توجد تعديلات معلّقة في الإعدادات العامة والترحيب."}):null));
  }
  async function pc3OpenHistory() {
    const guildId=state.guild?.id;
    if(!guildId)return;
    const host=el("div",{class:"pc3-layout-list",role:"status",text:"جارٍ تحميل سجل التعديلات…"});
    pc3Dialog("سجل تعديلات الإعدادات",host);
    try {
      const response=await api("api/guild/"+guildId+"/settings/history");
      if(!response.ok)throw Error("history");
      const data=await readJson(response,{});
      if(state.guild?.id!==guildId||!host.isConnected)return;
      const rows=Array.isArray(data.history)?data.history:[];
      const format=v=>typeof v==="object"?JSON.stringify(v):String(v??"—");
      host.replaceChildren(...rows.map((row,i)=>{
        const canUndo=i===0&&row.revision===state.revision;
        const button=el("button",{type:"button",class:"pc3-tool-button",disabled:!canUndo,text:"استعادة القيم السابقة",onClick:async()=>{
          if(state.guild?.id!==guildId||dirty()||onboardingDirty()||state.saving){toast("احفظ تعديلاتك أو ألغها أولاً","warn");return;}
          if(!window.confirm("استعادة قيم آخر تعديل؟ سيُسجّل التراجع كتعديل جديد."))return;
          button.disabled=true;
          try {
            const result=await writeApi("api/guild/"+guildId+"/settings/history/undo",{id:row.id,revision:row.revision});
            const payload=await readJson(result,{});
            if(!result.ok||!payload.ok){toast("تعذر التراجع؛ قد تكون الإعدادات تغيرت أو لم تعد صالحة","warn");return;}
            if(state.guild?.id!==guildId)return;
            if(payload.revision>=state.revision)adopt(payload,true);
            host.closest("dialog")?.close();renderPage();toast("تمت استعادة القيم السابقة","success");
          }catch{toast("تعذر الاتصال","warn");}finally{button.disabled=false;}
        }});
        return el("article",{class:"pc3-compare-row"},el("strong",{text:"إصدار "+row.revision}),el("small",{text:"المشرف: "+row.actor_id+" · "+row.created_at}),
          ...Object.keys(row.before||{}).map(key=>el("div",{},el("b",{text:key}),el("small",{text:"قبل: "+format(row.before[key])}),el("span",{text:"بعد: "+format(row.after[key])}))),
          canUndo?button:null);
      }),!rows.length?el("p",{text:"لا توجد تغييرات مسجلة بعد."}):null);
    }catch{if(host.isConnected)host.textContent="تعذر تحميل السجل. حاول مجدداً.";}
  }
  function pc3ToggleFocus() {
    const active=app.classList.toggle("pc3-focus");
    if(active)closeNavigationOverlays();
    syncWorkspaceNavAccessibility();
    const button=$(".pc3-focus-toggle");if(button){button.setAttribute("aria-pressed",String(active));button.textContent=active?"إنهاء التركيز":"تركيز";}
  }
  function workspaceToolbar(view) {
    const group = workspaceGroups.find(item => item.views.includes(view));
    return el("div", { class: "pc3-workspace-toolbar" },
      el("div", { class: "pc3-breadcrumb" },
        el("button", { type: "button", text: "مركز القيادة", onClick: () => navigateView("overview") }),
        el("span", { text: "/", "aria-hidden": "true" }),
        el("span", { text: group?.label || "الأقسام" }),
        el("span", { text: "/", "aria-hidden": "true" }),
        el("strong", { text: viewLabels[view]?.label || view }),
      ),
      el("div", { class: "pc3-workspace-actions" },
        el("button", { class: "pc3-tool-button", type: "button", text: "بحث الأقسام", onClick: openCommandPalette, title:"Ctrl+K" }),
        el("details",{class:"pc31-action-menu"},el("summary",{class:"pc3-tool-button",text:"أدوات إضافية ▾"}),el("div",{class:"pc31-action-list",onClick:e=>{if(e.target.closest("button"))e.currentTarget.parentElement.open=false;}},
        el("button", { class: "pc3-tool-button", type: "button", "data-pc3-favorite": view, "aria-pressed": String(favoriteViews().includes(view)), text: favoriteViews().includes(view) ? "★ مثبت" : "☆ تثبيت", onClick: () => toggleFavorite(view) }),
        el("button",{class:"pc3-tool-button pc3-focus-toggle",type:"button",text:app.classList.contains("pc3-focus")?"إنهاء التركيز":"تركيز","aria-pressed":String(app.classList.contains("pc3-focus")),onClick:pc3ToggleFocus}),
        el("button",{class:"pc3-tool-button",type:"button",text:"مراجعة التعديلات",onClick:pc3CompareDraft}),
        el("button",{class:"pc3-tool-button",type:"button",text:"سجل التعديلات",onClick:pc3OpenHistory}),
        el("button",{class:"pc3-tool-button",type:"button",text:"هوية اللوحة",onClick:pc3EditBrand}),
        el("button",{class:"pc3-tool-button",type:"button",text:"المساعد الذكي",onClick:()=>navigateView("ai")}),
        el("button", { class: "pc3-tool-button", type: "button", "data-pc3-density": "", "aria-pressed": String(workspaceDensity() === "compact"), text: workspaceDensity() === "compact" ? "عرض مريح" : "عرض مدمج", onClick: toggleWorkspaceDensity }),
        el("button",{class:"pc3-tool-button",type:"button",text:"تخصيص التنقل",onClick:pc31CustomizeNav}))),
        el("button", { class: "pc3-tool-button", type: "button", "data-pc3-notices": "", text: currentNotices().some(item => item.unread) ? `الإشعارات (${currentNotices().filter(item => item.unread).length})` : "الإشعارات", onClick: openWorkspaceNotices }),
      ),
    );
  }
  function closeMobileMoreMenus() {
    document.querySelectorAll(".mobile-more-menu").forEach((menu) => {
      menu.hidden = true;
      menu.parentElement?.querySelector('[aria-expanded="true"]')?.setAttribute("aria-expanded", "false");
    });
  }
  const isMobileWorkspace = () => window.matchMedia("(max-width: 720px)").matches;
  function syncWorkspaceNavAccessibility() {
    const nav = $(".workspace-nav");
    if (!nav) return;
    const hidden = isMobileWorkspace() && !state.drawerOpen || app.classList.contains("pc3-focus") && !state.drawerOpen;
    nav.setAttribute("aria-hidden", String(hidden));
    nav.inert = hidden;
  }
  function closeNavigationOverlays() {
    state.drawerOpen = false;
    closeMobileMoreMenus();
    document.querySelectorAll(".workspace-nav").forEach((nav) => {
      nav.classList.remove("drawer-open");
      nav.setAttribute("aria-hidden", String(isMobileWorkspace()));
    });
    document.querySelectorAll(".drawer-scrim").forEach((scrim) => {
      scrim.classList.remove("show");
    });
    document.body.classList.remove("drawer-visible");
    syncWorkspaceNavAccessibility();
    document.querySelectorAll(".menu-toggle").forEach((button) => {
      button.setAttribute("aria-expanded", "false");
    });
  }
  function navigateView(view) {
    if (!viewLabels[view] || (state.aiGuard && !state.aiGuard())) return;
    // Tear down every live overlay before changing the page. This must happen
    // before renderPage so a stale scrim cannot capture the next tap/back gesture.
    closeNavigationOverlays();
    motion.marker(view);
    state.activeView = view;
    pc31RememberView(view);
    pc31RefreshRecent();
    sessionStorage.setItem("dashboard-view", view);
    document.querySelectorAll("[data-nav-view]").forEach((item) => {
      item.classList.toggle("active", item.dataset.navView === view);
      item.setAttribute("aria-current", item.dataset.navView === view ? "page" : "false");
    });
    document.querySelectorAll("[data-pc3-more]").forEach(button => {
      button.classList.toggle("active", !pc31QuickViews().includes(view));
    });
    document.querySelectorAll(".pc3-nav-group").forEach(group => {
      group.open = Boolean(group.querySelector(`[data-nav-view="${view}"]`)) || group.dataset.pc3Group === "home";
    });
    renderPage();
    window.scrollTo({ top: 0, behavior: "auto" });
  }
  function toggleDrawer(force = null) {
    state.drawerOpen = force == null ? !state.drawerOpen : Boolean(force);
    if (state.drawerOpen) closeMobileMoreMenus();
    $(".workspace-nav")?.classList.toggle("drawer-open", state.drawerOpen);
    $(".drawer-scrim")?.classList.toggle("show", state.drawerOpen);
    document.body.classList.toggle("drawer-visible", state.drawerOpen);
    $(".menu-toggle")?.setAttribute("aria-expanded", String(state.drawerOpen));
    syncWorkspaceNavAccessibility();
    navigator.vibrate?.(12);
  }
  function openCommandPalette() {
    if (!state.guild || !app.classList.contains("pc3-shell")) return;
    $(".pc3-notice-dialog")?.close();
    $(".command-palette-back")?.close();
    const back = el("dialog", { class: "command-palette-back pc3-palette-dialog", "aria-label": "بحث وتنقل" });
    const input = el("input", {
      class: "command-palette-input", type: "search",
      placeholder: "ابحث عن قسم أو أمر أو إعداد…", "aria-label": "بحث الأقسام والأوامر",
    });
    const list = el("div", { class: "command-palette-list", "aria-label": "نتائج البحث" });
    const shortcuts = [
      ["commands", "الاختصارات والردود", "alias prefix اختصار ردود تلقائية سلاش", "responders"],
      ["commands", "صلاحيات الأوامر وتسجيل السلاش", "رتب permissions slash سياسة مزامنة", "policy"],
      ["controlCenter", "إدارة الأعضاء والسجن", "عقوبة سجن حظر طرد كتم", null],
      ["onboarding", "الترحيب والوداع", "welcome ترحيب صورة عضو جديد", null],
      ["leveling", "البروفايل والمستويات", "rank profile xp لفل بطاقة", null],
      ["analytics", "قناة السجلات", "logs سجلات audit", null],
      ["settings", "إعدادات الحماية", "spam captcha حماية سبام", null],
    ];
    const normalize = value => String(value ?? "").normalize("NFKC").toLocaleLowerCase().replace(/[\u064b-\u065f\u0670]/g, "").trim();
    const renderMatches = () => {
      const query = normalize(input.value);
      const groups = Object.entries(viewLabels).map(([view, meta]) => ({
        view, label: meta.label, hint: meta.hint,
        keywords: workspaceGroups.find(group => group.views.includes(view))?.label || "",
      }));
      const special = shortcuts.map(([view, label, keywords, tab]) => ({ view, label, keywords, tab, hint: viewLabels[view].label }));
      const commands = query ? (state.commandStudio?.commands || []).filter(command => command.command_name).map(command => ({
        view: "commands", label: "/" + command.command_name,
        keywords: [command.cog, ...(command.aliases || []), ...(command.custom_aliases || [])].join(" "),
        hint: "قائمة الأوامر", tab: "commands", search: command.command_name,
      })) : [];
      const entries = (query ? [...groups, ...special, ...commands] : groups).filter(item =>
        !query || normalize([item.label, item.hint, item.keywords].join(" ")).includes(query)
      ).slice(0, 35);
      list.replaceChildren(...(entries.length ? entries.map(item => el("button", {
        class: "command-palette-item", type: "button",
        onClick: () => {
          if (item.tab) state.commandTab = item.tab;
          if (item.search) {
            state.commandSearch = item.search;
            state.commandCogFilter = state.commandStatusFilter = state.commandRoleFilter = "all";
          }
          back.close();
          navigateView(item.view);
        },
      }, navGlyph(item.view, viewLabels[item.view].icon),
      el("span", {}, el("strong", { text: item.label }), el("small", { text: item.hint }))))
      : [el("p", { class: "pc3-search-empty", text: "لا توجد نتائج مطابقة." })]));
    };
    input.addEventListener("input", renderMatches);
    back.append(el("div", { class: "command-palette" },
      el("div", { class: "command-palette-head" }, el("strong", { text: "البحث السريع" }),
        el("button", { type: "button", class: "pc3-tool-button", text: "إغلاق", onClick: () => back.close() })),
      input, list,
    ));
    back.addEventListener("keydown", event => {
      const buttons = [...list.querySelectorAll("button")];
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const current = buttons.indexOf(document.activeElement);
        const next = event.key === "ArrowDown" ? Math.min(current + 1, buttons.length - 1) : Math.max(current - 1, 0);
        buttons[next]?.focus();
      } else if (event.key === "Enter" && document.activeElement === input && buttons.length) {
        event.preventDefault(); buttons[0].click();
      }
    });
    back.addEventListener("close", () => back.remove(), { once: true });
    document.body.append(back);
    renderMatches();
    back.showModal();
    input.focus();
  }
  const navPaths = {
    chat: "M4 4H20Q22 4 22 6V16Q22 18 20 18H9L4 22V18Q2 18 2 16V6Q2 4 4 4ZM7 9H17M7 13H13",
    overview: "M3 10 12 3 21 10V21H15V14H9V21H3Z",
    controlCenter: "M3 3H10V13H3ZM14 3H21V9H14ZM3 17H10V21H3ZM14 13H21V21H14Z",
    reputation: "M12 2 15 9 22 10 17 15 18 22 12 18 6 22 7 15 2 10 9 9Z",
    tickets: "M3 5H21V9A3 3 0 0 0 21 15V19H3V15A3 3 0 0 0 3 9ZM14 8V10M14 14V16",
    gaming: "M8 6H16Q20 6 21 13T17 18L15 16H9L7 18Q2 21 3 13T8 6ZM6 11H10M8 9V13M15 12H15.2M18 10H18.2",
    subscriptions: "M2 5H22V19H2ZM2 10H22M6 15H10",
    clan: "M3 6 8 11 12 4 16 11 21 6 19 17H5ZM6 21H18",
    broadcast: "M9 8 16 12 9 16ZM5 6Q0 12 5 18M19 6Q24 12 19 18",
    dmBroadcast: "M3 5H21V19H3ZM3 6L12 13L21 6",
    announcements: "M3 9H8L20 4V18L8 14H3ZM6 14 8 21H11L10 15M8 9V14",
    interactiveInfo: "M3 3H20V10M3 3V18H9M11 11 21 15 17 17 15 21Z",
    tempVoice: "M8 11V6A4 4 0 0 1 16 6V11A4 4 0 0 1 8 11ZM4 11A8 8 0 0 0 20 11M12 19V22",
    commands: "M3 4H21V20H3ZM7 9 10 12 7 15M13 15H17",
    onboarding: "M6 7A4 4 0 1 0 14 7A4 4 0 1 0 6 7M2 21Q3 11 16 16M19 7V13M16 10H22",
    security: "M12 2 21 6Q21 18 12 22Q3 18 3 6ZM8 12 11 15 16 9",
    moderation: "M2 12Q12 -3 22 12Q12 27 2 12ZM9 12A3 3 0 1 0 15 12A3 3 0 1 0 9 12",
    analytics: "M4 3V20H21M9 16V11M14 16V5M19 16V8",
    leveling: "M4 12 12 5 20 12M4 19 12 12 20 19",
    economy: "M3 7A9 4 0 1 0 21 7A9 4 0 1 0 3 7V17A9 4 0 0 0 21 17V7M3 12A9 4 0 0 0 21 12",
    community: "M4 8A4 4 0 1 0 12 8A4 4 0 1 0 4 8M2 20Q8 9 15 20M16 4Q23 8 16 12M17 15Q21 16 22 20",
    applications: "M8 5H4V22H20V5H16M8 3H16V7H8ZM8 12H16M8 17H13",
    ai: "M10 3Q11 12 19 13Q11 14 10 22Q9 14 2 13Q9 12 10 3ZM19 2V8M16 5H22",
    appearance: "M2 12A10 10 0 1 0 22 12A10 10 0 1 0 2 12M12 2V22M16 8V16",
    settings: "M10 2H14L15 5L17 6L20 5L22 9L20 11V13L22 15L20 19L17 18L15 19L14 22H10L9 19L7 18L4 19L2 15L4 13V11L2 9L4 5L7 6L9 5ZM8.5 12A3.5 3.5 0 1 0 15.5 12A3.5 3.5 0 1 0 8.5 12",
    backup: "M12 3V15M7 10 12 15 17 10M3 15V21H21V15",
    system: "M2 12H7L10 4 14 20 17 12H22",
  };
  function navGlyph(view, fallback) {
    const icon = el("span", { class: "nav-icon", "aria-hidden": "true" });
    if (!navPaths[view]) {
      icon.textContent = fallback;
      return icon;
    }
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", "19");
    svg.setAttribute("height", "19");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("stroke-linecap", "round");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", navPaths[view]);
    svg.append(path);
    icon.append(svg);
    return icon;
  }
  function navButton(view) {
    const meta = viewLabels[view];
    return el(
      "button",
      {
        class: `nav-item sidebar-item nav-link ${state.activeView === view ? "active" : ""}`,
        type: "button",
        "data-nav-view": view,
        title: meta.label,
        "aria-label": meta.label,
        "aria-current": state.activeView === view ? "page" : "false",
        onClick: () => navigateView(view),
      },
      navGlyph(view, meta.icon),
      el("span", { class: "nav-copy" }, el("b", { text: meta.label }), el("small", { text: meta.hint })),
    );
  }
  function profileStoreAdminLink() {
    const guildId = state.guild?.id;
    if (!guildId) return null;
    return el(
      "a",
      {
        class: "nav-item sidebar-item nav-link profile-store-admin-link",
        style: "text-decoration:none",
        href: `/profile-store-admin/${encodeURIComponent(guildId)}`,
        target: "_blank",
        rel: "noopener noreferrer",
        "aria-label": "فتح إدارة متجر البروفايل في صفحة جديدة",
      },
      el("span", { class: "nav-icon", text: "▧", "aria-hidden": "true" }),
      el("span", { class: "nav-copy" },
        el("b", { text: "إدارة متجر البروفايل" }),
        el("small", { text: "القوالب والأسعار والصور" }),
      ),
    );
  }
  function workspaceNav() {
    return el(
      "aside",
      {
        class: `workspace-nav ${state.drawerOpen ? "drawer-open" : ""}`,
        "aria-label": "التنقل الرئيسي",
        "aria-hidden": String(isMobileWorkspace() && !state.drawerOpen),
      },
      el(
        "div",
        { class: "workspace-nav-head" },
        el("div",{class:"pc31-nav-brand"},navGlyph("security","A"),el("div",{class:"pc31-brand-copy"},el("strong",{text:"AIGES CONTROL"}),el("small",{text:"مركز القيادة · 3.1"})),el("button",{class:"pc3-tool-button pc31-rail-toggle",type:"button","data-pc31-rail":"","aria-label":"تصغير أو توسيع القائمة",title:"تصغير القائمة","aria-pressed":String(pc31RailCollapsed()),text:"⇔",onClick:()=>pc31SetRail(!app.classList.contains("pc31-rail"))}),el("button",{class:"pc3-tool-button pc31-drawer-close",type:"button","aria-label":"إغلاق القائمة",text:"×",onClick:()=>toggleDrawer(false)})),
        pc31NavTools(),
      ),
      el(
        "nav",
        { class: "nav-list" },
        favoriteNavigation(),
        pc31RecentNavigation(),
        ...groupedNavigation(),
      ),
      el(
        "div",
        { class: "workspace-nav-foot" },
        el("span", { class: "nav-status-dot" }),
        el("span", { "data-pc3-connection": "", text: state.online ? "الاتصال متاح" : "الاتصال يحتاج مراجعة" }),
      ),
    );
  }
  function mobileNav() {
    const primary = pc31QuickViews();
    const moreMenu = el(
      "div",
      { class: "mobile-more-menu", hidden: true },
      el("div",{class:"pc31-more-heading"},el("strong",{text:"الأقسام والخدمات"}),pc31NavTools(true)),
      favoriteNavigation(),
      pc31RecentNavigation(),
      ...groupedNavigation(primary),
    );
    const moreButton = el(
      "button",
      {
         class: `nav-item ${!primary.includes(state.activeView) ? "active" : ""}`,
        "data-pc3-more": "",
        type: "button",
        "aria-expanded": "false",
        onClick: () => {
          const open = moreMenu.hidden;
          moreMenu.hidden = !open;
          moreButton.setAttribute("aria-expanded", String(open));
        },
      },
      el("span", { class: "nav-icon", text: "•••", "aria-hidden": "true" }),
      el("span", { class: "nav-copy" }, el("b", { text: "المزيد" }), el("small", { text: "إدارة" })),
    );
    return el(
      "div",
      { class: "mobile-nav-wrap" },
      moreMenu,
      el("nav", { class: "mobile-nav", "aria-label": "التنقل السريع" }, ...primary.map((view) => navButton(view)), moreButton),
    );
  }
  function updatePing(kind = "online", latency = null) {
    document.querySelectorAll("[data-pc3-connection]").forEach(node => {
      node.textContent = kind === "online" ? "الاتصال متاح" : kind === "wait" ? "إعادة الاتصال…" : "الاتصال غير متاح";
    });
    const p = $("#ping");
    if (!p) return;
    p.replaceChildren(
      el("span", {
        class: `dot ${kind === "online" ? "" : kind === "wait" ? "wait" : "off"}`,
      }),
      document.createTextNode(
        kind === "online"
          ? `متصل ${latency == null ? "—" : latency + "ms"}`
          : kind === "wait"
            ? "إعادة الاتصال..."
            : "غير متصل",
      ),
    );
  }
  function renderShell() {
    const main = el(
      "main",
      { class: "page", id: "main" },
      el(
        "div",
        { class: "loading royal-loading", role: "status" },
        el("span", { class: "royal-monogram", "aria-hidden": "true", text: "A" }),
        el("p", { text: "جارٍ تحميل إعدادات السيرفر…" }),
      ),
    );
    app.replaceChildren(
      header(),
      el("div", { class: "workspace-layout" }, workspaceNav(), main),
      el("button", {
        class: "drawer-scrim",
        type: "button",
        "aria-label": "إغلاق قائمة الأقسام",
        onClick: () => toggleDrawer(false),
      }),
      mobileNav(),
    );
    app.classList.add("pc3-shell");
    pc31SetRail(pc31RailCollapsed());
    pc31RememberView(state.activeView);
    pc31RefreshRecent();
    syncWorkspaceDensity();
    syncWorkspaceNavAccessibility();
    updatePing(state.online ? "online" : "offline");
  }
  // Form components
  function field(label, node, key, hint = "") {
    const f = el("div", { class: "field" }),
      target = node.id || node.querySelector?.("[id]")?.id;
    f.append(el("label", { for: target, text: label }), node);
    if (hint) f.append(el("div", { class: "hint", text: hint }));
    f.append(el("div", { class: "field-error", id: `err-${key}` }));
    return f;
  }
  function input(key, label, type, attrs = {}) {
    const n = el("input", { id: `in-${key}`, type, ...attrs });
    n.value = state.draft[key] ?? "";
    n.addEventListener("input", () => {
      state.draft[key] =
        type === "number" ? (n.value === "" ? "" : Number(n.value)) : n.value;
      state.fields[key] = "";
      renderDynamic();
    });
    return field(label, n, key);
  }
  function settingSelect(key, label, options, hint = "") {
    const n = el("select", { id: `in-${key}` });
    options.forEach(([value, text]) =>
      n.append(el("option", { value, text })),
    );
    n.value = state.draft[key] ?? options[0]?.[0] ?? "";
    n.addEventListener("change", () => {
      state.draft[key] = n.value;
      state.fields[key] = "";
      if (key.endsWith("_action")) renderPage();
      else renderDynamic();
    });
    return field(label, n, key, hint);
  }
  function managementRoleSelect(tier, label) {
    const key = "management_role_ids";
    const select = el("select", { id: `in-management-role-${tier}` });
    select.append(el("option", { value: "", text: "غير محدد" }));
    Object.values(window.guildRoles)
      .sort((a, b) => Number(b.position || 0) - Number(a.position || 0))
      .forEach((role) => {
        select.append(el("option", { value: String(role.id), text: role.name }));
      });
    const current = state.draft.management_role_ids || {};
    select.value = String(current[tier] || "");
    select.addEventListener("change", () => {
      state.draft.management_role_ids = {
        admin: "",
        moderator: "",
        staff: "",
        ...(state.draft.management_role_ids || {}),
        [tier]: select.value,
      };
      state.fields[key] = "";
      renderDynamic();
    });
    return field(label, select, key);
  }
  function multiSettingSelect(key, label, type, hint = "") {
    const choices =
      type === "channel" ? Object.values(window.guildChannels) : Object.values(window.guildRoles);
    const selected = new Set(
      (Array.isArray(state.draft[key]) ? state.draft[key] : []).map(String),
    );
    const n = el("select", {
      id: `in-${key}`,
      class: "security-multi-select",
      multiple: true,
      size: Math.min(5, Math.max(3, choices.length || 3)),
    });
    choices.forEach((choice) => {
      const option = el("option", {
        value: choice.id,
        text: type === "channel" ? `#${choice.name}` : choice.name,
      });
      option.selected = selected.has(String(choice.id));
      n.append(option);
    });
    n.addEventListener("change", () => {
      state.draft[key] = [...n.selectedOptions].map((option) => option.value);
      state.fields[key] = "";
      renderDynamic();
    });
    return field(label, n, key, hint);
  }
  function securityAccordion(key, title, summary, content, open = true) {
    const panel = el(
      "div",
      { class: `security-accordion-panel${open ? " is-open" : ""}`, "aria-hidden": String(!open) },
      el("div", { class: "security-accordion-inner" }, content),
    );
    const button = el(
      "button",
      {
        class: "security-accordion-trigger",
        type: "button",
        "aria-expanded": String(open),
        "aria-controls": `security-panel-${key}`,
      },
      el("span", { class: "security-accordion-copy" },
        el("strong", { text: title }),
        el("small", { text: summary }),
      ),
      el("span", { class: "security-accordion-chevron", text: "⌄", "aria-hidden": "true" }),
    );
    panel.id = `security-panel-${key}`;
    button.onclick = () => {
      const next = !panel.classList.contains("is-open");
      panel.classList.toggle("is-open", next);
      panel.setAttribute("aria-hidden", String(!next));
      button.setAttribute("aria-expanded", String(next));
    };
    return el("section", { class: "security-accordion" }, button, panel);
  }
  function toggle(key, label) {
    const b = el("button", {
      class: "switch",
      type: "button",
      role: "switch",
      "aria-label": label,
      "aria-checked": String(!!state.draft[key]),
    });
    b.append(el("b"));
    const go = () => {
      state.draft[key] = !state.draft[key];
      b.setAttribute("aria-checked", String(state.draft[key]));
      if (
        ["welcome_embed_enabled", "leave_embed_enabled", "welcome_dm_embed_enabled",
          "welcome_enabled", "leave_enabled", "welcome_dm_enabled"].includes(key)
         || ["anti_spam", "anti_mass_mention", "anti_mention_target_enabled"].includes(key)
       ) renderPage();
      else {
        renderDynamic();
        refreshEmbedPreview();
      }
    };
    b.onclick = go;
    b.onkeydown = (e) => {
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        go();
      }
    };
    return el("div", { class: "switch-row" }, el("label", { text: label }), b);
  }
  function selector(key, label, type) {
    const wrap = el("div", { class: "select-wrap" }),
      b = el("button", {
        class: "select-button",
        id: `in-${key}`,
        type: "button",
        "aria-expanded": "false",
      }),
      pop = el("div", { class: "popover", hidden: true }),
      search = el("input", {
        class: "search",
        type: "text",
        placeholder: "ابحث…",
        "aria-label": "بحث",
      }),
      list = el("div", { class: "options" });
    pop.append(search, list);
    wrap.append(b, pop);
    let choices =
        type === "channel"
          ? Object.values(window.guildChannels)
          : type === "sticker"
            ? state.meta.stickers || []
            : Object.values(window.guildRoles),
      active = 0;
    const value = () => state.draft[key];
    const nameFor = (id) =>
      choices.find((x) => String(x.id) === String(id));
    function display() {
      const found = nameFor(value());
      let current;
      if (found)
        current = el(
          "span",
          { class: "choice" },
          type === "channel"
            ? el("span", { text: "#" })
            : type === "sticker"
              ? el("span", { text: "✦" })
              : el("span", {
                class: "role-dot",
                style: `background:${found.color || "#64748b"}`,
              }),
          el("span", { class: "ell", text: found.name }),
        );
      else if (value()) current = el("span", { text: `غير موجود: ${value()}` });
      else current = el("span", { class: "choice none", text: "بدون" });
      b.classList.toggle("invalid", !!value() && !found);
      b.replaceChildren(current, el("span", { text: "⌄" }));
      const err = $(`#err-${key}`);
      if (err)
        err.textContent =
          value() && !found
            ? "العنصر المحفوظ لم يعد موجوداً. اختر قيمة أخرى."
            : state.fields[key] || "";
    }
    function select(id) {
      state.draft[key] = id;
      state.fields[key] = "";
      pop.hidden = true;
      b.setAttribute("aria-expanded", "false");
      display();
      renderDynamic();
    }
    function build() {
      choices =
        type === "channel"
          ? Object.values(window.guildChannels)
          : type === "sticker"
            ? state.meta.stickers || []
            : Object.values(window.guildRoles);
      const q = search.value.trim().toLowerCase();
      list.replaceChildren();
      const add = (x, txt, group) => {
        if (q && !x.name.toLowerCase().includes(q)) return;
        if (group) list.append(el("div", { class: "group", text: group }));
        const blocked = type === "role" && x.assignable === false;
        const o = el(
          "button",
          {
            class: blocked ? "option blocked" : "option",
            type: "button",
            disabled: blocked,
            title: blocked ? "أعلى من رتبة البوت أو رتبة مُدارة" : null,
            onClick: () => select(x.id),
          },
          type === "channel"
            ? el("span", { text: "#" })
            : type === "sticker"
              ? el("span", { text: "✦" })
              : el("span", {
                class: "role-dot",
                style: `background:${x.color || "#64748b"}`,
              }),
          el("span", { text: txt || x.name }),
          blocked ? el("small", { class: "hint", text: "غير متاحة للبوت" }) : [],
        );
        list.append(o);
      };
      const none = el("button", {
        class: "option none",
        type: "button",
        onClick: () => select(null),
        text: "بدون",
      });
      list.append(none);
      if (type === "channel") {
        let last;
        choices.forEach((x) => {
          const group = x.category || "قنوات أخرى";
          add(x, x.name, group !== last ? group : null);
          last = group;
        });
      } else choices.forEach((x) => add(x));
      if (list.children.length === 1)
        list.append(
          el("div", { class: "empty-row", text: "لا توجد نتائج مطابقة" }),
        );
      active = 0;
    }
    function open() {
      build();
      pop.hidden = false;
      b.setAttribute("aria-expanded", "true");
      search.focus();
    }
    function close() {
      pop.hidden = true;
      b.setAttribute("aria-expanded", "false");
    }
    b.onclick = () => (pop.hidden ? open() : close());
    search.oninput = build;
    pop.onkeydown = (e) => {
      const opts = [...list.querySelectorAll(".option")];
      if (e.key === "Escape") {
        close();
        b.focus();
      }
      if (["ArrowDown", "ArrowUp"].includes(e.key)) {
        e.preventDefault();
        active =
          (active + (e.key === "ArrowDown" ? 1 : -1) + opts.length) %
          opts.length;
        opts.forEach((x, i) => x.classList.toggle("active", i === active));
        opts[active]?.focus();
      }
      if (e.key === "Enter" && document.activeElement === search)
        opts[active]?.click();
    };
    display();
    return field(label, wrap, key);
  }
  function appendSafeMarkdown(parent, source) {
    const lines = String(source || "").split("\n");
    const tokenPattern = /(\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\n]+\*|`[^`\n]+`)/g;
    lines.forEach((line, lineIndex) => {
      let cursor = 0;
      for (const match of line.matchAll(tokenPattern)) {
        const start = match.index || 0;
        if (start > cursor) parent.append(document.createTextNode(line.slice(cursor, start)));
        const token = match[0];
        const inner = token.slice(token.startsWith("`") ? 1 : 2, token.startsWith("`") ? -1 : -2);
        const tag = token.startsWith("`")
          ? "code"
          : token.startsWith("**") || token.startsWith("__")
            ? "strong"
            : "em";
        parent.append(el(tag, { text: inner }));
        cursor = start + token.length;
      }
      if (cursor < line.length) parent.append(document.createTextNode(line.slice(cursor)));
      if (lineIndex < lines.length - 1) parent.append(el("br"));
    });
  }
  function onboardingTemplate(key = "welcome_message") {
    const guild = state.guild || {};
    return String(state.draft?.[key] || "")
      .replace(/\{user\}/g, "@عضو_جديد")
      .replace(/\{username\}/g, "عضو جديد")
      .replace(/\{server\}/g, guild.name || "السيرفر")
      .replace(/\{count\}/g, guild.members == null ? "1,284th" : `${Number(guild.members).toLocaleString("en-US")}th`)
      .replace(/\{inviter\}/g, "دعوة تجريبية")
      .replace(/\{invite_code\}/g, "مثال");
  }
  function embedTemplate(template) {
    return String(template || "")
      .replace(/\{user\}/g, "@عضو_جديد")
      .replace(/\{username\}/g, "عضو جديد")
      .replace(/\{server\}/g, state.guild?.name || "السيرفر")
      .replace(/\{count\}/g, state.guild?.members == null ? "1,284" : Number(state.guild.members).toLocaleString("en-US"))
      .replace(/\{inviter\}/g, "دعوة تجريبية")
      .replace(/\{invite_code\}/g, "مثال");
  }
  function normalizeEmbedColor(value) {
    return /^#[0-9a-f]{6}$/i.test(String(value || "")) ? String(value) : "#7c3aed";
  }
  function onboardingEmbedPreview(deliveryType = "welcome") {
    const draft = state.draft || {};
    const variant = {
      welcome: {
        prefix: "welcome_embed",
        textKey: "welcome_message",
        titleDefault: "أهلاً بك في {server} ✨",
        descriptionDefault: "يا هلا {user} في {server}! أنت العضو رقم {count}.",
      },
      leave: {
        prefix: "leave_embed",
        textKey: "leave_message",
        titleDefault: "{username} غادر {server}",
        descriptionDefault: "{username} غادر {server}. كان عدد الأعضاء {count}.",
      },
      dm: {
        prefix: "welcome_dm_embed",
        textKey: "welcome_dm_message",
        titleDefault: "أهلاً بك في {server} ✨",
        descriptionDefault: "مرحباً {user} في {server}!",
      },
    }[deliveryType];
    const prefix = variant.prefix;
    const sticker = (state.meta?.stickers || []).find(
      (item) => String(item.id) === String(draft.welcome_embed_sticker_id),
    );
    const image = draft[`${prefix}_image_url`] || (deliveryType === "welcome" ? sticker?.url : "");
    const color = normalizeEmbedColor(draft[`${prefix}_color`]);
    const title = embedTemplate(draft[`${prefix}_title`] || variant.titleDefault);
    const description = embedTemplate(
      draft[`${prefix}_description`] ||
        draft[variant.textKey] ||
        variant.descriptionDefault,
    );
    const card = el(
      "div",
      { class: "welcome-embed-preview", style: `--embed-accent:${color}` },
      el("div", { class: "embed-preview-author" },
        el("span", { class: "embed-avatar", text: "✦" }),
        el("strong", { text: "AIGES | TEAM" }),
        el("small", { text: "BOT" }),
      ),
      el("h3", { text: title }),
      el("p", { text: description }),
    );
    if (deliveryType === "welcome") {
      card.append(el("div", { class: "embed-preview-stats" },
        el("span", { text: `العضو رقم  #${state.guild?.members || "1,284"}` }),
        el("span", { text: `${state.guild?.members || "1,284"} عضو` }),
      ));
    }
    if (draft[`${prefix}_show_avatar`] !== false) {
      card.append(el("div", { class: "embed-preview-member", text: "@عضو_جديد  •  عضو جديد" }));
    }
    if (image) {
      const imageNode = el("img", { class: "embed-preview-image", src: image, alt: "صورة المعاينة" });
      imageNode.onerror = () => imageNode.remove();
      card.append(imageNode);
    }
    if (draft[`${prefix}_footer`] || draft[`${prefix}_enabled`]) {
      card.append(el("small", { class: "embed-preview-footer", text: draft[`${prefix}_footer`] || "AIGES | TEAM" }));
    }
    return card;
  }
  function onboardingTabPreview(deliveryType = state.onboardingTab) {
    if (deliveryType === "history") return el("div");
    const variants = {
      welcome: {
        textKey: "welcome_message",
        embedKey: "welcome_embed_enabled",
      },
      leave: {
        textKey: "leave_message",
        embedKey: "leave_embed_enabled",
      },
      dm: {
        textKey: "welcome_dm_message",
        embedKey: "welcome_dm_embed_enabled",
      },
    };
    const variant = variants[deliveryType] || variants.welcome;
    const body = el("div", { class: "embed" });
    appendSafeMarkdown(
      body,
      onboardingTemplate(variant.textKey) || "اكتب نص الرسالة لرؤية المعاينة.",
    );
    return el(
      "div",
      { class: "onboarding-preview-content" },
      el("div", { class: "preview-title" },
        el("span", { text: state.draft?.[variant.embedKey] ? "معاينة Embed" : "معاينة الرسالة" }),
        el("small", { text: "تُحدّث مع التعديلات" }),
      ),
      state.draft?.[variant.embedKey]
        ? onboardingEmbedPreview(deliveryType)
        : body,
    );
  }
  function welcomeEmbedPreview() {
    return onboardingEmbedPreview("welcome");
  }
  function refreshEmbedPreview() {
    const current = $("#onboarding-preview");
    if (current) current.replaceChildren(onboardingTabPreview());
  }
  function preview() {
    if (state.draft?.welcome_embed_enabled) {
      return el(
        "div",
        { id: "preview" },
        el("div", { class: "preview-title" }, el("span", { text: "معاينة Embed احترافية" }), el("small", { text: "تتحدث بعد كل تعديل" })),
        welcomeEmbedPreview(),
      );
    }
    const body = el("div", { class: "embed" });
    appendSafeMarkdown(body, onboardingTemplate() || "اكتب رسالة الترحيب لرؤية المعاينة.");
    return el(
      "div",
      { id: "preview" },
      el("div", { class: "preview-title" }, el("span", { text: "معاينة Discord مباشرة" }), el("small", { text: "تتحدث بعد كل تعديل" })),
      el(
        "div",
        { class: "discord" },
        el(
          "div",
          { class: "msg-head" },
          el("span", { class: "bot-face", text: "ب" }),
          el("b", { text: "البوت" }),
          el("span", { class: "bot-tag", text: "BOT" }),
          el("span", { class: "msg-time", text: "الآن" }),
        ),
        body,
      ),
    );
  }
  // Page rendering
  function card(title, ...content) {
    return el(
      "section",
      { class: "card" },
      el(
        "div",
        { class: "card-head" },
        el("h2", { text: title }),
        el("small", { text: "إعدادات مباشرة" }),
      ),
      ...content,
    );
  }
  function incidentBody() {
    const body = el("div", { class: "incident-list security-incidents" });
    if (!state.incidents.length) {
      body.append(
        el("div", {
          class: "empty-row",
          text: "لا توجد حوادث أمنية مسجلة مؤخراً",
        }),
      );
    } else {
      state.incidents
        .slice()
        .reverse()
        .forEach((incident) => {
          const date = new Date(incident.timestamp);
          const when = Number.isNaN(date.getTime())
            ? incident.timestamp
            : date.toLocaleString("ar", {
                dateStyle: "short",
                timeStyle: "short",
              });
          body.append(
            el(
              "article",
              { class: "incident-row" },
              el(
                "div",
                { class: "incident-row-head" },
                el("strong", { text: incident.action_type }),
                el("time", { dateTime: incident.timestamp, text: when }),
              ),
              el(
                "div",
                { class: "incident-row-meta" },
                el("span", {
                  text: `${incident.culprit_name} (${incident.culprit_id})`,
                }),
                el("span", { text: incident.mitigation_taken }),
              ),
            ),
          );
        });
    }
    return body;
  }
  function incidentsCard() {
    return el(
      "section",
      { class: "security-feed card" },
      el(
        "div",
        { class: "card-head" },
        el("h2", { text: "بث التهديدات الحي" }),
        el("small", { class: "feed-status", text: "LIVE / 50" }),
      ),
      el(
        "div",
        { class: "terminal-label" },
        el("span", { class: "terminal-dot" }),
        el("span", { text: "SECURITY EVENT STREAM" }),
      ),
      incidentBody(),
    );
  }
  function refreshIncidentBody() {
    const current = $(".security-incidents");
    if (current) current.replaceWith(incidentBody());
  }
  function antiAltTone(value) {
    if (value >= 14) return "critical";
    if (value >= 7) return "warning";
    return "safe";
  }
  function securityView() {
    const section = el("section", { id: "view-security", class: "security-view" });
    const lockButton = el("button", {
      class: "lockdown-trigger",
      type: "button",
      text: state.lockdown
        ? "إلغاء الإغلاق الطارئ"
        : "إغلاق السيرفر الفوري (Emergency Lockdown)",
      onClick: () => confirmLockdown(!state.lockdown),
    });
    const lockCard = el(
      "article",
      { class: `lockdown-card ${state.lockdown ? "is-locked" : ""}` },
      el(
        "div",
        { class: "tactical-heading" },
        el("span", { class: "tactical-kicker", text: "CRISIS CONTROL / 01" }),
        el("h2", { text: "بروتوكول العزل الطارئ" }),
        el("p", {
          text: state.lockdown
            ? "الإغلاق قيد التنفيذ عبر طابور القنوات العامة."
            : "أوقف الكتابة العامة فوراً عند الاشتباه بغارة أو تخريب منسق.",
        }),
        el("div", { class: "lockdown-protected-note" },
          el("strong", { text: "القنوات المحمية تلقائياً" }),
          el("span", {
            text: state.protectedChannels.length
              ? state.protectedChannels.map((channel) => `#${channel.name}`).join("، ")
              : "لا توجد قنوات إدارية معروفة بالأسماء الحالية",
          }),
        ),
      ),
      lockButton,
    );
    const current = Math.max(
      0,
      Math.min(30, Number(state.draft?.anti_alt_days) || 0),
    );
    const output = el("output", {
      class: `anti-alt-value ${antiAltTone(current)}`,
      text: `${current} يوم`,
      for: "anti-alt-range",
    });
    const range = el("input", {
      id: "anti-alt-range",
      class: `anti-alt-range ${antiAltTone(current)}`,
      type: "range",
      min: "0",
      max: "30",
      step: "1",
      value: String(current),
      "aria-label": "الحد الأدنى لعمر الحساب",
    });
    range.addEventListener("input", () => {
      const value = Number(range.value);
      state.draft.anti_alt_days = value;
      state.fields.anti_alt_days = "";
      output.className = `anti-alt-value ${antiAltTone(value)}`;
      output.textContent = `${value} يوم`;
      range.className = `anti-alt-range ${antiAltTone(value)}`;
      renderDynamic();
    });
    const sliderCard = el(
      "article",
      { class: "tactical-card anti-alt-card" },
      el(
        "div",
        { class: "tactical-heading compact" },
        el("span", { class: "tactical-kicker", text: "ACCOUNT AGE GATE / 02" }),
        el("h2", { text: "حد عمر الحساب" }),
        el("p", { text: "الحسابات الأحدث من الحد المحدد ستخضع للحماية." }),
      ),
      el("div", { class: "anti-alt-readout" }, output),
      range,
      el(
        "div",
        { class: "range-scale" },
        el("span", { text: "0" }),
        el("span", { text: "7" }),
        el("span", { text: "14" }),
        el("span", { text: "30 يوم" }),
      ),
    );
    const whitelistInput = el("input", {
      class: "whitelist-input",
      type: "text",
      inputmode: "numeric",
      maxlength: "22",
      placeholder: "أدخل Discord User ID",
      "aria-label": "معرف عضو موثوق",
    });
    const whitelistBody = el("div", { class: "whitelist-chips" });
    const drawWhitelist = () => {
      whitelistBody.replaceChildren();
      if (!state.whitelist.length) {
        whitelistBody.append(
          el("span", { class: "whitelist-empty", text: "لا توجد معرفات موثوقة مضافة" }),
        );
        return;
      }
      state.whitelist.forEach((id) => {
        const chip = el(
          "span",
          { class: "whitelist-chip" },
          el("span", { text: id }),
          el("button", {
            type: "button",
            "aria-label": `إزالة ${id} من القائمة البيضاء`,
            text: "×",
            onClick: () => updateWhitelist("remove", id),
          }),
        );
        whitelistBody.append(chip);
      });
    };
    const addWhitelist = () => {
      const id = whitelistInput.value.trim();
      if (!/^\d{15,22}$/.test(id)) {
        toast("أدخل Discord User ID صالحاً", "warn");
        return;
      }
      updateWhitelist("add", id);
    };
    whitelistInput.onkeydown = (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        addWhitelist();
      }
    };
    const addButton = el("button", {
      class: "btn whitelist-add",
      type: "button",
      text: "إضافة موثوق",
      onClick: addWhitelist,
    });
    drawWhitelist();
    const whitelistCard = el(
      "article",
      { class: "tactical-card whitelist-card" },
      el(
        "div",
        { class: "tactical-heading compact" },
        el("span", { class: "tactical-kicker", text: "TRUSTED OPERATORS / 03" }),
        el("h2", { text: "القائمة البيضاء للمشرفين" }),
        el("p", { text: "أضف معرفات المشرفين الموثوقين لمنع تدخل Anti-Nuke ضدهم." }),
      ),
      el("div", { class: "whitelist-entry" }, whitelistInput, addButton),
      whitelistBody,
    );
    section.append(
      el(
        "div",
        { class: "security-section-head" },
        el("div", { class: "eyebrow", text: "TACTICAL SECURITY / LIVE" }),
        el("h2", { text: "مركز الدفاع والأزمات" }),
        el("p", { text: "تحكم مباشر في عزل السيرفر ومراقبة النشاط الإداري عالي الخطورة." }),
      ),
      workspaceSections("security", [
        ["emergency","الطوارئ",el("div",{class:"security-grid pc31-single-grid"},lockCard)],
        ["accounts","الحسابات الموثوقة",el("div",{class:"security-grid"},sliderCard,whitelistCard)],
        ["incidents","سجل الحوادث",incidentsCard()],
      ]),
    );
    return section;
  }
  function confirmLockdown(locked) {
    navigator.vibrate?.([30, 50, 30]);
    const back = el("div", {
        class: "modal-back crisis-modal-back",
        role: "dialog",
        "aria-modal": "true",
      }),
      modal = el(
        "div",
        { class: "modal crisis-modal" },
        el("div", { class: "crisis-modal-icon", text: locked ? "⚠" : "✓" }),
        el("h2", { text: locked ? "تأكيد الإغلاق الطارئ" : "إلغاء الإغلاق الطارئ" }),
        el("p", {
          text: locked
            ? "سيتم منع الإرسال في جميع القنوات النصية العامة. هل تريد المتابعة؟"
            : "سيتم إعادة السماح بالإرسال في القنوات التي تم عزلها.",
        }),
      ),
      actions = el("div", { class: "modal-actions" });
    actions.append(
      el("button", {
        class: locked ? "crisis-confirm" : "save",
        type: "button",
        text: locked ? "نعم، فعّل الإغلاق" : "نعم، ألغِ الإغلاق",
        onClick: () => {
          navigator.vibrate?.([30, 50, 30]);
          back.remove();
          setLockdown(locked);
        },
      }),
      el("button", {
        type: "button",
        text: "إلغاء",
        onClick: () => back.remove(),
      }),
    );
    modal.append(actions);
    back.append(modal);
    document.body.append(back);
  }
  async function setLockdown(locked) {
    if (!state.online) {
      toast("الحفظ معطّل أثناء انقطاع الاتصال", "warn");
      return;
    }
    try {
      const r = await api(`api/guild/${state.guild.id}/security/lockdown`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": state.session.csrf,
        },
        body: JSON.stringify({ locked }),
      });
      const data = await readJson(r, {});
      if (r.ok && data.ok) {
        state.lockdown = locked;
        toast(
          locked ? "🚨 بدأ عزل القنوات العامة" : "✅ تم إلغاء الإغلاق الطارئ",
          locked ? "warn" : "success",
          4000,
        );
        await refreshIncidents(state.guild.id, true);
        renderPage();
      } else if (r.status === 429) {
        toast(`تم تجاوز الحد، حاول بعد ${data.retry_after || 5} ثانية`, "warn");
      } else {
        toast("تعذر تنفيذ بروتوكول الإغلاق");
      }
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بمحرك الأمان");
    }
  }
  async function updateWhitelist(action, userId) {
    try {
      const r = await api(`api/guild/${state.guild.id}/security/whitelist`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": state.session.csrf,
        },
        body: JSON.stringify({ action, user_id: userId }),
      });
      const data = await readJson(r, {});
      if (r.ok && data.ok) {
        state.whitelist = data.whitelist || [];
        toast(action === "add" ? "تمت إضافة المشرف إلى القائمة البيضاء" : "تمت الإزالة", "success", 2600);
        renderPage();
        return;
      }
      toast(data.fields?.user_id || "تعذر تحديث القائمة البيضاء");
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بمحرك الأمان");
    }
  }
  function scheduleOnboardingPreview() {
    clearTimeout(state.onboardingPreviewTimer);
    state.onboardingPreviewTimer = setTimeout(() => {
      const current = $("#onboarding-preview");
      if (current) current.replaceChildren(onboardingTabPreview());
    }, 120);
  }
  function insertTemplateVariable(textarea, token, settingKey = "welcome_message") {
    const start = textarea.selectionStart ?? textarea.value.length;
    const end = textarea.selectionEnd ?? start;
    textarea.value = `${textarea.value.slice(0, start)}${token}${textarea.value.slice(end)}`;
    textarea.selectionStart = textarea.selectionEnd = start + token.length;
    state.draft[settingKey] = textarea.value;
    navigator.vibrate?.(10);
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
    textarea.focus();
  }
  function variableChips(textarea, settingKey = "welcome_message") {
    const wrap = el("div", { class: "variable-chips", "aria-label": "متغيرات الرسالة" });
    [
      ["{user}", "منشن العضو"],
      ["{server}", "اسم السيرفر"],
      ["{count}", "ترتيب العضو"],
      ["{inviter}", "صاحب الدعوة"],
      ["{invite_code}", "رمز الدعوة"],
    ].forEach(([token, label]) => {
      wrap.append(
        el("button", {
          class: "variable-chip",
          type: "button",
          title: label,
          text: token,
          onClick: () => insertTemplateVariable(textarea, token, settingKey),
        }),
      );
    });
    return wrap;
  }
  function roleName(id) {
    return window.guildRoles[String(id)]?.name || "بدون رتبة";
  }
  function channelName(id) {
    return window.guildChannels[String(id)]?.name || "بدون قناة";
  }
  function applyGuildMeta(meta) {
    const normalized = {
      ...(meta || {}),
      channels: Array.isArray(meta?.channels) ? meta.channels : [],
      roles: Array.isArray(meta?.roles) ? meta.roles : [],
    };
    window.guildChannels = Object.fromEntries(
      normalized.channels.map((channel) => [String(channel.id), channel]),
    );
    window.guildRoles = Object.fromEntries(
      normalized.roles.map((role) => [String(role.id), role]),
    );
    state.meta = normalized;
    return normalized;
  }
  function normalizePanelColor(value) {
    return /^#[0-9a-f]{6}$/i.test(String(value || "")) ? String(value) : "#5865f2";
  }
  function ensureSelfRoleBuilder() {
    if (state.selfRoleBuilder) return state.selfRoleBuilder;
    const saved = state.onboarding?.self_roles?.[0];
    state.selfRoleBuilder = {
      target_channel_id: String(
        saved?.channel_id || state.draft?.welcome_channel_id || state.meta?.channels?.[0]?.id || "",
      ),
      title: saved?.title || "اختر رتبتك",
      description: saved?.description || "اختر الرتب التي تناسبك من القائمة التالية:",
      color: normalizePanelColor(saved?.color_hex || saved?.color),
      emoji: saved?.emoji || "🏷️",
      roles: (saved?.buttons || saved?.role_specs || []).map((role) => ({
        id: String(role.role_id || role.id),
        label: String(role.label || role.name || role.role_id || role.id),
        emoji: String(role.emoji || ""),
      })),
    };
    return state.selfRoleBuilder;
  }
  function nativeSelect(label, value, options, onChange) {
    const select = el("select", { class: "studio-select", "aria-label": label });
    options.forEach((option) =>
      select.append(el("option", { value: String(option.value), text: option.label })),
    );
    select.value = String(value ?? "");
    select.onchange = () => onChange(select.value);
    return select;
  }
  function selfRolePreview(builder) {
    const panel = el(
      "div",
      { class: "self-role-preview-panel", style: `--panel-accent:${normalizePanelColor(builder.color)}` },
      el("div", { class: "self-role-preview-kicker", text: "DISCORD / ROLE SELECTOR" }),
      el("h3", { text: `${builder.emoji || "🏷️"} ${builder.title || "اختر رتبتك"}` }),
      el("p", { text: builder.description || "اختر الرتب التي تناسبك:" }),
    );
    const grid = el("div", { class: "role-button-grid" });
    (builder.roles.length ? builder.roles : [{ id: "preview", label: "رتبة تجريبية", emoji: "✨" }]).forEach(
      (role) => {
        grid.append(
          el("button", {
            class: "role-preview-button",
            type: "button",
            text: `${role.emoji || "🏷️"} ${role.label || roleName(role.id)}`,
          }),
        );
      },
    );
    panel.append(grid);
    return panel;
  }
  function selfRolesBuilder() {
    const builder = ensureSelfRoleBuilder();
    const roles = state.meta?.roles || [];
    const availableRoles = roles.filter(
      (role) =>
        role.assignable !== false &&
        !role.managed &&
        !role.default &&
        !builder.roles.some((selected) => String(selected.id) === String(role.id)),
    );
    const roleRows = el("div", { class: "builder-role-list" });
    if (!builder.roles.length)
      roleRows.append(el("div", { class: "builder-empty", text: "أضف رتبة واحدة على الأقل لتفعيل النشر." }));
    builder.roles.forEach((role, index) => {
      const label = el("input", {
        class: "builder-role-input",
        type: "text",
        maxlength: "100",
        value: role.label || roleName(role.id),
        "aria-label": `اسم الرتبة ${index + 1}`,
      });
      const emoji = el("input", {
        class: "builder-emoji-input",
        type: "text",
        maxlength: "8",
        value: role.emoji || "",
        "aria-label": `إيموجي الرتبة ${index + 1}`,
      });
      label.oninput = () => (role.label = label.value);
      emoji.oninput = () => (role.emoji = emoji.value);
      roleRows.append(
        el(
          "div",
          { class: "builder-role-row" },
          el("span", { class: "role-dot", style: `background:${roles.find((r) => String(r.id) === String(role.id))?.color || "#64748b"}` }),
          emoji,
          label,
          el("small", { class: "builder-role-source", text: roleName(role.id) }),
          el("button", {
            class: "icon-button",
            type: "button",
            "aria-label": "إزالة الرتبة",
            text: "×",
            onClick: () => {
              builder.roles.splice(index, 1);
              renderPage();
            },
          }),
        ),
      );
    });
    const channelOptions = (state.meta?.channels || []).map((channel) => ({
      value: channel.id,
      label: `# ${channel.name}`,
    }));
    const rolePicker = nativeSelect(
      "إضافة رتبة للوحة",
      "",
      [{ value: "", label: "إضافة رتبة…" }, ...availableRoles.map((role) => ({ value: role.id, label: role.name }))],
      (value) => {
        if (!value) return;
        const role = roles.find((item) => String(item.id) === String(value));
        if (!role) return;
        builder.roles.push({ id: String(role.id), label: role.name, emoji: "🏷️" });
        navigator.vibrate?.(10);
        renderPage();
      },
    );
    const title = el("input", {
      class: "builder-input",
      type: "text",
      maxlength: "256",
      value: builder.title,
      "aria-label": "عنوان لوحة الرتب",
    });
    const description = el("textarea", {
      class: "builder-textarea",
      maxlength: "4000",
      "aria-label": "وصف لوحة الرتب",
    });
    description.value = builder.description;
    const color = el("input", {
      class: "builder-color",
      type: "color",
      value: normalizePanelColor(builder.color),
      "aria-label": "لون لوحة الرتب",
    });
    const emoji = el("input", {
      class: "builder-emoji-input panel-emoji",
      type: "text",
      maxlength: "8",
      value: builder.emoji,
      "aria-label": "إيموجي لوحة الرتب",
    });
    title.oninput = () => {
      builder.title = title.value;
      const current = $(".self-role-preview-panel");
      if (current) current.replaceWith(selfRolePreview(builder));
    };
    description.oninput = () => {
      builder.description = description.value;
      const current = $(".self-role-preview-panel");
      if (current) current.replaceWith(selfRolePreview(builder));
    };
    color.oninput = () => {
      builder.color = normalizePanelColor(color.value);
      const current = $(".self-role-preview-panel");
      if (current) current.replaceWith(selfRolePreview(builder));
    };
    emoji.oninput = () => {
      builder.emoji = emoji.value;
      const current = $(".self-role-preview-panel");
      if (current) current.replaceWith(selfRolePreview(builder));
    };
    const targetChannel = nativeSelect(
      "قناة لوحة الرتب",
      builder.target_channel_id,
      channelOptions.length ? channelOptions : [{ value: "", label: "لا توجد قنوات" }],
      (value) => (builder.target_channel_id = value),
    );
    const deploy = el("button", {
      class: "btn builder-deploy",
      type: "button",
      text: "نشر لوحة الرتب في Discord",
      onClick: deploySelfRoles,
    });
    const form = el(
      "div",
      { class: "self-role-builder-form" },
      el("div", { class: "builder-form-row" }, el("label", { text: "القناة" }), targetChannel),
      el("div", { class: "builder-form-row" }, el("label", { text: "العنوان" }), title),
      el("div", { class: "builder-form-row" }, el("label", { text: "الوصف" }), description),
      el("div", { class: "builder-inline-fields" }, el("div", { class: "builder-form-row" }, el("label", { text: "الإيموجي" }), emoji), el("div", { class: "builder-form-row" }, el("label", { text: "اللون" }), color)),
      el("div", { class: "builder-form-row" }, el("label", { text: "الرتب" }), rolePicker),
      roleRows,
      deploy,
    );
    const previewPane = el("div", { class: "self-role-builder-preview" }, el("div", { class: "preview-title", text: "المعاينة" }), selfRolePreview(builder));
    const existing = el("div", { class: "deployed-panels" });
    const panels = state.onboarding?.self_roles || [];
    if (panels.length) {
      existing.append(el("div", { class: "deployed-heading", text: "لوحات منشورة" }));
      panels.slice(0, 4).forEach((panel) => {
        existing.append(
          el("div", { class: "deployed-panel" },
            el("span", { class: "deployed-panel-icon", text: panel.emoji || "🏷️" }),
            el("span", { class: "ell", text: panel.title || "لوحة رتب" }),
             el("small", { text: `${panel.buttons?.length || panel.role_specs?.length || 0} رتب · رسالة ${panel.message_id}` }),
          ),
        );
      });
    }
    return el("div", { class: "self-role-builder" }, form, previewPane, existing);
  }
  function onboardingView() {
    const section = el("section", { id: "view-onboarding", class: "onboarding-view" });
    const messageEditor = (key, title, placeholder, hint = "") => {
      const area = el("textarea", {
        id: `in-${key}`,
        maxlength: "1000",
        placeholder,
      });
      area.value = state.draft[key] || "";
      const count = el("div", { class: "counter", text: `${area.value.length} / 1000` });
      area.oninput = () => {
        state.draft[key] = area.value;
        state.fields[key] = "";
        count.textContent = `${area.value.length} / 1000`;
        renderDynamic();
      };
      const editor = field(title, area, key, hint);
      editor.classList.add("wide", "message-template-field");
      editor.append(variableChips(area, key), count);
      return editor;
    };
    const embedEditor = (prefix, title, includeSticker = false) => {
      const descriptionKey = `${prefix}_description`;
      const description = el("textarea", {
        id: `in-${descriptionKey}`,
        maxlength: "1000",
        placeholder: "أضف وصفاً واستخدم متغيرات العضو والسيرفر.",
      });
      description.value = state.draft[descriptionKey] || "";
      description.oninput = () => {
        state.draft[descriptionKey] = description.value;
        state.fields[descriptionKey] = "";
        renderDynamic();
      };
      const descriptionField = field("وصف الـ Embed", description, descriptionKey);
      descriptionField.classList.add("wide");
      const controls = [
        toggle(`${prefix}_enabled`, `تفعيل Embed ${title}`),
        toggle(`${prefix}_show_avatar`, "إظهار صورة العضو"),
        input(`${prefix}_title`, "العنوان", "text", {
          maxlength: "256",
          placeholder: "عنوان الرسالة",
        }),
        input(`${prefix}_color`, "لون الـ Embed", "color"),
        input(`${prefix}_image_url`, "رابط صورة اختيارية", "url", {
          maxlength: "2048",
          placeholder: "https://example.com/image.png",
        }),
        input(`${prefix}_footer`, "التذييل", "text", {
          maxlength: "2048",
          placeholder: "AIGES | TEAM",
        }),
        descriptionField,
      ];
      if (includeSticker) {
        controls.splice(5, 0, selector("welcome_embed_sticker_id", "ملصق من السيرفر", "sticker"));
      }
      if (prefix === "welcome_embed") {
        controls.splice(2, 0, toggle(
          "welcome_generated_image_enabled",
          "إنشاء صورة ترحيب شخصية من صورة العضو",
        ));
      }
      return card(`مصمم ${title}`, el("div", { class: "onboarding-card-body embed-builder-card" },
        el("p", {
          class: "hint wide",
          text: "عند تفعيل Embed، يرسله البوت دون نص منفصل. إذا تركت الوصف فارغاً يستخدم قالب الرسالة أعلاه داخله. عند إيقافه يرسل القالب كنص.",
        }),
        el("div", { class: "embed-builder-grid" }, ...controls),
        el("div", { id: "onboarding-preview" }, onboardingTabPreview()),
      ));
    };
    const testButton = (deliveryType, label) => el("button", {
      class: "btn onboarding-test",
      type: "button",
      "data-delivery-type": deliveryType,
      text: label,
      onClick: () => sendTestDelivery(deliveryType),
    });
    const saveButton = el("button", {
      class: "btn onboarding-save",
      type: "button",
      text: "حفظ الإعدادات",
      onClick: saveOnboarding,
    });
    const actions = el("div", { class: "onboarding-actions" }, saveButton);
    const tabs = [
      ["welcome", "الترحيب"],
      ["leave", "الوداع"],
      ["dm", "الرسالة الخاصة"],
      ["history", "سجل الإرسال"],
    ];
    const tabBar = el("div", { class: "onboarding-tabs", role: "tablist", "aria-label": "أقسام الترحيب والوداع" });
    tabs.forEach(([key, label]) => tabBar.append(el("button", {
      class: `onboarding-tab${state.onboardingTab === key ? " active" : ""}`,
      type: "button",
      role: "tab",
      "aria-selected": String(state.onboardingTab === key),
      text: label,
      onClick: () => {
        state.onboardingTab = key;
        renderPage();
      },
    })));

    const welcomePanel = () => {
      const fields = el("div", { class: "fields onboarding-fields" },
        toggle("welcome_enabled", "إرسال ترحيب القناة"),
        selector("welcome_channel_id", "قناة الترحيب", "channel"),
        messageEditor("welcome_message", "قالب رسالة الترحيب",
          "مرحباً {user} في {server} — أنت العضو {count}.",
          "تُزال المتغيرات غير المتاحة تلقائياً. يدعم Markdown محدوداً."),
        el("div", { class: "onboarding-actions" }, testButton("welcome", "إرسال تجربة ترحيب")),
      );
      const memberSettings = el("div", { class: "fields onboarding-fields" },
        selector("rules_channel_id", "قناة القوانين", "channel"),
        selector("verified_role_id", "رتبة العضو الموثق", "role"),
        selector("unverified_role_id", "رتبة العضو غير الموثق", "role"),
        el("div", { class: "field wide role-matrix-field" },
          el("label", { text: "مصفوفة الأدوار التلقائية" }),
          el("div", { class: "role-matrix" },
            el("div", { class: "role-matrix-card human" }, el("span", { class: "matrix-icon", text: "◉" }), el("div", { class: "matrix-copy" }, el("strong", { text: "الأعضاء البشر" }), el("small", { "data-role-matrix-key": "member_auto_role_id", text: roleName(state.draft.member_auto_role_id) })), selector("member_auto_role_id", "رتبة الأعضاء", "role")),
            el("div", { class: "role-matrix-card bot" }, el("span", { class: "matrix-icon", text: "⌘" }), el("div", { class: "matrix-copy" }, el("strong", { text: "البوتات" }), el("small", { "data-role-matrix-key": "bot_auto_role_id", text: roleName(state.draft.bot_auto_role_id) })), selector("bot_auto_role_id", "رتبة البوتات", "role")),
            el("div", { class: "role-matrix-card all" }, el("span", { class: "matrix-icon", text: "✦" }), el("div", { class: "matrix-copy" }, el("strong", { text: "رتبة افتراضية للجميع" }), el("small", { "data-role-matrix-key": "auto_role_id", text: roleName(state.draft.auto_role_id) })), selector("auto_role_id", "رتبة عامة", "role")),
          ),
        ),
      );
      const canvasEditorAction = el("div", { class: "welcome-editor-launch" },
        el("div", {}, el("strong", { text: "محرر صورة الترحيب" }), el("p", { text: "تحكم مستقل بمواقع العناصر والألوان، مع معاينة مباشرة وحفظ دائم." })),
        el("button", { class: "btn primary", type: "button", text: "فتح المحرر المرئي", onClick: () => {
          if (!window.PRIMEWelcomeEditor) return toast("تعذر تحميل محرر الترحيب. حدّث الصفحة.", "error");
          window.PRIMEWelcomeEditor.guildId = String(state.guild.id);
          window.PRIMEWelcomeEditor.csrfToken = state.session?.csrf || "";
          window.PRIMEWelcomeEditor.open({
            config: state.draft.welcome_canvas_config || {},
            onSave: async (config) => {
              state.draft.welcome_canvas_config = config;
              state.draft.welcome_generated_image_enabled = true;
              state.fields.welcome_canvas_config = "";
              renderDynamic();
              // A no-op save is still successful when the current saved document is unchanged.
              const saved = onboardingDirty() ? await saveOnboarding() : true;
              if (saved) window.PRIMEWelcomeEditor.close();
              return saved;
            },
          });
        }}),
      );
      return [
        card("رسالة الترحيب", el("div", { class: "onboarding-card-body" }, fields)),
        card("تخصيص صورة الترحيب", el("div", { class: "onboarding-card-body" }, canvasEditorAction)),
        embedEditor("welcome_embed", "الترحيب", true),
        card("قواعد الدخول والأدوار", el("div", { class: "onboarding-card-body" }, memberSettings)),
        card("منشئ لوحة الرتب الذاتية", selfRolesBuilder()),
      ];
    };
    const leavePanel = () => [
      card("رسالة الوداع", el("div", { class: "onboarding-card-body" },
        el("div", { class: "fields onboarding-fields" },
          toggle("leave_enabled", "إرسال رسالة عند مغادرة العضو"),
          selector("leave_channel_id", "قناة الوداع", "channel"),
          messageEditor("leave_message", "قالب رسالة الوداع",
            "{username} غادر {server}. كان عدد الأعضاء {count}."),
          el("div", { class: "onboarding-actions" }, testButton("leave", "إرسال تجربة وداع")),
        ),
      )),
      embedEditor("leave_embed", "الوداع"),
    ];
    const dmPanel = () => [
      card("رسالة خاصة للعضو", el("div", { class: "onboarding-card-body" },
        el("div", { class: "fields onboarding-fields" },
          toggle("welcome_dm_enabled", "إرسال رسالة خاصة بعد الانضمام"),
          messageEditor("welcome_dm_message", "قالب الرسالة الخاصة",
            "أهلاً {username}، نرحب بك في {server}!"),
          el("p", { class: "hint wide", text: "زر التجربة يرسل رسالة خاصة إلى حساب Discord المستخدم حالياً في اللوحة." }),
          el("div", { class: "onboarding-actions" }, testButton("dm", "إرسال تجربة خاصة إليّ")),
        ),
      )),
      embedEditor("welcome_dm_embed", "الرسالة الخاصة"),
    ];
    const historyPanel = () => {
      const logs = state.onboarding?.delivery_logs || [];
      const labels = {
        welcome: "ترحيب",
        leave: "وداع",
        dm: "رسالة خاصة",
        member_join: "انضمام عضو",
        member_leave: "مغادرة عضو",
        dashboard_test: "اختبار من اللوحة",
        forbidden: "صلاحيات Discord لا تسمح بالإرسال",
        timeout: "انتهت مهلة الإرسال",
        discord_http_error: "رفض Discord الإرسال",
        delivery_error: "خطأ أثناء الإرسال",
        avatar_image_unavailable: "أُرسلت الرسالة دون الصورة الشخصية",
      };
      const list = el("div", { class: "delivery-log-list" });
      if (!logs.length) {
        list.append(el("div", { class: "delivery-log-empty", text: "لا توجد محاولات إرسال محفوظة بعد." }));
      }
      logs.forEach((item) => {
        const channel = item.channel_id ? window.guildChannels[String(item.channel_id)] : null;
        let timestamp = item.created_at || "";
        try {
          const date = new Date(`${timestamp.replace(" ", "T")}Z`);
          if (!Number.isNaN(date.getTime())) timestamp = date.toLocaleString("ar");
        } catch {}
        const row = el("article", { class: `delivery-log-row ${item.status === "sent" ? "is-sent" : "is-failed"}` },
          el("div", { class: "delivery-log-heading" },
            el("strong", { text: labels[item.delivery_type] || item.delivery_type }),
            el("span", { class: "delivery-log-status", text: item.status === "sent" ? "وصلت إلى Discord" : "فشل الإرسال" }),
          ),
          el("div", { class: "delivery-log-meta" },
            el("span", { text: labels[item.trigger_type] || item.trigger_type }),
            el("span", { text: item.target_type === "dm" ? "رسالة خاصة" : channel ? `#${channel.name}` : "قناة Discord" }),
            el("time", { text: timestamp }),
          ),
          item.reason ? el("p", { class: "delivery-log-reason", text: labels[item.reason] || item.reason }) : null,
        );
        list.append(row);
      });
      return card("سجل محاولات الإرسال", el("div", { class: "onboarding-card-body" },
        el("div", { class: "onboarding-history-toolbar" },
          el("p", { class: "hint", text: "يحفظ السجل نوع الإرسال ووجهته ونتيجته ووقته، ولا يحتفظ بنص الرسالة." }),
          el("button", { class: "btn", type: "button", text: "تحديث السجل", onClick: refreshOnboardingLogs }),
        ),
        list,
      ));
    };
    let panelContent;
    if (state.onboardingTab === "leave") panelContent = leavePanel();
    else if (state.onboardingTab === "dm") panelContent = dmPanel();
    else if (state.onboardingTab === "history") panelContent = [historyPanel()];
    else panelContent = welcomePanel();
    section.append(
      el("div", { class: "studio-hero" },
        el("div", { class: "eyebrow", text: "AIGES • MEMBER MESSAGES" }),
        el("h2", { text: "استوديو الترحيب والوداع" }),
        el("p", { text: "اضبط رسائل القناة والخاص كلٌّ على حدة، عاين التصميم، ثم اختبر الإرسال الفعلي." }),
        actions,
      ),
      tabBar,
      ...panelContent,
    );
    return section;
  }
  function pulse() {
    navigator.vibrate?.(10);
  }
  function commandRoles(command) {
    return new Set((command.allowed_roles || []).map(String));
  }
  function commandShortcuts(command) {
    const name = String(command.command_name || "").toLowerCase();
    const policyAliases = (Array.isArray(command.custom_aliases)
      ? command.custom_aliases
      : (Array.isArray(command.aliases) ? command.aliases : [])
    ).map((trigger) => ({
      trigger: String(trigger),
      target_type: "command",
      target: `/${name}`,
      policyAlias: true,
    }));
    return policyAliases;
  }
  function commandPermissionWarnings(command) {
    const raw = [
      ...(Array.isArray(command.permission_warnings) ? command.permission_warnings : []),
      ...(Array.isArray(command.missing_permissions) ? command.missing_permissions : []),
      ...(command.permission_warning ? [command.permission_warning] : []),
    ];
    return raw.filter(Boolean).map((item) => typeof item === "string" ? item : item.name || item.permission || JSON.stringify(item));
  }
  function commandMatchesFilters(command) {
    const query = state.commandSearch.trim().toLowerCase();
    const roleId = String(state.commandRoleFilter || "");
    return (
      (!query || `${command.command_name || ""} ${command.cog || ""}`.toLowerCase().includes(query)) &&
      (state.commandCogFilter === "all" || String(command.cog || "Commands") === state.commandCogFilter) &&
      (state.commandStatusFilter === "all" ||
        (state.commandStatusFilter === "enabled" && command.enabled !== false) ||
        (state.commandStatusFilter === "disabled" && command.enabled === false) ||
        (state.commandStatusFilter === "warning" && commandPermissionWarnings(command).length > 0)) &&
      (state.commandRoleFilter === "all" || commandRoles(command).has(roleId))
    );
  }
  const COMMAND_UI_LABELS = {
    warn: ["تحذير", "إرسال تحذير لعضو من السيرفر", "⚠️", "violet"],
    ban: ["حظر", "حظر عضو ومنعه من دخول السيرفر", "🔨", "red"],
    kick: ["طرد", "طرد عضو من السيرفر", "👤", "red"],
    timeout: ["تايم أوت", "إسكات عضو لمدة محددة", "⏱", "red"],
    untimeout: ["فك التايم أوت", "السماح للعضو بالكلام من جديد", "🔓", "red"],
    clear: ["مسح الرسائل", "حذف رسائل القناة بسرعة", "🗑", "blue"],
    lockdown: ["قفل القناة", "منع الأعضاء من الكتابة في القناة", "🔒", "blue"],
    unlock: ["فتح القناة", "السماح للأعضاء بالكتابة", "🔓", "blue"],
    slowmode: ["الوضع البطيء", "تحديد وقت بين رسائل الأعضاء", "🐌", "blue"],
    mute: ["إسكات", "منع العضو من التحدث", "🔇", "gold"],
    unmute: ["فك الإسكات", "إعادة صلاحية التحدث للعضو", "🔊", "gold"],
    poll: ["استطلاع", "إنشاء استطلاع داخل القناة", "📊", "gold"],
    ticket: ["التذاكر", "إدارة تذاكر الدعم والمساعدة", "🎫", "purple"],
  };
  function commandVisual(command) {
    const name = String(command.command_name || "").toLowerCase().split(/\s+/).pop();
    const metadata = state.commandRegistry?.byKey?.[name];
    const item = COMMAND_UI_LABELS[name];
    return {
      name: metadata?.display_name || item?.[0] || `/${name}`,
      description: metadata?.description || item?.[1] || command.description || "إدارة هذا الأمر من إعدادات السيرفر.",
      icon: item?.[2] || "✦",
      tone: item?.[3] || "slate",
      premium: Boolean(command.premium || command.is_premium || command.pro),
    };
  }
  function commandSectionVisual(cog) {
    const value = String(cog || "").toLowerCase();
    if (value.includes("moder")) return { label: "الطرد والحظر", icon: "📌", tone: "red" };
    if (value.includes("econom")) return { label: "مزایا", icon: "✦", tone: "pink" };
    if (value.includes("engage") || value.includes("community")) return { label: "الإسكات والصوت", icon: "🔇", tone: "gold" };
    if (value.includes("ticket") || value.includes("channel")) return { label: "إدارة القنوات", icon: "🖌", tone: "blue" };
    if (value.includes("security")) return { label: "Blacklist", icon: "⛔", tone: "red" };
    if (value.includes("utility") || value.includes("command")) return { label: "التحذيرات والإدارة", icon: "★", tone: "purple" };
    return { label: cog || "الأوامر", icon: "✦", tone: "slate" };
  }
  function commandRows() {
    const commands = (state.commandStudio.commands || []).filter(commandMatchesFilters);
    const groups = new Map();
    commands.forEach((command) => {
      const key = command.cog || "Commands";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(command);
    });
    const root = el("div", { id: "command-rows", class: "command-groups" });
    if (!commands.length) {
      root.append(el("div", { class: "empty studio-empty", text: "لا توجد أوامر مطابقة للبحث" }));
      return root;
    }
    groups.forEach((items, cog) => {
      const section = commandSectionVisual(cog);
      const collapsed = Boolean(state.commandCollapsedGroups[cog]);
      const group = el("section", { class: `command-group${collapsed ? " is-collapsed" : ""}` });
      const groupButton = el("button", {
        class: "command-section-head",
        type: "button",
        "aria-expanded": String(!collapsed),
        onClick: () => {
          state.commandCollapsedGroups[cog] = !state.commandCollapsedGroups[cog];
          renderPage();
        },
      },
        el("span", { class: `command-section-icon tone-${section.tone}`, text: section.icon }),
        el("span", { class: "command-section-copy" },
          el("strong", { text: section.label }),
          el("small", { text: `${items.length} أمر` }),
        ),
        el("span", { class: "command-section-chevron", text: collapsed ? "⌄" : "⌃" }),
      );
      group.append(groupButton);
      if (collapsed) {
        root.append(group);
        return;
      }
      const list = el("div", { class: "command-section-list" });
      items.forEach((command) => {
        const roles = commandRoles(command);
        const commandId = String(command.command_name);
        const warnings = commandPermissionWarnings(command);
        const shortcuts = commandShortcuts(command);
        const visual = commandVisual(command);
        const toggleButton = el("button", {
          class: `studio-switch command-list-switch${command.enabled ? " on" : ""}`,
          type: "button",
          role: "switch",
          "aria-checked": String(!!command.enabled),
          "aria-label": `تفعيل ${command.command_name}`,
        }, el("i"));
        toggleButton.onclick = () => {
          pulse();
          updateCommand(command, !command.enabled, [...roles]);
        };
        const select = el("input", {
          class: "command-select command-list-check",
          type: "checkbox",
          checked: state.selectedCommandIds.includes(commandId),
          "aria-label": `تحديد ${command.command_name}`,
        });
        select.onchange = () => {
          state.selectedCommandIds = select.checked
            ? [...new Set([...state.selectedCommandIds, commandId])]
            : state.selectedCommandIds.filter((id) => id !== commandId);
          renderPage();
        };
        const row = el("article", { class: `command-list-row${warnings.length ? " has-warning" : ""}` },
          el("div", { class: `command-list-icon tone-${visual.tone}`, text: visual.icon }),
          el("div", { class: "command-list-copy" },
            el("div", { class: "command-list-title" },
              el("strong", { text: visual.name }),
              visual.premium ? el("span", { class: "command-pro-badge", text: "Pro ✨" }) : [],
            ),
            el("small", { text: visual.description }),
            shortcuts.length ? el("div", { class: "command-list-aliases" }, shortcuts.slice(0, 3).map((item) => el("code", { text: item.trigger }))) : [],
          ),
          el("div", { class: "command-list-actions" },
            select,
            el("button", { class: "command-list-settings", type: "button", text: "⚙", title: "إعدادات الأمر", onClick: () => openCommandDetail(command) }),
            toggleButton,
          ),
        );
        list.append(row);
      });
      group.append(list);
      root.append(group);
    });
    return root;
  }
  async function updateCommand(command, enabled, allowedRoles, allowedChannels = command.allowed_channels || []) {
    try {
      const r = await api(`api/guild/${state.guild.id}/commands/toggle`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.csrf },
        body: JSON.stringify({
          command_name: command.command_name,
          enabled,
          allowed_roles: allowedRoles,
          allowed_channels: allowedChannels,
        }),
      });
      const data = await readJson(r, {});
      if (!r.ok) {
        toast(data.fields ? Object.values(data.fields)[0] : "تعذر تحديث صلاحية الأمر");
        return;
      }
      Object.assign(command, data.command);
      toast(`✅ تم ${enabled ? "تفعيل" : "تعطيل"} /${command.command_name}`, "success", 2200);
      renderPage();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
    }
  }
  async function saveCommandPolicy(
    command,
    enabled,
    allowedRoles,
    allowedChannels,
    aliases = command.custom_aliases || command.aliases || [],
    policyExtras = {},
  ) {
    try {
      const r = await api(`api/guild/${state.guild.id}/commands/${encodeURIComponent(command.command_name)}/policy`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.csrf },
        body: JSON.stringify({
          command_name: command.command_name,
          is_enabled: Boolean(enabled),
          aliases,
          allowed_roles: allowedRoles,
          allowed_channels: allowedChannels,
          auto_delete_seconds: policyExtras.auto_delete_seconds,
          response_mode: policyExtras.response_mode,
          custom_template: policyExtras.custom_template,
        }),
      });
      const data = await readJson(r, {});
      if (!r.ok || !data.command) {
        toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ إعدادات الأمر", "warn");
        return false;
      }
      const saved = data.command;
      const savedAliases = Array.isArray(saved.aliases)
        ? [...saved.aliases]
        : [...(aliases || [])];
      Object.assign(command, saved, {
        aliases: savedAliases,
        custom_aliases: savedAliases,
      });
      const policyStore = state.commandRegistry?.policies || {};
      const policyKeys = [
        String(command.command_name || "").toLowerCase(),
        String(command.command_name || "").toLowerCase().split(/\s+/).pop(),
      ];
      policyKeys.forEach((key) => {
        const policy = policyStore[key];
        if (policy) {
          Object.assign(policy, {
            enabled: command.enabled,
            aliases: [...savedAliases],
            allowed_roles: [...(command.allowed_roles || [])],
            allowed_channels: [...(command.allowed_channels || [])],
            auto_delete_seconds: Number(command.auto_delete_seconds || 0),
            response_mode: command.response_mode || command.response_style || "default",
            custom_template: command.custom_template || command.response_template || "",
          });
        }
      });
      return true;
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم", "warn");
      return false;
    }
  }
  function parseCommandAliases(input) {
    const aliases = [...new Set(
      (Array.isArray(input) ? input : String(input?.value || "").split(/[,،\n]+/))
        .map((value) => String(value))
        .map((value) => value.trim().replace(/^[/!]/, ""))
        .filter(Boolean),
    )];
    if (aliases.length > 20) {
      toast("يمكن إضافة 20 اختصاراً كحد أقصى للأمر", "warn");
      return null;
    }
    if (aliases.some((value) => /\s/.test(value) || value.length > 80)) {
      toast("كل اختصار يجب أن يكون كلمة واحدة وبحد أقصى 80 حرفاً", "warn");
      return null;
    }
    return aliases;
  }
  async function saveCommandPrefix(input, feedback) {
    const value = input.value.trim();
    if (!value || value.length > 5 || /\s/.test(value)) {
      feedback.textContent = "استخدم prefix من 1 إلى 5 أحرف بدون مسافات";
      feedback.className = "prefix-feedback bad";
      return;
    }
    try {
      const r = await api(`api/guild/${state.guild.id}/settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.csrf },
        body: JSON.stringify({ revision: state.revision, changes: { prefix: value } }),
      });
      const data = await readJson(r, {});
      if (r.ok && data.revision != null) {
        state.baseline = { ...state.baseline, prefix: data.settings.prefix };
        state.draft = { ...state.draft, prefix: data.settings.prefix };
        state.revision = data.revision;
        feedback.textContent = "تم تطبيق prefix فورياً";
        feedback.className = "prefix-feedback good";
        pulse();
        toast("✅ تم تحديث prefix", "success", 2200);
        setTimeout(() => renderPage(), 700);
      } else if (r.status === 409) {
        feedback.textContent = "توجد نسخة أحدث من الإعدادات، أعد المحاولة";
        feedback.className = "prefix-feedback bad";
      } else {
        feedback.textContent = data.fields?.prefix || "تعذر حفظ prefix";
        feedback.className = "prefix-feedback bad";
      }
    } catch (error) {
      if (error.message !== "unauth") {
        feedback.textContent = "تعذر الاتصال بالخادم";
        feedback.className = "prefix-feedback bad";
      }
    }
  }
  function commandListForWorkspace() {
    return (state.commandStudio.commands || []).filter(commandMatchesFilters);
  }
  function closeCommandDetail() {
    document.querySelector(".command-detail-back")?.remove();
    state.commandDetail = null;
  }
  function commandChoiceEditor(title, choices, selected, placeholder, icon, formatter) {
    const picked = new Set((selected || []).map(String));
    const search = el("input", {
      class: "studio-input command-policy-search",
      type: "search",
      placeholder,
      "aria-label": title,
    });
    const chips = el("div", { class: "command-policy-chips" });
    const list = el("div", { class: "command-policy-options" });
    const root = el("section", { class: "command-policy-section" },
      el("div", { class: "command-policy-heading" },
        el("span", { class: "command-policy-icon", text: icon }),
        el("div", {}, el("strong", { text: title }), el("small", { text: "اتركه فارغاً للسماح للجميع" })),
      ),
      chips,
      search,
      list,
    );
    const render = () => {
      const query = search.value.trim().toLowerCase();
      const chipNodes = picked.size
        ? [...picked].map((id) => {
            const item = choices.find((choice) => String(choice.id) === id);
            const chip = el("button", { class: "command-policy-chip", type: "button", text: `× ${formatter(item || { id })}` });
            chip.onclick = () => { picked.delete(id); render(); };
            return chip;
          })
        : [el("span", { class: "command-policy-empty", text: "لم يتم تحديد أي عنصر" })];
      chips.replaceChildren(...chipNodes);

      const optionNodes = choices
          .filter((item) => !query || formatter(item).toLowerCase().includes(query))
          .slice(0, 80)
          .map((item) => {
            const id = String(item.id);
            const button = el("button", {
              class: `command-policy-option${picked.has(id) ? " selected" : ""}`,
              type: "button",
              text: `${picked.has(id) ? "✓ " : ""}${formatter(item)}`,
            });
            button.onclick = () => {
              if (picked.has(id)) picked.delete(id);
              else if (picked.size < 25) picked.add(id);
              render();
            };
            return button;
          });
      list.replaceChildren(...optionNodes);
    };
    search.oninput = render;
    render();
    return { root, values: () => [...picked] };
  }
  function openCommandDetail(command) {
    closeCommandDetail();
    state.commandDetail = command;
    const commandKey = String(command.command_name || "").toLowerCase().split(/\s+/).pop();
    const registryMeta = state.commandRegistry?.byKey?.[commandKey] || {};
    const registryPolicies = state.commandRegistry?.policies || {};
    const registryPolicy = registryPolicies[command.command_name]
      || registryPolicies[String(command.command_name || "").toLowerCase()]
      || registryPolicies[commandKey]
      || {};
    const effectivePolicy = {
      ...registryPolicy,
      ...command,
      custom_aliases: command.custom_aliases || registryPolicy.aliases || command.aliases || [],
      allowed_roles: command.allowed_roles || registryPolicy.allowed_roles || [],
      allowed_channels: command.allowed_channels || registryPolicy.allowed_channels || [],
    };
    const warnings = commandPermissionWarnings(command);
    const visual = commandVisual(command);
    let detailEnabled = effectivePolicy.enabled !== false;
    let activeTab = "general";
    const back = el("div", { class: "modal-back command-detail-back", role: "dialog", "aria-modal": "true" });
    const permissionBox = warnings.length
      ? el("div", { class: "permission-warning" },
          el("strong", { text: "تنبيه صلاحيات" }),
          el("p", { text: warnings.join("، ") }),
        )
      : el("div", { class: "permission-ok", text: "لا توجد تحذيرات صلاحيات من البيانات الحالية" });
    let aliasValues = [...new Set(effectivePolicy.custom_aliases.map((value) => String(value).trim().replace(/^[/!]/, "")).filter(Boolean))].slice(0, 20);
    const aliasInput = el("input", {
      class: "studio-input command-alias-input",
      type: "text",
      placeholder: "اكتب اسماً بديلاً ثم اضغط Enter أو Space",
      "aria-label": "إضافة اسم بديل",
      autocomplete: "off",
    });
    const aliasChips = el("div", { class: "command-alias-chips" });
    const renderAliases = () => {
      const nodes = aliasValues.length
        ? aliasValues.map((alias) => {
            const chip = el("span", { class: "command-alias-chip" },
              el("span", { text: alias }),
              el("button", {
                type: "button",
                class: "command-alias-remove",
                text: "×",
                title: `إزالة ${alias}`,
                "aria-label": `إزالة ${alias}`,
                onClick: () => {
                  aliasValues = aliasValues.filter((value) => value !== alias);
                  renderAliases();
                },
              }),
            );
            return chip;
          })
        : [el("span", { class: "hint", text: "لا توجد اختصارات مخصصة لهذا الأمر بعد" })];
      aliasChips.replaceChildren(...nodes);
      aliasCount.textContent = `${aliasValues.length}/20`;
    };
    const aliasCount = el("span", { class: "alias-count", text: "0/20" });
    const addAlias = () => {
      const value = aliasInput.value.trim().replace(/^[/!]/, "");
      if (!value) return;
      if (/\s/.test(value) || value.length > 80) {
        toast("كل اسم بديل يجب أن يكون كلمة واحدة وبحد أقصى 80 حرفاً", "warn");
        return;
      }
      if (!aliasValues.some((item) => item.toLocaleLowerCase() === value.toLocaleLowerCase())) {
        if (aliasValues.length >= 20) {
          toast("يمكن إضافة 20 اسماً بديلاً كحد أقصى للأمر", "warn");
          return;
        }
        aliasValues = [...aliasValues, value];
      }
      aliasInput.value = "";
      renderAliases();
      aliasInput.focus();
    };
    aliasInput.onkeydown = (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        addAlias();
      } else if (event.key === "Backspace" && !aliasInput.value && aliasValues.length) {
        aliasValues = aliasValues.slice(0, -1);
        renderAliases();
      }
    };
    renderAliases();
    const aliasesSection = el("section", { class: "command-aliases" },
      el("div", { class: "section-heading compact" },
        el("div", {}, el("div", { class: "eyebrow", text: "CUSTOM ALIASES" }), el("h3", { text: "الأسماء البديلة" })),
        aliasCount,
      ),
      el("p", { class: "hint", text: "اضغط Enter أو Space بعد كل اسم. اضغط × للحذف أو Backspace لإزالة آخر اسم." }),
      aliasInput,
      aliasChips,
      el("button", {
        class: "btn primary alias-save-button",
        type: "button",
        text: "حفظ الاختصارات والإعدادات",
        onClick: saveDetails,
      }),
    );
    const rolesEditor = commandChoiceEditor(
      "الرتب المسموحة",
      state.commandStudio.roles || [],
      effectivePolicy.allowed_roles,
      "ابحث عن رتبة...",
      "♟",
      (item) => `@${item.name || item.id}`,
    );
    const channelsEditor = commandChoiceEditor(
      "القنوات المسموحة",
      state.commandStudio.channels || [],
      effectivePolicy.allowed_channels,
      "ابحث عن قناة...",
      "#",
      (item) => `#${item.name || item.id}`,
    );
    const autoDeleteValue = Number(effectivePolicy.auto_delete_seconds || 0);
    const autoDeleteButtons = el("div", { class: "command-choice-buttons" });
    let selectedAutoDelete = [0, 5, 10, 30, 60, 300].includes(autoDeleteValue) ? autoDeleteValue : 0;
    const renderAutoDelete = () => {
      const nodes = [0, 5, 10, 30, 60, 300].map((seconds) => {
        const label = seconds === 0 ? "لا تحذف" : `${seconds} ث`;
        return el("button", {
          class: `command-choice-button${selectedAutoDelete === seconds ? " selected" : ""}`,
          type: "button",
          text: label,
          onClick: () => {
            selectedAutoDelete = seconds;
            renderAutoDelete();
          },
        });
      });
      autoDeleteButtons.replaceChildren(...nodes);
    };
    renderAutoDelete();
    const autoDeleteSection = el("section", { class: "command-detail-policy command-detail-subsection" },
      el("div", { class: "command-detail-policy-heading" },
        el("span", { class: "command-policy-icon", text: "⌫" }),
        el("div", {}, el("strong", { text: "الحذف التلقائي" }), el("small", { text: "حذف رد البوت بعد المدة المحددة" })),
      ),
      autoDeleteButtons,
    );
    const responseStyleSelect = el("select", { class: "studio-input command-response-select", "aria-label": "نمط الرد" },
      [
        ["default", "افتراضي"],
        ["embed", "Embed منسق"],
        ["compact", "مختصر"],
        ["silent", "خاص"],
      ].map(([value, label]) => el("option", { value, text: label })),
    );
    responseStyleSelect.value = effectivePolicy.response_mode || effectivePolicy.response_style || "default";
    const responseTemplate = el("textarea", {
      class: "studio-textarea command-response-template",
      rows: "5",
      placeholder: "اختياري: اكتب قالب الرد المخصص (حتى 2000 حرف)…",
      "aria-label": "قالب الرد المخصص",
    });
    responseTemplate.value = effectivePolicy.custom_template || effectivePolicy.response_template || "";
    responseTemplate.maxLength = 2000;
    const responsePreview = el("div", { class: "command-response-preview" });
    const responseLength = el("small", { class: "hint" });
    const sampleValues = { text: "تم تنفيذ الإجراء بنجاح.", title: "نتيجة الإجراء", member: "@Hana", user: "@Hana", actor: "@Moderator", guild: "AIGES TEAM", reason: "مخالفة القوانين", minutes: "10", channel: "#chat", duration: "10 دقائق" };
    const variables = el("div", { class: "command-template-variables" },
      ...Object.keys(sampleValues).map(key => el("button", {
        type: "button", class: "command-choice-button", text: "{" + key + "}",
        title: "إدراج متغير؛ يعتمد توفره على الأمر",
        onClick: () => insertVariable(responseTemplate, "{" + key + "}"),
      })),
    );
    const resetTemplate = el("button", {
      class: "command-choice-button", type: "button", text: "استعادة النص الافتراضي",
      onClick: () => { responseTemplate.value = ""; updateResponsePreview(); },
    });
    function updateResponsePreview() {
      const template = responseTemplate.value.trim() || sampleValues.text;
      const preview = template.replace(/\{([a-zA-Z_][a-zA-Z_0-9]*)\}/g, (full, key) => sampleValues[key] || full);
      const mode = responseStyleSelect.value;
      responseLength.textContent = `${responseTemplate.value.length} / 2000 حرف`;
      responsePreview.replaceChildren(
        el("small", { class: "hint", text: "معاينة توضيحية للنجاح" }),
        el("div", { class: "command-preview-bot", text: "A1 BOT" }),
        el("div", { class: mode === "compact" ? "command-preview-text" : "command-preview-embed", text: preview }),
        el("small", { class: "hint", text: mode === "silent" ? "رد خاص للأوامر التي تدعم هذا النمط" : "معاينة الرد في الشات" }),
        el("small", { class: "hint", text: "عند فشل التنفيذ تبقى رسالة الخطأ الأصلية في الأوامر المحدّثة." }),
      );
    }
    responseStyleSelect.addEventListener("change", updateResponsePreview);
    responseTemplate.addEventListener("input", updateResponsePreview);
    updateResponsePreview();
    const responsePanel = el("section", { class: "command-detail-policy command-response-panel" },
      el("div", { class: "command-detail-policy-heading" },
        el("span", { class: "command-policy-icon", text: "↗" }),
        el("div", {}, el("strong", { text: "شكل رد البوت" }), el("small", { text: "تخصيص طريقة عرض رد هذا الأمر" })),
      ),
      responseStyleSelect,
      el("label", { class: "command-field-label", text: "القالب المخصص" }),
      responseTemplate,
      responseLength,
      variables,
      resetTemplate,
      responsePreview,
      el("small", { class: "hint", text: "القوالب للأوامر المدعومة فقط. الاختصارات ترسل الرد الخاص إلى الرسائل الخاصة دون كشفه في الشات." }),
    );
    const syntaxCode = el("code", { text: registryMeta.syntax || `!${commandKey}` });
    const exampleCode = el("code", { text: registryMeta.example || `!${commandKey}` });
    const registryAliases = Array.isArray(registryMeta.default_aliases) ? registryMeta.default_aliases : [];
    const usagePanel = el("section", { class: "command-detail-policy command-usage-panel" },
      el("div", { class: "command-detail-policy-heading" },
        el("span", { class: "command-policy-icon", text: "?" }),
        el("div", {}, el("strong", { text: "طريقة الاستخدام" }), el("small", { text: "المعلومات الرسمية لهذا الأمر" })),
      ),
      el("dl", { class: "command-detail-list command-usage-list" },
        el("div", {}, el("dt", { text: "الصياغة" }), el("dd", {}, syntaxCode)),
        el("div", {}, el("dt", { text: "مثال" }), el("dd", {}, exampleCode)),
        el("div", {}, el("dt", { text: "الصلاحية المطلوبة" }), el("dd", { text: registryMeta.required_permission || "send_messages" })),
        el("div", {}, el("dt", { text: "الأسماء الرسمية" }), el("dd", { text: registryAliases.length ? registryAliases.join("، ") : "لا توجد" })),
      ),
    );
    const statusSwitch = el("button", {
      class: `studio-switch command-detail-switch${detailEnabled ? " on" : ""}`,
      type: "button",
      role: "switch",
      "aria-checked": String(detailEnabled),
      "aria-label": "حالة الأمر",
    }, el("i"));
    const statusCopy = el("div", { class: "command-detail-status-copy" },
      el("strong", { text: "تفعيل الأمر" }),
      el("small", { text: "عند التعطيل، المستخدمون لن يقدروا على استخدام هذا الأمر." }),
    );
    statusSwitch.onclick = () => {
      detailEnabled = !detailEnabled;
      statusSwitch.classList.toggle("on", detailEnabled);
      statusSwitch.setAttribute("aria-checked", String(detailEnabled));
    };
    const generalPanel = el("div", { class: "command-detail-tab-panel", "data-detail-panel": "general" },
      permissionBox,
      el("section", { class: "command-detail-policy" },
        el("div", { class: "command-detail-policy-heading" },
          el("span", { class: "command-policy-icon", text: "◉" }),
          el("div", {}, el("strong", { text: "حالة الأمر" }), el("small", { text: "هذه القيمة تُحفظ وتُطبق على Discord" })),
        ),
        el("div", { class: "command-detail-status-editor" }, statusCopy, statusSwitch),
      ),
      aliasesSection,
      rolesEditor.root,
      channelsEditor.root,
      autoDeleteSection,
    );
    const tabPanels = el("div", { class: "command-detail-tab-panels" }, generalPanel, responsePanel, usagePanel);
    const tabs = el("nav", { class: "command-detail-tabs", "aria-label": "إعدادات الأمر" });
    const tabDefinitions = [
      ["general", "عام", generalPanel],
      ["response", "رد البوت", responsePanel],
      ["usage", "طريقة الاستخدام", usagePanel],
    ];
    const setActiveTab = (key) => {
      activeTab = key;
      tabs.querySelectorAll(".command-detail-tab").forEach((tab) => {
        const selected = tab.dataset.tab === key;
        tab.classList.toggle("active", selected);
        tab.setAttribute("aria-selected", String(selected));
      });
      tabDefinitions.forEach(([panelKey, , panel]) => {
        const isActive = panelKey === key;
        panel.hidden = !isActive;
        panel.style.display = isActive ? "grid" : "none";
      });
    };
    tabDefinitions.forEach(([key, label]) => tabs.append(el("button", {
      class: `command-detail-tab${key === activeTab ? " active" : ""}`,
      type: "button",
      role: "tab",
      "aria-selected": String(key === activeTab),
      "data-tab": key,
      text: label,
      onClick: () => setActiveTab(key),
    })));
    setActiveTab(activeTab);
    let savingDetails = false;
    async function saveDetails() {
      if (savingDetails) return;
      const pendingAlias = aliasInput.value.trim().replace(/^[/!]/, "");
      if (pendingAlias) {
        if (/\s/.test(pendingAlias) || pendingAlias.length > 80) {
          toast("كل اسم بديل يجب أن يكون كلمة واحدة وبحد أقصى 80 حرفاً", "warn");
          aliasInput.focus();
          return;
        }
        if (!aliasValues.some((item) => item.toLocaleLowerCase() === pendingAlias.toLocaleLowerCase())) {
          if (aliasValues.length >= 20) {
            toast("يمكن إضافة 20 اسماً بديلاً كحد أقصى للأمر", "warn");
            aliasInput.focus();
            return;
          }
          aliasValues = [...aliasValues, pendingAlias];
        }
        aliasInput.value = "";
        renderAliases();
      }
      const aliases = parseCommandAliases(aliasValues);
      if (aliases === null) return;
      savingDetails = true;
      try {
        const policySaved = await saveCommandPolicy(
          command,
          detailEnabled,
          rolesEditor.values(),
          channelsEditor.values(),
          aliases,
          {
            auto_delete_seconds: selectedAutoDelete,
            response_mode: responseStyleSelect.value,
            custom_template: responseTemplate.value,
          },
        );
        if (!policySaved) return;
        pulse();
        toast("تم حفظ إعدادات الأمر وتطبيقها على السيرفر", "success", 2600);
      } finally {
        savingDetails = false;
      }
    }
    const modal = el("aside", { class: "modal command-detail-drawer" },
      el("div", { class: "drawer-head" },
        el("div", {}, el("span", { class: "eyebrow", text: `${command.cog || "COMMANDS"} / POLICY` }), el("h2", {}, el("span", { text: visual.name }), el("small", { text: ` (${command.command_name})` }))),
        el("button", { class: "icon-action", type: "button", text: "×", title: "إغلاق", onClick: closeCommandDetail }),
      ),
      el("div", { class: "detail-status-line" },
        el("span", { class: `status-pill ${detailEnabled ? "on" : "off"}`, text: detailEnabled ? "مفعّل" : "معطّل" }),
        el("span", { class: "detail-meta", text: command.configured ? "سياسة مخصصة" : "إعداد افتراضي" }),
      ),
      el("p", { class: "command-detail-description", text: visual.description }),
      tabs,
      tabPanels,
      el("div", { class: "modal-actions" },
        el("button", { class: "btn ghost", type: "button", text: "إلغاء", onClick: closeCommandDetail }),
        el("button", { class: "btn primary command-detail-save", type: "button", text: "حفظ التعديلات ✓", onClick: saveDetails }),
      ),
    );
    back.onclick = (event) => { if (event.target === back) closeCommandDetail(); };
    back.append(modal);
    document.body.append(back);
    aliasInput.focus();
  }
  async function bulkUpdateCommands(enabled) {
    const selected = (state.commandStudio.commands || []).filter((command) => state.selectedCommandIds.includes(String(command.command_name)));
    if (!selected.length) return toast("حدد أمراً واحداً على الأقل", "info", 2200);
    if (!confirm(`${enabled ? "تفعيل" : "تعطيل"} ${selected.length} أوامر؟`)) return;
    let changed = 0;
    for (const command of selected) {
      try {
        const r = await api(`api/guild/${state.guild.id}/commands/toggle`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.csrf },
          body: JSON.stringify({ command_name: command.command_name, enabled, allowed_roles: [...commandRoles(command)] }),
        });
        const data = await readJson(r, {});
        if (r.ok && data.command) {
          Object.assign(command, data.command);
          changed++;
        }
      } catch (error) {
        if (error.message === "unauth") return;
      }
    }
    state.selectedCommandIds = [];
    pulse();
    toast(`تم تحديث ${changed} من ${selected.length} أوامر`, changed === selected.length ? "success" : "warn", 2500);
    renderPage();
  }
  function commandRegistrationPanel() {
    const result = el("div", { class: "studio-empty", text: "اضغط فحص لعرض حالة تسجيل أوامر السلاش." });
    const button = el("button", { class: "studio-button", type: "button", text: "فحص تسجيل السلاشات", onClick: async () => {
      button.disabled = true;
      result.textContent = "جاري مقارنة أوامر Discord...";
      try {
        const response = await api(`api/guild/${state.guild.id}/commands/registration`);
        if (!response.ok) throw new Error("registration unavailable");
        const data = await readJson(response, {});
        result.replaceChildren(...[["global", "عالمي"], ["guild", "هذا السيرفر"]].map(([key, title]) => {
          const report = data[key] || {};
          return el("section", { class: "command-detail-policy" },
            el("strong", { text: title }),
            el("p", { text: `المسجلة: ${report.remote_count ?? "—"} / ${report.root_limit ?? 100} · المحلية: ${report.local_count ?? "—"}` }),
            el("p", { text: "غير المسجلة في هذا النطاق: " + ((report.missing || []).map(x => "/" + x).join("، ") || "لا يوجد") }),
            el("p", { text: "تحتاج تحديثاً: " + ((report.changed || []).map(x => "/" + x).join("، ") || "لا يوجد") }),
            el("p", { text: "مسجلة دون تعريف محلي: " + ((report.remote_only || []).map(x => "/" + x).join("، ") || "لا يوجد") }),
          );
        }));
      } catch (error) {
        result.textContent = "تعذر جلب حالة التسجيل من Discord. جرّب لاحقاً.";
      } finally {
        button.disabled = false;
      }
    }});
    return el("section", { class: "command-detail-policy" },
      el("strong", { text: "تشخيص تسجيل الأوامر" }),
      el("small", { class: "hint", text: "فحص للقراءة فقط؛ الأوامر العالمية ليست مطالبة بالتسجيل مرة أخرى في كل سيرفر." }),
      button, result);
  }

  function commandPolicyMatrix() {
    const roles = (state.commandStudio.roles || []).slice(0, 6);
    const commands = commandListForWorkspace().slice(0, 30);
    const table = el("div", { class: "policy-matrix", role: "table" });
    const head = el("div", { class: "policy-matrix-row matrix-head", role: "row" },
      el("span", { role: "columnheader", text: "الأمر" }),
      ...roles.map((role) => el("span", { role: "columnheader", text: `@${role.name}` })),
    );
    table.append(head);
    if (!commands.length) {
      table.append(el("div", { class: "empty studio-empty", text: "لا توجد بيانات كافية لبناء مصفوفة السياسات" }));
      return table;
    }
    commands.forEach((command) => {
      const allowed = commandRoles(command);
      table.append(el("div", { class: "policy-matrix-row", role: "row" },
        el("button", { class: "matrix-command", type: "button", text: `/${command.command_name}`, onClick: () => openCommandDetail(command) }),
        ...roles.map((role) => el("button", {
          class: `matrix-cell ${allowed.has(String(role.id)) ? "allowed" : ""}`,
          type: "button",
          title: allowed.has(String(role.id)) ? "مسموح" : "غير مسموح",
          text: allowed.has(String(role.id)) ? "●" : "—",
          onClick: () => openCommandDetail(command),
        })),
      ));
    });
    return table;
  }
  function insertVariable(textarea, value) {
    const start = textarea.selectionStart ?? textarea.value.length;
    const end = textarea.selectionEnd ?? start;
    textarea.setRangeText(value, start, end, "end");
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
    textarea.focus();
    pulse();
  }
  function setRuleForm(rule = null) {
    const form = $("#auto-responder-form");
    if (!form) return;
    form.dataset.ruleId = rule?.id || "";
    form.dataset.enabled = rule?.enabled === false ? "false" : "true";
    form.elements.trigger.value = rule?.trigger || "";
    form.elements.response.value = rule?.response || "";
    form.elements.cooldown_seconds.value = rule?.cooldown_seconds ?? 5;
    form.elements.channel_id.value = rule?.channel_id || "";
    form.elements.target_type.value = rule?.target_type || "everyone";
    form.elements.target_role_id.value = rule?.target_type === "role" ? String(rule?.target_id || "") : "";
    if (form._setAutoMember) {
      form._setAutoMember(rule?.target_type === "user" ? String(rule?.target_id || "") : "");
    } else {
      form.elements.target_user_id.value = rule?.target_type === "user" ? String(rule?.target_id || "") : "";
    }
    if (form._setAutoReaction) {
      form._setAutoReaction(rule?.reaction_emoji || "");
    } else {
      form.elements.reaction_emoji.value = rule?.reaction_emoji || "";
    }
    updateAutoTargetFields(form);
    form.elements.trigger.dispatchEvent(new Event("input", { bubbles: true }));
    form.elements.response.dispatchEvent(new Event("input", { bubbles: true }));
    form.querySelectorAll("[data-match-type]").forEach((button) => {
      button.classList.toggle("active", button.dataset.matchType === (rule?.match_type || "exact"));
    });
    const title = $("#auto-form-title");
    if (title) title.textContent = rule ? "تعديل قاعدة الرد" : "إنشاء رد تلقائي";
    form.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  function updateAutoTargetFields(form) {
    const type = form.elements.target_type.value;
    form.querySelector(".auto-role-target")?.toggleAttribute("hidden", type !== "role");
    form.querySelector(".auto-user-target")?.toggleAttribute("hidden", type !== "user");
  }
  async function saveAutoResponder(form) {
    const selected = form.querySelector(".match-badge.active")?.dataset.matchType || "exact";
    const body = {
      trigger: form.elements.trigger.value.trim(),
      match_type: selected,
      response: form.elements.response.value,
      cooldown_seconds: Number(form.elements.cooldown_seconds.value),
      channel_id: form.elements.channel_id.value || null,
      target_type: form.elements.target_type.value,
      target_id: form.elements.target_type.value === "role"
        ? form.elements.target_role_id.value
        : form.elements.target_type.value === "user"
          ? form.elements.target_user_id.value.trim()
          : 0,
      reaction_emoji: form.elements.reaction_emoji.value.trim(),
      enabled: form.dataset.enabled !== "false",
    };
    if (!body.trigger || (!body.response.trim() && !body.reaction_emoji)) {
      toast("أدخل المشغل ونص الرد أو اختر إيموجي التفاعل");
      return;
    }
    try {
      const r = await api(`api/guild/${state.guild.id}/auto-responses`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.csrf },
        body: JSON.stringify(body),
      });
      const data = await readJson(r, {});
      if (!r.ok) {
        toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ قاعدة الرد");
        return;
      }
      const index = state.autoResponses.findIndex((item) => String(item.id) === String(data.rule.id));
      if (index >= 0) state.autoResponses[index] = data.rule;
      else state.autoResponses.push(data.rule);
      pulse();
      toast(body.enabled ? "✅ تم حفظ قاعدة الرد وتفعيلها" : "تم حفظ قاعدة الرد وهي معطّلة", "success", 2500);
      renderPage();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
    }
  }
  async function toggleAutoResponder(rule) {
    const enabled = rule.enabled === false;
    try {
      const r = await api(`api/guild/${state.guild.id}/auto-responses/${rule.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.csrf },
        body: JSON.stringify({ enabled }),
      });
      const data = await readJson(r, {});
      if (!r.ok) {
        toast(data.fields ? Object.values(data.fields)[0] : "تعذر تغيير حالة قاعدة الرد");
        return;
      }
      const index = state.autoResponses.findIndex((item) => String(item.id) === String(data.rule.id));
      if (index >= 0) state.autoResponses[index] = data.rule;
      pulse();
      toast(enabled ? "تم تفعيل قاعدة الرد" : "تم تعطيل قاعدة الرد", "success", 2200);
      renderPage();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
    }
  }
  async function deleteAutoResponder(rule) {
    if (!confirm(`حذف قاعدة «${rule.trigger}»؟`)) return;
    try {
      const r = await api(`api/guild/${state.guild.id}/auto-responses/${rule.id}`, {
        method: "DELETE",
        headers: { "X-CSRF-Token": state.session.csrf },
      });
      const data = await readJson(r, {});
      if (!r.ok) {
        toast(data.error === "auto_responder_not_found" ? "القاعدة غير موجودة" : "تعذر حذف القاعدة");
        return;
      }
      state.autoResponses = state.autoResponses.filter((item) => String(item.id) !== String(rule.id));
      pulse();
      toast("تم حذف قاعدة الرد", "success", 2200);
      renderPage();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
    }
  }
  function formatDuration(seconds) {
    if (seconds == null || Number.isNaN(Number(seconds))) return "—";
    const total = Math.max(0, Math.round(Number(seconds)));
    if (total < 60) return `${total}ث`;
    if (total < 3600) return `${Math.round(total / 60)}د`;
    return `${(total / 3600).toFixed(1)}س`;
  }
  async function refreshTickets() {
    const id = state.guild.id;
    try {
      const [active, archive, kpis, canned, configResponse, panels, analytics, settings, permissions, categories, blacklist, ratingsResponse] = await Promise.all([
        api(`api/guild/${id}/tickets/active`),
        api(`api/guild/${id}/tickets/archive?q=${encodeURIComponent(state.ticketSearch)}`),
        api(`api/guild/${id}/tickets/kpis`),
        api(`api/guild/${id}/tickets/canned`),
        api(`api/guild/${id}/tickets/config`),
        api(`api/guild/${id}/tickets/panels`),
        api(`api/guild/${id}/tickets/analytics`),
        api(`api/guilds/${id}/tickets/settings`),
        api(`api/guilds/${id}/tickets/permissions`),
        api(`api/guilds/${id}/tickets/categories`),
        api(`api/guilds/${id}/tickets/blacklist`),
        api(`api/guilds/${id}/tickets/ratings`),
      ]);
      state.tickets = {
        active: (await readJson(active, { tickets: state.tickets.active })).tickets || [],
        archive: (await readJson(archive, { tickets: state.tickets.archive })).tickets || [],
        kpis: (await readJson(kpis, { kpis: state.tickets.kpis })).kpis || [],
        canned: (await readJson(canned, { responses: state.tickets.canned })).responses || [],
      };
      if (configResponse.ok) {
        const configData = await readJson(configResponse, {});
        state.ticketConfig = { ...state.ticketConfig, ...(configData.config || {}) };
        if (Array.isArray(configData.categories) && configData.categories.length) {
          state.ticketCategories = configData.categories;
        }
      }
      if (panels.ok) state.ticketPanels = (await readJson(panels, { panels: [] })).panels || [];
      if (analytics.ok) state.ticketAnalytics = {
        ...state.ticketAnalytics,
        ...(await readJson(analytics, state.ticketAnalytics)),
      };
      if (settings.ok) {
        const settingsData = await readJson(settings, {});
        state.ticketSettings = settingsData.config || null;
        state.ticketConfig = { ...state.ticketConfig, ...(settingsData.config || {}) };
        state.ticketPermissions = settingsData.permissions || state.ticketPermissions;
      }
      if (permissions.ok) {
        const permissionsData = await readJson(permissions, {});
        state.ticketPermissions = permissionsData.permissions || state.ticketPermissions;
      }
      if (categories.ok) {
        const categoriesData = await readJson(categories, {});
        if (Array.isArray(categoriesData.categories) && categoriesData.categories.length) {
          state.ticketCategories = categoriesData.categories.map((item) => ({
            ...item,
            key: item.key || item.name,
            welcome_msg: item.welcome_msg || item.welcome_message || "",
            support_role_ids: item.support_role_ids || item.staff_role_ids || [],
          }));
        }
      }
      if (blacklist.ok) state.ticketBlacklist = (await readJson(blacklist, { entries: [] })).entries || [];
      if (ratingsResponse.ok) state.ticketRatings = (await readJson(ratingsResponse, { ratings: [] })).ratings || [];
      renderPage();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر تحديث مركز التذاكر");
    }
  }
  async function loadAndHydratePermissions(guildId) {
    const response = await api(`api/guilds/${guildId}/tickets/permissions`);
    const data = await readJson(response, {});
    if (!response.ok) return {};
    const permissions = data.permissions && typeof data.permissions === "object"
      ? data.permissions
      : {};
    if (state.guild?.id !== guildId) return permissions;
    state.ticketPermissions = permissions;
    document.querySelectorAll(".perm-checkbox").forEach((input) => {
      const action = input.dataset.permissionAction;
      const roleId = String(input.dataset.roleId || input.value);
      const checked = Array.isArray(permissions[action])
        && permissions[action].map(String).includes(roleId);
      input.checked = checked;
      input.classList.toggle("checked", checked);
      input.classList.toggle("is-checked", checked);
      input.closest("label")?.classList.toggle("is-checked", checked);
    });
    return permissions;
  }
  async function deployTicketPanel(form) {
    const channelId = form.elements.target_channel_id.value;
    if (!channelId) return toast("اختر قناة نشر اللوحة");
    const color = form.elements.embed_color.value || "#5865f2";
    try {
      const r = await api(`api/guild/${state.guild.id}/tickets/deploy`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.csrf },
        body: JSON.stringify({
          target_channel_id: channelId,
          categories: state.ticketCategories,
          embed_title: form.elements.embed_title.value.trim(),
          embed_description: form.elements.embed_description.value.trim(),
          embed_color: color,
          footer_text: form.elements.footer_text.value.trim(),
        }),
      });
      const data = await readJson(r, {});
      if (!r.ok) {
        toast(data.fields ? Object.values(data.fields)[0] : "تعذر نشر لوحة التذاكر");
        return;
      }
      pulse();
      toast("نُشرت لوحة التذاكر للسيرفر", "success", 3000);
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال لنشر لوحة التذاكر");
    }
  }
  const ticketStatusLabels = {
    active: "قيد المعالجة",
    waiting_user: "بانتظار العميل",
    waiting_staff: "بانتظار فريق الدعم",
    closed: "مغلقة",
  };
  const ticketPriorityLabels = {
    normal: "عادية",
    high: "عالية",
    management: "تصعيد إداري",
  };
  async function ticketAction(ticket, action, payload = {}) {
    let staffId = null;
    if (action === "reassign") {
      staffId = prompt("أدخل Discord ID للموظف الجديد:", ticket.claimed_by || "");
      if (!staffId) return;
    }
    if (action === "close" && !confirm(`إغلاق التذكرة #${ticket.id} وحفظ سجلها ثم حذف قناتها؟ سيُرسل طلب التقييم لصاحبها بالخاص.`)) return null;
    try {
      const r = await writeApi(`api/guild/${state.guild.id}/tickets/action`, {
          ticket_id: ticket.id,
          action,
          staff_id: staffId,
          reason: "أُغلقت من لوحة الإدارة",
          ...payload,
      });
      const data = await readJson(r, {});
      if (!r.ok) {
        toast(data.fields ? Object.values(data.fields)[0] : "تعذر تنفيذ الإجراء");
        return null;
      }
      pulse();
      const messages = {
        close: "تم إغلاق التذكرة وأرشفتها",
        reassign: "تمت إعادة إسناد التذكرة",
        reopen: "تمت إعادة فتح التذكرة",
        note: "تم حفظ الملاحظة الداخلية",
        status: "تم تحديث حالة التذكرة",
        priority: "تم تحديث أولوية التذكرة",
      };
      toast(messages[action] || "تم تحديث التذكرة", "success", 2400);
      await refreshTickets();
      return data.ticket || data.result || null;
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
      return null;
    }
  }
  async function openTicketDetail(ticket) {
    try {
      const r = await api(`api/guild/${state.guild.id}/tickets/detail/${ticket.id}`);
      const data = await readJson(r, {});
      if (!r.ok || !data.ticket) return toast("تعذر تحميل تفاصيل التذكرة");
      const current = data.ticket;
      const notes = data.notes || [];
      const closeDrawer = () => $(".ticket-drawer")?.remove();
      const statusSelect = el(
        "select",
        { class: "ticket-detail-select", "aria-label": "حالة التذكرة" },
        Object.entries(ticketStatusLabels).map(([value, label]) =>
          el("option", { value, text: label }),
        ),
      );
      statusSelect.value = current.status || "active";
      statusSelect.disabled = current.status === "closed";
      statusSelect.onchange = async () => {
        await ticketAction(current, "status", { status: statusSelect.value });
        closeDrawer();
      };
      const prioritySelect = el(
        "select",
        { class: "ticket-detail-select", "aria-label": "أولوية التذكرة" },
        Object.entries(ticketPriorityLabels).map(([value, label]) =>
          el("option", { value, text: label }),
        ),
      );
      prioritySelect.value = current.priority || "normal";
      prioritySelect.disabled = current.status === "closed";
      prioritySelect.onchange = async () => {
        await ticketAction(current, "priority", { priority: prioritySelect.value });
        closeDrawer();
      };
      const noteForm = el("form", { class: "ticket-note-form" },
        el("textarea", {
          name: "content",
          class: "studio-textarea",
          maxlength: "2000",
          placeholder: "ملاحظة لا تظهر لصاحب التذكرة…",
          required: true,
        }),
        el("button", { class: "btn primary", type: "submit", text: "حفظ الملاحظة" }),
      );
      noteForm.onsubmit = async (event) => {
        event.preventDefault();
        const content = noteForm.elements.content.value.trim();
        if (!content) return;
        await ticketAction(current, "note", { content });
        closeDrawer();
        await openTicketDetail(current);
      };
      const notesList = el("div", { class: "ticket-notes-list" });
      if (!notes.length) {
        notesList.append(el("div", { class: "empty studio-empty", text: "لا توجد ملاحظات داخلية" }));
      } else {
        notes.forEach((note) => notesList.append(el("article", { class: "ticket-note" },
          el("div", { class: "ticket-note-meta", text: `موظف #${note.staff_id} · ${note.created_at || ""}` }),
          el("p", { text: note.content }),
        )));
      }
      const intake = el("div", { class: "ticket-intake-grid" });
      Object.entries(current.intake_data || {}).forEach(([key, value]) => intake.append(
        el("div", { class: "ticket-intake-item" },
          el("small", { text: key }),
          el("strong", { text: String(value || "—") }),
        ),
      ));
      if (!intake.children.length) intake.append(el("small", { class: "muted", text: "لا توجد بيانات إضافية" }));
      const actions = el("div", { class: "ticket-detail-actions" },
        el("a", {
          class: "btn ghost",
          href: `https://discord.com/channels/${state.guild.id}/${current.channel_id}`,
          target: "_blank",
          text: "فتح القناة ↗",
        }),
      );
      if (current.channel_deleted != null) {
        const delivery = { sent: "أُرسل طلب التقييم بالخاص", failed: "تعذر إرسال التقييم بالخاص", rated: "سبق تقييم التذكرة", pending: "التقييم بانتظار الإرسال", sending: "لم يتأكد تسليم التقييم" };
        actions.replaceChildren(el("span", { text: current.channel_deleted ? "حُذفت القناة وحُفظ السجل" : "الحذف معلّق، تحقق من صلاحية إدارة القنوات" }),
          el("span", { text: current.rating ? "تم التقييم" : delivery[current.rating_delivery] || "" }),
          el("button", { class: "btn primary", type: "button", text: "عرض السجل", onClick: () => openTicketTranscript(current) }));
      } else if (current.status === "closed") {
        actions.append(el("button", {
          class: "btn primary",
          type: "button",
          text: "إعادة فتح التذكرة",
          onClick: async () => { await ticketAction(current, "reopen"); closeDrawer(); },
        }));
      } else {
        actions.append(el("button", {
          class: "btn danger",
          type: "button",
          text: "إغلاق وحذف القناة",
          onClick: async () => { await ticketAction(current, "close"); closeDrawer(); },
        }));
      }
      const drawer = el("aside", { class: "ticket-drawer ticket-detail-drawer", role: "dialog", "aria-modal": "true" },
        el("div", { class: "ticket-drawer-head" },
          el("div", {},
            el("span", { class: "eyebrow", text: `${current.category_label} / TICKET #${current.id}` }),
            el("h3", { text: current.subject }),
          ),
          el("button", { class: "icon-action", type: "button", text: "×", "aria-label": "إغلاق", onClick: closeDrawer }),
        ),
        el("div", { class: "ticket-detail-body" },
          el("div", { class: "ticket-detail-summary" },
            el("span", { class: `priority-tag ${current.priority || "normal"}`, text: ticketPriorityLabels[current.priority] || current.priority || "عادية" }),
            el("span", { class: "status-tag", text: ticketStatusLabels[current.status] || current.status }),
            el("span", { class: "ticket-detail-id", text: `العضو #${current.user_id}` }),
          ),
          el("p", { class: "ticket-detail-description", text: current.details || "بدون تفاصيل" }),
          el("div", { class: "ticket-detail-controls" },
            el("label", {}, "الحالة", statusSelect),
            el("label", {}, "الأولوية", prioritySelect),
          ),
          el("div", { class: "ticket-detail-section" }, el("h4", { text: "بيانات نموذج الفتح" }), intake),
          el("div", { class: "ticket-detail-section" }, el("h4", { text: "ملاحظة داخلية" }), noteForm),
          el("div", { class: "ticket-detail-section" }, el("h4", { text: "سجل الملاحظات" }), notesList),
          actions,
        ),
      );
      document.body.append(drawer);
      pulse();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر تحميل تفاصيل التذكرة");
    }
  }
  async function openTicketTranscript(ticket) {
    try {
      const r = await api(`api/guild/${state.guild.id}/tickets/transcript/${ticket.id}`);
      if (!r.ok) return toast("السجل غير متاح");
      const source = await r.text();
       const frame = el("iframe", {
         class: "ticket-transcript-frame",
         title: `Transcript #${ticket.id}`,
         sandbox: "",
       });
      frame.srcdoc = source;
      const drawer = el("aside", { class: "ticket-drawer", role: "dialog", "aria-modal": "true" },
        el("div", { class: "ticket-drawer-head" },
          el("div", {}, el("span", { class: "eyebrow", text: "TRANSCRIPT VAULT" }), el("h3", { text: `سجل التذكرة #${ticket.id}` })),
          el("button", { class: "icon-action", type: "button", text: "×", "aria-label": "إغلاق", onClick: () => drawer.remove() }),
        ),
        frame,
      );
      document.body.append(drawer);
      pulse();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر تحميل السجل");
    }
  }
  async function saveCannedResponse(form) {
    const body = {
      id: form.dataset.id || null,
      title: form.elements.title.value.trim(),
      content: form.elements.content.value.trim(),
      category: form.elements.category.value.trim() || "عام",
      shortcut: form.elements.shortcut.value.trim() || null,
      sticker_id: form.elements.sticker_id.value || null,
    };
    if (!body.title || !body.content) return toast("أدخل عنوان ونص الرد الجاهز");
    try {
      const r = await api(`api/guild/${state.guild.id}/tickets/canned`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.csrf },
        body: JSON.stringify(body),
      });
      const data = await readJson(r, {});
      if (!r.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ الرد الجاهز");
      pulse();
      toast("تم حفظ الرد الجاهز", "success", 2000);
      await refreshTickets();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
    }
  }
  async function deleteCannedResponse(item) {
    try {
      const r = await api(`api/guild/${state.guild.id}/tickets/canned`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.csrf },
        body: JSON.stringify({ action: "delete", id: item.id }),
      });
      if (!r.ok) return toast("تعذر حذف الرد الجاهز");
      await refreshTickets();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
    }
  }
  function ticketEmojiNode(value, className = "") {
    const raw = String(value || "🎫");
    const guildEmojis = [
      ...(Array.isArray(state.meta?.emojis) ? state.meta.emojis : []),
      ...(Array.isArray(state.meta?.guild_emojis) ? state.meta.guild_emojis : []),
    ];
    const custom = guildEmojis.find((emoji) =>
      (emoji.token || `<${emoji.animated ? "a" : ""}:${emoji.name}:${emoji.id}>`) === raw,
    );
    return custom?.url
      ? el("img", { class: `ticket-emoji-image ${className}`.trim(), src: custom.url, alt: custom.name || "" })
      : el("span", { class: `ticket-emoji-glyph ${className}`.trim(), text: raw });
  }
  function ticketCategoryEditor() {
    const wrap = el("div", { class: "ticket-category-list" });
    const defaultTicketEmojis = [
      ["🎫", "تذكرة"], ["🛠️", "دعم تقني"], ["❓", "استفسار"], ["🎁", "جوائز"],
      ["📹", "صناع محتوى"], ["🎮", "ألعاب"], ["📝", "تقديم"], ["🔒", "خاص"],
      ["⚠️", "بلاغ"], ["💎", "مميز"], ["📣", "اقتراح"], ["🛒", "شراء"],
      ["✅", "مكتمل"], ["🚨", "عاجل"], ["⭐", "نجمة"], ["🤝", "مساعدة"],
    ];
    const emojiCatalog = () => {
      const guildEmojis = [
        ...(Array.isArray(state.meta?.emojis) ? state.meta.emojis : []),
        ...(Array.isArray(state.meta?.guild_emojis) ? state.meta.guild_emojis : []),
      ];
      const seen = new Set(defaultTicketEmojis.map(([value]) => value));
      return [
        ...defaultTicketEmojis.map(([value, name]) => ({ value, name, custom: false })),
        ...guildEmojis
          .map((emoji) => ({
            value: emoji.token || `<${emoji.animated ? "a" : ""}:${emoji.name}:${emoji.id}>`,
            name: emoji.name || "server emoji",
            url: emoji.url || emoji.image || emoji.icon_url,
            custom: true,
          }))
          .filter((emoji) => emoji.value && !seen.has(emoji.value) && (seen.add(emoji.value), true)),
      ];
    };
    const emojiPicker = (category) => {
      const root = el("div", { class: "ticket-emoji-picker" });
      const input = el("input", {
        class: "studio-input ticket-emoji-input",
        value: category.emoji || "🎫",
        maxlength: "100",
        placeholder: "🎫 أو إيموجي السيرفر",
        "aria-label": "إيموجي القسم",
      });
      const preview = el("span", { class: "ticket-emoji-preview", "aria-hidden": "true" });
      const search = el("input", {
        class: "studio-input ticket-emoji-search",
        type: "search",
        placeholder: "ابحث في الإيموجيات…",
        "aria-label": "البحث عن إيموجي",
      });
      const grid = el("div", { class: "ticket-emoji-grid" });
      const popover = el("div", { class: "ticket-emoji-popover", hidden: true }, search, grid);
      const renderPreview = (value) => {
        preview.replaceChildren(ticketEmojiNode(value));
      };
      const setEmoji = (value) => {
        category.emoji = String(value || "🎫").trim() || "🎫";
        input.value = category.emoji;
        renderPreview(category.emoji);
        renderGrid(search.value);
      };
      const renderGrid = (query = "") => {
        const normalized = query.trim().toLocaleLowerCase();
        const items = emojiCatalog().filter((item) =>
          !normalized || `${item.name} ${item.value}`.toLocaleLowerCase().includes(normalized),
        );
        grid.replaceChildren(
          ...items.map((item) => el("button", {
            class: `ticket-emoji-chip${item.value === category.emoji ? " active" : ""}`,
            type: "button",
            title: item.name,
            onClick: () => {
              setEmoji(item.value);
              popover.hidden = true;
              toggle.setAttribute("aria-expanded", "false");
            },
          }, item.url
            ? el("img", { src: item.url, alt: item.name })
            : el("span", { class: "ticket-emoji-glyph", text: item.value }))),
        );
        if (!grid.children.length) grid.append(el("small", { class: "ticket-emoji-empty", text: "لا توجد نتائج" }));
      };
      const toggle = el("button", {
        class: "ticket-emoji-toggle",
        type: "button",
        "aria-expanded": "false",
        title: "اختيار إيموجي القسم",
        text: "اختيار إيموجي",
        onClick: () => {
          const open = popover.hidden;
          popover.hidden = !open;
          toggle.setAttribute("aria-expanded", String(open));
          if (open) {
            renderGrid(search.value);
            search.focus();
          }
        },
      });
      input.addEventListener("input", () => {
        category.emoji = input.value.trim() || "🎫";
        renderPreview(category.emoji);
      });
      search.addEventListener("input", () => renderGrid(search.value));
      renderPreview(input.value);
      renderGrid();
      root.append(el("div", { class: "ticket-emoji-control" }, preview, input, toggle), popover);
      return root;
    };
    state.ticketCategories.forEach((category, index) => {
      const label = el("input", { class: "studio-input", value: category.label, maxlength: "80" });
      label.oninput = () => { state.ticketCategories[index].label = label.value; };
      const description = el("input", {
        class: "studio-input",
        value: category.description || "",
        maxlength: "100",
        placeholder: "وصف مختصر يظهر في القائمة",
      });
      description.oninput = () => { state.ticketCategories[index].description = description.value; };
      const emoji = emojiPicker(category);
      const parent = el("select", { class: "studio-input", "aria-label": `فئة قنوات ${category.label}` },
        el("option", { value: "" }, "بدون فئة أب"),
        (state.meta?.categories || []).map((item) => el("option", { value: item.id }, item.name)),
      );
      parent.value = category.category_id || "";
      parent.onchange = () => { state.ticketCategories[index].category_id = parent.value || null; };
      const roles = el("select", { class: "ticket-role-select", multiple: "multiple", "aria-label": `رتب دعم ${category.label}` });
      (state.commandStudio.roles || []).forEach((role) => {
        const option = el("option", { value: role.id }, role.name);
        option.selected = (category.support_role_ids || []).map(String).includes(String(role.id));
        roles.append(option);
      });
      roles.onchange = () => {
        state.ticketCategories[index].support_role_ids = [...roles.selectedOptions].map((option) => option.value);
        state.ticketCategories[index].role_id = state.ticketCategories[index].support_role_ids[0] || null;
      };
      const seniorRoles = el("select", { class: "ticket-role-select ticket-senior-role-select", multiple: "multiple", "aria-label": `رتب التصعيد ${category.label}` });
      (state.commandStudio.roles || []).forEach((role) => {
        const option = el("option", { value: role.id }, role.name);
        option.selected = (category.senior_role_ids || []).map(String).includes(String(role.id));
        seniorRoles.append(option);
      });
      seniorRoles.onchange = () => {
        state.ticketCategories[index].senior_role_ids = [...seniorRoles.selectedOptions].map((option) => option.value);
      };
      const fields = el("div", { class: "ticket-intake-editor" });
      const welcome = el("textarea", {
        class: "studio-textarea",
        maxlength: "2000",
        rows: "2",
        placeholder: "رسالة ترحيبية اختيارية داخل التذكرة",
      });
      welcome.value = category.welcome_msg || "";
      welcome.oninput = () => { state.ticketCategories[index].welcome_msg = welcome.value; };
      const renderFields = () => {
        fields.replaceChildren();
        const intakeFields = category.intake_fields || [];
        intakeFields.forEach((field, fieldIndex) => {
          const key = el("input", { class: "studio-input", value: field.key || `field_${fieldIndex + 1}`, maxlength: "40", placeholder: "المفتاح" });
          const fieldLabel = el("input", { class: "studio-input", value: field.label || "", maxlength: "45", placeholder: "اسم الحقل" });
          const placeholder = el("input", { class: "studio-input", value: field.placeholder || "", maxlength: "100", placeholder: "النص الإرشادي" });
          const required = el("input", { type: "checkbox", checked: field.required === true });
          key.oninput = () => { field.key = key.value; };
          fieldLabel.oninput = () => { field.label = fieldLabel.value; };
          placeholder.oninput = () => { field.placeholder = placeholder.value; };
          required.onchange = () => { field.required = required.checked; };
          fields.append(el("div", { class: "ticket-intake-row" },
            key, fieldLabel, placeholder,
            el("label", { class: "ticket-required-toggle" }, required, "إلزامي"),
            el("button", { class: "icon-action danger", type: "button", text: "×", title: "حذف الحقل", onClick: () => {
              category.intake_fields.splice(fieldIndex, 1);
              renderFields();
            } }),
          ));
        });
        if (intakeFields.length < 3) {
          fields.append(el("button", { class: "btn ghost ticket-add-field", type: "button", text: "＋ إضافة حقل في نموذج الفتح", onClick: () => {
            category.intake_fields = category.intake_fields || [];
            category.intake_fields.push({ key: `field_${category.intake_fields.length + 1}`, label: "", placeholder: "", required: false });
            renderFields();
          } }));
        }
      };
      category.intake_fields = Array.isArray(category.intake_fields) ? category.intake_fields : [];
      category.support_role_ids = Array.isArray(category.support_role_ids) ? category.support_role_ids : [];
      category.senior_role_ids = Array.isArray(category.senior_role_ids) ? category.senior_role_ids : [];
      renderFields();
      wrap.append(el("div", { class: "ticket-category-row" },
        el("div", { class: "ticket-category-head" },
          el("span", { class: "ticket-category-index", text: String(index + 1).padStart(2, "0") }),
          emoji,
          el("button", {
            class: "icon-action danger ticket-remove-category",
            type: "button",
            text: "×",
            title: state.ticketCategories.length > 1 ? "حذف القسم" : "يجب إبقاء قسم واحد على الأقل",
            disabled: state.ticketCategories.length <= 1,
            onClick: () => {
              if (state.ticketCategories.length <= 1) return toast("يجب إبقاء قسم دعم واحد على الأقل");
              if (!confirm(`حذف قسم «${category.label || "بدون اسم"}»؟`)) return;
              state.ticketCategories.splice(index, 1);
              renderPage();
            },
          }),
        ),
        el("label", { class: "ticket-editor-label" }, "اسم القسم", label),
         el("label", { class: "ticket-editor-label" }, "وصف القائمة", description),
         el("label", { class: "ticket-editor-label" }, "الفئة الأب للقنوات", parent),
        el("label", { class: "ticket-editor-label" }, "فريق الدعم", roles),
        el("label", { class: "ticket-editor-label" }, "رتب التصعيد", seniorRoles),
         el("label", { class: "ticket-editor-label" }, "رسالة الترحيب", welcome),
        el("small", { class: "ticket-field-caption", text: "الرتب المحددة تمنح صلاحية متابعة هذا القسم والتصعيد الإداري." }),
        el("small", { class: "ticket-field-caption", text: "حقول نموذج الفتح (اختيارية، حتى 3)" }),
        fields,
      ));
    });
    return wrap;
  }
  function ticketsView() {
    const studio = state.commandStudio || { channels: [] };
    const ticketConfig = state.ticketConfig || {};
    const colorValue = Number(ticketConfig.embed_color);
    const embedColor = `#${(Number.isFinite(colorValue) ? colorValue : 0x5865F2)
      .toString(16).padStart(6, "0").slice(-6)}`;
    const launchForm = el("form", { class: "ticket-launcher-form" },
      el("div", { class: "ticket-preview-card" },
        el("div", { class: "ticket-preview-glow" }),
        el("span", { class: "eyebrow", text: "LIVE LAUNCHER PREVIEW" }),
        el("h3", { text: ticketConfig.embed_title || "مركز الدعم والتذاكر" }),
        el("p", { text: "اختر التصنيف المناسب وسيتولى فريق الدعم متابعة طلبك في قناة خاصة." }),
        el("div", { class: "ticket-preview-buttons" },
            state.ticketCategories.map((category) => el("span", { class: "ticket-preview-button" }, category.emoji || "T", category.label)),
        ),
      ),
      el("label", { class: "ticket-form-label" }, "قناة نشر لوحة التذاكر",
        el("select", { name: "target_channel_id", class: "studio-input" },
          el("option", { value: "" }, "اختر قناة نصية"),
          (studio.channels || []).map((channel) => el("option", { value: channel.id }, `#${channel.name}`)),
        ),
      ),
      el("div", { class: "ticket-config-grid" },
        el("label", { class: "ticket-editor-label" }, "عنوان الـ Embed",
          el("input", {
            name: "embed_title",
            class: "studio-input",
            maxlength: "256",
            value: ticketConfig.embed_title || "مركز الدعم والتذاكر",
            oninput: (event) => { state.ticketConfig.embed_title = event.target.value; },
          }),
        ),
        el("label", { class: "ticket-editor-label" }, "لون اللوحة",
          el("input", {
            name: "embed_color",
            class: "studio-input",
            type: "color",
            value: embedColor,
            oninput: (event) => { state.ticketConfig.embed_color = parseInt(event.target.value.slice(1), 16); },
          }),
        ),
        el("label", { class: "ticket-editor-label" }, "تذييل اللوحة",
          el("input", {
            name: "footer_text",
            class: "studio-input",
            maxlength: "2048",
            value: ticketConfig.footer_text || "",
            oninput: (event) => { state.ticketConfig.footer_text = event.target.value; },
          }),
        ),
        el("label", { class: "ticket-editor-label ticket-config-wide" }, "وصف اللوحة",
          el("textarea", {
            name: "embed_description",
            class: "studio-textarea",
            maxlength: "4096",
            rows: "3",
            placeholder: "النص الظاهر أعلى قائمة الأقسام",
          }),
        ),
      ),
      el("div", { class: "ticket-category-heading" },
        el("div", {}, el("h4", { text: "تصنيفات التذاكر" }), el("small", { text: "أضف أقسام الدعم وحدد فريق المتابعة ورتب التصعيد لكل قسم." })),
        el("div", { class: "ticket-category-heading-actions" },
          el("span", { class: "live-dot", text: `${state.ticketCategories.length} تصنيفات` }),
          el("button", {
            class: "btn ghost ticket-add-category",
            type: "button",
            text: "＋ قسم جديد",
            onClick: () => {
              if (state.ticketCategories.length >= 25) return toast("لا يمكن إضافة أكثر من 25 قسماً");
              const next = state.ticketCategories.length + 1;
              state.ticketCategories.push({
                key: `support_${Date.now()}_${next}`,
                label: `قسم دعم ${next}`,
                emoji: "T",
                support_role_ids: [],
                senior_role_ids: [],
                intake_fields: [],
              });
              renderPage();
            },
          }),
        ),
      ),
      ticketCategoryEditor(),
      el("button", { class: "btn primary ticket-deploy", type: "submit", text: "نشر لوحة التذاكر للسيرفر" }),
    );
    launchForm.elements.embed_description.value = ticketConfig.embed_description || "";
    launchForm.elements.embed_description.oninput = (event) => {
      state.ticketConfig.embed_description = event.target.value;
    };
    launchForm.onsubmit = (event) => { event.preventDefault(); deployTicketPanel(launchForm); };

    const kpis = state.tickets.kpis || [];
    const total = kpis.reduce((sum, item) => sum + Number(item.tickets_handled || 0), 0);
    const responseValues = kpis.filter((item) => item.avg_response_seconds != null).map((item) => Number(item.avg_response_seconds));
    const ratingValues = kpis.filter((item) => item.avg_rating != null).map((item) => Number(item.avg_rating));
    const avgResponse = responseValues.length ? responseValues.reduce((a, b) => a + b, 0) / responseValues.length : null;
    const avgRating = ratingValues.length ? ratingValues.reduce((a, b) => a + b, 0) / ratingValues.length : null;
    const kpiCards = el("div", { class: "ticket-kpi-grid" },
      [["↯", "متوسط أول رد", formatDuration(avgResponse)], ["✓", "التذاكر المحلولة", total], ["★", "رضا الأعضاء", avgRating == null ? "—" : `${avgRating.toFixed(1)}/5`]].map(([icon, label, value]) =>
        el("article", { class: "ticket-kpi-card" }, el("span", { class: "kpi-icon", text: icon }), el("small", { text: label }), el("strong", { text: String(value) })),
      ),
    );
    const active = el("div", { class: "ticket-radar-grid" });
    const queue = state.tickets.active.reduce((result, ticket) => {
      const status = ticket.status || "active";
      result[status] = (result[status] || 0) + 1;
      return result;
    }, {});
    const queueStats = el("div", { class: "ticket-queue-stats" },
      [["active", "قيد المعالجة"], ["waiting_staff", "بانتظار الدعم"], ["waiting_user", "بانتظار العميل"]].map(([key, label]) =>
        el("button", { class: `queue-stat ${state.ticketStatusFilter === key ? "selected" : ""}`, type: "button", onClick: () => {
          state.ticketStatusFilter = state.ticketStatusFilter === key ? "all" : key;
          renderPage();
        } }, el("strong", { text: String(queue[key] || 0) }), el("small", { text: label })),
      ),
    );
    active.append(queueStats);
    const filteredTickets = state.tickets.active.filter((ticket) =>
      state.ticketStatusFilter === "all" || (ticket.status || "active") === state.ticketStatusFilter
    );
    if (!filteredTickets.length) active.append(el("div", { class: "empty studio-empty", text: "لا توجد تذاكر مطابقة للفترة الحالية" }));
    filteredTickets.forEach((ticket) => {
      const priority = ticket.priority || "normal";
      const label = ticketPriorityLabels[priority] || priority;
      active.append(el("article", { class: `ticket-radar-card ${priority}` },
        el("div", { class: "ticket-radar-top" }, el("span", { class: `priority-tag ${priority}`, text: label }), el("small", { text: `#${ticket.id}` })),
        el("h4", { text: ticket.subject }),
        el("p", { text: `${ticket.category_label} · ${ticketStatusLabels[ticket.status] || "قيد المعالجة"} · ${ticket.claimed_by ? `مستلمة بواسطة ${ticket.claimed_by}` : "بانتظار الاستلام"}` }),
        el("div", { class: "ticket-radar-actions" },
          el("a", { class: "icon-action", href: `https://discord.com/channels/${state.guild.id}/${ticket.channel_id}`, target: "_blank", text: "↗", title: "فتح القناة" }),
          el("button", { class: "icon-action", type: "button", text: "⇄", title: "إعادة إسناد", onClick: () => ticketAction(ticket, "reassign") }),
          el("button", { class: "icon-action", type: "button", text: "◉", title: "التفاصيل والملاحظات", onClick: () => openTicketDetail(ticket) }),
          el("button", { class: "icon-action danger", type: "button", text: "⌫", title: "إغلاق قسري", onClick: () => ticketAction(ticket, "close") }),
        ),
      ));
    });
    const archiveSearch = el("input", { class: "studio-search", type: "search", placeholder: "ابحث في الأرشيف…", value: state.ticketSearch });
    let searchTimer;
    archiveSearch.oninput = () => {
      state.ticketSearch = archiveSearch.value;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(refreshTickets, 280);
    };
    const archiveRows = el("div", { class: "ticket-archive-list" });
    if (!state.tickets.archive.length) archiveRows.append(el("div", { class: "empty studio-empty", text: "لا توجد سجلات مغلقة" }));
    state.tickets.archive.forEach((ticket) => archiveRows.append(el("div", { class: "ticket-archive-row" },
      el("div", {}, el("strong", { text: `#${ticket.id} · ${ticket.subject}` }), el("small", { text: `${ticket.category_label} · ${ticket.close_reason || "بدون سبب"}` })),
      el("div", { class: "ticket-archive-actions" },
        el("button", { class: "btn ghost", type: "button", text: "التفاصيل", onClick: () => openTicketDetail(ticket) }),
        el("button", { class: "btn ghost", type: "button", text: "السجل", onClick: () => openTicketTranscript(ticket) }),
      ),
    )));
     const serverEmojis = [
       ...(Array.isArray(state.meta?.emojis) ? state.meta.emojis : []),
       ...(Array.isArray(state.meta?.guild_emojis) ? state.meta.guild_emojis : []),
       ...(Array.isArray(state.guild?.emojis) ? state.guild.emojis : []),
     ];
     const cannedForm = el("form", { class: "canned-form" },
       el("div", { class: "canned-form-heading" },
         el("div", {}, el("span", { class: "eyebrow", text: "REPLY KIT" }), el("h4", { text: "رد سريع للموظفين" })),
         el("small", { text: "يستخدمه الموظف داخل التذكرة عبر /ticket_reply" }),
       ),
       el("div", { class: "canned-form-fields" },
         el("label", { class: "canned-field" }, "العنوان",
           el("input", { name: "title", class: "studio-input", maxlength: "120", placeholder: "سياسة الاسترداد" }),
         ),
         el("label", { class: "canned-field" }, "التصنيف",
           el("input", { name: "category", class: "studio-input", maxlength: "80", placeholder: "عام", value: "عام" }),
         ),
         el("label", { class: "canned-field" }, "الاختصار",
           el("input", { name: "shortcut", class: "studio-input", maxlength: "80", placeholder: "refund أو /refund" }),
         ),
         el("label", { class: "canned-field" }, "ملصق اختياري",
           el("select", { name: "sticker_id", class: "studio-input canned-sticker-select" },
             el("option", { value: "" }, "بدون ملصق"),
             (state.meta?.stickers || []).map((sticker) => el("option", { value: sticker.id }, `◇ ${sticker.name}`)),
           ),
         ),
       ),
       el("div", { class: "canned-token-bar" },
         el("small", { text: "متغيرات قابلة للإدراج" }),
         ["{user}", "{staff}", "{channel}", "{server}", "{count}", "{members}", "{ticket}", "{subject}", "{category}", "{random:أهلاً|مرحباً}"].map((token) =>
           el("button", {
             class: "token-chip",
             type: "button",
             text: token,
             title: `إدراج ${token}`,
             onClick: () => {
               const textarea = cannedForm.elements.content;
               const start = textarea.selectionStart ?? textarea.value.length;
               const end = textarea.selectionEnd ?? start;
               textarea.value = `${textarea.value.slice(0, start)}${token}${textarea.value.slice(end)}`;
               textarea.focus();
               textarea.setSelectionRange(start + token.length, start + token.length);
             },
           }),
         ),
       ),
       el("div", { class: "server-emoji-picker" },
         el("div", { class: "server-emoji-heading" },
           el("span", { class: "eyebrow", text: "SERVER EMOJI" }),
           el("small", { text: serverEmojis.length ? "اختر رمزاً لإدراجه في الرد" : "لا توجد رموز سيرفر مقدمة من الخادم" }),
         ),
         el("div", { class: "server-emoji-list" },
           serverEmojis.length
             ? serverEmojis.slice(0, 40).map((emoji) => {
                 const token = emoji.token || `<:${emoji.name || "emoji"}:${emoji.id || ""}>`;
                 const image = emoji.url || emoji.image || emoji.icon_url;
                 const button = el("button", { class: "server-emoji-token", type: "button", title: `إدراج ${token}`, "aria-label": `إدراج ${token}` });
                 if (image) {
                   const imageNode = el("img", { src: image, alt: emoji.name || "emoji" });
                   imageNode.onerror = () => { imageNode.remove(); button.append(el("span", { text: emoji.name || token })); };
                   button.append(imageNode);
                 } else button.append(el("span", { text: emoji.name || token }));
                 button.onclick = () => insertVariable(cannedForm.elements.content, token);
                 return button;
               })
             : [el("span", { class: "empty-row", text: "سيظهر هنا ما يرسله Discord من رموز السيرفر." })],
         ),
       ),
       el("label", { class: "canned-content-field" }, "نص الرد",
         el("textarea", { name: "content", class: "studio-textarea", maxlength: "2000", rows: "5", placeholder: "أهلاً {user}، سيتابع {staff} طلبك في {channel}…" }),
       ),
       el("div", { class: "canned-form-actions" },
         el("button", { class: "btn ghost canned-cancel", type: "button", text: "تفريغ الحقول", onClick: () => {
           delete cannedForm.dataset.id;
           cannedForm.reset();
           cannedForm.elements.category.value = "عام";
           cannedForm.querySelector(".canned-submit").textContent = "حفظ الرد الجاهز";
         } }),
         el("button", { class: "btn primary canned-submit", type: "submit", text: "حفظ الرد الجاهز" }),
       ),
     );
    cannedForm.onsubmit = (event) => { event.preventDefault(); saveCannedResponse(cannedForm); };
    const cannedList = el("div", { class: "canned-list" });
     state.tickets.canned.forEach((item) => cannedList.append(el("div", { class: "canned-row" },
        el("div", { class: "canned-row-copy" },
          el("div", { class: "canned-row-title" },
            el("strong", { text: item.title }),
            ...(item.shortcut ? [el("code", { class: "canned-shortcut", text: item.shortcut })] : []),
          ),
          el("div", { class: "canned-row-meta" },
            el("span", { text: item.category || "عام" }),
            ...(item.sticker_id ? [el("span", { class: "canned-sticker-badge", text: "◇ ملصق مرفق" })] : []),
          ),
          el("p", { text: item.content }),
        ),
       el("div", { class: "canned-actions" },
         el("button", {
           class: "icon-action",
           type: "button",
           text: "✎",
           title: "تحرير الرد",
           onClick: () => {
             cannedForm.dataset.id = item.id;
             cannedForm.elements.title.value = item.title || "";
             cannedForm.elements.category.value = item.category || "عام";
              cannedForm.elements.shortcut.value = item.shortcut || "";
              cannedForm.elements.sticker_id.value = item.sticker_id || "";
             cannedForm.elements.content.value = item.content || "";
             cannedForm.querySelector(".canned-submit").textContent = "تحديث الرد";
             cannedForm.scrollIntoView({ behavior: "smooth", block: "center" });
             cannedForm.elements.title.focus();
           },
         }),
         el("button", { class: "icon-action danger", type: "button", text: "⌫", title: "حذف الرد", onClick: () => deleteCannedResponse(item) }),
       ),
     )));
    return el("section", { id: "view-tickets", class: "tickets-view" },
      el("div", { class: "studio-hero tickets-hero" },
        el("div", { class: "ticket-hero-copy" },
          el("div", { class: "eyebrow", text: `${state.guild.name} / TICKET CONTROL` }),
          el("h2", { text: "مركز عمليات التذاكر" }),
          el("p", { text: "طابور الدعم، الأرشيف، وأدوات النشر في مساحة واحدة سريعة لفريق AIGES." }),
          el("div", { class: "ticket-hero-actions" },
            el("button", { class: "btn ghost ticket-refresh", type: "button", text: "تحديث البيانات", onClick: refreshTickets }),
            el("span", { class: "live-dot", text: `${state.tickets.active.length} تذاكر مباشرة` }),
          ),
        ),
        el("div", { class: "ticket-hero-signal" },
          el("span", { class: "live-dot", text: "LIVE" }),
          el("strong", { text: `${state.tickets.active.length} مفتوحة` }),
          el("small", { text: "آخر مزامنة من مركز الدعم" }),
        ),
      ),
      card("استوديو لوحة الدعم", launchForm),
       ticketDropdownBuilder(),
      el("section", { class: "ticket-kpi-section" }, el("div", { class: "section-heading" }, el("div", {}, el("div", { class: "eyebrow", text: "STAFF VELOCITY" }), el("h3", { text: "مؤشرات فريق الدعم" })), el("span", { class: "live-dot", text: `${kpis.length} موظفين` })), kpiCards),
       el("section", { class: "ticket-radar-section" }, el("div", { class: "section-heading" }, el("div", {}, el("div", { class: "eyebrow", text: "ACTIVE RADAR" }), el("h3", { text: "التذاكر النشطة" })), el("span", { class: "live-dot", text: `${state.tickets.active.length} مفتوحة` })), active),
       card("خزينة السجلات", el("div", { class: "ticket-vault" }, archiveSearch, archiveRows)),
       card("مكتبة الردود السريعة", el("div", { class: "canned-drawer" }, cannedForm, cannedList)),
    );
  }
  function ticketsViewNextGen() {
    const config = state.ticketConfig || {};
    const analytics = state.ticketAnalytics || {};
    const overview = analytics.overview || {};
    const channels = state.commandStudio?.channels || [];
    const roles = state.commandStudio?.roles || [];
    const categories = state.ticketCategories || [];
    const activeCount = Number(overview.active ?? state.tickets.active.length);
    const closedCount = Number(overview.closed ?? state.tickets.archive.length);
    const ratings = analytics.ratings || [];
    const ratingCount = ratings.reduce((sum, item) => sum + Number(item.count || 0), 0);
    const ratingAverage = ratingCount
      ? ratings.reduce((sum, item) => sum + Number(item.rating || 0) * Number(item.count || 0), 0) / ratingCount
      : null;
    const priorities = { normal: 0, high: 0, management: 0 };
    (analytics.priorities || []).forEach((item) => { priorities[item.priority || "normal"] = Number(item.count || 0); });
    const priorityTotal = Object.values(priorities).reduce((sum, value) => sum + value, 0) || 1;
    const saveControlSettings = async (form) => {
      const permissions = {};
      form.querySelectorAll("[data-permission-key]").forEach((input) => {
        const key = input.dataset.permissionKey;
        permissions[key] = permissions[key] || [];
        if (input.checked) permissions[key].push(input.value);
      });
      const body = {
        closed_category_id: form.elements.closed_category_id.value || null,
        log_channel_id: form.elements.log_channel_id.value || null,
        evaluation_channel_id: form.elements.evaluation_channel_id.value || null,
        allow_user_close: form.elements.allow_user_close.checked,
        send_transcript_dm: form.elements.send_transcript_dm.checked,
        auto_close_minutes: Number(form.elements.auto_close_minutes.value || 0),
        open_limit: Number(form.elements.open_limit.value || 1),
        panel_mode: form.elements.panel_mode.value,
        select_placeholder: form.elements.select_placeholder.value.trim(),
        close_config: {
          move_to_category: form.elements.closed_category_id.value || null,
          archive_transcript: form.elements.send_transcript_dm.checked,
        },
      };
      try {
        const response = await writeApi(`api/guilds/${state.guild.id}/tickets/settings`, body);
        const data = await readJson(response, {});
        if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ إعدادات التذاكر");
        state.ticketConfig = { ...state.ticketConfig, ...(data.config || {}) };
        state.ticketSettings = data.config || state.ticketSettings;
        if (data.permissions) state.ticketPermissions = data.permissions;
        pulse();
        toast("تم حفظ إعدادات التذاكر", "success", 2400);
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
      }
    };
    const deployPanel = async (form) => {
      const channelId = form.elements.target_channel_id.value;
      if (!channelId) return toast("اختر قناة نشر اللوحة");
      const submitButton = form.querySelector("button[type=submit]");
      const originalLabel = submitButton?.textContent || "🚀 نشر في ديسكورد";
      if (submitButton) {
        submitButton.disabled = true;
        submitButton.replaceChildren(el("span", { class: "spinner" }), document.createTextNode(" جارٍ النشر…"));
      }
      try {
        const response = await writeApi(`api/guild/${state.guild.id}/tickets/deploy`, {
          target_channel_id: channelId,
          categories,
          embed_title: form.elements.embed_title.value.trim(),
          embed_description: form.elements.embed_description.value.trim(),
          embed_color: form.elements.embed_color.value,
          footer_text: form.elements.footer_text.value.trim(),
        });
        const data = await readJson(response, {});
        if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر نشر اللوحة");
        toast("✅ تم نشر وتحديث البانل في ديسكورد بنجاح!", "success", 2600);
        await refreshTickets();
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر الاتصال لنشر اللوحة");
      } finally {
        if (submitButton) {
          submitButton.disabled = false;
          submitButton.textContent = originalLabel;
        }
      }
    };
    const saveSections = async () => {
      try {
        const response = await writeApi(`api/guilds/${state.guild.id}/tickets/categories`, {
          categories,
          replace: true,
        });
        const data = await readJson(response, {});
        if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ الأقسام");
        const savedCategories = data.categories || categories;
        // Keep the legacy panel options synchronized for the running cog.
        const legacy = await writeApi(`api/guild/${state.guild.id}/tickets/config`, {
          categories: savedCategories,
          embed_title: config.embed_title,
          embed_description: config.embed_description,
          embed_color: config.embed_color,
          footer_text: config.footer_text,
        });
        const legacyData = await readJson(legacy, {});
        if (!legacy.ok) return toast(legacyData.fields ? Object.values(legacyData.fields)[0] : "تعذر مزامنة الأقسام");
        state.ticketCategories = legacyData.categories || savedCategories;
        toast("تم حفظ باني الأقسام", "success", 2200);
        renderPage();
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
      }
    };
    const removePanel = async (panel) => {
      if (!confirm("حذف هذه اللوحة من Discord؟")) return;
      try {
        const response = await api(`api/guild/${state.guild.id}/tickets/panels/${panel.message_id}`, {
          method: "DELETE",
          headers: { "X-CSRF-Token": state.session.csrf },
        });
        if (!response.ok) return toast("تعذر حذف اللوحة");
        state.ticketPanels = state.ticketPanels.filter((item) => String(item.message_id) !== String(panel.message_id));
        toast("تم حذف اللوحة", "success", 2000);
        renderPage();
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
      }
    };
    const publishPanel = async (panel, button = null) => {
      const originalLabel = button?.textContent || "🚀 نشر في ديسكورد";
      if (button) {
        button.disabled = true;
        button.replaceChildren(el("span", { class: "spinner" }), document.createTextNode(" جارٍ النشر…"));
      }
      try {
        const response = await writeApi(`api/guilds/${state.guild.id}/tickets/panels/${panel.id}/publish`, {});
        const data = await readJson(response, {});
        if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر نشر اللوحة");
        toast("✅ تم نشر وتحديث البانل في ديسكورد بنجاح!", "success", 2400);
        await refreshTickets();
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
      } finally {
        if (button) {
          button.disabled = false;
          button.textContent = originalLabel;
        }
      }
    };
    const duplicatePanel = async (panel) => {
      try {
        const response = await writeApi(`api/guilds/${state.guild.id}/tickets/panels`, {
          channel_id: panel.channel_id,
          title: `${panel.title || "مركز الدعم"} · نسخة`,
          description: panel.description || "",
          color: panel.color,
          mode: panel.mode || "dropdown",
          categories: panel.categories || [],
        });
        const data = await readJson(response, {});
        if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر نسخ اللوحة");
        state.ticketPanels.unshift(data.panel);
        toast("تم إنشاء نسخة مسودة من اللوحة", "success", 2200);
        renderPage();
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
      }
    };
    const exportPanel = (panel) => {
      const blob = new Blob([JSON.stringify(panel, null, 2)], { type: "application/json" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `aiges-ticket-panel-${panel.id || panel.message_id}.json`;
      link.click();
      URL.revokeObjectURL(link.href);
    };
    const addBlacklist = async (form) => {
      try {
        const response = await writeApi(`api/guilds/${state.guild.id}/tickets/blacklist`, {
          user_id: form.elements.user_id.value.trim(),
          duration_days: form.elements.duration_days.value || null,
          reason: form.elements.reason.value.trim(),
        });
        const data = await readJson(response, {});
        if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر حظر العضو");
        state.ticketBlacklist = [data.entry, ...state.ticketBlacklist.filter((item) => String(item.user_id) !== String(data.entry.user_id))];
        toast("تمت إضافة العضو إلى القائمة السوداء", "success", 2400);
        form.reset();
        renderPage();
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
      }
    };
    const removeBlacklist = async (entry) => {
      try {
        const response = await api(`api/guilds/${state.guild.id}/tickets/blacklist/${entry.user_id}`, {
          method: "DELETE",
          headers: { "X-CSRF-Token": state.session.csrf },
        });
        if (!response.ok) return toast("تعذر إزالة الحظر");
        state.ticketBlacklist = state.ticketBlacklist.filter((item) => String(item.user_id) !== String(entry.user_id));
        renderPage();
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
      }
    };
    const tab = (key, label, icon) => el("button", {
       class: `ticket-next-tab nav-link category-chip ${state.ticketTab === key ? "active" : ""}`,
      type: "button",
      "aria-selected": String(state.ticketTab === key),
      onClick: () => {
        state.ticketTab = key;
        sessionStorage.setItem("ticket-tab", key);
        renderPage();
           if (key === "permissions" && state.guild?.id) {
             loadAndHydratePermissions(state.guild.id).catch((error) => {
               if (error.message !== "unauth") toast("تعذر تحميل حالة الصلاحيات");
             });
           }
      },
    }, el("span", { class: "ticket-tab-icon", text: icon }), label);
    const categoryChannels = Array.isArray(state.meta?.categories)
      ? state.meta.categories
      : channels.filter((item) => item.type === "category");
    const channelOptions = (placeholder, onlyCategories = false) => [
      el("option", { value: "" }, placeholder),
      ...(onlyCategories ? categoryChannels : channels.filter((item) => item.type !== "category"))
        .map((item) => el("option", { value: item.id }, `${onlyCategories ? "▦" : "#"} ${item.name}`)),
    ];
    const metric = (label, value, detail, tone) => el("article", { class: `ticket-next-metric ${tone || ""}` },
      el("span", { class: "ticket-metric-label", text: label }),
      el("strong", { text: String(value) }),
      el("small", { text: detail }),
    );
    const overviewView = () => {
      const activity = analytics.activity || [];
      const live = el("div", { class: "ticket-live-feed" });
      if (!activity.length) live.append(el("div", { class: "ticket-next-empty", text: "لا يوجد نشاط مسجل بعد" }));
      activity.slice(0, 8).forEach((item) => {
        const closed = item.status === "closed";
        live.append(el("article", { class: "ticket-live-item" },
          el("span", { class: `ticket-live-mark ${closed ? "rose" : "emerald"}`, text: closed ? "✓" : "•" }),
          el("div", {},
            el("strong", { text: `${closed ? "أُغلقت" : "تذكرة نشطة"} · #${item.id}` }),
            el("small", { text: `${item.category_label || "دعم"} · ${item.subject || "بدون عنوان"}` }),
          ),
          el("time", { text: item.closed_at || item.opened_at || "الآن" }),
        ));
      });
      const donut = el("div", {
        class: "ticket-priority-donut",
        style: `--normal:${(priorities.normal / priorityTotal) * 100}%;--high:${(priorities.high / priorityTotal) * 100}%;--management:${(priorities.management / priorityTotal) * 100}%;`,
      }, el("strong", { text: String(activeCount) }), el("small", { text: "مفتوحة" }));
      const satisfactionRows = [5, 4, 3, 2, 1].map((stars) => {
        const count = Number(ratings.find((item) => Number(item.rating) === stars)?.count || 0);
        const width = ratingCount ? Math.round((count / ratingCount) * 100) : 0;
        return el("div", { class: "ticket-rating-row" },
          el("span", { text: `${stars} ★` }),
          el("i", {}, el("b", { style: `width:${width}%` })),
          el("small", { text: String(count) }),
        );
      });
      const leaderboard = el("div", { class: "ticket-leaderboard" });
      (analytics.staff || []).slice(0, 5).forEach((item, index) => leaderboard.append(
        el("div", { class: "ticket-leader-row" },
          el("span", { class: "ticket-rank", text: String(index + 1).padStart(2, "0") }),
          el("div", {}, el("strong", { text: `عضو #${item.staff_id}` }), el("small", { text: `${item.resolved || 0} تذاكر محلولة` })),
          el("b", { text: item.avg_rating == null ? "—" : `${Number(item.avg_rating).toFixed(1)} ★` }),
        ),
      ));
      if (!leaderboard.children.length) leaderboard.append(el("div", { class: "ticket-next-empty", text: "ستظهر الترتيبات بعد حل التذاكر" }));
      const queueRows = state.tickets.active
        .filter((ticket) => state.ticketStatusFilter === "all" || (ticket.status || "active") === state.ticketStatusFilter)
        .slice(0, 8)
        .map((ticket) => el("button", {
          class: "ticket-queue-row",
          type: "button",
          onClick: () => openTicketDetail(ticket),
        },
          el("span", { class: `ticket-queue-priority ${ticket.priority || "normal"}` }),
          el("strong", { text: `#${ticket.id} · ${ticket.subject}` }),
          el("small", { text: ticket.category_label || "دعم" }),
          el("b", { text: ticket.claimed_by ? `#${ticket.claimed_by}` : "غير مستلمة" }),
        ));
      return el("div", { class: "ticket-next-content ticket-overview-content" },
        el("div", { class: "ticket-next-metrics" },
          metric("التذاكر المفتوحة", activeCount, "مزامنة مباشرة من SQLite", "amber"),
          metric("التذاكر المحلولة", closedCount, "كل السجلات المغلقة", "emerald"),
          metric("متوسط أول رد", formatDuration(overview.avg_response), "من وقت فتح التذكرة", "cyan"),
          metric("رضا الأعضاء", ratingAverage == null ? "—" : `${ratingAverage.toFixed(1)}/5`, `${ratingCount} تقييم محفوظ`, "rose"),
        ),
        el("div", { class: "ticket-bento-grid" },
          el("section", { class: "ticket-next-card ticket-priority-card" },
            el("div", { class: "ticket-card-heading" }, el("div", {}, el("span", { class: "ticket-kicker", text: "PRIORITIES" }), el("h3", { text: "توزيع الأولويات" })), el("span", { class: "ticket-card-icon", text: "◌" })),
            el("div", { class: "ticket-donut-wrap" }, donut, el("div", { class: "ticket-priority-legend" },
              [["normal", "عادية", "#a2a1aa"], ["high", "عالية", "#ffb547"], ["management", "إدارية", "#ff5b81"]].map(([key, label, color]) =>
                el("span", {}, el("i", { style: `background:${color}` }), label, el("b", { text: `${priorities[key]} · ${Math.round((priorities[key] / priorityTotal) * 100)}%` })),
              ),
            )),
          ),
          el("section", { class: "ticket-next-card ticket-satisfaction-card" },
            el("div", { class: "ticket-card-heading" }, el("div", {}, el("span", { class: "ticket-kicker", text: "MEMBER FEEDBACK" }), el("h3", { text: "رضا الأعضاء" })), el("strong", { class: "ticket-rating-score", text: ratingAverage == null ? "—" : `${ratingAverage.toFixed(1)} ★` })),
            el("div", { class: "ticket-rating-bars" }, satisfactionRows),
          ),
          el("section", { class: "ticket-next-card ticket-staff-card" },
            el("div", { class: "ticket-card-heading" }, el("div", {}, el("span", { class: "ticket-kicker", text: "STAFF LEADERBOARD" }), el("h3", { text: "أفضل الموظفين" })), el("span", { class: "ticket-card-icon", text: "↗" })),
            leaderboard,
          ),
          el("section", { class: "ticket-next-card ticket-activity-card" },
            el("div", { class: "ticket-card-heading" }, el("div", {}, el("span", { class: "ticket-kicker", text: "LIVE ACTIVITY" }), el("h3", { text: "النشاط المباشر" })), el("span", { class: "ticket-live-pill", text: "● LIVE" })),
            live,
          ),
        ),
        el("section", { class: "ticket-next-card ticket-queue-card" },
          el("div", { class: "ticket-card-heading" }, el("div", {}, el("span", { class: "ticket-kicker", text: "ACTIVE QUEUE" }), el("h3", { text: "طابور التذاكر" })), el("button", { class: "ticket-inline-action", type: "button", text: "تحديث", onClick: refreshTickets })),
          el("div", { class: "ticket-queue-grid" }, [["active", "قيد المعالجة"], ["waiting_staff", "بانتظار الدعم"], ["waiting_user", "بانتظار العضو"]].map(([key, label]) =>
            el("button", { class: `ticket-queue-chip ${state.ticketStatusFilter === key ? "selected" : ""}`, type: "button", onClick: () => { state.ticketStatusFilter = state.ticketStatusFilter === key ? "all" : key; renderPage(); } },
              el("strong", { text: String(state.tickets.active.filter((ticket) => (ticket.status || "active") === key).length) }), el("span", { text: label }),
            ),
          )),
          el("div", { class: "ticket-queue-list" },
            queueRows,
            state.tickets.active.length ? null : el("div", { class: "ticket-next-empty", text: "لا توجد تذاكر نشطة حالياً" }),
          ),
        ),
      );
    };
    const formatTicketDate = (value) => {
      if (!value) return "—";
      const date = new Date(String(value).replace(" ", "T") + (String(value).includes("Z") ? "" : "Z"));
      return Number.isNaN(date.getTime())
        ? String(value)
        : date.toLocaleString("ar", { dateStyle: "medium", timeStyle: "short" });
    };
    const ticketSearchInput = (placeholder, onChange) => {
      const input = el("input", {
        class: "studio-search ticket-collection-search",
        type: "search",
        value: state.ticketSearch,
        placeholder,
        "aria-label": placeholder,
      });
      let timer;
      input.oninput = () => {
        state.ticketSearch = input.value;
        onChange?.();
        clearTimeout(timer);
        timer = setTimeout(refreshTickets, 280);
      };
      return input;
    };
    const ticketStatusFilterBar = () => el("div", { class: "ticket-collection-filters" },
      [["all", "الكل"], ["active", "قيد المعالجة"], ["waiting_staff", "بانتظار الدعم"], ["waiting_user", "بانتظار العضو"]].map(([value, label]) =>
        el("button", {
          class: `ticket-collection-filter ${state.ticketStatusFilter === value ? "active" : ""}`,
          type: "button",
          text: label,
          onClick: () => {
            state.ticketStatusFilter = value;
            renderPage();
          },
        }),
      ),
    );
    const ticketRow = (ticket, archived = false) => {
      const priority = ticket.priority || "normal";
      const status = ticket.status || (archived ? "closed" : "active");
      const actions = [
        el("button", { class: "ticket-inline-action", type: "button", text: "التفاصيل", onClick: () => openTicketDetail(ticket) }),
      ];
      if (archived) {
        actions.push(el("button", { class: "ticket-inline-action", type: "button", text: "السجل", onClick: () => openTicketTranscript(ticket) }));
        if (status === "closed" && ticket.channel_deleted == null) {
          actions.push(el("button", { class: "ticket-inline-action", type: "button", text: "إعادة فتح", onClick: () => ticketAction(ticket, "reopen") }));
        }
      } else {
        actions.push(
          el("button", { class: "ticket-inline-action", type: "button", text: "إسناد", onClick: () => ticketAction(ticket, "reassign") }),
          el("button", { class: "ticket-inline-action danger", type: "button", text: "إغلاق", onClick: () => ticketAction(ticket, "close") }),
        );
      }
      return el("article", { class: `ticket-collection-row ${priority}` },
        el("div", { class: "ticket-collection-priority" }),
        el("div", { class: "ticket-collection-main" },
          el("div", { class: "ticket-collection-title" },
            el("strong", { text: `#${ticket.id} · ${ticket.subject || "بدون عنوان"}` }),
            el("span", { class: `status-tag ${status}`, text: ticketStatusLabels[status] || status }),
          ),
          el("small", { text: `${ticket.category_label || "دعم"} · العضو #${ticket.user_id || "—"} · ${ticket.claimed_by ? `المسؤول #${ticket.claimed_by}` : "غير مستلمة"}` }),
          el("p", { text: ticket.details || ticket.close_reason || "بدون تفاصيل إضافية" }),
        ),
        el("div", { class: "ticket-collection-meta" },
          el("span", { class: `priority-tag ${priority}`, text: ticketPriorityLabels[priority] || priority }),
          el("time", { text: formatTicketDate(ticket.closed_at || ticket.opened_at || ticket.created_at) }),
          el("div", { class: "ticket-collection-actions" }, actions),
        ),
      );
    };
    const ticketsListView = () => {
      const query = state.ticketSearch.trim().toLocaleLowerCase();
      const tickets = state.tickets.active.filter((ticket) => {
        const matchesStatus = state.ticketStatusFilter === "all" || (ticket.status || "active") === state.ticketStatusFilter;
        const haystack = `${ticket.id} ${ticket.subject || ""} ${ticket.category_label || ""} ${ticket.user_id || ""}`.toLocaleLowerCase();
        return matchesStatus && (!query || haystack.includes(query));
      });
      const list = el("div", { class: "ticket-collection-list" });
      if (!tickets.length) list.append(el("div", { class: "ticket-next-empty", text: "لا توجد تذاكر نشطة مطابقة للبحث الحالي" }));
      tickets.forEach((ticket) => list.append(ticketRow(ticket)));
      return el("div", { class: "ticket-next-content" },
        el("div", { class: "ticket-section-title-row" },
          el("div", {}, el("span", { class: "ticket-kicker", text: "ACTIVE TICKETS" }), el("h3", { text: "كل التذاكر النشطة" }), el("p", { text: "راجع الطابور الكامل ونفّذ الإسناد أو الإغلاق من دون فتح Discord." })),
          el("span", { class: "ticket-live-pill", text: `${tickets.length} معروض` }),
        ),
        el("section", { class: "ticket-next-card ticket-collection-card" },
          el("div", { class: "ticket-collection-toolbar" }, ticketSearchInput("ابحث بالرقم أو العنوان أو العضو…"), ticketStatusFilterBar()),
          list,
        ),
      );
    };
    const archiveView = () => {
      const query = state.ticketSearch.trim().toLocaleLowerCase();
      const tickets = state.tickets.archive.filter((ticket) => {
        const haystack = `${ticket.id} ${ticket.subject || ""} ${ticket.category_label || ""} ${ticket.user_id || ""} ${ticket.close_reason || ""}`.toLocaleLowerCase();
        return !query || haystack.includes(query);
      });
      const list = el("div", { class: "ticket-collection-list" });
      if (!tickets.length) list.append(el("div", { class: "ticket-next-empty", text: "لا توجد سجلات مغلقة مطابقة للبحث الحالي" }));
      tickets.forEach((ticket) => list.append(ticketRow(ticket, true)));
      return el("div", { class: "ticket-next-content" },
        el("div", { class: "ticket-section-title-row" },
          el("div", {}, el("span", { class: "ticket-kicker", text: "ARCHIVE VAULT" }), el("h3", { text: "أرشيف التذاكر" }), el("p", { text: "ارجع إلى التفاصيل والـ transcript وأعد فتح التذاكر المغلقة عند الحاجة." })),
          el("span", { class: "ticket-live-pill", text: `${tickets.length} سجل` }),
        ),
        el("section", { class: "ticket-next-card ticket-collection-card" },
          el("div", { class: "ticket-collection-toolbar" }, ticketSearchInput("ابحث في الأرشيف…")),
          list,
        ),
      );
    };
    const ratingsView = () => {
      const directRatings = state.ticketRatings || [];
      const distribution = [5, 4, 3, 2, 1].map((stars) => ({
        stars,
        count: directRatings.filter((item) => Number(item.stars ?? item.rating) === stars).length,
      }));
      const total = directRatings.length;
      const average = total
        ? directRatings.reduce((sum, item) => sum + Number(item.stars ?? item.rating ?? 0), 0) / total
        : Number(analytics.overview?.average_rating || 0) || null;
      const rows = el("div", { class: "ticket-rating-list" });
      if (!directRatings.length) rows.append(el("div", { class: "ticket-next-empty", text: "ستظهر تقييمات الأعضاء بعد إغلاق التذاكر واستلام التقييم." }));
      directRatings.forEach((rating) => rows.append(el("article", { class: "ticket-rating-item" },
        el("div", { class: "ticket-rating-stars", text: `${"★".repeat(Math.max(0, Math.min(5, Number(rating.stars || 0))))}${"☆".repeat(Math.max(0, 5 - Number(rating.stars || 0)))}` }),
        el("div", {}, el("strong", { text: `التذكرة #${rating.ticket_id}` }), el("small", { text: `${rating.subject || "بدون عنوان"} · العضو #${rating.user_id || "—"} · الموظف #${rating.staff_id || "—"}` })),
        el("time", { text: formatTicketDate(rating.created_at) }),
        rating.comment ? el("p", { text: rating.comment }) : null,
      )));
      return el("div", { class: "ticket-next-content" },
        el("div", { class: "ticket-section-title-row" },
          el("div", {}, el("span", { class: "ticket-kicker", text: "MEMBER FEEDBACK" }), el("h3", { text: "تقييمات الأعضاء" }), el("p", { text: "راقب رضا الأعضاء واربط كل تقييم بالتذكرة والموظف المسؤول." })),
          el("span", { class: "ticket-live-pill", text: `${total} تقييم` }),
        ),
        el("div", { class: "ticket-rating-summary-grid" },
          metric("متوسط التقييم", average == null ? "—" : `${average.toFixed(1)}/5`, `${total} تقييم محفوظ`, "amber"),
          metric("تقييمات 5 نجوم", distribution[0].count, total ? `${Math.round((distribution[0].count / total) * 100)}% من الإجمالي` : "لا توجد بيانات", "emerald"),
          el("section", { class: "ticket-next-card ticket-rating-distribution-card" },
            el("div", { class: "ticket-card-heading" }, el("div", {}, el("span", { class: "ticket-kicker", text: "RATING DISTRIBUTION" }), el("h3", { text: "توزيع النجوم" }))),
            el("div", { class: "ticket-rating-bars" }, distribution.map((item) => {
              const width = total ? Math.round((item.count / total) * 100) : 0;
              return el("div", { class: "ticket-rating-row" }, el("span", { text: `${item.stars} ★` }), el("i", {}, el("b", { style: `width:${width}%` })), el("small", { text: String(item.count) }));
            })),
          ),
        ),
        el("section", { class: "ticket-next-card ticket-collection-card" },
          el("div", { class: "ticket-card-heading" }, el("div", {}, el("span", { class: "ticket-kicker", text: "RATING LOG" }), el("h3", { text: "آخر التقييمات" })), el("button", { class: "ticket-inline-action", type: "button", text: "تحديث", onClick: refreshTickets })),
          rows,
        ),
      );
    };
    const panelsView = () => {
      const cards = state.ticketPanels.map((panel) => el("article", { class: "ticket-panel-tile" },
        (() => {
          const isDraft = !Number(panel.message_id);
          const panelTitle = panel.title || config.embed_title || "مركز الدعم والتذاكر";
          const panelDescription = panel.description || config.embed_description || "اختر القسم المناسب لطلبك";
          const panelColor = `#${Number(panel.color || 0x5865F2).toString(16).padStart(6, "0").slice(-6)}`;
          const preview = el("div", { class: "ticket-panel-preview-mini", style: `--panel-accent:${panelColor}` },
            el("span", { class: "ticket-kicker", text: "AIGES SUPPORT" }),
            el("strong", { text: panelTitle }),
            el("small", { text: panelDescription }),
            el("div", { class: "ticket-panel-category-list" }, (panel.categories || []).slice(0, 4).map((item) =>
              el("span", {}, ticketEmojiNode(item.emoji || "🎫"), item.label || "قسم دعم"),
            )),
          );
          const actions = [
            el("button", { class: "ticket-inline-action", type: "button", text: "تحرير", onClick: () => { state.ticketCategories = (panel.categories || []).map((item) => ({ ...item })); state.ticketTab = "builder"; renderPage(); } }),
            isDraft
              ? el("button", { class: "ticket-inline-action publish ticket-publish-button", type: "button", text: "🚀 نشر في ديسكورد", onClick: (event) => publishPanel(panel, event.currentTarget) })
              : null,
            el("button", { class: "ticket-inline-action", type: "button", text: "نسخ", onClick: () => duplicatePanel(panel) }),
            el("button", { class: "ticket-inline-action", type: "button", text: "JSON", onClick: () => exportPanel(panel) }),
            el("button", { class: "ticket-inline-action danger", type: "button", text: "حذف", onClick: () => removePanel(panel) }),
          ];
          return [
            el("div", { class: "ticket-panel-tile-top" },
              el("span", { class: `ticket-panel-status ${isDraft ? "draft" : ""}`, text: isDraft ? "○ مسودة" : "● منشورة" }),
              el("small", { text: `v${panel.version || 1} · ${isDraft ? "بدون رسالة" : `#${panel.message_id}`}` }),
            ),
            preview,
            el("div", { class: "ticket-panel-tile-meta" },
              el("span", { text: `#${window.guildChannels?.[panel.channel_id] || panel.channel_id}` }),
              el("span", { text: `${panel.mode === "buttons" ? "أزرار" : "Dropdown"} · ${(panel.categories || []).length} أقسام` }),
            ),
            el("div", { class: "ticket-tile-actions" }, actions),
          ];
        })(),
      ));
      if (!cards.length) cards.push(el("div", { class: "ticket-next-empty", text: "لم تنشر أي لوحة بعد. أنشئ أول لوحة من المحرر المرئي." }));
      return el("div", { class: "ticket-next-content" },
        el("div", { class: "ticket-section-title-row" }, el("div", {}, el("span", { class: "ticket-kicker", text: "DISCORD PANELS" }), el("h3", { text: "لوحات التذاكر" }), el("p", { text: "أدر الرسائل المنشورة واتصل بالمحرر المرئي دون مغادرة لوحة التحكم." })), el("button", { class: "ticket-add-button", type: "button", text: "+ بانل جديد", onClick: () => { state.ticketCategories = state.ticketCategories.map((item) => ({ ...item })); state.ticketTab = "builder"; renderPage(); } })),
        el("div", { class: "ticket-panels-grid" }, cards),
      );
    };
    const builderView = (sectionsOnly = false) => {
      const form = el("form", { class: "ticket-visual-builder" },
        !sectionsOnly && el("div", { class: "ticket-builder-preview" },
          el("span", { class: "ticket-kicker", text: "VISUAL BUILDER" }),
          el("h3", { text: config.embed_title || "مركز الدعم والتذاكر" }),
          el("p", { text: config.embed_description || "اختر القسم المناسب لفتح تذكرة خاصة مع فريق الدعم." }),
          el("div", { class: "ticket-builder-options" }, categories.slice(0, 6).map((item) => el("span", {}, ticketEmojiNode(item.emoji || "🎫"), item.label))),
        ),
        !sectionsOnly && el("div", { class: "ticket-builder-form-grid" },
          el("label", {}, "قناة النشر", el("select", { name: "target_channel_id", class: "studio-input" }, channelOptions("اختر قناة نصية"))),
          el("label", {}, "عنوان اللوحة", el("input", { name: "embed_title", class: "studio-input", value: config.embed_title || "مركز الدعم والتذاكر", maxlength: "256" })),
          el("label", {}, "لون Accent", el("input", { name: "embed_color", class: "studio-input ticket-color-input", type: "color", value: `#${Number(config.embed_color || 0xF4B740).toString(16).padStart(6, "0").slice(-6)}` })),
          el("label", { class: "ticket-builder-wide" }, "الوصف", el("textarea", { name: "embed_description", class: "studio-textarea", rows: "2", maxlength: "4096", text: config.embed_description || "" })),
          el("label", { class: "ticket-builder-wide" }, "التذييل", el("input", { name: "footer_text", class: "studio-input", value: config.footer_text || "" })),
        ),
        el("div", { class: "ticket-builder-section-head" }, el("div", {}, el("span", { class: "ticket-kicker", text: "SECTION BUILDER" }), el("h3", { text: "أقسام البانل" }), el("small", { text: "اضبط emoji السيرفر، الفئة الأب، رتب الدعم ونموذج الفتح لكل قسم." })), el("button", { class: "ticket-inline-action", type: "button", text: "+ إضافة قسم", onClick: () => { if (categories.length >= 25) return toast("الحد الأقصى 25 قسماً"); categories.push({ key: `support_${Date.now()}`, label: "قسم دعم جديد", description: "", emoji: "🎫", support_role_ids: [], senior_role_ids: [], intake_fields: [] }); renderPage(); } })),
        ticketCategoryEditor(),
        el("div", { class: "ticket-builder-footer" },
          el("button", { class: "ticket-add-button", type: "submit", text: sectionsOnly ? "حفظ الأقسام" : "نشر البانل في Discord" }),
          !sectionsOnly && el("span", { class: "ticket-builder-note", text: "سيبقى المحرك الحالي والصلاحيات والقنوات كما هي." }),
        ),
      );
      form.onsubmit = (event) => { event.preventDefault(); sectionsOnly ? saveSections() : deployPanel(form); };
      return el("div", { class: "ticket-next-content" },
        el("div", { class: "ticket-section-title-row" }, el("div", {}, el("span", { class: "ticket-kicker", text: sectionsOnly ? "SECTION BUILDER" : "PANEL EDITOR" }), el("h3", { text: sectionsOnly ? "باني الأقسام" : "المحرر المرئي" })), state.ticketTab === "builder" && el("button", { class: "ticket-inline-action", type: "button", text: "إلغاء", onClick: () => { state.ticketTab = "panels"; renderPage(); } })),
        form,
      );
    };
    const settingsView = () => {
      const current = state.ticketSettings || config;
      const settingsForm = el("form", { class: "ticket-settings-layout" },
        el("section", { class: "ticket-next-card ticket-settings-card" },
          el("div", { class: "ticket-card-heading" }, el("div", {}, el("span", { class: "ticket-kicker", text: "GENERAL SETTINGS" }), el("h3", { text: "الإعدادات العامة" })), el("span", { class: "ticket-card-icon", text: "⚙" })),
          el("div", { class: "ticket-settings-grid" },
            el("label", {}, "الفئة المغلقة", el("select", { name: "closed_category_id", class: "studio-input" }, channelOptions("بدون نقل تلقائي", true))),
            el("label", {}, "قناة سجل التذاكر", el("select", { name: "log_channel_id", class: "studio-input" }, channelOptions("بدون قناة سجل"))),
            el("label", {}, "قناة التقييمات", el("select", { name: "evaluation_channel_id", class: "studio-input" }, channelOptions("بدون قناة تقييم"))),
            el("label", {}, "مهلة الإغلاق التلقائي (دقائق)", el("input", { name: "auto_close_minutes", class: "studio-input", type: "number", min: "0", max: "10080", value: current.auto_close_minutes || 0 })),
            el("label", {}, "حد التذاكر للعضو", el("input", { name: "open_limit", class: "studio-input", type: "number", min: "1", max: "20", value: current.open_limit || 1 })),
            el("label", {}, "نمط لوحة Discord", el("select", { name: "panel_mode", class: "studio-input" }, el("option", { value: "dropdown" }, "Dropdown"), el("option", { value: "buttons" }, "Buttons"))),
            el("label", { class: "ticket-builder-wide" }, "النص الإرشادي للمنتقي", el("input", { name: "select_placeholder", class: "studio-input", maxlength: "200", value: current.select_placeholder || "اختر القسم المناسب لطلبك" })),
          ),
          el("div", { class: "ticket-toggle-list" },
            el("label", {}, el("input", { name: "allow_user_close", type: "checkbox", checked: Boolean(current.allow_user_close) }), "السماح للعضو بإغلاق تذكرته"),
            el("label", {}, el("input", { name: "send_transcript_dm", type: "checkbox", checked: current.send_transcript_dm !== false }), "حفظ وإرسال transcript عند الإغلاق"),
          ),
        ),
        el("section", { class: "ticket-next-card ticket-blacklist-card" },
          el("div", { class: "ticket-card-heading" }, el("div", {}, el("span", { class: "ticket-kicker", text: "ACCESS CONTROL" }), el("h3", { text: "Blacklist" })), el("span", { class: "ticket-card-icon rose", text: "⊘" })),
          el("p", { class: "ticket-muted-copy", text: "امنع أعضاء محددين من فتح تذاكر جديدة دون التأثير على التذاكر الموجودة." }),
          el("form", { class: "ticket-blacklist-form" },
            el("input", { name: "user_id", class: "studio-input", placeholder: "Discord User ID", inputmode: "numeric", required: true }),
            el("input", { name: "duration_days", class: "studio-input", type: "number", min: "1", placeholder: "أيام (اختياري)" }),
            el("input", { name: "reason", class: "studio-input", placeholder: "سبب الحظر" }),
            el("button", { class: "ticket-inline-action danger", type: "submit", text: "حظر العضو" }),
          ),
          el("div", { class: "ticket-blacklist-list" }, state.ticketBlacklist.length ? state.ticketBlacklist.map((entry) => el("div", { class: "ticket-blacklist-row" }, el("span", {}, el("strong", { text: `#${entry.user_id}` }), el("small", { text: entry.reason || "بدون سبب" })), el("button", { class: "ticket-inline-action danger", type: "button", text: "إزالة", onClick: () => removeBlacklist(entry) }))) : el("div", { class: "ticket-next-empty", text: "القائمة السوداء فارغة" })),
        ),
        el("button", { class: "ticket-add-button ticket-settings-save", type: "submit", text: "حفظ الإعدادات" }),
      );
      settingsForm.elements.closed_category_id.value = current.closed_category_id || "";
      settingsForm.elements.log_channel_id.value = current.log_channel_id || "";
      settingsForm.elements.evaluation_channel_id.value = current.evaluation_channel_id || "";
      settingsForm.elements.panel_mode.value = current.panel_mode || "dropdown";
      settingsForm.onsubmit = (event) => {
        event.preventDefault();
        if (event.submitter?.closest(".ticket-blacklist-form")) return;
        saveControlSettings(settingsForm);
      };
      settingsForm.querySelector(".ticket-blacklist-form").onsubmit = (event) => { event.preventDefault(); addBlacklist(event.currentTarget); };
      return el("div", { class: "ticket-next-content" }, el("div", { class: "ticket-section-title-row" }, el("div", {}, el("span", { class: "ticket-kicker", text: "CLOSE & ARCHIVE" }), el("h3", { text: "الإعدادات العامة والسلوك" }), el("p", { text: "تحكم في النقل، الأرشفة، التقييم وقنوات السجل." }))), settingsForm);
    };
     const permissionsView = () => {
       const permissionDefaults = state.ticketPermissions && Object.keys(state.ticketPermissions).length
         ? state.ticketPermissions
         : (config.permissions_json || config.permissions || {});
      const permissionRows = [
        ["claim", "استلام التذكرة"],
        ["close", "إغلاق وأرشفة"],
        ["rename", "إعادة تسمية"],
        ["priority", "تغيير الأولوية"],
        ["transfer", "تحويل القسم"],
        ["add_member", "إضافة عضو"],
        ["remove_member", "إزالة عضو"],
        ["private_ticket", "تذكرة خاصة"],
        ["summon", "استدعاء عضو"],
        ["tag", "إدارة الوسوم"],
        ["note", "ملاحظة داخلية"],
        ["reopen", "إعادة فتح"],
      ];
      const matrix = el("div", { class: "ticket-permission-matrix" });
      const header = el("div", { class: "ticket-permission-row head" });
      header.append(el("strong", { text: "السلوك" }));
      roles.slice(0, 8).forEach((role) => header.append(el("span", { text: `@${role.name}` })));
      matrix.append(header);
      permissionRows.forEach(([key, label]) => {
        const row = el("div", { class: "ticket-permission-row" });
        row.append(el("strong", { text: label }));
        roles.slice(0, 8).forEach((role) => {
           const input = el("input", {
            type: "checkbox",
             class: "perm-checkbox",
            value: String(role.id),
            "data-permission-key": key,
             "data-permission-action": key,
             "data-role-id": String(role.id),
            checked: (permissionDefaults[key] || []).map(String).includes(String(role.id)),
          });
           const labelNode = el("label", {}, input, el("span", { text: "●" }));
           const initiallyChecked = Boolean(input.checked);
           labelNode.classList.toggle("is-checked", initiallyChecked);
           input.classList.toggle("checked", initiallyChecked);
           input.classList.toggle("is-checked", initiallyChecked);
           input.addEventListener("change", () => {
             labelNode.classList.toggle("is-checked", input.checked);
             input.classList.toggle("checked", input.checked);
             input.classList.toggle("is-checked", input.checked);
           });
           row.append(labelNode);
        });
        matrix.append(row);
      });
       const save = el("button", {
         class: "ticket-add-button perm-save-button",
        type: "button",
        text: "حفظ مصفوفة الصلاحيات",
         onClick: async (event) => {
          const permissions = {};
          matrix.querySelectorAll("[data-permission-key]").forEach((input) => {
            if (input.checked) (permissions[input.dataset.permissionKey] ||= []).push(input.value);
          });
           const button = event.currentTarget;
           button.disabled = true;
           button.replaceChildren(el("span", { class: "spinner" }), document.createTextNode(" جارٍ الحفظ…"));
           try {
             const response = await writeApi(`api/guilds/${state.guild.id}/tickets/permissions`, { permissions });
             const data = await readJson(response, {});
             if (!response.ok) {
               toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ الصلاحيات");
               return;
             }
             state.ticketPermissions = data.permissions || permissions;
             await loadAndHydratePermissions(state.guild.id);
             toast("✅ تم حفظ مصفوفة الصلاحيات وتثبيتها بنجاح!", "success", 2600);
           } catch (error) {
             if (error.message !== "unauth") toast("تعذر الاتصال بالخادم");
           } finally {
             button.disabled = false;
             button.textContent = "حفظ مصفوفة الصلاحيات";
           }
        },
      });
      return el("div", { class: "ticket-next-content" },
        el("div", { class: "ticket-section-title-row" },
          el("div", {},
            el("span", { class: "ticket-kicker", text: "PERMISSIONS" }),
            el("h3", { text: "الصلاحيات وسلوك الإغلاق" }),
            el("p", { text: "المصفوفة تحفظ الرتب المختارة وتبقى متوافقة مع فحوصات محرك التذاكر." }),
          ),
        ),
         el("section", { class: "ticket-next-card ticket-permissions-card" },
           el("div", { class: "table-responsive-wrapper" }, matrix),
          el("div", { class: "ticket-permissions-actions" }, save),
        ),
      );
    };
    function currentPermissions(value) {
      return value && typeof value === "object" ? value : {};
    }
    let body;
    if (state.ticketTab === "panels") body = panelsView();
    else if (state.ticketTab === "tickets") body = ticketsListView();
    else if (state.ticketTab === "archive") body = archiveView();
    else if (state.ticketTab === "ratings") body = ratingsView();
    else if (state.ticketTab === "builder") body = builderView(false);
    else if (state.ticketTab === "sections") body = builderView(true);
    else if (state.ticketTab === "settings") body = settingsView();
    else if (state.ticketTab === "permissions") body = permissionsView();
    else body = overviewView();
    const tabs = el("nav", { class: "ticket-next-tabs", "aria-label": "وحدات مركز التذاكر" },
      tab("overview", "نظرة عامة", "◈"), tab("panels", "البانلات", "▦"), tab("tickets", "التذاكر", "▤"), tab("archive", "الأرشيف", "◫"), tab("ratings", "التقييمات", "★"), tab("settings", "الإعدادات", "⚙"), tab("builder", "محرر البانل", "✦"), tab("sections", "باني الأقسام", "☷"), tab("permissions", "الصلاحيات", "⌘"),
    );
    return el("section", { id: "view-tickets", class: "tickets-view tickets-nextgen" },
      el("header", { class: "ticket-next-hero" },
        el("div", {}, el("span", { class: "ticket-kicker amber", text: "AIGES / TICKET CRM" }), el("h2", { text: "مركز التذاكر" }), el("p", { text: "إدارة الدعم، اللوحات، الأداء، والصلاحيات من مساحة واحدة متصلة بمحرك Discord." })),
        el("div", { class: "ticket-next-hero-actions" }, el("span", { class: "ticket-live-pill", text: "● LIVE DATA" }), el("button", { class: "ticket-refresh-button", type: "button", text: "↻ تحديث", onClick: refreshTickets })),
      ),
      tabs,
      body,
    );
  }

  function commandsView() {
    const studio = state.commandStudio || { commands: [], roles: [], channels: [] };
    const prefixInput = el("input", {
      class: "prefix-input",
      value: state.draft?.prefix || "!",
      maxlength: "5",
      "aria-label": "بادئة الأوامر",
    });
    const prefixFeedback = el("span", { class: "prefix-feedback", text: "يؤثر فوراً على أوامر السيرفر" });
    const prefixForm = el("form", { class: "prefix-pill" },
      el("div", { class: "prefix-mark", text: "⌁" }),
      el("div", { class: "prefix-copy" },
        el("span", { class: "eyebrow", text: "DYNAMIC PREFIX" }),
        el("strong", { text: "بادئة الأوامر" }),
        prefixFeedback,
      ),
      prefixInput,
      el("button", { class: "btn prefix-save", type: "submit", text: "تطبيق" }),
    );
    prefixForm.onsubmit = (event) => {
      event.preventDefault();
      saveCommandPrefix(prefixInput, prefixFeedback);
    };
    const prefixExamples = el("div", { class: "prefix-examples" });
    const renderPrefixExamples = () => {
      const prefix = prefixInput.value.trim() || "!";
      prefixExamples.replaceChildren(
        el("span", { class: "eyebrow", text: "LIVE EXAMPLES" }),
        el("code", { text: `${prefix}help` }),
        el("code", { text: `${prefix}ticket status` }),
        el("code", { text: `${prefix}rules` }),
      );
    };
    prefixInput.oninput = renderPrefixExamples;
    renderPrefixExamples();
    const commandTabs = el("nav", { class: "command-tabs pc3-command-tabs", "aria-label": "أقسام مركز الأوامر" });
    const tabSpecs = [
      ["commands", "الأوامر", "command-panel"],
      ["policy", "الصلاحيات والتسجيل", "policy-panel"],
      ["responders", "الردود التلقائية", "auto-responder-panel"],
      ["audit", "سجل النشاط", "command-audit-panel"],
    ];
    if (!tabSpecs.some(([key]) => key === state.commandTab)) state.commandTab = "commands";
    const selectCommandTab = (key) => {
      state.commandTab = key;
      commandTabs.querySelectorAll("[data-command-tab]").forEach(item => {
        const active = item.dataset.commandTab === key;
        item.classList.toggle("active", active);
        item.setAttribute("aria-pressed", String(active));
        item.setAttribute("aria-selected", String(active));
      });
      const root = commandTabs.closest("#view-commands");
      root?.querySelectorAll("[data-command-panel]").forEach(panel => { panel.hidden = panel.dataset.commandPanel !== key; });
    };
    tabSpecs.forEach(([key, label, target]) => commandTabs.append(el("button", {
      class: `command-tab ${state.commandTab === key ? "active" : ""}`,
      type: "button", "data-command-tab": key, "aria-controls": target,
      "aria-pressed": String(state.commandTab === key), "aria-selected": String(state.commandTab === key),
      text: label, onClick: () => selectCommandTab(key),
    })));
    const commandMetrics = el("div", { class: "command-metrics" },
      el("article", { class: "command-metric accent-blue" }, el("small", { text: "إجمالي الأوامر" }), el("strong", { text: String(studio.commands.length) }), el("span", { text: "مسجلة في البوت" })),
      el("article", { class: "command-metric accent-green" }, el("small", { text: "متاحة الآن" }), el("strong", { text: String(studio.commands.filter((command) => command.enabled !== false).length) }), el("span", { text: "أمر مفعّل" })),
      el("article", { class: "command-metric accent-amber" }, el("small", { text: "تحتاج مراجعة" }), el("strong", { text: String(studio.commands.filter((command) => commandPermissionWarnings(command).length).length) }), el("span", { text: "تحذير صلاحيات" })),
      el("article", { class: "command-metric accent-purple" }, el("small", { text: "ردود تلقائية" }), el("strong", { text: String(state.autoResponses.filter((rule) => rule.enabled !== false).length) }), el("span", { text: "قاعدة مفعّلة" })),
    );
    const search = el("input", {
      class: "studio-search",
      type: "search",
      placeholder: "ابحث عن أمر أو Cog…",
      value: state.commandSearch,
      "aria-label": "بحث في الأوامر",
    });
    search.oninput = () => {
      state.commandSearch = search.value;
      const rows = $("#command-rows");
      if (rows) rows.replaceWith(commandRows());
    };
    const cogChoices = [...new Set(studio.commands.map((command) => command.cog || "Commands"))].sort();
    const filterSelect = (label, value, options, key) => {
      const select = el("select", { class: "studio-input command-filter", "aria-label": label },
        options.map(([optionValue, optionLabel]) => el("option", { value: optionValue, text: optionLabel })),
      );
      select.value = value;
      select.onchange = () => {
        state[key] = select.value;
        renderPage();
      };
      return select;
    };
    const filterBar = el("div", { class: "command-filter-bar" },
      filterSelect("تصفية حسب Cog", state.commandCogFilter, [["all", "كل الـ Cogs"], ...cogChoices.map((cog) => [cog, cog])], "commandCogFilter"),
      filterSelect("تصفية حسب الحالة", state.commandStatusFilter, [["all", "كل الحالات"], ["enabled", "مفعّلة"], ["disabled", "معطّلة"], ["warning", "تحذير صلاحيات"]], "commandStatusFilter"),
      filterSelect("تصفية حسب الرتبة", state.commandRoleFilter, [["all", "كل الرتب"], ...(studio.roles || []).map((role) => [String(role.id), `@${role.name}`])], "commandRoleFilter"),
    );
    const quickFilters = el("div", { class: "command-quick-filters" },
      [["all", "الكل"], ["enabled", "مفعل"], ["disabled", "معطل"]].map(([value, label]) => el("button", {
        class: `command-quick-filter${state.commandStatusFilter === value ? " active" : ""}`,
        type: "button",
        text: label,
        onClick: () => {
          state.commandStatusFilter = value;
          renderPage();
        },
      })),
    );
    const bulkBar = el("div", { class: "command-bulk-bar" },
      el("label", { class: "bulk-select-all" },
        el("input", { type: "checkbox", checked: commandListForWorkspace().length > 0 && commandListForWorkspace().every((command) => state.selectedCommandIds.includes(String(command.command_name))), onChange: (event) => {
          const ids = commandListForWorkspace().map((command) => String(command.command_name));
          state.selectedCommandIds = event.target.checked ? [...new Set([...state.selectedCommandIds, ...ids])] : state.selectedCommandIds.filter((id) => !ids.includes(id));
          renderPage();
        } }),
        el("span", { text: `${state.selectedCommandIds.length} محدد` }),
      ),
      el("button", { class: "btn ghost", type: "button", disabled: !state.selectedCommandIds.length, text: "تفعيل المحدد", onClick: () => bulkUpdateCommands(true) }),
      el("button", { class: "btn ghost danger-outline", type: "button", disabled: !state.selectedCommandIds.length, text: "تعطيل المحدد", onClick: () => bulkUpdateCommands(false) }),
    );
    const commandPanel = card("قائمة الأوامر",
      el("div", { class: "command-panel" },
        el("div", { class: "commands-list-toolbar" }, search, quickFilters),
        filterBar,
        bulkBar,
        commandRows(),
      ),
    );
    commandPanel.id = "command-panel";
    const responderRoles = state.autoResponderMeta?.roles || studio.roles || [];
    const responderEmojis = state.autoResponderMeta?.emojis || [];
    const responderMembers = state.autoResponderMeta?.members || state.meta?.members || [];
    const targetUserId = el("input", { name: "target_user_id", type: "hidden" });
    const memberSearch = el("input", {
      class: "studio-input member-picker-search",
      type: "search",
      placeholder: "ابحث باسم العضو…",
      autocomplete: "off",
      "aria-label": "البحث عن عضو",
    });
    const memberOptions = el("div", { class: "member-picker-options" });
    const memberPicker = el(
      "div",
      { class: "member-picker" },
      memberSearch,
      memberOptions,
      targetUserId,
    );
    const renderMemberOptions = (query = "") => {
      const normalized = query.trim().toLocaleLowerCase();
      const filtered = responderMembers
        .filter((member) => !normalized || String(member.name || "").toLocaleLowerCase().includes(normalized))
        .slice(0, 100);
      memberOptions.replaceChildren(
        ...(filtered.length
          ? filtered.map((member) => el(
              "button",
              {
                type: "button",
                class: `member-picker-option${String(targetUserId.value) === String(member.id) ? " active" : ""}`,
                "data-member-id": member.id,
                onClick: () => {
                  targetUserId.value = String(member.id);
                  memberSearch.value = member.name;
                  memberOptions.querySelectorAll("[data-member-id]").forEach((item) => item.classList.remove("active"));
                  memberOptions.querySelector(`[data-member-id="${member.id}"]`)?.classList.add("active");
                  pulse();
                },
              },
              el("img", { src: member.avatar || "", alt: "", loading: "lazy" }),
              el("span", { text: member.name }),
            ))
          : [el("small", { class: "hint", text: "لا يوجد عضو مطابق" })]),
      );
    };
    memberSearch.oninput = () => renderMemberOptions(memberSearch.value);
    const setAutoMember = (memberId = "") => {
      targetUserId.value = String(memberId || "");
      const selected = responderMembers.find((member) => String(member.id) === String(memberId));
      memberSearch.value = selected?.name || "";
      renderMemberOptions(memberSearch.value);
    };
    renderMemberOptions();
    const targetScope = el(
      "div",
      { class: "auto-target-panel" },
      el("label", { text: "نطاق الاستهداف (Target Scope)" }),
      el(
        "select",
        { name: "target_type", class: "studio-input" },
        el("option", { value: "everyone" }, "الجميع (Everyone)"),
        el("option", { value: "role" }, "رتبة مخصصة (By Role)"),
        el("option", { value: "user" }, "عضو محدد (Specific Member)"),
      ),
      el(
        "label",
        { class: "auto-role-target", hidden: true },
        "الرتبة المستهدفة",
        el(
          "select",
          { name: "target_role_id", class: "studio-input" },
          el("option", { value: "" }, "اختر رتبة"),
          responderRoles.map((role) => el("option", { value: role.id }, `@${role.name}`)),
        ),
      ),
      el(
        "label",
        { class: "auto-user-target", hidden: true },
        "العضو المستهدف",
        memberPicker,
      ),
    );
    const reactionInput = el("input", { name: "reaction_emoji", type: "hidden" });
    const reactionManualInput = el("input", {
      class: "studio-input reaction-manual-input",
      maxlength: "100",
      placeholder: "أو اكتب إيموجي Unicode مثل 👍",
    });
    const reactionPreview = el("span", { class: "reaction-preview-empty", text: "لم يتم الاختيار" });
    const emojiGrid = el("div", { class: "emoji-picker-grid" });
    const emojiSearch = el("input", {
      class: "studio-input emoji-picker-search",
      type: "search",
      placeholder: "ابحث باسم الإيموجي…",
      autocomplete: "off",
      "aria-label": "البحث عن إيموجي",
    });
    const emojiPopover = el(
      "div",
      { class: "emoji-picker-popover", hidden: true },
      emojiSearch,
      emojiGrid,
    );
    const emojiToggle = el("button", {
      class: "emoji-picker-toggle",
      type: "button",
      "aria-expanded": "false",
      text: "😀 اختيار إيموجي التفاعل (انقر لفتح القائمة) ▼",
      onClick: () => {
        const open = emojiPopover.hasAttribute("hidden");
        emojiPopover.toggleAttribute("hidden", !open);
        emojiToggle.setAttribute("aria-expanded", String(open));
        if (open) emojiSearch.focus();
      },
    });
    const reactionPreviewPill = el("div", { class: "reaction-preview-pill", hidden: true }, reactionPreview);
    const setAutoReaction = (value = "", emoji = null) => {
      const normalized = String(value || "").trim();
      reactionInput.value = normalized;
      reactionManualInput.value = normalized.startsWith("<") ? "" : normalized;
      reactionPreviewPill.toggleAttribute("hidden", !normalized);
      reactionPreview.replaceChildren();
      if (!normalized) {
        reactionPreview.textContent = "لم يتم الاختيار";
      } else if (emoji?.url) {
        reactionPreview.append(
          el("img", { src: emoji.url, alt: emoji.name || "" }),
          el("span", { text: emoji.name || normalized }),
        );
      } else {
        reactionPreview.textContent = normalized;
      }
      if (normalized) {
        const clear = el("button", {
          class: "reaction-preview-clear",
          type: "button",
          title: "مسح الإيموجي",
          text: "✕",
          onClick: (event) => {
            event.stopPropagation();
            setAutoReaction("");
          },
        });
        reactionPreviewPill.append(clear);
      }
      emojiGrid.querySelectorAll("[data-reaction-chip]").forEach((chip) => {
        chip.classList.toggle("active", chip.dataset.reactionChip === normalized);
      });
    };
    const renderEmojiGrid = (query = "") => {
      const normalized = query.trim().toLocaleLowerCase();
      const filtered = responderEmojis.filter((emoji) => !normalized || String(emoji.name || "").toLocaleLowerCase().includes(normalized));
      emojiGrid.replaceChildren(
        ...(filtered.length
          ? filtered.map((emoji) => {
              const token = emoji.token || `<${emoji.animated ? "a" : ""}:${emoji.name}:${emoji.id}>`;
              return el("button", {
                class: "emoji-picker-chip",
                type: "button",
                "data-reaction-chip": token,
                title: emoji.name,
                onClick: () => {
                  setAutoReaction(token, emoji);
                  emojiPopover.setAttribute("hidden", "");
                  emojiToggle.setAttribute("aria-expanded", "false");
                  if (navigator.vibrate) navigator.vibrate(10);
                },
              }, el("img", { src: emoji.url, alt: emoji.name }), el("span", { text: emoji.name }));
            })
          : [el("small", { class: "hint", text: "لا يوجد إيموجي مطابق" })]),
      );
    };
    emojiSearch.oninput = () => renderEmojiGrid(emojiSearch.value);
    reactionManualInput.oninput = () => setAutoReaction(reactionManualInput.value);
    renderEmojiGrid();
    const reactionPicker = el(
      "div",
      { class: "auto-reaction-panel" },
      el("label", { text: "إيموجي التفاعل (Reaction Emoji)" }),
      el("div", { class: "reaction-picker-toolbar" }, emojiToggle, reactionPreviewPill),
      emojiPopover,
      reactionManualInput,
      reactionInput,
    );
    const form = el("form", { id: "auto-responder-form", class: "auto-form" },
      el("div", { class: "auto-form-heading" },
        el("div", { class: "eyebrow", text: "TRIGGER ENGINE" }),
        el("h3", { id: "auto-form-title", text: "إنشاء رد تلقائي" }),
        el("p", { text: "حوّل الكلمات المتكررة إلى ردود ذكية قابلة للتخصيص." }),
      ),
      el("label", { text: "المشغل" }),
      el("input", { name: "trigger", class: "studio-input", maxlength: "500", placeholder: "مثال: مرحباً أو ^help$" }),
      el("label", { text: "نوع المطابقة" }),
      el("div", { class: "match-badges" },
        ["exact", "contains", "regex"].map((type, index) => {
          const labels = { exact: "مطابقة تامة", contains: "يحتوي على الكلمة", regex: "تعبير نمطي Regex" };
          const button = el("button", {
            class: `match-badge${index === 0 ? " active" : ""}`,
            type: "button",
            "data-match-type": type,
            text: labels[type],
          });
          button.onclick = () => {
            form.querySelectorAll("[data-match-type]").forEach((item) => item.classList.remove("active"));
            button.classList.add("active");
            pulse();
          };
          return button;
        }),
      ),
      el("label", { text: "نص الرد" }),
      el("textarea", { name: "response", class: "studio-textarea", maxlength: "8000", rows: "6", placeholder: "اكتب الرد هنا… (حتى 8000 حرف)" }),
      el("small", { class: "hint auto-response-count", text: "0 / 8000 حرف · سيتم تقسيم الرد تلقائياً إلى رسائل" }),
      el("div", { class: "variable-strip" },
        el("span", { text: "إدراج سريع:" }),
        ["{user}", "{channel}", "{server}", "{random:نعم|لا}"].map((variable) => {
          const chip = el("button", { class: "variable-chip", type: "button", text: variable });
          chip.onclick = () => insertVariable(form.elements.response, variable);
          return chip;
        }),
      ),
      el("div", { class: "auto-form-grid" },
        el("label", {}, "التبريد",
          el("input", { name: "cooldown_seconds", type: "range", min: "0", max: "60", step: "1", value: "5" }),
          el("output", { class: "range-output", text: "5s" }),
        ),
        el("label", {}, "نطاق القناة",
          el("select", { name: "channel_id", class: "studio-input" },
            el("option", { value: "" }, "كل القنوات"),
            (studio.channels || []).map((channel) => el("option", { value: channel.id }, `#${channel.name}`)),
          ),
        ),
      ),
      targetScope,
      reactionPicker,
      el("div", { class: "auto-form-actions" },
        el("button", { class: "btn primary", type: "submit", text: "حفظ القاعدة" }),
        el("button", { class: "btn ghost", type: "button", text: "مسح", onClick: () => setRuleForm() }),
      ),
    );
    const autoPreview = el("section", { class: "auto-live-preview" },
      el("div", { class: "section-heading compact" }, el("div", {}, el("div", { class: "eyebrow", text: "LIVE PREVIEW" }), el("h3", { text: "معاينة الرد" }))),
      el("div", { class: "auto-preview-message", text: "اكتب المشغل والرد لرؤية المعاينة هنا." }),
      el("button", { class: "btn ghost auto-test-button", type: "button", text: "اختبار محلي", onClick: () => {
        const trigger = form.elements.trigger.value.trim() || "المشغل";
        const response = form.elements.response.value.trim() || "لا يوجد رد بعد";
        toast(`اختبار «${trigger}»: ${response.slice(0, 90)}`, "info", 3200);
      } }),
    );
    form.append(autoPreview);
    const updateAutoPreview = () => {
      const trigger = form.elements.trigger.value.trim() || "المشغل";
      const response = form.elements.response.value.trim() || "اكتب نص الرد هنا…";
      const responseCount = form.querySelector(".auto-response-count");
      if (responseCount) responseCount.textContent = form.elements.response.value.length.toLocaleString("ar") + " / 8000 حرف · سيتم تقسيم الرد تلقائياً إلى رسائل";
      autoPreview.querySelector(".auto-preview-message").replaceChildren(
        el("span", { class: "preview-trigger", text: trigger }),
        el("span", { text: response }),
      );
    };
    form.elements.trigger.oninput = updateAutoPreview;
    form.elements.response.oninput = updateAutoPreview;
    form._setAutoMember = setAutoMember;
    form._setAutoReaction = setAutoReaction;
    form.elements.target_type.onchange = () => updateAutoTargetFields(form);
    updateAutoTargetFields(form);
    updateAutoPreview();
    form.elements.cooldown_seconds.oninput = () => {
      form.querySelector(".range-output").textContent = `${form.elements.cooldown_seconds.value}s`;
    };
    form.onsubmit = (event) => {
      event.preventDefault();
      saveAutoResponder(form);
    };
    const cards = el("div", { class: "trigger-grid" });
    if (!state.autoResponses.length) {
      cards.append(el("div", { class: "empty studio-empty", text: "لا توجد قواعد رد تلقائي بعد" }));
    } else {
      state.autoResponses.forEach((rule) => {
        const cardNode = el("article", { class: "trigger-card" },
          el("div", { class: "trigger-card-top" },
            el("span", { class: "trigger-type", text: rule.match_type }),
            el("span", { class: "trigger-state " + (rule.enabled === false ? "is-disabled" : "is-enabled"), text: rule.enabled === false ? "معطّلة" : "مفعّلة" }),
            el("span", { class: "trigger-count", text: `${rule.execution_count || 0} تنفيذ` }),
          ),
          el("h4", { text: rule.trigger }),
          el("p", { text: rule.response.length > 280 ? rule.response.slice(0, 280) + "…" : rule.response }),
          el("small", { text: `${rule.channel_id ? "قناة محددة" : "كل القنوات"} · تبريد ${rule.cooldown_seconds}s` }),
          ...(Array.isArray(rule.conflicts) && rule.conflicts.length ? [
            el("small", {
              class: "trigger-conflict",
              text: "⚠️ تعارض مع اختصار: " + rule.conflicts.map((item) => item.trigger).join("، "),
              title: "الاختصار له أولوية التنفيذ على الرد التلقائي عند تطابق الرسالة.",
            }),
          ] : []),
          el("div", { class: "trigger-actions" },
            el("button", { class: "icon-action", type: "button", title: "نسخ المشغل", text: "⧉", onClick: () => navigator.clipboard?.writeText(rule.trigger).then(() => toast("تم نسخ المشغل", "success", 1600)) }),
            el("button", { class: "icon-action", type: "button", title: rule.enabled === false ? "تفعيل القاعدة" : "تعطيل القاعدة", text: rule.enabled === false ? "▶" : "⏸", onClick: () => toggleAutoResponder(rule) }),
            el("button", { class: "icon-action", type: "button", title: "تعديل", text: "✎", onClick: () => setRuleForm(rule) }),
            el("button", { class: "icon-action danger", type: "button", title: "حذف", text: "⌫", onClick: () => deleteAutoResponder(rule) }),
          ),
        );
        cards.append(cardNode);
      });
    }
    const policyPanel = card("Policy Matrix / مصفوفة الوصول", el("div", { class: "policy-panel-body" },
      el("p", { class: "hint", text: "عرض سريع لعلاقة الأوامر بالرتب المسموحة. افتح أي أمر لتعديل السياسة من التفاصيل." }),
      commandRegistrationPanel(),
      commandPolicyMatrix(),
    ));
    policyPanel.id = "policy-panel";
    const auditEntries = [
      ...(state.incidents || []).map((item) => ({
        title: item.action_type || item.action || item.type || "حدث أمني",
        detail: item.culprit_name || item.reason || item.mitigation_taken || "سجل وارد من محرك الحماية",
        at: item.timestamp,
      })),
      ...(studio.commands || []).filter((command) => command.last_used_at).map((command) => ({
        title: `/${command.command_name}`,
        detail: `آخر استخدام · ${command.cog || "Commands"}`,
        at: command.last_used_at,
      })),
    ].sort((a, b) => new Date(b.at || 0) - new Date(a.at || 0)).slice(0, 8);
    const auditPanel = card("Activity / سجل النشاط والتدقيق", el("div", { class: "command-audit-panel-body" },
      auditEntries.length
        ? auditEntries.map((entry, index) => el("div", { class: "audit-row" },
            el("span", { class: "audit-marker" }),
            el("div", {}, el("strong", { text: entry.title }), el("small", { text: `${entry.detail} · ${entry.at ? new Date(entry.at).toLocaleString("ar") : "وقت غير متاح" }` })),
          ))
        : [el("div", { class: "empty studio-empty", text: "لا توجد أحداث تدقيق مقدمة من الخادم بعد" })],
    ));
    auditPanel.id = "command-audit-panel";
    const autoCard = card("Visual Auto-Responder Studio", form);
    autoCard.id = "auto-responder-panel";
    const panel = (key, ...children) => el("div", {
      class: "pc3-command-panel", "data-command-panel": key, hidden: state.commandTab !== key,
    }, ...children);
    return el("section", { id: "view-commands", class: "commands-view" },
      el("div", { class: "studio-hero commands-hero" },
        el("div", { class: "eyebrow", text: `${state.guild.name} / COMMANDS` }),
        el("h2", { text: "مركز الأوامر" }),
        el("p", { text: "تحكم بالأوامر والاختصارات والصلاحيات والردود من مساحات منفصلة." }),
      ),
      commandMetrics,
      commandTabs,
      panel("commands", prefixForm, prefixExamples, commandPanel),
      panel("policy", policyPanel),
      panel("responders", autoCard,
        el("section", { class: "active-trigger-section" },
          el("div", { class: "section-heading" },
            el("div", {}, el("div", { class: "eyebrow", text: "LIVE REGISTRY" }), el("h3", { text: "قواعد الرد التلقائي" })),
            el("span", { class: "live-dot", text: `${state.autoResponses.filter((rule) => rule.enabled !== false).length} مفعّل · ${state.autoResponses.filter((rule) => rule.enabled === false).length} معطّل` }),
          ), cards,
        ),
      ),
      panel("audit", auditPanel),
    );
  }
  function overviewMetric(label, value, hint, tone, view) {
    return el(
      "button",
      {
        class: `overview-metric metric-${tone}`,
        type: "button",
        onClick: () => navigateView(view),
      },
      el("span", { class: "metric-label", text: label }),
      el("strong", { text: String(value) }),
      el("small", { text: hint }),
    );
  }
  function dashboardBentoCard({
    eyebrow,
    title,
    description,
    value,
    valueLabel,
    icon,
    tone,
    view,
    span = 6,
    action = "فتح القسم",
  }) {
    return el(
      "article",
      { class: `dashboard-bento-card bento-span-${span} bento-tone-${tone}` },
      el(
        "div",
        { class: "dashboard-bento-head" },
        el("span", { class: "dashboard-bento-icon", text: icon, "aria-hidden": "true" }),
        el(
          "div",
          {},
          el("span", { class: "dashboard-bento-eyebrow", text: eyebrow }),
          el("h3", { text: title }),
        ),
      ),
      el("p", { class: "dashboard-bento-description", text: description }),
      el(
        "div",
        { class: "dashboard-bento-stat" },
        el("strong", { text: String(value) }),
        el("span", { text: valueLabel }),
      ),
      el(
        "button",
        {
          class: "dashboard-bento-action",
          type: "button",
          onClick: () => navigateView(view),
        },
        el("span", { text: action }),
        el("span", { text: "←", "aria-hidden": "true" }),
      ),
    );
  }
  function chartCard(title, subtitle, canvasId, tone = "blue") {
    const canvas = el("canvas", {
      class: `metric-chart chart-${tone}`,
      id: canvasId,
      width: "640",
      height: "220",
      role: "img",
      "aria-label": title,
    });
    return el(
      "section",
      { class: "overview-panel chart-card" },
      el("div", { class: "panel-heading" }, el("div", { class: "eyebrow", text: "LIVE TELEMETRY" }), el("h2", { text: title }), el("small", { text: subtitle })),
      canvas,
    );
  }
  function drawLine(canvas, values, color) {
    if (!canvas || !values.length) return;
    const ratio = window.devicePixelRatio || 1;
    const width = canvas.clientWidth || 640;
    const height = 220;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio, ratio);
    const max = Math.max(...values, 1);
    const min = Math.min(...values, 0);
    const span = Math.max(max - min, 1);
    ctx.clearRect(0, 0, width, height);
    ctx.strokeStyle = "#162338";
    ctx.lineWidth = 1;
    for (let row = 1; row < 4; row += 1) {
      const y = (height * row) / 4;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(width, y);
      ctx.stroke();
    }
    const points = values.map((value, index) => [
      values.length === 1 ? width / 2 : (index / (values.length - 1)) * width,
      height - 18 - ((value - min) / span) * (height - 32),
    ]);
    ctx.strokeStyle = color;
    ctx.lineWidth = 3;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.beginPath();
    points.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.stroke();
    ctx.fillStyle = color;
    points.slice(-1).forEach(([x, y]) => {
      ctx.beginPath();
      ctx.arc(x, y, 4, 0, Math.PI * 2);
      ctx.fill();
    });
  }
  const trafficMetrics = [
    ["members", "الأعضاء", "legend-members"],
    ["messages", "الرسائل", "legend-messages"],
    ["joins", "الانضمام", "legend-joins"],
    ["leaves", "المغادرة", "legend-leaves"],
    ["latency", "الاستجابة", "legend-latency"],
  ];
  function drawOverviewTrafficChart(canvas) {
    if (!canvas) return;
    const series = overviewSeriesData();
    if (!series.length) return;
    const ratio = window.devicePixelRatio || 1;
    const width = Math.max(canvas.clientWidth || 620, 280);
    const height = 220;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const left = 8;
    const right = width - 8;
    const top = 12;
    const bottom = height - 25;
    const styles = getComputedStyle(canvas);
    const configs = trafficMetrics.map(([key, label]) =>
      [key, label, styles.getPropertyValue("--chart-" + key).trim()]);
    const values = configs.flatMap(([key]) => series.map((point) => point[key]).filter(Number.isFinite));
    const max = Math.max(...values, 1);
    const xAt = (index) => series.length === 1
      ? (left + right) / 2
      : left + (index / (series.length - 1)) * (right - left);
    const yAt = (value) => bottom - (value / max) * (bottom - top);
    ctx.strokeStyle = styles.getPropertyValue("--line").trim();
    ctx.lineWidth = 1;
    for (let row = 0; row < 4; row += 1) {
      const y = top + ((bottom - top) * row) / 3;
      ctx.beginPath();
      ctx.moveTo(left, y);
      ctx.lineTo(right, y);
      ctx.stroke();
    }
    const points = [];
    configs.forEach(([key, label, color]) => {
      const line = series.map((point, index) => ({
        index,
        value: point[key],
        x: xAt(index),
        y: yAt(Number.isFinite(point[key]) ? point[key] : 0),
      })).filter((point) => Number.isFinite(point.value));
      if (!line.length) return;
      points.push({ key, label, color, line });
      if (key === "members" && line.length > 1) {
        const fade = ctx.createLinearGradient(0, top, 0, bottom);
        fade.addColorStop(0, color + "44");
        fade.addColorStop(1, color + "00");
        ctx.fillStyle = fade;
        ctx.beginPath();
        ctx.moveTo(line[0].x, bottom);
        line.forEach(p => ctx.lineTo(p.x, p.y));
        ctx.lineTo(line[line.length - 1].x, bottom);
        ctx.fill();
      }
      ctx.beginPath();
      line.forEach((point, index) => index ? ctx.lineTo(point.x, point.y) : ctx.moveTo(point.x, point.y));
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.stroke();
      line.forEach((point) => {
        ctx.beginPath();
        ctx.fillStyle = color;
        ctx.arc(point.x, point.y, 3, 0, Math.PI * 2);
        ctx.fill();
      });
    });
    ctx.fillStyle = styles.getPropertyValue("--muted").trim();
    ctx.font = "10px system-ui";
    series.forEach((point, index) => {
      if (index === 0 || index === series.length - 1 || series.length < 8) {
        ctx.fillText(point.label, Math.max(left, xAt(index) - 18), height - 6);
      }
    });
    const tooltip = canvas.parentElement?.querySelector(".overview-chart-tooltip");
    canvas.onpointermove = (event) => {
      if (!tooltip || !series.length) return;
      const rect = canvas.getBoundingClientRect();
      const x = Math.max(0, Math.min(width, event.clientX - rect.left));
      const index = series.length === 1
        ? 0
        : Math.round(((x - left) / Math.max(1, right - left)) * (series.length - 1));
      const point = series[Math.max(0, Math.min(series.length - 1, index))];
      tooltip.hidden = false;
      tooltip.textContent = `${point.label}  ·  ${points.map((item) => `${item.label}: ${overviewNumber(point[item.key])}`).join("  ·  ")}`;
    };
    canvas.onpointerleave = () => {
      if (tooltip) tooltip.hidden = true;
    };
  }
  function drawDashboardCharts() {
    const series = state.stats?.series || [];
    drawLine(
      $("#latency-chart"),
      series.map((point) => Number(point.latency_ms)).filter(Number.isFinite),
      getComputedStyle(document.documentElement).getPropertyValue("--chart-latency").trim(),
    );
    drawLine(
      $("#members-chart"),
      series.map((point) => Number(point.members)).filter(Number.isFinite),
      getComputedStyle(document.documentElement).getPropertyValue("--chart-members").trim(),
    );
    drawOverviewTrafficChart($("#overview-traffic-chart"));
    document.querySelectorAll(".overview-live-counter").forEach((counter) => {
      if (counter.dataset.counterValue) {
        counter.textContent = Number(counter.dataset.counterValue).toLocaleString("en-US");
      }
    });
  }
  function operationsActivityList() {
    const actions = (state.actions || []).slice(0, 8);
    return el("div", { class: "overview-activity pc3-operations-activity" }, ...(actions.length ?
      actions.map(action => el("div", { class: "activity-row" },
        el("span", { class: "activity-dot" }),
        el("div", {}, el("strong", { text: action.action || action.action_type || "إجراء" }), el("small", { text: action.reason || "تم تسجيل الإجراء" })),
      )) : [el("div", { class: "empty-row", text: "لا توجد إجراءات مسجلة لهذا السيرفر" })]));
  }
  function refreshLiveActionPanels() {
    // Only read-only regions are replaced. Live events must never remount
    // an editor, discard its input, or close a service workspace.
    const stream = $(".overview-stream-card");
    if (state.activeView === "overview" && stream) stream.replaceWith(overviewActivityStream());
    const activity = $(".pc3-operations-activity");
    if (["moderation", "community", "system"].includes(state.activeView) && activity) activity.replaceWith(operationsActivityList());
  }
  function operationsView(view) {
    const counts = state.stats?.counts || {};
    const labels = {
      moderation: ["المراقبة", "أحدث الإنذارات وإجراءات الإدارة", counts.infractions ?? "—", "controlCenter"],
      economy: ["الاقتصاد", "الحسابات المسجلة في الخزينة", counts.economy_accounts || 0, "economy"],
      community: ["المجتمع", "التذاكر المفتوحة والأرشيف", counts.tickets_active ?? "—", "tickets"],
      ai: ["الذكاء الاصطناعي", "أدوات الذكاء متاحة من أوامر Discord", counts.commands_enabled || 0, "commands"],
      system: ["النظام", "حالة الاتصالات والقياسات الحية", state.online ? "ONLINE" : "OFFLINE", "overview"],
    };
    const [title, description, value, target] = labels[view];
    const links = {
      moderation: [["controlCenter", "إدارة الأعضاء والعقوبات"], ["security", "الحماية والاستثناءات"], ["commands", "صلاحيات الأوامر"]],
      community: [["tickets", "مركز التذاكر"], ["applications", "طلبات الخدمات"], ["onboarding", "الترحيب والأدوار"], ["tempVoice", "الرومات المؤقتة"]],
      system: [["analytics", "مسارات السجلات"], ["backup", "النسخ والاستعادة"], ["settings", "إعدادات النظام"]],
    }[view] || [];
    return el(
      "section",
      { class: "operations-view" },
      el("div", { class: "section-intro" }, el("div", { class: "eyebrow", text: `${state.guild.name} / ${title.toUpperCase()}` }), el("h1", { text: title }), el("p", { text: description })),
      el(
        "div",
        { class: "overview-metrics" },
        overviewMetric("القيمة الحالية", value, "من الحالة الحية", "blue", target),
        overviewMetric("التذاكر المفتوحة", counts.tickets_active ?? "—", "Help Desk", "purple", "tickets"),
        overviewMetric("الحوادث والمخالفات", counts.infractions ?? "—", "سجل الإجراءات", "red", "security"),
        overviewMetric("الأتمتة النشطة", counts.auto_responses ?? "—", "ردود تلقائية", "green", "commands"),
      ),
      el("section", { class: "pc3-quick-access" },
        el("header", { class: "pc3-section-heading" }, el("div", {}, el("h2", { text: "إدارة مباشرة" }), el("p", { text: "اختر المهمة التي تريد تنفيذها." }))),
        el("div", { class: "pc3-quick-grid" }, ...links.map(([target, title]) => el("button", { type: "button", class: "pc3-quick-card", onClick: () => navigateView(target) }, navGlyph(target, viewLabels[target].icon), el("strong", { text: title }), el("span", { class: "pc3-quick-arrow", text: "‹", "aria-hidden": "true" })))),
      ),
      el(
        "section",
        { class: "overview-panel" },
        el("div", { class: "panel-heading" }, el("div", { class: "eyebrow", text: "ACTION STREAM" }), el("h2", { text: "آخر الإجراءات" })),
        operationsActivityList(),
      ),
    );
  }
  function overviewView() {
    const openIncidents = state.incidents.length;
    const counts = state.stats?.counts || {};
    const members = Number(state.guild.members ?? counts.members ?? 0);
    const latestActions = [
      ...(state.actions || []).map((item) => ({
        title: item.action || item.action_type || "إجراء مسجل",
        detail: item.reason || item.target_name || "تمت معالجة الإجراء من النظام",
        at: item.timestamp || item.created_at,
        tone: "cyan",
      })),
      ...(state.incidents || []).map((item) => ({
        title: item.action || item.type || "تنبيه أمني",
        detail: item.reason || "تم تسجيل الحدث من محرك الحماية",
        at: item.timestamp || item.created_at,
        tone: "red",
      })),
    ].sort((a, b) => new Date(b.at || 0) - new Date(a.at || 0)).slice(0, 4);
    const serviceRows = [
      ["إدارة النظام", "إعدادات البوت وملفات السيرفر", "settings", "system"],
      ["التقارير", "التحليلات والإحصائيات", "analytics", "reports"],
      ["الحماية", "جدار الحماية والفحص", "security", "shield"],
      ["الإعدادات", "تخصيص النظام", "settings", "tune"],
    ];
    const serviceHealth = [
      ["خادم التطبيقات", state.online ? "يعمل بشكل طبيعي" : "الاتصال يحتاج مراجعة", state.online],
      ["قاعدة البيانات", "الحفظ والمزامنة يعملان", true],
      ["خدمة الحماية", state.lockdown ? "وضع الإغلاق مفعّل" : "مراقبة فعّالة", !state.lockdown || openIncidents > 0],
    ];
    const formatTime = (value) => value
      ? new Date(value).toLocaleTimeString("ar", { hour: "2-digit", minute: "2-digit" })
      : "الآن";
    const activityList = el("div", { class: "overview-activity" });
    if (!latestActions.length) {
      activityList.append(
        el("div", { class: "activity-empty", text: "لا توجد نشاطات جديدة في هذا السيرفر" }),
      );
    } else {
      latestActions.forEach((item) => {
        activityList.append(
          el("div", { class: `activity-row activity-${item.tone}` },
            el("span", { class: "activity-icon", "aria-hidden": "true" }),
            el("div", {},
              el("strong", { text: item.title }),
              el("small", { text: item.detail }),
            ),
            el("time", { text: formatTime(item.at) }),
          ),
        );
      });
    }
    const serviceList = el("div", { class: "service-list" });
    serviceRows.forEach(([title, description, view, icon]) => {
      serviceList.append(
        el("button", { class: "service-row", type: "button", onClick: () => navigateView(view) },
          el("span", { class: `service-icon service-icon-${icon}`, "aria-hidden": "true" }),
          el("span", {}, el("strong", { text: title }), el("small", { text: description })),
          el("span", { class: "service-chevron", text: "‹", "aria-hidden": "true" }),
        ),
      );
    });
    const healthList = el("div", { class: "health-list" });
    serviceHealth.forEach(([title, detail, online]) => {
      healthList.append(
        el("div", { class: "health-row" },
          el("span", { class: `health-icon ${online ? "" : "is-offline"}`, "aria-hidden": "true" }),
          el("span", {}, el("strong", { text: title }), el("small", { text: detail })),
          el("span", { class: `health-state ${online ? "" : "is-offline"}`, text: online ? "طبيعي" : "متوقف" }),
        ),
      );
    });
    return el(
      "section",
      { class: "overview-view" },
      el(
        "div",
        { class: "overview-hero" },
        el("div", { class: "overview-hero-art", "aria-hidden": "true" }),
        el("div", { class: "overview-hero-copy" },
          el("div", { class: "eyebrow", text: "AIGES TEAM / CONTROL CENTER" }),
          el("h1", { text: "كل شيء تحت السيطرة." }),
          el("p", { text: "مراقبة، حماية، أداء، مستمر — نظامك يعمل بكفاءة وأمان." }),
          el("div", { class: "hero-meta" },
            el("span", { class: `status-pulse ${state.online ? "" : "offline"}` }),
            el("span", { text: state.online ? "النظام نشط" : "الاتصال يحتاج مراجعة" }),
            el("small", { text: `آخر تحديث: ${formatTime(new Date())}` }),
          ),
        ),
        el("div", { class: "overview-hero-status" },
          el("span", { class: `hero-shield ${state.online ? "" : "is-offline"}`, "aria-hidden": "true" }),
          el("div", {},
            el("strong", { text: state.online ? "آمن ومتصل" : "غير متصل" }),
            el("small", { text: `${members || "—"} عضو متصل` }),
          ),
        ),
      ),
      el(
        "div",
        { class: "overview-metrics" },
        overviewMetric("المستخدمون النشطون", members || "—", "مستخدم", "blue", "community"),
        overviewMetric("الحوادث الأمنية", openIncidents, openIncidents ? "تحتاج مراجعة" : "لا توجد تهديدات", "red", "security"),
        overviewMetric("الأجهزة المتصلة", counts.devices || members || "—", "جهاز متصل", "purple", "analytics"),
        overviewMetric("حالة النظام", state.online ? "آمن" : "مراجعة", "لا توجد تهديدات", "green", "system"),
      ),
      el("section", { class: "overview-panel overview-services" },
        el("div", { class: "panel-heading overview-panel-heading" },
          el("h2", { text: "الخدمات الرئيسية" }),
          el("button", { class: "text-link", type: "button", text: "عرض الكل", onClick: () => navigateView("settings") }),
        ),
        serviceList,
      ),
      el("div", { class: "overview-columns overview-lower-grid" },
        el("section", { class: "overview-panel overview-recent" },
          el("div", { class: "panel-heading overview-panel-heading" },
            el("h2", { text: "أحدث الأنشطة" }),
            el("button", { class: "text-link", type: "button", text: "عرض الكل", onClick: () => navigateView("security") }),
          ),
          activityList,
        ),
        el("section", { class: "overview-panel overview-health" },
          el("div", { class: "panel-heading" }, el("h2", { text: "حالة الخدمات" })),
          healthList,
        ),
      ),
    );
  }
  function overviewMetricValue(point, keys) {
    for (const key of keys) {
      const value = Number(point?.[key]);
      if (Number.isFinite(value)) return value;
    }
    return null;
  }
  function overviewSeriesData() {
    const raw = Array.isArray(state.stats?.series) ? state.stats.series : [];
    const rangeDays = state.overviewRange === "30d" ? 30 : state.overviewRange === "all" ? Infinity : 7;
    const cutoff = rangeDays === Infinity ? 0 : Date.now() - rangeDays * 86400000;
    return raw
      .map((point, index) => {
        const timestamp = Number(point.ts || point.timestamp || point.created_at || 0);
        const date = timestamp > 100000000000 ? new Date(timestamp) : new Date(timestamp * 1000);
        return {
          raw: point,
          index,
          timestamp: date.getTime() || Date.now(),
          label: date.getTime()
            ? date.toLocaleDateString("ar", { month: "short", day: "numeric" })
            : `قياس ${index + 1}`,
          members: overviewMetricValue(point, ["members", "member_count"]),
          latency: overviewMetricValue(point, ["latency_ms", "latency"]),
          messages: overviewMetricValue(point, ["messages", "message_count", "messages_count"]),
          joins: overviewMetricValue(point, ["joins", "join_count", "joins_count"]),
          leaves: overviewMetricValue(point, ["leaves", "leave_count", "leaves_count"]),
          voiceSessions: overviewMetricValue(point, ["voice_sessions", "voice_sessions_count"]),
          voiceMinutes: overviewMetricValue(point, ["avg_voice_minutes", "voice_minutes"]),
        };
      })
      .filter((point) => point.timestamp >= cutoff)
      .slice(-120);
  }
  function overviewNumber(value, fallback = "—") {
    return Number.isFinite(Number(value)) ? Number(value).toLocaleString("en-US") : fallback;
  }
  function overviewTime(value) {
    if (!value) return "الآن";
    const numeric = Number(value);
    const date = Number.isFinite(numeric)
      ? new Date(numeric > 100000000000 ? numeric : numeric * 1000)
      : new Date(value);
    return Number.isNaN(date.getTime())
      ? "الآن"
      : date.toLocaleTimeString("ar", { hour: "2-digit", minute: "2-digit" });
  }
  function overviewCounterCard(label, value, hint, tone, icon, view, status = "") {
    const numeric = Number(value);
    return el(
      "button",
      {
        class: `overview-pro-kpi kpi-${tone} ${status ? `kpi-${status}` : ""}`,
        type: "button",
        onClick: () => navigateView(view),
      },
      el("span", { class: "overview-pro-kpi-icon", "aria-hidden": "true" }, navGlyph(view, icon)),
      el("span", { class: "overview-pro-kpi-copy" },
        el("small", { text: label }),
        el("strong", {
          class: "overview-live-counter",
          text: Number.isFinite(numeric) ? "0" : String(value),
          "data-counter-value": Number.isFinite(numeric) ? String(numeric) : "",
        }),
        el("em", { text: hint }),
      ),
      status ? el("span", { class: "overview-kpi-status", text: status === "good" ? "طبيعي" : "يحتاج مراجعة" }) : null,
    );
  }
  function overviewSkeleton(label) {
    return el(
      "div",
      { class: "overview-skeleton-state", role: "status" },
      el("span", { class: "overview-skeleton-orb", "aria-hidden": "true" }),
      el("strong", { text: label }),
      el("small", { text: "بانتظار أول قياس من الخدمة…" }),
      el("div", { class: "overview-skeleton-lines", "aria-hidden": "true" },
        el("i"), el("i"), el("i"),
      ),
    );
  }
  function overviewTrafficChart() {
    const range = el("select", { class: "overview-range-select", "aria-label": "الفترة الزمنية" });
    [
      ["7d", "آخر 7 أيام"],
      ["30d", "هذا الشهر"],
      ["all", "كل القياسات"],
    ].forEach(([value, text]) => range.append(el("option", { value, text })));
    range.value = state.overviewRange;
    range.onchange = () => {
      state.overviewRange = range.value;
      sessionStorage.setItem("overview-range", range.value);
      renderPage();
    };
    const canvas = el("canvas", {
      id: "overview-traffic-chart",
      class: "overview-traffic-chart",
      height: "220",
      role: "img",
      "aria-label": "مخطط قياسات النشاط",
    });
    const series = overviewSeriesData();
    const availableMetrics = trafficMetrics.filter(([key]) => series.some((point) => Number.isFinite(point[key])));
    const hasTraffic = availableMetrics.length > 0;
    return el(
      "section",
      { class: "overview-pro-card overview-traffic-card" },
      el("div", { class: "overview-pro-card-head" },
        el("div", {},
          el("span", { class: "overview-kicker", text: "GROWTH / TRAFFIC" }),
          el("h2", { text: "النمو وحركة السيرفر" }),
          el("p", { text: hasTraffic ? "قياسات حية من نفس مصدر الإحصائيات الحالي." : "ستظهر القياسات هنا عند وصول أول نبضة." }),
        ),
        range,
      ),
      hasTraffic ? canvas : overviewSkeleton("البث اللحظي"),
      el("div", { class: "overview-chart-legend" },
        ...availableMetrics.map(([, label, className]) => el("span", { class: className, text: label })),
      ),
      el("div", { class: "overview-chart-tooltip", role: "status", "aria-live": "polite", hidden: true }),
    );
  }
  function overviewPulsePanel() {
    const points = overviewSeriesData();
    const latest = points[points.length - 1];
    const latency = latest?.latency;
    const totalMembers = Number(state.guild?.members ?? latest?.members);
    const cachedMembers = Array.isArray(state.meta?.members) ? state.meta.members.length : null;
    const channelCount = Array.isArray(state.meta?.channels) ? state.meta.channels.length : 0;
    const eventCount = (state.actions || []).length + (state.incidents || []).length;
    const memberRatio = Number.isFinite(totalMembers) && totalMembers > 0 && cachedMembers != null
      ? Math.min(100, Math.round((cachedMembers / totalMembers) * 100))
      : null;
    const bars = [
      ["الاتصال", state.online ? "متصل" : "غير متصل", state.online ? 100 : 0, "cyan"],
      ["الأعضاء المحملون", cachedMembers == null ? "—" : `${overviewNumber(cachedMembers)}/${overviewNumber(totalMembers)}`, memberRatio, "green"],
      ["القنوات المعروفة", overviewNumber(channelCount), channelCount > 0 ? 100 : 0, "purple"],
      ["الأحداث المسجلة", overviewNumber(eventCount), Math.min(100, eventCount * 10), "pink"],
    ];
    const circumference = 2 * Math.PI * 44;
    const connectionPercent = state.online ? 100 : 0;
    return el(
      "section",
      { class: "overview-pro-card overview-pulse-card" },
      el("div", { class: "overview-pro-card-head compact" },
        el("div", {}, el("span", { class: "overview-kicker", text: "ACTIVITY PULSE" }), el("h2", { text: "نبض النشاط" })),
        el("span", { class: `overview-live-chip ${state.online ? "" : "offline"}` }, state.online ? "LIVE" : "OFFLINE"),
      ),
      el("div", { class: "overview-pulse-layout" },
        el("div", { class: "overview-gauge" },
          el("svg", { viewBox: "0 0 110 110", "aria-hidden": "true" },
            el("circle", { class: "gauge-track", cx: "55", cy: "55", r: "44" }),
            el("circle", {
              class: "gauge-value",
              cx: "55",
              cy: "55",
              r: "44",
              "stroke-dasharray": `${(circumference * connectionPercent) / 100} ${circumference}`,
            }),
          ),
          el("strong", { text: Number.isFinite(latency) ? `${overviewNumber(latency)}ms` : state.online ? "متصل" : "—" }),
          el("small", { text: "زمن الاستجابة الفعلي" }),
        ),
        el("div", { class: "overview-pulse-bars" },
          bars.map(([label, value, width, tone]) => el("div", { class: `pulse-bar-row pulse-${tone}` },
              el("div", {}, el("span", { text: label }), el("b", { text: value })),
              el("i", {}, el("em", { style: `width:${width == null ? 0 : width}%` })),
            )),
        ),
      ),
    );
  }
  function overviewActivityStream() {
    const recent = [...(state.actions || []), ...(state.incidents || [])]
      .sort((a, b) => new Date(b.timestamp || b.created_at || 0) - new Date(a.timestamp || a.created_at || 0))
      .slice(0, 5);
    return el(
      "section",
      { class: "overview-pro-card overview-stream-card" },
      el("div", { class: "overview-pro-card-head compact" },
        el("div", {}, el("span", { class: "overview-kicker", text: "LIVE STREAM" }), el("h2", { text: "آخر الأحداث" })),
        el("button", { class: "overview-inline-action", type: "button", text: "السجلات", onClick: () => navigateView("analytics") }),
      ),
      recent.length
        ? el("div", { class: "overview-stream-list" }, ...recent.map((item) => el("div", { class: "overview-stream-row" },
            el("span", { class: "overview-stream-dot" }),
            el("div", {}, el("strong", { text: item.action || item.action_type || item.type || "حدث جديد" }), el("small", { text: item.reason || item.target_name || "تمت المعالجة من محرك النظام" })),
            el("time", { text: overviewTime(item.timestamp || item.created_at) }),
          )))
        : overviewSkeleton("البث اللحظي"),
    );
  }
  function overviewMembersPanel() {
    const allMembers = Array.isArray(state.meta?.members) ? state.meta.members.filter(Boolean) : [];
    const members = allMembers.slice(0, 3);
    const featured = members[0];
    const totalMembers = Number(state.guild?.members);
    return el(
      "section",
      { class: "overview-pro-card overview-members-card" },
      el("div", { class: "overview-pro-card-head compact" },
        el("div", {}, el("span", { class: "overview-kicker", text: "MEMBER INSIGHTS" }), el("h2", { text: "الأعضاء والنشاط" })),
        el("button", { class: "overview-inline-action", type: "button", text: "المجتمع", onClick: () => navigateView("community") }),
      ),
      featured
        ? el("div", { class: "overview-featured-member" },
            avatar(featured.avatar, featured.name),
             el("div", {}, el("strong", { text: featured.name }), el("small", { text: "عضو حقيقي من قائمة السيرفر" })),
             el("span", { class: "member-score", text: "متاح الآن" }),
          )
        : overviewSkeleton("تتبع المنضمين الجدد"),
      el("div", { class: "overview-member-insight-grid" },
        el("div", {}, el("span", { text: "الأعضاء المحملون فعلياً" }), el("strong", { text: allMembers.length ? overviewNumber(allMembers.length) : "لا توجد بيانات" })),
        el("div", {}, el("span", { text: "إجمالي Discord" }), el("strong", { class: "safe", text: Number.isFinite(totalMembers) ? overviewNumber(totalMembers) : "غير متاح" })),
      ),
    );
  }
  function overviewHeatmapPanel() {
    const dayLabels = ["أحد", "اثن", "ثلث", "أربع", "خمس", "جمع", "سبت"];
    const events = [...(state.actions || []), ...(state.incidents || [])];
    const cells = [];
    for (let day = 0; day < 7; day += 1) {
      for (let slot = 0; slot < 12; slot += 1) {
        const count = events.filter((item) => {
          const date = new Date(item.timestamp || item.created_at || 0);
          return date.getDay() === day && Math.floor(date.getHours() / 2) === slot;
        }).length;
        const level = Math.min(4, count);
        cells.push(el("button", {
          class: `heat-cell heat-${level}`,
          type: "button",
          title: `${dayLabels[day]} · ${slot * 2}:00 · ${count} أحداث`,
          "aria-label": `${dayLabels[day]}، ${slot * 2}:00، ${count} أحداث`,
        }));
      }
    }
    const written = state.overviewHeatMode === "written";
    return el(
      "section",
      { class: "overview-pro-card overview-heatmap-card" },
      el("div", { class: "overview-pro-card-head compact" },
        el("div", {}, el("span", { class: "overview-kicker", text: "INTERACTION HEATMAP" }), el("h2", { text: "النشاط الكتابي والصوتي" })),
        el("div", { class: "overview-segmented" },
          el("button", { class: written ? "active" : "", type: "button", "aria-pressed": String(written), text: "كتابي", onClick: () => { state.overviewHeatMode = "written"; renderPage(); } }),
          el("button", { class: !written ? "active" : "", type: "button", "aria-pressed": String(!written), text: "صوتي", onClick: () => { state.overviewHeatMode = "voice"; renderPage(); } }),
        ),
      ),
      written ? el("div", { class: "overview-heatmap" }, dayLabels.map((label) => el("div", { class: "heat-row" }, el("span", { text: label }), ...cells.slice(dayLabels.indexOf(label) * 12, dayLabels.indexOf(label) * 12 + 12)))) : overviewSkeleton("بيانات الصوت"),
      el("div", { class: "overview-heatmap-footer" },
        el("span", { text: events.length ? `آخر ${events.length} أحداث مرصودة` : "لا توجد أحداث كافية بعد" }),
        el("span", { class: "heat-legend", text: "منخفض  ▪ ▪ ▪  مرتفع" }),
      ),
    );
  }
  function overviewChannelsPanel() {
    const channels = Array.isArray(state.meta?.channels) ? state.meta.channels.slice(0, 8) : [];
    return el(
      "section",
      { class: "overview-pro-card overview-channels-card" },
      el("div", { class: "overview-pro-card-head compact" },
        el("div", {}, el("span", { class: "overview-kicker", text: "CHANNEL MATRIX" }), el("h2", { text: "القنوات والنظام" })),
        el("button", { class: "overview-inline-action", type: "button", text: "الإعدادات", onClick: () => navigateView("settings") }),
      ),
      channels.length
        ? el("div", { class: "overview-channel-list" }, ...channels.map((channel, index) => el("div", { class: "overview-channel-row" },
            el("span", { class: "channel-rank", text: String(index + 1).padStart(2, "0") }),
            el("div", {}, el("strong", { text: `# ${channel.name || "قناة"}` }), el("small", { text: channel.type || "Text Channel" })),
            el("span", { class: "channel-health", text: channel.type === "voice" ? "صوتي" : "متاح" }),
          )))
        : overviewSkeleton("قنوات السيرفر"),
      el("div", { class: "overview-system-matrix" },
        [
          ["التذاكر", state.tickets.active.length > 0, "tickets"],
          ["الاقتصاد", Boolean(state.economy.settings), "economy"],
          ["الإدارة", state.online, "settings"],
        ].map(([label, active, view]) => el("div", { class: `system-status-card ${active ? "is-active" : "is-disabled"}` },
          el("span", { text: active ? "●" : "—" }),
          el("div", {}, el("strong", { text: label }), el("small", { text: active ? "مفعل" : "غير مفعل" })),
          el("button", { type: "button", text: active ? "فتح" : "إعداد", onClick: () => navigateView(view) }),
        )),
      ),
    );
  }
  function analyticsNumber(value, fallback = "—") {
    if (value === null || value === undefined || value === "") return fallback;
    const numeric = Number(value);
    return Number.isFinite(numeric) ? numeric.toLocaleString("en-US") : fallback;
  }
  function analyticsDuration(seconds) {
    const total = Math.max(0, Number(seconds) || 0);
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    return hours ? `${hours}س ${minutes}د` : `${minutes}د`;
  }
  function overviewAnalyticsToolbar() {
    const ranges = [
      ["today", "اليوم"],
      ["7d", "7 أيام"],
      ["30d", "شهر"],
      ["3m", "3 أشهر"],
      ["year", "سنة"],
    ];
    return el(
      "section",
      { class: "analytics-toolbar" },
      el("div", { class: "analytics-toolbar-copy" },
        el("strong", { text: "نشاط السيرفر" }),
        el("details", { class: "royal-explain" },
          el("summary", { "aria-label": "مصدر الإحصائيات", text: "؟" }),
          el("p", { text: "تعتمد الأرقام على سجلات السيرفر وبيانات Discord خلال الفترة المحددة. تظهر شرطة عند غياب البيانات." })),
      ),
      el("div", { class: "analytics-toolbar-actions" },
        el("div", { class: "analytics-range-tabs", role: "tablist", "aria-label": "الفترة الزمنية" },
          ...ranges.map(([value, label]) => el("button", {
            class: state.analyticsRange === value ? "active" : "",
            type: "button",
            role: "tab",
            "aria-selected": String(state.analyticsRange === value),
            text: label,
            onClick: () => {
              if (state.analyticsRange === value) return;
              state.analyticsRange = value;
              sessionStorage.setItem("analytics-range", value);
              fetchGuildAnalytics(state.guild.id, value, true);
            },
          })),
        ),
      ),
    );
  }
  function overviewAnalyticsSummaryStrip() {
    const summary = state.analytics?.summary || {};
    const trend = summary.activity_trend_pct == null ? NaN : Number(summary.activity_trend_pct);
    const trendText = Number.isFinite(trend) ? `${trend > 0 ? "+" : ""}${trend}%` : "—";
    return el(
      "div",
      { class: "analytics-summary-strip" },
      [
        ["chat", "إجمالي الرسائل", analyticsNumber(summary.total_messages), "رسالة في الفترة", "pink"],
        ["community", "الكتّاب النشطون", analyticsNumber(summary.active_chatters), summary.active_chatters_pct == null ? "خلال الفترة" : `${analyticsNumber(summary.active_chatters_pct)}% من الأعضاء`, "cyan"],
        ["analytics", "اتجاه النشاط", trendText, "مقارنة بالفترة السابقة", !Number.isFinite(trend) ? "neutral" : trend >= 0 ? "green" : "red"],
        ["tempVoice", "وقت الصوت", summary.total_voice_seconds == null ? "—" : analyticsDuration(summary.total_voice_seconds), "جلسات مسجلة", "purple"],
      ].map(([glyph, label, value, hint, tone]) => el("div", { class: `analytics-summary-item tone-${tone}` },
        navGlyph(glyph, ""),
        el("span", { text: label }),
        el("strong", { text: value }),
        el("small", { text: hint }),
      )),
    );
  }
  function overviewAnalyticsHealthPanel() {
    const health = state.analytics?.health_score || {};
    const score = health.score === null || health.score === undefined
      ? NaN
      : Number(health.score);
    const circumference = 2 * Math.PI * 48;
    const value = Number.isFinite(score) ? Math.max(0, Math.min(100, score)) : 0;
    const metrics = [
      ["متصلون الآن", `${analyticsNumber(health.online_pct)}%`, "cyan"],
      ["كتّاب نشطون", `${analyticsNumber(health.active_writers_pct)}%`, "green"],
      ["الاحتفاظ", `${analyticsNumber(health.retention_pct)}%`, "purple"],
      ["الكثافة", health.chat_density || "—", "pink"],
    ];
    return el(
      "section",
      { class: "overview-pro-card analytics-health-card" },
      el("div", { class: "overview-pro-card-head compact" },
        el("div", {}, el("span", { class: "overview-kicker", text: "SERVER HEALTH / SCORE" }), el("h2", { text: "نبض صحة السيرفر" })),
        el("span", { class: `overview-live-chip ${state.analytics?.status_banner?.healthy === false ? "offline" : ""}` }, health.status || "بانتظار البيانات"),
      ),
      state.analytics
        ? el("div", { class: "analytics-health-layout" },
            el("div", { class: "analytics-score-ring" },
              el("svg", { viewBox: "0 0 120 120", "aria-hidden": "true" },
                el("circle", { class: "score-ring-track", cx: "60", cy: "60", r: "48" }),
                el("circle", { class: "score-ring-value", cx: "60", cy: "60", r: "48", "stroke-dasharray": `${(circumference * value) / 100} ${circumference}` }),
              ),
              el("strong", { text: Number.isFinite(score) ? String(Math.round(score)) : "—" }),
              el("small", { text: "من 100" }),
            ),
            el("div", { class: "analytics-health-metrics" },
              ...metrics.map(([label, metric, tone]) => el("div", { class: `analytics-health-metric metric-${tone}` },
                el("span", { text: label }),
                el("strong", { text: metric }),
                el("i", {}, el("em", { style: `width:${tone === "pink" ? Math.min(100, Number(health.active_writers_pct) || 0) : Number(health[ tone === "cyan" ? "online_pct" : tone === "green" ? "active_writers_pct" : "retention_pct" ]) || 0}%` })),
              )),
            ),
          )
        : overviewSkeleton("جاري تحميل صحة السيرفر"),
      state.analytics?.status_banner
        ? el("div", { class: `analytics-status-banner ${state.analytics.status_banner.healthy ? "healthy" : "unhealthy"}` },
            el("span", { text: state.analytics.status_banner.healthy ? "●" : "!" }),
            el("span", { text: state.analytics.status_banner.text }),
          )
        : null,
    );
  }
  function overviewTopMessengerPanel() {
    const top = state.analytics?.top_messenger;
    return el(
      "section",
      { class: "overview-pro-card analytics-top-messenger-card" },
      el("div", { class: "overview-pro-card-head compact" },
        el("div", {}, el("span", { class: "overview-kicker", text: "PERIOD STAR" }), el("h2", { text: "نجم الفترة" })),
        el("span", { class: "overview-inline-label", text: state.analyticsRange === "today" ? "اليوم" : state.analyticsRange }),
      ),
      top
        ? el("div", { class: "analytics-top-messenger" },
            avatar(top.avatar_url, top.username),
            el("div", {}, el("strong", { text: top.username }), el("small", { text: top.tag || "عضو في السيرفر" })),
            el("div", { class: "analytics-top-count" },
              el("strong", { text: analyticsNumber(top.message_count) }),
              el("small", { text: "رسالة" }),
            ),
            el("span", { class: "analytics-role-badge", text: top.role_badge || "عضو" }),
          )
        : overviewSkeleton("ستظهر نجمة الفترة بعد تسجيل الرسائل"),
    );
  }
  function overviewAnalyticsHeatmap() {
    const data = state.analytics?.heatmap?.[state.analyticsHeatMode];
    const dayLabels = ["أحد", "اثن", "ثلث", "أربع", "خمس", "جمع", "سبت"];
    const golden = state.analytics?.golden_hour;
    const hasData = Array.isArray(data) && data.some((row) => row.some((value) => Number(value) > 0));
    const cells = hasData
      ? el("div", { class: "analytics-heatmap-grid" },
          el("div", { class: "analytics-heatmap-hours", "aria-hidden": "true" },
            el("span"),
            ...Array.from({ length: 24 }, (_, hour) => el("span", { text: hour % 6 === 0 ? `${hour}` : "" })),
          ),
          ...data.map((row, day) => el("div", { class: "analytics-heatmap-row" },
            el("span", { text: dayLabels[day] }),
            ...row.map((value, hour) => el("button", {
              class: "analytics-heat-cell",
              type: "button",
              style: `--heat-value:${Math.max(0, Math.min(100, Number(value) || 0))}%`,
              title: `${dayLabels[day]} ${hour}:00 — ${Number(value) || 0}%`,
              "aria-label": `${dayLabels[day]}، الساعة ${hour}، شدة النشاط ${Number(value) || 0}%`,
            })),
          )),
        )
      : overviewSkeleton(state.analytics ? "لا توجد حركة مسجلة في الفترة" : "جاري تحميل heatmap");
    return el(
      "section",
      { class: "overview-pro-card analytics-heatmap-card" },
      el("div", { class: "overview-pro-card-head compact" },
        el("div", {}, el("span", { class: "overview-kicker", text: "ACTIVITY MATRIX / 7 × 24" }), el("h2", { text: "مصفوفة النشاط" })),
        el("div", { class: "overview-segmented" },
          el("button", { class: state.analyticsHeatMode === "written" ? "active" : "", type: "button", text: "كتابي", "aria-pressed": String(state.analyticsHeatMode === "written"), onClick: () => { state.analyticsHeatMode = "written"; renderPage(); } }),
          el("button", { class: state.analyticsHeatMode === "voice" ? "active" : "", type: "button", text: "صوتي", "aria-pressed": String(state.analyticsHeatMode === "voice"), onClick: () => { state.analyticsHeatMode = "voice"; renderPage(); } }),
        ),
      ),
      cells,
      el("div", { class: "analytics-golden-hour" },
        el("span", { class: "analytics-golden-icon", text: "✦", "aria-hidden": "true" }),
        el("div", {},
          el("span", { class: "overview-kicker", text: "GOLDEN HOUR" }),
          el("strong", { text: golden?.day && golden.day !== "—" ? `${golden.day} · ${golden.window}` : "الساعة الذهبية بانتظار البيانات" }),
          el("small", { text: golden?.multiplier ? `${golden.multiplier}x المعدل — ${golden.tip}` : golden?.tip || "ستظهر التوصية بعد تسجيل نشاط كافٍ." }),
        ),
      ),
    );
  }
  function overviewAnalyticsChannels() {
    const traffic = state.analytics?.channels_traffic || {};
    const active = Array.isArray(traffic.active) ? traffic.active : [];
    const dead = Array.isArray(traffic.dead) ? traffic.dead : [];
    return el(
      "section",
      { class: "overview-pro-card analytics-channel-card" },
      el("div", { class: "overview-pro-card-head compact" },
        el("div", {}, el("span", { class: "overview-kicker", text: "TRAFFIC MONITOR" }), el("h2", { text: "حركة القنوات" })),
        el("span", { class: "overview-inline-label", text: `${analyticsNumber(active.length)} نشطة` }),
      ),
      active.length
        ? el("div", { class: "analytics-channel-list" }, ...active.map((channel, index) => el("div", { class: "analytics-channel-item" },
            el("span", { class: `analytics-rank rank-${index + 1}`, text: String(index + 1).padStart(2, "0") }),
            el("div", { class: "analytics-channel-copy" },
              el("div", {}, el("strong", { text: `#${channel.name}` }), el("small", { text: `${analyticsNumber(channel.count)} رسالة · ${analyticsNumber(channel.percentage)}%` })),
              el("i", {}, el("em", { style: `width:${Math.min(100, Number(channel.percentage) || 0)}%` })),
            ),
          )))
        : overviewSkeleton("ستظهر حركة القنوات بعد تسجيل الرسائل"),
      el("details", { class: "analytics-dead-channels" },
        el("summary", {}, el("span", { text: "قنوات خاملة / ميتة" }), el("b", { text: analyticsNumber(dead.length) })),
        dead.length
          ? el("div", { class: "analytics-dead-list" }, ...dead.slice(0, 12).map((channel) => el("div", {},
              el("span", { text: `#${channel.name}` }),
              el("small", { text: "0 رسالة في الفترة" }),
            )))
          : el("p", { text: "لا توجد قنوات خاملة ضمن القنوات المعروفة." }),
      ),
    );
  }
  function overviewQuickAccess() {
    const pinned = favoriteViews();
    const views = pinned.length ? pinned : ["commands", "tickets", "applications", "gaming", "security", "ai"];
    return el("section", { class: "pc3-quick-access" },
      el("header", { class: "pc3-section-heading" },
        el("div", {}, el("h2", { text: pinned.length ? "أقسامك المثبتة" : "وصول سريع" })),
        el("button", { type: "button", class: "pc3-tool-button", text: "كل الأقسام", onClick: openCommandPalette }),
      ),
      el("div", { class: "pc3-quick-grid" }, ...views.map(view =>
        el("button", { type: "button", class: "pc3-quick-card", onClick: () => navigateView(view) },
          navGlyph(view, viewLabels[view].icon),
          el("span", {}, el("strong", { text: viewLabels[view].label }), el("small", { text: viewLabels[view].hint })),
          el("span", { class: "pc3-quick-arrow", text: "‹", "aria-hidden": "true" }),
        ),
      )),
    );
  }
  function enhancedOverviewView() {
    const counts = state.stats?.counts || {};
    const members = state.guild?.members ?? counts.members ?? "—";
    const series = overviewSeriesData();
    const latest = series[series.length - 1];
    const updatedAt = state.stats?.updated_at || latest?.timestamp;
    return el(
      "section",
      { class: "overview-view overview-pro-view" },
      el("section", { class: "overview-command-center" },
        el("div", { class: "command-center-grid" },
          el("div", {},
            el("span", { class: "overview-kicker", text: "AIGES   /   COMMAND CENTER" }),
            el("h1", { text: "مركز القيادة" }),
            el("div", { class: "overview-live-meta" },
              el("span", { class: `overview-live-chip ${state.online ? "" : "offline"}` }, state.online ? "● LIVE" : "○ OFFLINE"),
              el("span", { text: updatedAt ? `آخر تحديث ${overviewTime(updatedAt)}` : "بانتظار القياسات" }),
            ),
          ),
          el("div", { class: "command-center-orb", "aria-hidden": "true" }, el("span", { class: "royal-monogram", text: "A" })),
        ),
        el("div", { class: "overview-command-actions" },
          el("button", { type: "button", text: "تحديث الآن", onClick: () => refreshDashboardStats(state.guild.id, true) }),
          el("button", { type: "button", text: "تخصيص العرض", onClick: pc3CustomizeOverview }),
        ),
      ),
      overviewAnalyticsToolbar(),
      overviewAnalyticsSummaryStrip(),
      overviewQuickAccess(),
      el("div", { class: "overview-pro-kpis" },
        overviewCounterCard("أعضاء السيرفر", members, "من Discord", "pink", "♟", "community"),
        overviewCounterCard("حسابات الاقتصاد", counts.economy_accounts ?? "—", "من قاعدة البيانات", "cyan", "◉", "economy"),
        overviewCounterCard("التذاكر المفتوحة", counts.tickets_active ?? "—", "من السيرفر", "red", "!", "tickets"),
        overviewCounterCard("الأوامر المفعلة", counts.commands_enabled ?? "—", "من سجل الأوامر", "purple", "✦", "commands"),
      ),
      el("div", { class: "overview-pro-grid overview-grid-primary" },
        overviewAnalyticsHealthPanel(),
        overviewTrafficChart(),
      ),
      el("div", { class: "overview-pro-grid overview-grid-secondary" },
        overviewActivityStream(),
        overviewTopMessengerPanel(),
      ),
      el("div", { class: "overview-pro-grid analytics-grid-bottom" },
        overviewAnalyticsHeatmap(),
        overviewAnalyticsChannels(),
      ),
      overviewChannelsPanel(),
    );
  }
  // Keep live forms mounted when switching sections. This avoids losing
  // unsaved input values and preserves existing API and validation handlers.
  const pc3SectionSelection = new Map();
  function workspaceSummary(label, value, detail = "") {
    return el("article", { class: "pc3-summary-card" },
      el("small", { text: label }),
      el("strong", { text: value == null ? "—" : String(value) }),
      detail ? el("span", { text: detail }) : null,
    );
  }
  function workspaceSections(namespace, sections) {
    const key = String(state.guild?.id || "") + ":" + namespace;
    let active = pc3SectionSelection.get(key) || sections[0][0];
    if (!sections.some(section => section[0] === active)) active = sections[0][0];
    const tabs = el("nav", { class: "pc3-section-tabs", "aria-label": "أقسام الصفحة" });
    const host = el("div", { class: "pc3-section-panels" });
    const select = selected => {
      pc3SectionSelection.set(key, selected);
      tabs.querySelectorAll("[data-pc3-section-tab]").forEach(button => {
        const current = button.dataset.pc3SectionTab === selected;
        button.setAttribute("aria-pressed", String(current));
        button.classList.toggle("active", current);
      });
      host.querySelectorAll(":scope > [data-pc3-section-panel]").forEach(panel => {
        panel.hidden = panel.dataset.pc3SectionPanel !== selected;
      });
    };
    sections.forEach(([id, title, content]) => {
      const panelId = "pc3-" + namespace + "-" + id;
      tabs.append(el("button", { type: "button", class: "pc3-section-tab", title:title, "data-pc3-section-tab": id,
        "aria-controls": panelId, text: title, onClick: () => select(id) }));
      host.append(el("section", { class: "pc3-section-panel", id: panelId, "data-pc3-section-panel": id }, content));
    });
    select(active);
    return el("div", { class: "pc3-section-workspace" }, tabs, host);
  }
  function settingsView() {
    const general = el("div", { class: "fields" });
    general.append(
      input("prefix", "بادئة الأوامر", "text", {
        minlength: "1",
        maxlength: "5",
        required: true,
      }),
    );
    const protect = el("div", { class: "security-settings-stack" }),
      switches = el("div", { class: "field wide security-toggle-list" });
    switches.append(
      toggle("anti_nuke", "حماية من التخريب الجماعي"),
      toggle("captcha_enabled", "تفعيل كابتشا التحقق"),
      toggle("anti_invites", "حظر دعوات Discord"),
      toggle("anti_links", "حظر الروابط المشبوهة"),
      toggle("anti_spam", "تفعيل رادار السبام"),
      toggle("anti_mass_mention", "حماية المنشن الجماعي"),
    );
    if (state.draft.anti_spam) {
      const spamFields = el("div", { class: "fields security-rule-grid" });
      spamFields.append(
        input("anti_spam_max_messages", "الحد الأقصى للرسائل", "number", { min: "1", max: "100" }),
        input("anti_spam_time_window_seconds", "النافذة الزمنية (ثوانٍ)", "number", { min: "1", max: "3600" }),
        settingSelect("anti_spam_action", "الإجراء التلقائي", [
          ["warn_delete", "حذف الرسائل وتنبيه"],
          ["timeout", "كتم مؤقت"],
          ["kick", "طرد"],
          ["ban", "حظر"],
        ]),
        ...(state.draft.anti_spam_action === "timeout"
          ? [input("anti_spam_timeout_duration_minutes", "مدة الكتم (دقائق)", "number", { min: "1", max: "10080" })]
          : []),
        multiSettingSelect(
          "anti_spam_ignored_role_ids",
          "الرتب المستثناة",
          "role",
          "أعضاء هذه الرتب لا تُطبّق عليهم حماية السبام.",
        ),
        multiSettingSelect(
          "anti_spam_ignored_channel_ids",
          "القنوات المستثناة",
          "channel",
          "اتركها فارغة لتطبيق الحماية على جميع القنوات.",
        ),
      );
      protect.append(
        securityAccordion(
          "anti-spam",
          "إعدادات رادار السبام",
          "الحدود، الإجراء، والاستثناءات",
          spamFields,
        ),
      );
    }
    if (state.draft.anti_mass_mention) {
      const mentionFields = el("div", { class: "fields security-rule-grid" });
      mentionFields.append(
        input("anti_mention_max_per_message", "أقصى منشن في الرسالة", "number", { min: "1", max: "100" }),
        toggle("anti_mention_target_enabled", "منع تكرار منشن نفس العضو"),
        ...(state.draft.anti_mention_target_enabled
          ? [
              input("anti_mention_target_max_repeats", "أقصى تكرار لنفس العضو", "number", { min: "1", max: "100" }),
              input("anti_mention_target_time_window_seconds", "نافذة تكرار المنشن (ثوانٍ)", "number", { min: "1", max: "3600" }),
            ]
          : []),
        settingSelect("anti_mention_action", "الإجراء التلقائي", [
          ["warn_delete", "حذف الرسائل وتنبيه"],
          ["timeout", "كتم مؤقت"],
          ["kick", "طرد"],
          ["ban", "حظر"],
        ]),
        ...(state.draft.anti_mention_action === "timeout"
          ? [input("anti_mention_timeout_duration_minutes", "مدة الكتم (دقائق)", "number", { min: "1", max: "10080" })]
          : []),
        multiSettingSelect(
          "anti_mention_ignored_role_ids",
          "الرتب المستثناة",
          "role",
          "مثل المشرفين أو فريق الإدارة.",
        ),
        multiSettingSelect(
          "anti_mention_ignored_channel_ids",
          "القنوات المستثناة",
          "channel",
          "لن تُحتسب المنشنات في القنوات المحددة.",
        ),
      );
      protect.append(
        securityAccordion(
          "anti-mention",
          "إعدادات حماية المنشن",
          "المنشن العام والتكرار الموجّه",
          mentionFields,
        ),
      );
    }
    protect.append(
      switches,
      input("anti_alt_days", "عمر الحساب الأدنى (أيام)", "number", { min: "0", max: "365" }),
      selector("captcha_role_id", "رتبة اجتياز الكابتشا", "role"),
      selector("log_channel_id", "قناة السجل", "channel"),
    );
    const managementRoles = el("div", { class: "fields security-rule-grid" });
    managementRoles.append(
      managementRoleSelect("admin", "رتبة AIGES Admin"),
      managementRoleSelect("moderator", "رتبة AIGES Moderator"),
      managementRoleSelect("staff", "رتبة AIGES Staff"),
      el("p", {
        class: "hint wide",
        text: "المالك وAdministrator يُحددان من Discord. هذه الرتب تضيف شروط AIGES فقط ولا تمنح صلاحيات Discord؛ تبقى صلاحيات Discord وترتيب الرتب شرطاً لكل إجراء. إذا تركت المستويات فارغة يستمر السلوك الحالي.",
      }),
    );
    protect.append(
      securityAccordion(
        "management-roles",
        "مستويات إدارة AIGES",
        "ربط رتبة مستقلة بكل مستوى في هذا السيرفر",
        managementRoles,
        false,
      ),
    );
    const econ = el("div", { class: "fields" }),
      tax = input("economy_tax", "ضريبة الاقتصاد", "number", { min: "0", max: "100", step: "0.5" });
    tax.classList.add("suffix");
    tax.append(el("span", { text: "%" }));
    econ.append(tax, input("daily_amount", "المبلغ اليومي", "number", { min: "0", max: "1000000", step: "1" }));
    return el(
      "section",
      { class: "settings-view" },
      el("div", { class: "section-intro" }, el("div", { class: "eyebrow", text: `${state.guild.name} / SETTINGS` }), el("h1", { text: "الإعدادات" }), el("p", { text: "الإعدادات المتقدمة للبوت والحماية والاقتصاد." })),
      workspaceSections("settings", [
      ["general", "عام", card("الإعدادات العامة", general)],
      ["security", "الحماية والرتب", card("الحماية", protect)],
      ["economy", "الاقتصاد", card("الاقتصاد", econ)],
      ["backup", "النسخ الاحتياطي", card(
        "النسخ الاحتياطي والاستعادة",
        el("p", { class: "hint", text: "نزّل نسخة كاملة من بيانات AIGES لهذا السيرفر أو استعد ملفاً سابقاً." }),
        el("button", {
          class: "btn ghost",
          type: "button",
          text: "فتح النسخ الاحتياطي",
          onClick: () => navigateView("backup"),
        }),
      )],
      ]),
      el("footer", { class: "footer", text: "الإعدادات تُحفظ في قاعدة بيانات البوت وتُطبّق على الميزات المرتبطة بها" }),
    );
  }
  function backupView() {
    const guildId = String(state.guild?.id || "");
    const selectedFileLabel = el("p", {
      class: "backup-file-meta",
      "aria-live": "polite",
      text: "لم يتم اختيار ملف.",
    });
    const fileInput = el("input", {
      class: "backup-file-input",
      type: "file",
      accept: ".json,application/json",
      "aria-label": "اختيار ملف نسخة AIGES",
      hidden: true,
    });
    const restoreButton = el("button", {
      class: "btn danger",
      type: "button",
      text: "استعادة بيانات السيرفر",
      disabled: true,
    });
    let selectedFile = null;

    fileInput.addEventListener("change", () => {
      selectedFile = fileInput.files?.[0] || null;
      if (!selectedFile) {
        selectedFileLabel.textContent = "لم يتم اختيار ملف.";
        restoreButton.disabled = true;
        return;
      }
      const jsonFile = selectedFile.name.toLowerCase().endsWith(".json")
        || selectedFile.type === "application/json";
      if (!jsonFile) {
        selectedFile = null;
        fileInput.value = "";
        selectedFileLabel.textContent = "اختر ملف JSON صادرًا من لوحة AIGES.";
        restoreButton.disabled = true;
        toast("صيغة الملف غير مدعومة؛ اختر نسخة JSON.", "warn");
        return;
      }
      if (selectedFile.size > 64 * 1024 * 1024) {
        selectedFile = null;
        fileInput.value = "";
        selectedFileLabel.textContent = "حجم الملف أكبر من الحد المسموح (64 ميغابايت).";
        restoreButton.disabled = true;
        toast("حجم ملف النسخة أكبر من 64 ميغابايت.", "warn");
        return;
      }
      const sizeMb = (selectedFile.size / (1024 * 1024)).toFixed(2);
      selectedFileLabel.textContent = `${selectedFile.name} · ${sizeMb} ميغابايت`;
      restoreButton.disabled = false;
    });

    const downloadButton = el("button", {
      class: "btn primary backup-download-button",
      type: "button",
      text: "تنزيل نسخة كاملة",
      onClick: async (event) => {
        const button = event.currentTarget;
        const originalText = button.textContent;
        button.disabled = true;
        button.textContent = "جارٍ إنشاء النسخة…";
        try {
          const response = await api(`api/guild/${guildId}/backup`, { cache: "no-store" });
          if (!response.ok) {
            const payload = await response.clone().json().catch(() => ({}));
            throw new Error(typeof payload.error === "string" ? payload.error : "تعذر تنزيل النسخة.");
          }
          const blob = await response.blob();
          const filename = response.headers.get("Content-Disposition")
            ?.match(/filename="([^"]+)"/i)?.[1] || `aiges-guild-${guildId}.json`;
          const objectUrl = URL.createObjectURL(blob);
          const link = document.createElement("a");
          link.href = objectUrl;
          link.download = filename;
          document.body.append(link);
          link.click();
          link.remove();
          setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
          toast("تم تنزيل نسخة السيرفر على جهازك.", "success");
        } catch (error) {
          if (error.message !== "unauth") {
            toast(error.message || "تعذر إنشاء النسخة الاحتياطية.", "warn");
          }
        } finally {
          button.disabled = false;
          button.textContent = originalText;
        }
      },
    });
    const chooseFileButton = el("button", {
      class: "btn ghost",
      type: "button",
      text: "اختيار ملف النسخة",
      onClick: () => fileInput.click(),
    });

    restoreButton.addEventListener("click", async () => {
      if (!selectedFile || restoreButton.disabled) return;
      const confirmed = window.confirm(
        `سيتم استبدال جميع بيانات AIGES المحفوظة لسيرفر «${state.guild?.name || guildId}» ` +
        "بالبيانات الموجودة في هذا الملف. لن تتغير بيانات السيرفرات الأخرى. " +
        "قد تحتوي النسخة على سجلات ومحتوى محفوظ؛ هل تريد المتابعة؟",
      );
      if (!confirmed) return;

      restoreButton.disabled = true;
      const originalText = restoreButton.textContent;
      restoreButton.textContent = "جارٍ التحقق والاستعادة…";
      const url = `api/guild/${guildId}/backup/restore`;
      const options = {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": state.session?.csrf || "",
        },
        body: selectedFile,
      };
      try {
        let response = await api(url, options);
        if (response.status === 403) {
          const payload = await response.clone().json().catch(() => ({}));
          if (payload.error === "csrf" && await refreshSession()) {
            options.headers["X-CSRF-Token"] = state.session?.csrf || "";
            response = await api(url, options);
          }
        }
        if (!response.ok) {
          const payload = await response.clone().json().catch(() => ({}));
          const knownErrors = {
            backup_must_be_json: "اختر ملف JSON صالحاً.",
            backup_too_large: "حجم ملف النسخة أكبر من 64 ميغابايت.",
            backup_file_required: "اختر ملف النسخة أولاً.",
            csrf: "انتهت صلاحية الحماية؛ حدّث الصفحة وحاول مجدداً.",
          };
          throw new Error(
            knownErrors[payload.error] ||
            (typeof payload.error === "string" ? payload.error : "تعذر استعادة النسخة."),
          );
        }
        toast("تمت استعادة بيانات السيرفر. سيتم تحديث اللوحة الآن.", "success", 6000);
        setTimeout(() => location.reload(), 1200);
      } catch (error) {
        if (error.message !== "unauth") {
          toast(error.message || "تعذر استعادة النسخة.", "warn", 6000);
        }
        restoreButton.disabled = !selectedFile;
        restoreButton.textContent = originalText;
      }
    });

    return el(
      "section",
      { class: "backup-view" },
      el(
        "div",
        { class: "section-intro" },
        el("div", { class: "eyebrow", text: `${state.guild?.name || "السيرفر"} / BACKUP` }),
        el("h1", { text: "النسخ الاحتياطي والاستعادة" }),
        el("p", { text: "احفظ بيانات AIGES لهذا السيرفر واستعدها عند الحاجة." }),
      ),
      el(
        "aside",
        { class: "backup-scope-callout", role: "note" },
        el("span", { class: "backup-scope-icon", text: "i", "aria-hidden": "true" }),
        el(
          "div",
          {},
          el("strong", { text: "النطاق: هذا السيرفر فقط" }),
          el("p", {
            text: "النسخة تشمل إعدادات البوت والسجلات والمستويات والاقتصاد والتذاكر والتسجيلات والصور والبيانات الأخرى المرتبطة بهذا السيرفر. لا تشمل بيانات السيرفرات الأخرى أو تفضيلات الحساب الشخصية أو التعريفات المشتركة بين السيرفرات.",
          }),
        ),
      ),
      el(
        "div",
        { class: "backup-actions-grid" },
        card(
          "إنشاء نسخة احتياطية",
          el("p", { class: "hint", text: "سيُنزّل ملف JSON مباشرة إلى جهازك، ولن يُحفظ على خادم AIGES أو في Git." }),
          el("div", { class: "backup-card-actions" }, downloadButton),
        ),
        card(
          "استعادة نسخة",
          el("p", { class: "hint", text: "اختر ملف JSON من AIGES. يتحقق الخادم من سلامته ومن تطابق السيرفر قبل أي تغيير." }),
          fileInput,
          el("div", { class: "backup-card-actions" }, chooseFileButton, restoreButton),
          selectedFileLabel,
        ),
      ),
      el(
        "div",
        { class: "backup-warning", role: "alert" },
        el("strong", { text: "تنبيه قبل الاستعادة" }),
        el("p", {
          text: "الاستعادة تستبدل بيانات AIGES الحالية لهذا السيرفر بالكامل، ولا يمكن التراجع عنها من داخل اللوحة. ستُرفض النسخة التالفة أو التابعة لسيرفر آخر دون تعديل البيانات.",
        }),
      ),
    );
  }
  function gamingView() {
    const filters=state.arcadeFilters;
    const games=[...state.arcadeSettings,...state.arcadePartyGames.map(g=>({...g,runtime:"party"}))];
    const gameName=key=>games.find(g=>g.key===key)?.name||String(key||"لعبة");
    const familyName={room:"غرف تنافسية",live:"ألعاب جماعية",party:"ألعاب الروم"};
    const panel=(title,desc,...nodes)=>el("section",{class:"arcade-panel"},el("header",{class:"arcade-panel-head"},el("h3",{text:title}),el("p",{text:desc})),...nodes);
    const channels = state.meta?.channels || [];
    const channelOptions = channels
      .map((channel) => el("option", {
        value: channel.id,
        text: `#${channel.name}${channel.type && channel.type !== "text" ? ` (${channel.type})` : ""}`,
      }));
    const form = el(
      "form",
      { class: "fields gaming-deploy-form" },
      el("label", {}, el("span", { text: "عنوان السكريم" }), el("input", { name: "title", required: true, maxlength: "150", placeholder: "Friday Night Scrim" })),
      el("label", {}, el("span", { text: "اللعبة" }), el("input", { name: "game_type", required: true, maxlength: "80", placeholder: "Valorant / PUBG / FIFA" })),
      el("label", {}, el("span", { text: "القناة" }), el("select", { name: "target_channel_id", required: true }, el("option", { value: "", text: "اختر قناة النشر" }), channelOptions)),
      el("label", {}, el("span", { text: "حجم الفريق" }), el("input", { name: "team_size", type: "number", min: "1", max: "16", value: "5" })),
      el("label", {}, el("span", { text: "عدد المقاعد" }), el("input", { name: "max_slots", type: "number", min: "1", max: "128", value: "8" })),
      el("button", { class: "btn primary", type: "submit", text: "نشر لوحة سكريم" }),
    );
    form.onsubmit = async (event) => {
      event.preventDefault();
      const body = Object.fromEntries(new FormData(form).entries());
      body.team_size = Number(body.team_size);
      body.max_slots = Number(body.max_slots);
      const button = event.submitter || form.querySelector("button[type=submit]");
      if (button) button.disabled = true;
      try {
        const response = await writeApi(`api/guild/${state.guild.id}/gaming/deploy`, body);
        const data = await readJson(response, {});
        if (!response.ok) {
          toast(data.fields ? Object.values(data.fields)[0] : "تعذر نشر لوحة السكريم", "warn");
          return;
        }
        toast("✅ نُشرت لوحة السكريم في Discord", "success", 3000);
        await refreshGaming();
      } catch (error) {
        if (error.message !== "unauth") toast("تعذر نشر لوحة السكريم", "warn");
      } finally {
        if (button) button.disabled = false;
      }
    };
    const list = el("div", { class: "gaming-list" });
    if (!state.gaming.length) {
      list.append(el("div", { class: "empty studio-empty", text: "لا توجد لوحات سكريم محفوظة بعد" }));
    } else {
      state.gaming.forEach((scrim) => {
        const closed = !scrim.is_active;
        const registrations = scrim.registrations || [];
        const roster = registrations.length
          ? registrations.map((item) => `#${item.slot_number} ${item.team_name}${item.checked_in ? " ✅" : ""}`).join(" · ")
          : "لا توجد فرق مسجلة";
        const actions = [];
        if (!closed) {
          actions.push(el("button", {
            class: "btn danger",
            type: "button",
            text: "إغلاق التسجيل",
            onClick: async (event) => {
              if (!confirm(`إغلاق سكريم «${scrim.title}»؟`)) return;
              const button = event.currentTarget;
              button.disabled = true;
              try {
                const response = await writeApi(`api/guild/${state.guild.id}/gaming/close`, { scrim_id: scrim.id });
                if (response.ok) {
                  toast("تم إغلاق السكريم", "success", 2500);
                  await refreshGaming();
                } else toast("تعذر إغلاق السكريم", "warn");
              } catch (error) {
                if (error.message !== "unauth") toast("تعذر إغلاق السكريم", "warn");
              } finally {
                button.disabled = false;
              }
            },
          }));
          actions.push(el("button", {
            class: "btn ghost",
            type: "button",
            text: "إرسال بيانات الغرفة",
            onClick: () => openCredentialPrompt(scrim.id),
          }));
        }
        list.append(el("article", { class: `overview-panel gaming-card ${closed ? "is-closed" : ""}` },
          el("div", { class: "gaming-card-head" },
            el("div", {}, el("span", { class: "eyebrow", text: `${scrim.game_type} / ${closed ? "CLOSED" : "LIVE"}` }), el("h3", { text: scrim.title })),
            el("strong", { text: `${scrim.occupied_slots || 0}/${scrim.max_slots}` }),
          ),
          el("p", { class: "muted", text: `حجم الفريق ${scrim.team_size} · ${roster}` }),
          el("div", { class: "gaming-card-actions" }, actions),
        ));
      });
    }
    const gameList = el("div", { class: "gaming-list" });
    if (!state.gameSessions.length) {
      gameList.append(el("div", {
        class: "empty studio-empty",
        text: "لا توجد مباريات تفاعلية جارية. شغّل /game xo من Discord لبدء مباراة.",
      }));
    } else {
      state.gameSessions.forEach((session) => {
        const gameLabel = gameName(session.game_key);
        const players = (session.players || []).map((id, index) => `لاعب ${index + 1}: ${id}`).join(" · ");
        const turn = session.current_player_id
          ? `الدور الحالي: ${session.current_player_id}`
          : "لا يوجد دور نشط";
        gameList.append(el("article", { class: "overview-panel gaming-card" },
          el("div", { class: "gaming-card-head" },
            el("div", {},
              el("span", { class: "eyebrow", text: `${gameLabel} / LIVE` }),
              el("h3", { text: `مباراة تفاعلية #${session.id}` }),
            ),
            el("strong", { text: `${(session.players || []).length} لاعب` }),
          ),
          el("p", { class: "muted", text: `${players} · ${turn}` }),
        ));
      });
    }
    const rooms = el("div", { class: "gaming-list" });
    if (!state.arcadeRooms.length) rooms.append(el("p",{class:"muted",text:"لا توجد غرف انتظار نشطة. افتح /arcade من Discord."}));
    state.arcadeRooms.forEach(room => {
      const button = el("button",{class:"btn",type:"button",text:"إغلاق الغرفة",onClick:async()=>{
        if(!confirm("إغلاق غرفة الانتظار؟")) return;
        try {
          const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/close`,{room_id:room.id});
          if(!response.ok) {toast("تعذر إغلاق الغرفة");return;}
          await refreshGaming();
        } catch(error) {toast("تعذر إغلاق الغرفة");}
      }});
      rooms.append(el("article",{class:"overview-panel gaming-card"},
        el("h3",{text:gameName(room.game_key)}),
        el("p",{class:"muted",text:`${room.player_count}/${room.capacity} لاعب · ${room.locked?"بدعوة":"عامة"} · قناة ${room.channel_id}`}),button));
    });
    const arcadeBanner = (key, title) => el("img", {
      src: `static/arcade-${encodeURIComponent(key)}.png`,
      alt: title, loading: "lazy", decoding: "async",
      class:"arcade-cover-image",
      onError: event => { event.currentTarget.hidden=true; },
    });
    const controls=el("div",{class:"arcade-catalog"});
    const catalogGrid=el("div",{class:"arcade-catalog-grid"});
    const rewardList=el("div",{class:"arcade-reward-grid"});
    const visibleCount=el("span",{class:"arcade-muted"});
    const emptySearch=el("p",{class:"arcade-empty",text:"لا توجد ألعاب تطابق البحث."});
    const search=el("input",{type:"search",value:filters.query,placeholder:"ابحث باسم اللعبة أو الاختصار…","aria-label":"البحث عن لعبة"});
    const family=el("select",{"aria-label":"فئة الألعاب"},...[[ "all","كل الألعاب"],["live","الجماعية"],["room","غرف المنافسات"],["party","ألعاب الروم"]].map(([value,text])=>el("option",{value,text,selected:filters.family===value})));
    const gameCards=[];
    const filterGames=()=>{
      filters.query=search.value;filters.family=family.value;
      let count=0;
      gameCards.forEach(({card,game})=>{
        const q=search.value.trim().toLowerCase();
        card.hidden=(family.value!=="all"&&game.family!==family.value)||Boolean(q&&![game.name,game.key,...(game.aliases||[])].join(" ").toLowerCase().includes(q));
        if(!card.hidden)count++;
      });
      visibleCount.textContent=count+" من "+games.length+" لعبة";
      emptySearch.hidden=count!==0;
    };
    search.addEventListener("input",filterGames);
    family.addEventListener("change",filterGames);
    controls.append(el("div",{class:"arcade-toolbar"},search,family,visibleCount),el("p",{class:"arcade-help",text:"افتح إعدادات اللعبة لتعديل اسمها واختصاراتها. افصل الاختصارات بفاصلة. تعطيل اللعبة يمنع بدء مباريات جديدة ولا يحذف السجلات."}),catalogGrid,emptySearch);
    games.forEach(game=>{
      const name=el("input",{type:"text",maxLength:64,value:game.name});
      const aliases=el("input",{type:"text",value:(game.aliases||[]).map(a=>"."+a).join("، "),placeholder:".مافيا، .mafia"});
      const enabled=el("input",{type:"checkbox",checked:game.enabled});
      const save=el("button",{class:"btn",type:"button",text:"حفظ اللعبة",onClick:async()=>{
        const list=aliases.value.split(/[,،]/).map(x=>x.trim().replace(/^\./,"")).filter(Boolean);
        if(!name.value.trim()||name.value.trim().length>64||list.length>8)return toast("تحقق من الاسم والاختصارات (8 كحد أقصى)");
        try{
          const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/catalog`,{family:game.family,game_key:game.key,name:name.value.trim(),aliases:list,enabled:enabled.checked});
          if(!response.ok)return toast("تعذر الحفظ: تحقق من الاسم أو تعارض الاختصارات");
          await refreshGaming();
        }catch(error){toast("تعذر حفظ اللعبة");}
      }});
      const reset=el("button",{class:"btn",type:"button",text:"استعادة الاسم والاختصارات الأصلية",onClick:()=>{
        name.value=game.default_name;
        aliases.value=game.default_aliases.map(a=>"."+a).join("، ");
      }});
      const rewardInput=el("input",{type:"number",min:0,max:100,step:1,value:game.reward_coins??0,"aria-label":"مكافأة الفوز"});
      const rewardSave=el("button",{class:"btn",type:"button",text:"حفظ المكافأة",onClick:async()=>{
        try{
          const coins=Number(rewardInput.value);
          if(rewardInput.value.trim()===""||!Number.isInteger(coins)||coins<0||coins>100)return toast("المكافأة من 0 إلى 100");
          const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/reward`,{game_key:game.key,coins});
          if(!response.ok)return toast("تعذر حفظ المكافأة");
          await refreshGaming();
        }catch(error){toast("تعذر حفظ المكافأة");}
      }});
      const key=game.family+":"+game.key;
      const edit=el("details",{class:"arcade-game-edit",open:filters.expanded===key},el("summary",{text:"إعدادات اللعبة"}),el("div",{class:"arcade-game-form"},el("label",{},"اسم العرض",name),el("label",{},"اختصارات التشغيل",aliases),el("label",{},enabled," السماح باللعب"),el("div",{class:"arcade-actions"},save,reset)));
      edit.addEventListener("toggle",()=>{if(edit.open)filters.expanded=key;else if(filters.expanded===key)filters.expanded="";});
      const gameCard=el("article",{class:"arcade-game-card"},
        el("div",{class:"arcade-cover"},el("strong",{text:game.key.toUpperCase().replaceAll("_"," ")}),game.runtime==="party"?null:arcadeBanner(game.key,game.name)),
        el("div",{class:"arcade-game-info"},el("div",{class:"arcade-game-meta"},el("span",{text:familyName[game.family]||"ألعاب"}),el("span",{class:game.enabled?"arcade-on":"arcade-off",text:game.enabled?"مفعلة":"معطلة"})),el("h3",{text:game.name}),el("p",{class:"muted",text:game.runtime==="party"?"منافسة داخل القناة":game.min_players+"–"+game.max_players+" لاعب"}),el("p",{class:"arcade-aliases",text:(game.aliases||[]).map(a=>"."+a).join(" · ")||"بدون اختصارات"})),edit);
      gameCards.push({card:gameCard,game});catalogGrid.append(gameCard);
      if(game.runtime==="durable")rewardList.append(el("article",{class:"arcade-reward-item"},el("strong",{text:game.name}),el("label",{},"عملات لكل فوز",rewardInput),rewardSave));
    });
    filterGames();
    const studio=el("div",{class:"gaming-list"});
    const studioSelect=el("select",{"aria-label":"اختر لعبة للاستوديو"},...state.arcadeStudio.map(p=>el("option",{value:p.game_key,text:gameName(p.game_key),selected:p.game_key===filters.studio})));
    const studioFields=el("div",{class:"arcade-studio-fields"});
    const loadStudio=()=>{
      studioFields.replaceChildren();
      const p=state.arcadeStudio.find(g=>g.game_key===studioSelect.value);
      if(!p){studioFields.append(el("p",{class:"arcade-empty",text:"لا توجد ألعاب متاحة للاستوديو."}));return;}
      filters.studio=p.game_key;
      const useAccent=el("input",{type:"checkbox",checked:Boolean(p.accent)});
      const useSecondary=el("input",{type:"checkbox",checked:Boolean(p.secondary)});
      const accent=el("input",{type:"color",value:p.accent||"#53e6f6"});
      const secondary=el("input",{type:"color",value:p.secondary||"#fa77aa"});
      const motion=el("input",{type:"checkbox",checked:p.motion!==false});
      const mode=el("select",{},...(p.game_key==="xo"?[["tactical","Neon Battle 3×3"],["grand","Grand Arena 5×5"],["classic","Classic"]]:[["modern","Eclipse — القدرات الجديدة"],["classic","القواعد الكلاسيكية"]]).map(([value,text])=>el("option",{value,text,selected:p.mode===value})));
      const roundMotion=el("input",{type:"checkbox",checked:p.round_motion===true});
      const preview=el("div",{style:"padding:24px;border:1px solid #53667f;border-radius:16px;min-height:100px;background:#101d32;color:white"},el("strong",{text:"AIGES ECLIPSE"}),el("p",{text:"معاينة الألوان التقريبية"}));
      const paint=()=>{preview.style.borderColor=useAccent.checked?accent.value:"#53667f";preview.style.background="linear-gradient(135deg,"+(useAccent.checked?accent.value+"55":"#101d32")+","+(useSecondary.checked?secondary.value+"44":"#151d31")+")";};
      for(const input of [useAccent,useSecondary,accent,secondary])input.addEventListener("input",paint);
      paint();
      const ruleLabels={freeze:"تجميد الخانات",move_cap:"حد الحركات (0 = تلقائي)",flip:"قلب الجاذبية",boost:"مضاعفة الزوج",trap:"خلط البطاقات",heal:"استعادة الصحة",double:"ضربة مزدوجة",shield:"درع",reroll:"إعادة الرمي",critical:"الضربة الحرجة",health:"الصحة الابتدائية (النمط المطور)",round_cap:"الحد الأقصى للجولات (النمط المطور)",fifty:"حذف إجابتين",rounds:"عدد الجولات (النمط المطور للكلاسيكية)",hint:"كشف حرف",reveal:"كشف حرفين",night_seconds:"مدة الليل (ثانية)",day_seconds:"مدة النهار (ثانية)",trial_seconds:"مدة المحاكمة (ثانية)",turn_seconds:"مدة القرار (ثانية)",bid_seconds:"نافذة المزايدة (ثانية)",heavy_anvil:"القرص الحديدي",freeze_column:"تجميد عمود",disk_bomb:"قنبلة اللعبة",gravity_shift:"قلب الجاذبية",swap:"تبديل ورقة UNO",idle_seconds:"مهلة عدم النشاط (ثانية)",music_min_seconds:"أقل مدة للموسيقى",music_max_seconds:"أطول مدة للموسيقى",seating_seconds:"مدة اختيار الكرسي"};
      const ruleControls={};
      const ruleBox=el("div",{class:"arcade-form-grid"},el("h3",{text:"قواعد المباراة والقدرات"}),el("p",{class:"muted",text:"تطبق على المباريات المحلية الجديدة. الحقول المرتبطة بالنمط المطور لا تغير القواعد الكلاسيكية أو البطولات."}));
      Object.entries(p.rule_fields||{}).forEach(([key,spec])=>{
        const value=p.rules?.[key]??spec.default;
        const input=spec.type==="bool"?el("input",{type:"checkbox",checked:value}):el("input",{type:"number",min:spec.min,max:spec.max,step:spec.step,value});
        ruleControls[key]={input,spec};
        ruleBox.append(el("label",{},ruleLabels[key]||key,input));
      });
      ruleBox.append(el("button",{class:"btn",type:"button",text:"استعادة القواعد الافتراضية",onClick:()=>{Object.values(ruleControls).forEach(({input,spec})=>{if(spec.type==="bool")input.checked=spec.default;else input.value=spec.default;});}}));
      const actualPreview=el("img",{alt:"معاينة محرك ECLIPSE",style:"width:100%;height:auto;border-radius:14px;display:none"});
      const selectedVisuals=()=>({game_key:p.game_key,accent:useAccent.checked?accent.value:null,secondary:useSecondary.checked?secondary.value:null,motion:motion.checked,round_motion:roundMotion.checked,mode:p.mode===null?null:mode.value});
      const previewButton=el("button",{class:"btn",type:"button",text:"معاينة فعلية للوحة اللعبة",onClick:async()=>{
        previewButton.disabled=true;
        try{const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/preview`,selectedVisuals());
          if(!response.ok)return toast("تعذر إنشاء المعاينة");
          const result=await readJson(response,{});
          if(!["image/jpeg","image/gif"].includes(result.mime)||typeof result.data!=="string")return toast("تعذر قراءة المعاينة");
          actualPreview.src="data:"+result.mime+";base64,"+result.data;actualPreview.style.display="block";
        }catch(error){toast("تعذر إنشاء المعاينة");}finally{previewButton.disabled=false;}
      }});
      const assetBox=el("div",{class:"arcade-assets"},el("h3",{text:"AIGES ASSET STUDIO"}),el("p",{class:"muted",text:"رفع حتى 4MiB. الغلاف ثابت، والخلفية المتحركة تُختصر إلى ستة إطارات. تحفظ الأصول مباشرة لهذا السيرفر."}));
      for(const [kind,label] of [["background","خلفية لوحة اللعب"],["cover","غلاف اللعبة"]]){
        const meta=p.assets?.[kind];
        const picker=el("input",{type:"file",accept:"image/png,image/jpeg,image/webp,image/gif"});
        const status=el("p",{class:"muted",text:meta?Math.ceil(meta.size/1024)+" KiB · "+meta.frames+" إطار":kind==="background"&&p.has_background?"خلفية قديمة محفوظة":"التصميم الأصلي"});
        const thumbnail=meta?el("img",{src:`api/guild/${state.guild.id}/gaming/arcade/assets/${p.game_key}/${kind}`,alt:label,loading:"lazy",style:"width:100%;max-width:320px;height:auto;border-radius:10px"}):null;
        const uploadAsset=el("button",{class:"btn",type:"button",text:"رفع "+label,onClick:async()=>{
          const file=picker.files?.[0];if(!file)return toast("اختر ملفًا");
          if(file.size>4*1024*1024)return toast("الحد الأقصى 4MiB");
          uploadAsset.disabled=true;
          try{const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file);});
            const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/assets`,{action:"upload",game_key:p.game_key,kind,data:String(data).split(",")[1]});
            if(!response.ok)return toast("تعذر رفع الأصل: تحقق من حجم الصورة أو حصة التخزين");
            await refreshGaming();
          }catch(error){toast("تعذر رفع الأصل");}finally{uploadAsset.disabled=false;}
        }});
        const removeAsset=el("button",{class:"btn",type:"button",text:"استعادة الأصل الافتراضي",onClick:async()=>{
          try{const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/assets`,{action:"remove",game_key:p.game_key,kind});if(!response.ok)return toast("تعذر الحذف");await refreshGaming();}catch(error){toast("تعذر الحذف");}
        }});
        assetBox.append(el("article",{class:"arcade-asset"},el("h4",{text:label}),status,thumbnail,picker,el("div",{class:"arcade-actions"},uploadAsset,removeAsset)));
      }
      const saveStudio=el("button",{class:"btn",type:"button",text:"حفظ إعدادات Game Studio",onClick:async()=>{
        const body=selectedVisuals();
        body.rules={};
        for(const [key,{input,spec}] of Object.entries(ruleControls)){
          const value=spec.type==="bool"?input.checked:Number(input.value);
          if(spec.type!=="bool"&&(input.value.trim()===""||!Number.isInteger(value)||value<spec.min||value>spec.max||(value-spec.min)%spec.step!==0))return toast("تحقق من "+(ruleLabels[key]||key));
          body.rules[key]=value;
        }
        try{const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/studio`,body);if(!response.ok)return toast("تعذر الحفظ: تحقق من الألوان والصورة");await refreshGaming();}catch(error){toast("تعذر حفظ Game Studio");}
      }});
      const visual=el("div",{class:"arcade-two-col"},el("div",{class:"arcade-stack"},preview,previewButton,actualPreview),el("div",{class:"arcade-form-grid"},el("label",{},useAccent," لون أساسي مخصص",accent),el("label",{},useSecondary," لون ثانوي مخصص",secondary),el("label",{},motion," تفعيل GIF للانتصار والحركة"),el("label",{},roundMotion," حركة اللوحة أثناء اللعب")));
      const rules=el("div",{class:"arcade-stack"},p.mode===null?null:el("label",{},"نمط اللعب الافتراضي للمباريات الجديدة",mode),ruleBox);
      const sections={visual,rules,assets:assetBox};
      const tabs=el("div",{class:"arcade-inner-nav",role:"group","aria-label":"أقسام الاستوديو"});
      const content=el("div",{class:"arcade-inner-content"});
      const show=key=>{if(!sections[key])key="visual";filters.studioTab=key;content.replaceChildren(sections[key]);for(const button of tabs.children)button.setAttribute("aria-pressed",String(button.dataset.key===key));};
      for(const [key,title] of [["visual","المظهر والحركة"],["rules","القواعد والقدرات"],["assets","الأغلفة والخلفيات"]])tabs.append(el("button",{type:"button","data-key":key,text:title,onClick:()=>show(key)}));
      saveStudio.classList.add("primary");
      studioFields.append(tabs,content,el("div",{class:"arcade-savebar"},el("p",{class:"muted",text:"حفظ المظهر والقواعد معًا؛ الملفات تحفظ مباشرة عند رفعها أو حذفها."}),saveStudio));
      show(filters.studioTab);
    };
    studioSelect.addEventListener("change",loadStudio);
    studio.append(el("label",{},"اختر اللعبة",studioSelect),el("p",{class:"arcade-help",text:"التخصيص لهذا السيرفر فقط. الجماعية تطبقه في المباراة الجديدة؛ الكلاسيكية عند تحديث اللوحة. قواعد البطولات والعالم لا تتغير."}),studioFields);
    loadStudio();
    const aiBox=el("div",{class:"gaming-list"});
    const aiSelect=el("select",{},...state.arcadeAI.map((p,i)=>el("option",{value:String(i),selected:filters.ai===p.family+":"+p.key,text:(familyName[p.family]||"ألعاب")+" · "+gameName(p.key)})));
    const aiFields=el("div",{class:"arcade-form-grid"});
    const showAI=()=>{
      aiFields.replaceChildren();
      const p=state.arcadeAI[Number(aiSelect.value)];if(!p){aiFields.append(el("p",{class:"arcade-empty",text:"لا توجد إعدادات كمبيوتر متاحة."}));return;}
      filters.ai=p.family+":"+p.key;
      const enabled=el("input",{type:"checkbox",checked:p.enabled});
      const maximum=el("input",{type:"number",min:0,max:p.capacity,step:1,value:p.max_bots});
      const count=el("input",{type:"number",min:0,max:p.capacity,step:1,value:p.default_bots});
      const level=el("select",{},...([["easy","سهل"],["medium","متوسط"],["hard","صعب"],["mixed","مختلط"]].map(([value,text])=>el("option",{value,text,selected:p.level===value}))));
      const save=el("button",{class:"btn",type:"button",text:"حفظ سياسة الكمبيوتر",onClick:async()=>{
        const max=Number(maximum.value),n=Number(count.value);
        if(!Number.isInteger(max)||!Number.isInteger(n)||n<0||n>max||max>p.capacity)return toast("تحقق من عدد المقاعد");
        try{const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/ai`,{family:p.family,key:p.key,enabled:enabled.checked,max_bots:max,default_bots:n,level:level.value});
          if(!response.ok)return toast("تعذر حفظ الإعدادات");await refreshGaming();
        }catch(error){toast("تعذر حفظ السياسة");}
      }});
      aiFields.append(el("label",{},enabled," السماح بالكمبيوتر"),el("label",{},"أقصى عدد ("+p.capacity+")",maximum),el("label",{},"العدد الافتراضي",count),el("label",{},"الصعوبة",level),save);
    };
    aiSelect.addEventListener("change",showAI);
    aiBox.append(el("p",{class:"muted",text:"الكمبيوتر محلي وشخصياته متنوعة. المباريات معه ودية ولا تمنح تصنيفًا أو عملات. عدد افتراضي صفر يحافظ على المباريات العادية. /game smart للغرف المختلطة، /game party_ai للروم."}),aiSelect,aiFields);showAI();
    const partyEnabled=el("input",{type:"checkbox",checked:state.arcadeParty.enabled!==false});
    const partySeconds=el("input",{type:"number",min:10,max:90,step:1,value:state.arcadeParty.seconds??30});
    const partyRounds=el("input",{type:"number",min:1,max:10,step:1,value:state.arcadeParty.rounds??5});
    const party=el("div",{class:"gaming-list"},
      el("p",{text:"AIGES PARTY · ألعاب مباشرة لكل أعضاء الروم. شغّل /game party من Discord."}),
      el("label",{},partyEnabled," تفعيل ألعاب الروم"),
      el("label",{},"مدة الجولة بالثواني",partySeconds),
      el("label",{},"عدد الجولات (حتى المتاح في بنك الأسئلة)",partyRounds),
      el("button",{class:"btn",type:"button",text:"حفظ إعدادات الروم",onClick:async()=>{
        const seconds=Number(partySeconds.value),rounds=Number(partyRounds.value);
        if(!Number.isInteger(seconds)||seconds<10||seconds>90||!Number.isInteger(rounds)||rounds<1||rounds>10)return toast("تحقق من وقت الجولة وعدد الجولات");
        try{
          const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/party`,{enabled:partyEnabled.checked,seconds,rounds});
          if(!response.ok)return toast("تعذر حفظ ألعاب الروم");
          await refreshGaming();
        }catch(error){toast("تعذر حفظ ألعاب الروم");}
      }}),
      el("p",{class:"muted",text:"تعديل الأسماء والاختصارات والتفعيل من تبويب مكتبة الألعاب."}),
      el("h3",{text:"متصدرو ألعاب الروم"}),...state.arcadePartyRank.map((row,i)=>el("p",{text:`#${i+1} · ${row.user_id} · ${row.points} نقطة`})));
    const geo=el("div",{class:"gaming-list"});
    const geoFields={};
    for(const [key,label,min,max,def] of [["rounds","الجولات",1,10,6],["seconds","وقت التخمين بالثواني",10,90,30],["lobby_seconds","مدة اللوبي",15,120,45],["points","أقصى نقاط الجولة",10,1000,1000],["cutoff_km","المسافة التي تصبح عندها النقاط صفراً (كم)",500,10000,5000]]){
      const input=el("input",{type:"number",min,max,step:1,value:state.arcadeGeo[key]??def});
      geoFields[key]={input,min,max};geo.append(el("label",{},label,input));
    }
    const hints=el("input",{type:"checkbox",checked:state.arcadeGeo.hints!==false});
    const source=el("select",{},el("option",{value:"auto",text:"Mapillary عند توفر المفتاح + Wikimedia احتياطي",selected:state.arcadeGeo.source!=="commons"}),el("option",{value:"commons",text:"Wikimedia Commons فقط",selected:state.arcadeGeo.source==="commons"}));
    geo.append(el("label",{},hints," السماح بالتلميحات (خصم 25%)"),el("label",{},"مصدر الصور",source),el("p",{class:"muted",text:"1–8 لاعبين · يبدأ حتى بلاعب واحد · عدم الإجابة = صفر · النقاط منفصلة عن العملات · Mapillary يحتاج MAPILLARY_ACCESS_TOKEN في بيئة الاستضافة."}),el("button",{class:"btn",type:"button",text:"حفظ Geo Hunt",onClick:async()=>{
      const body={hints:hints.checked,source:source.value};
      for(const [key,{input,min,max}] of Object.entries(geoFields)){
        const value=Number(input.value);
        if(!Number.isInteger(value)||value<min||value>max)return toast("تحقق من إعدادات Geo Hunt");
        body[key]=value;
      }
      try{const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/geo`,body);if(!response.ok)return toast("تعذر حفظ Geo Hunt");await refreshGaming();}catch(error){toast("تعذر حفظ Geo Hunt");}
    }}));
    const missions=el("div",{class:"gaming-list"});
    const missionInputs={};
    for(const [key,label,min,max,def] of [["match_target","عدد المباريات المطلوب",1,20,3],["win_target","عدد الانتصارات المطلوب",1,10,1],["match_reward","مكافأة تحدي المباريات",0,50,0],["win_reward","مكافأة تحدي الانتصارات",0,50,0]]){
      const input=el("input",{type:"number",min,max,step:1,value:state.arcadeMissions[key]??def});
      missionInputs[key]={input,min,max};
      missions.append(el("label",{},el("span",{text:label}),input));
    }
    missions.append(el("p",{class:"muted",text:"الصفر يعطل المكافأة. التحديات تتجدد عند منتصف الليل UTC، والحد المشترك 250 عملة لكل لاعب خلال 24 ساعة. تسري سياسة المكافأة على نتيجة المباراة وقت انتهائها."}),el("button",{class:"btn",type:"button",text:"حفظ التحديات",onClick:async()=>{
      const body={};
      for(const [key,{input,min,max}] of Object.entries(missionInputs)){
        const value=Number(input.value);
        if(input.value.trim()===""||!Number.isInteger(value)||value<min||value>max)return toast("تحقق من قيم التحديات");
        body[key]=value;
      }
      try{
        const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/missions`,body);
        if(!response.ok)return toast("تعذر حفظ التحديات");
        await refreshGaming();
      }catch(error){toast("تعذر حفظ التحديات");}
    }}));
    const shop=el("div",{class:"gaming-list"});
    state.arcadeShop.forEach(item=>{
      const price=el("input",{type:"number",min:0,max:10000,value:item.price});
      const enabled=el("input",{type:"checkbox",checked:item.enabled});
      const save=el("button",{class:"btn",type:"button",text:"حفظ المنتج",onClick:async()=>{
        try{
          const amount=Number(price.value);
          if(!Number.isInteger(amount)||amount<0||amount>10000) return toast("السعر غير صالح");
          const result=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/shop`,{sku:item.sku,price:amount,enabled:enabled.checked});
          if(!result.ok) return toast("تعذر حفظ المنتج");
          await refreshGaming();
        }catch(error){toast("تعذر حفظ المنتج");}
      }});
      shop.append(el("article",{class:"overview-panel gaming-card"},el("h3",{text:item.name}),el("label",{},el("span",{text:"السعر"}),price),el("label",{},enabled,el("span",{text:"متاح للشراء"})),save));
    });
    const brackets=el("div",{class:"gaming-list"});
    if(!state.arcadeBrackets.length) brackets.append(el("p",{class:"muted",text:"لا توجد مواجهات مجدولة. افتح بطولة في Discord ثم ولّد جدول الإقصاء."}));
    const configuredTournaments=new Set();
    state.arcadeBrackets.forEach(match=>{
      const select=el("select",{},...state.arcadeSettings.filter(g=>g.enabled&&g.runtime!=="realtime"&&g.min_players<=2&&g.max_players>=2).map(g=>el("option",{value:g.key,text:g.name})));
      const launch=el("button",{class:"btn",type:"button",disabled:Boolean(match.active_session_id),text:match.active_session_id?"المباراة نشطة":"نشر المباراة",onClick:async()=>{
        try{
          const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/tournament`,{match_id:match.id,game_key:select.value});
          if(!response.ok)return toast("تعذر نشر المباراة");
          await refreshGaming();
        }catch(error){toast("تعذر نشر المباراة");}
      }});
      if(!configuredTournaments.has(match.tournament_id)){
        configuredTournaments.add(match.tournament_id);
        const autoGame=el("select",{},...state.arcadeSettings.filter(g=>g.runtime!=="realtime"&&g.min_players<=2&&g.max_players>=2&&(g.enabled||g.key===match.auto_game_key)).map(g=>el("option",{value:g.key,text:g.name,selected:g.key===match.auto_game_key})));
        const auto=el("input",{type:"checkbox",checked:Boolean(match.auto_enabled)});
        brackets.append(el("article",{class:"overview-panel gaming-card"},el("h3",{text:match.title+" · النشر الآلي"}),el("label",{},auto,"نشر المواجهات الجديدة تلقائياً"),autoGame,el("p",{class:"muted",text:"يفحص البوت الجدول كل دقيقة. التعادل أو تعذر النشر يتطلب إعادة يدوية."}),el("button",{class:"btn",type:"button",text:"حفظ السياسة",onClick:async()=>{
          try{
            const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/tournament-auto`,{tournament_id:match.tournament_id,game_key:autoGame.value,enabled:auto.checked});
            if(!response.ok)return toast("تعذر حفظ السياسة");
            await refreshGaming();
          }catch(error){toast("تعذر حفظ السياسة");}
        }})));
      }
      brackets.append(el("article",{class:"overview-panel gaming-card"},el("h3",{text:match.title}),el("p",{text:`جولة ${match.round_number} · مواجهة ${match.match_number} · ${match.player_one_id} ضد ${match.player_two_id}`}),select,launch));
    });
    const ranks=el("div",{class:"gaming-list"});
    if(!state.arcadeLeaderboard.length) ranks.append(el("p",{class:"muted",text:"لا توجد نتائج مكتملة بعد"}));
    state.arcadeLeaderboard.forEach((player,i)=>ranks.append(el("p",{text:`#${i+1} · ${player.user_id} · ${player.wins} انتصار`})));
    const tabs=[
      ["overview","◈","قاعة الألعاب","نظرة عامة، الغرف النشطة ودليل البداية"],
      ["library","▦","مكتبة الألعاب","الأسماء والاختصارات والتفعيل"],
      ["studio","✦","استوديو التصميم","المظهر والحركة والقواعد والأصول"],
      ["ai","◎","الكمبيوتر","العدد والصعوبة لكل لعبة"],
      ["party","◉","ألعاب الروم وGeo","الجولات والأسئلة والتخمين"],
      ["ranked","◇","المنافسات والبطولات","المواسم والترتيب والمواجهات"],
      ["rewards","✧","المكافآت والمتجر","العملات والتحديات والمظاهر"],
      ["scrims","⚑","السكريمات","النشر والتسجيل وإدارة الفرق"]
    ];
    const nav=el("nav",{class:"arcade-nav","aria-label":"أقسام مركز الألعاب"});
    const heading=el("h2",{class:"arcade-page-title"});
    const description=el("p",{class:"muted"});
    const body=el("div",{class:"arcade-page-body",id:"arcade-page-body"});
    const main=el("div",{class:"arcade-main"});
    const open=(key,focus=false)=>{
      const tab=tabs.find(t=>t[0]===key)||tabs[0];
      state.arcadeTab=tab[0];sessionStorage.setItem("prime-arcade-tab",tab[0]);
      heading.textContent=tab[2];description.textContent=tab[3];
      body.replaceChildren(...pages[tab[0]]);
      for(const button of nav.children)button.setAttribute("aria-current",button.dataset.key===tab[0]?"page":"false");
      if(focus){heading.tabIndex=-1;heading.focus({preventScroll:true});main.scrollIntoView({block:"start",behavior:"instant"});}
    };
    const metric=(name,n,detail)=>el("div",{class:"arcade-metric"},el("span",{text:name}),el("strong",{text:String(n)}),el("small",{text:detail}));
    const quick=(key,title,desc)=>el("button",{class:"arcade-quick",type:"button",onClick:()=>open(key,true)},el("strong",{text:title}),el("span",{text:desc}),el("span",{class:"arcade-arrow",text:"‹","aria-hidden":"true"}));
    const commands=el("div",{class:"arcade-command-grid"},...[
      ["/arcade","فتح قاعة الألعاب في Discord"],["/game list","استعراض المكتبة"],["/game practice","تدريب خاص"],["/game smart","غرفة مع الأصدقاء والكمبيوتر"],["/game party","ألعاب الروم"],["/game party_ai","الروم مع الكمبيوتر"],["/game ranked","تحدٍ تنافسي"],["/game season","ترتيب الموسم"]
    ].map(([cmd,desc])=>el("div",{class:"arcade-command"},el("code",{text:cmd,dir:"ltr"}),el("span",{text:desc}))));
    const rankedRows=el("div",{class:"arcade-rank-list"});
    if(!state.arcadeRanked.rows.length)rankedRows.append(el("p",{class:"arcade-empty",text:"لا توجد نتائج تنافسية في هذا الموسم."}));
    state.arcadeRanked.rows.forEach((r,i)=>rankedRows.append(el("div",{class:"arcade-rank-row"},el("span",{text:"#"+(i+1)}),el("div",{},el("strong",{text:String(r.user_id)}),el("small",{text:r.matches+" مباراة"})),el("span",{class:"arcade-tier",text:r.tier}),el("strong",{text:r.rating+" RP"}))));
    const world=el("div",{class:"arcade-stack"},el("p",{class:"muted",text:"المواجهات العالمية خاصة بلا شات أو كشف للسيرفرات."}),el("button",{class:"btn",type:"button",text:state.arcadeWorldEnabled?"تعطيل البحث العالمي":"تفعيل البحث العالمي",onClick:async()=>{try{const response=await writeApi(`api/guild/${state.guild.id}/gaming/arcade/world`,{enabled:!state.arcadeWorldEnabled});if(!response.ok)return toast("تعذر حفظ السياسة");await refreshGaming();}catch(error){toast("تعذر حفظ السياسة");}}}));
    const pages={
      overview:[el("div",{class:"arcade-metrics"},metric("الألعاب",games.length,"إجمالي المكتبة"),metric("المفعّلة",games.filter(g=>g.enabled).length,"متاحة للبدء"),metric("غرف الانتظار",state.arcadeRooms.length,"غرف المحرك المحفوظ"),metric("المباريات",state.gameSessions.length,"جلسات المحرك المحفوظ")),
        panel("ابدأ من هنا","انتقل مباشرة إلى المكان الذي تحتاجه.",el("div",{class:"arcade-two-col"},quick("library","إدارة الألعاب","الأسماء والاختصارات والتفعيل"),quick("studio","تصميم اللعبة","الألوان والقواعد والأغلفة"),quick("ai","خصوم الكمبيوتر","العدد والصعوبة"),quick("ranked","المنافسات","الموسم والبطولات"))),
        el("div",{class:"arcade-two-col"},panel("غرف الانتظار","الغرف المحفوظة الظاهرة في الداشبورد.",rooms),panel("المباريات النشطة","الجلسات المحفوظة فقط، وليست جميع المباريات اللحظية.",gameList)),panel("دليل أوامر Discord","أوامر التشغيل حسب صلاحيات السيرفر.",commands)],
      library:[panel("مكتبة الألعاب","إعدادات كل لعبة داخل بطاقتها؛ مكافآت الفوز في قسم المكافآت.",controls)],
      studio:[panel("AIGES GAME STUDIO","اختر لعبة ثم المظهر أو القواعد أو ملفات التصميم.",studio)],
      ai:[panel("AIGES AI","سياسة مستقلة لكل لعبة؛ تسري على المباريات الجديدة.",aiBox)],
      party:[el("div",{class:"arcade-two-col"},panel("AIGES PARTY","وقت الجولة وعددها وتفعيل ألعاب القناة.",party),panel("GEO HUNT","وقت التخمين واللوبي والنقاط ومصدر الصور.",geo))],
      ranked:[panel("AIGES RANKED · "+(state.arcadeRanked.season||"الموسم الحالي"),"نقاط Elo للمواجهات البشرية المقبولة من الطرفين.",rankedRows),el("div",{class:"arcade-two-col"},panel("المتصدرون المحليون","نتائج محرك الألعاب المحفوظ.",ranks),panel("المنافسات العالمية","سياسة المطابقة بين السيرفرات.",world)),panel("البطولات","المواجهات المجدولة والنشر الآلي.",brackets)],
      rewards:[panel("مكافآت الفوز","من 0 إلى 100 عملة لكل فوز في الألعاب المحفوظة المدعومة.",rewardList),el("div",{class:"arcade-two-col"},panel("التحديات اليومية","الأهداف والمكافآت.",missions),panel("متجر المظاهر","الأسعار وإتاحة المنتجات.",shop))],
      scrims:[panel("نشر لوحة سكريم","اختر اللعبة والقناة والمقاعد ثم انشر التسجيل في Discord.",form),panel("اللوحات المحفوظة","تابع الفرق والحجوزات وأرسل بيانات الغرف.",list)]
    };
    for(const [key,icon,title] of tabs)nav.append(el("button",{type:"button","data-key":key,"aria-controls":"arcade-page-body",onClick:()=>open(key,true)},el("span",{class:"arcade-nav-icon","aria-hidden":"true",text:icon}),el("span",{text:title})));
    main.append(el("header",{class:"arcade-page-head"},el("div",{},heading,description),el("button",{type:"button",class:"btn ghost",text:"تحديث البيانات",onClick:async e=>{const button=e.currentTarget;button.disabled=true;try{await refreshGaming();}finally{button.disabled=false;}}})),body);
    const root=el("section",{id:"view-gaming",class:"gaming-view prime-arcade-workspace",dir:"rtl"},el("header",{class:"arcade-hero"},el("div",{},el("span",{class:"arcade-kicker",text:"AIGES / ECLIPSE"}),el("h1",{text:"قاعة الألعاب"}),el("p",{text:"مركز إدارة ألعاب "+String(state.guild?.name||"السيرفر")+" — التصميم والمنافسات والمكافآت في مساحة واحدة."})),el("div",{class:"arcade-emblem","aria-hidden":"true"},el("strong",{text:"A"}),el("small",{text:"ARCADE"}))),el("div",{class:"arcade-layout"},nav,main));
    open(state.arcadeTab);
    return root;
  }
  async function refreshGaming() {
    if (!state.guild?.id) return;
    try {
      const response = await api(`api/guild/${state.guild.id}/gaming`);
      if (response.ok) {
        const payload = await readJson(response, { scrims: [], games: [] });
        state.gaming = payload.scrims || [];
        state.gameSessions = payload.games || [];
        state.arcadeRooms = payload.arcade_rooms || [];
        state.arcadeSettings = payload.arcade_settings || [];
        state.arcadeStudio = payload.arcade_studio || [];
        state.arcadeAI = payload.arcade_ai || [];
        state.arcadeRanked = payload.arcade_ranked || {season:"",rows:[]};
        state.arcadeMissions = payload.arcade_missions || {};
        state.arcadeParty = payload.arcade_party || {};
        state.arcadeGeo = payload.arcade_geo || {};
        state.arcadePartyGames = payload.arcade_party_games || [];
        state.arcadePartyRank = payload.arcade_party_rank || [];
        state.arcadeShop = payload.arcade_shop || [];
        state.arcadeWorldEnabled = Boolean(payload.arcade_world_enabled);
        state.arcadeBrackets = payload.arcade_brackets || [];
        state.arcadeLeaderboard = payload.arcade_leaderboard || [];
        if (state.activeView === "gaming") renderPage();
      }
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر تحديث مركز الألعاب");
    }
  }
  async function openCredentialPrompt(scrimId) {
    const credentials = prompt("أدخل بيانات غرفة اللعب (الرابط/الكود):", "");
    if (!credentials?.trim()) return;
    try {
      const response = await writeApi(`api/guild/${state.guild.id}/gaming/credentials`, { scrim_id: scrimId, credentials: credentials.trim() });
      const data = await readJson(response, {});
      if (response.ok) {
        const suffix = data.failed_count ? `، وتعذر الوصول إلى ${data.failed_count}` : "";
        toast(`تم إرسال بيانات الغرفة برسائل خاصة إلى ${data.sent_count || 0} مشارك${suffix}`, "success", 3500);
      } else toast("تعذر إرسال البيانات الخاصة للمشاركين", "warn");
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر إرسال بيانات الغرفة", "warn");
    }
  }
  function channelOptions(includeEmpty = true) {
    const channels = state.meta?.channels || [];
    return [
      ...(includeEmpty ? [el("option", { value: "", text: "اختر قناة" })] : []),
      ...channels.map((channel) => el("option", {
        value: channel.id,
        text: `#${channel.name}`,
      })),
    ];
  }
  function roleOptions(includeEmpty = true) {
    const roles = state.meta?.roles || [];
    return [
      ...(includeEmpty ? [el("option", { value: "", text: "اختر رتبة" })] : []),
      ...roles.map((role) => el("option", { value: role.id, text: role.name })),
    ];
  }
  async function refreshClanOps() {
    if (!state.guild?.id) return;
    const id = state.guild.id;
    const fallback = [
      { applications: [] },
      { roster: [] },
      { scrims: [] },
      { config: {}, categories: [] },
    ];
    try {
      const results = await Promise.allSettled([
        optionalJson(`api/guild/${id}/clan/applications?status=all`, fallback[0]),
        optionalJson(`api/guild/${id}/clan/roster`, fallback[1]),
        optionalJson(`api/guild/${id}/clan/scrims`, fallback[2]),
        optionalJson(`api/guild/${id}/tickets/dropdown-config`, fallback[3]),
      ]);
      if (state.guild?.id !== id) return;
      const value = (index) => results[index].status === "fulfilled" ? results[index].value : fallback[index];
      const applications = value(0);
      const roster = value(1);
      const scrims = value(2);
      const dropdown = value(3);
      state.clanOps = {
        applications: applications.applications || [],
        roster: roster.roster || [],
        scrims: scrims.scrims || [],
        dropdown: { config: dropdown.config || {}, categories: dropdown.categories || [] },
      };
      state.ticketDropdown = {
        config: { ...state.ticketDropdown.config, ...(dropdown.config || {}) },
        categories: Array.isArray(dropdown.categories) && dropdown.categories.length
          ? dropdown.categories
          : state.ticketCategories.map((item) => ({ ...item })),
      };
      if (state.activeView === "clan" || state.activeView === "tickets") renderPage();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر تحديث عمليات الكلان");
    }
  }
  async function clanApplicationAction(application, action, roleId) {
    if (action === "approve" && !roleId) return toast("اختر رتبة أعضاء الكلان", "warn");
    try {
      const response = await writeApi(
        `api/guild/${state.guild.id}/clan/applications/${application.id}/action`,
        { action, clan_member_role_id: roleId || null },
      );
      const data = await readJson(response, {});
      if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر تحديث الطلب", "warn");
      toast(action === "approve" ? "تم قبول الطلب وإسناد الرتبة" : "تم رفض طلب الانضمام", "success", 2600);
      await refreshClanOps();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر تنفيذ إجراء طلب الكلان");
    }
  }
  async function saveClanRoster(form) {
    const body = Object.fromEntries(new FormData(form).entries());
    body.display_order = Number(body.display_order || 0);
    try {
      const response = await writeApi(`api/guild/${state.guild.id}/clan/roster`, body);
      const data = await readJson(response, {});
      if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ اللاعب", "warn");
      toast("تم حفظ اللاعب في التشكيلة", "success", 2200);
      form.reset();
      await refreshClanOps();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال لحفظ التشكيلة");
    }
  }
  async function deleteClanRosterPlayer(player) {
    if (!confirm(`حذف ${player.player_name} من التشكيلة؟`)) return;
    try {
      const response = await writeApi(`api/guild/${state.guild.id}/clan/roster`, { action: "delete", id: player.id });
      if (!response.ok) return toast("تعذر حذف اللاعب", "warn");
      toast("تم حذف اللاعب", "success", 1800);
      await refreshClanOps();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر حذف اللاعب");
    }
  }
  async function publishClanRoster(form) {
    const body = Object.fromEntries(new FormData(form).entries());
    if (!body.target_channel_id) return toast("اختر قناة نشر التشكيلة", "warn");
    try {
      const response = await writeApi(`api/guild/${state.guild.id}/clan/roster/publish`, body);
      const data = await readJson(response, {});
      if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر نشر التشكيلة", "warn");
      form.elements.message_id.value = data.message_id || "";
      toast("تم نشر التشكيلة في Discord", "success", 2800);
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر نشر التشكيلة");
    }
  }
  async function saveScrimLog(form) {
    const body = Object.fromEntries(new FormData(form).entries());
    body.score_prime = Number(body.score_prime);
    body.score_enemy = Number(body.score_enemy);
    try {
      const response = await writeApi(`api/guild/${state.guild.id}/clan/scrims`, body);
      const data = await readJson(response, {});
      if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ نتيجة السكريم", "warn");
      form.reset();
      toast("تم حفظ نتيجة السكريم", "success", 2200);
      await refreshClanOps();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر حفظ نتيجة السكريم");
    }
  }
  function ticketDropdownCategoriesEditor() {
    const wrap = el("div", { class: "clan-category-editor" });
    const categories = state.ticketDropdown.categories;
    categories.forEach((category, index) => {
      const row = el("div", { class: "clan-category-row" });
      const label = el("input", { class: "studio-input", name: "label", maxlength: "80", value: category.label || "", placeholder: "اسم التصنيف" });
      const description = el("input", { class: "studio-input", name: "description", maxlength: "100", value: category.description || "", placeholder: "وصف مختصر" });
      const emoji = el("input", { class: "studio-input", name: "emoji", maxlength: "2", value: category.emoji || "T", placeholder: "رمز" });
      const role = el("select", { class: "studio-input", name: "role_id" }, roleOptions());
      role.value = category.role_id || "";
      const parent = el("select", { class: "studio-input", name: "category_id" }, [
        el("option", { value: "", text: "بدون فئة أب" }),
        ...(state.meta?.categories || []).map((item) => el("option", { value: item.id, text: item.name })),
      ]);
      parent.value = category.category_id || "";
      const update = () => {
        Object.assign(categories[index], {
          label: label.value,
          description: description.value,
          emoji: emoji.value,
          role_id: role.value || null,
          category_id: parent.value || null,
        });
      };
      [label, description, emoji, role, parent].forEach((node) => node.addEventListener(node.tagName === "SELECT" ? "change" : "input", update));
      row.append(
        el("span", { class: "ticket-category-index", text: String(index + 1).padStart(2, "0") }),
        label,
        description,
        emoji,
        role,
        parent,
        el("button", {
          class: "icon-action danger",
          type: "button",
          text: "×",
          title: "حذف التصنيف",
          disabled: categories.length <= 1,
          onClick: () => {
            if (categories.length <= 1) return;
            categories.splice(index, 1);
            renderPage();
          },
        }),
      );
      wrap.append(row);
    });
    return wrap;
  }
  async function saveTicketDropdownConfig(form, publish = false) {
    const body = {
      channel_id: form.elements.channel_id.value || null,
      message_id: form.elements.message_id.value || null,
      embed_title: form.elements.embed_title.value.trim(),
      embed_description: form.elements.embed_description.value.trim(),
      embed_color: form.elements.embed_color.value,
      footer_text: form.elements.footer_text.value.trim(),
      categories: state.ticketDropdown.categories,
    };
    const endpoint = publish
      ? `api/guild/${state.guild.id}/tickets/dropdown-config/publish`
      : `api/guild/${state.guild.id}/tickets/dropdown-config`;
    try {
      const response = await writeApi(endpoint, body);
      const data = await readJson(response, {});
      if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ لوحة التذاكر", "warn");
      state.ticketDropdown = { config: data.config || body, categories: data.categories || body.categories };
      form.elements.message_id.value = data.config?.message_id || "";
      pulse();
      toast(publish ? "تم نشر لوحة التذاكر الجديدة" : "تم حفظ إعدادات لوحة التذاكر", "success", 2800);
      renderPage();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بحفظ لوحة التذاكر");
    }
  }
  function ticketDropdownBuilder() {
    const config = state.ticketDropdown.config || {};
    const categories = state.ticketDropdown.categories.length
      ? state.ticketDropdown.categories
      : (state.ticketCategories || []).map((item) => ({ ...item }));
    state.ticketDropdown.categories = categories;
    const form = el("form", { class: "clan-ops-form ticket-dropdown-form" },
      el("div", { class: "panel-heading" },
        el("div", {}, el("span", { class: "eyebrow", text: "TICKET BUILDER / PERSISTENT DROPDOWN" }), el("h3", { text: "باني لوحة التذاكر" })),
        el("small", { text: "يحفظ إعدادات اللوحة الجديدة دون حذف اللوحات القديمة." }),
      ),
      el("div", { class: "fields clan-form-grid" },
        el("label", {}, el("span", { text: "قناة النشر" }), el("select", { name: "channel_id", required: true }, channelOptions())),
        el("label", {}, el("span", { text: "معرف الرسالة للتحديث (اختياري)" }), el("input", { name: "message_id", class: "studio-input", inputmode: "numeric", value: config.message_id || "" })),
        el("label", {}, el("span", { text: "عنوان اللوحة" }), el("input", { name: "embed_title", class: "studio-input", maxlength: "256", required: true, value: config.embed_title || "مركز الدعم والتذاكر" })),
        el("label", {}, el("span", { text: "لون اللوحة" }), el("input", { name: "embed_color", type: "color", class: "studio-input", value: config.embed_color || "#5865F2" })),
        el("label", { class: "form-wide" }, el("span", { text: "وصف اللوحة" }), el("textarea", { name: "embed_description", class: "studio-textarea", maxlength: "4096", rows: "2" })),
        el("label", { class: "form-wide" }, el("span", { text: "التذييل" }), el("input", { name: "footer_text", class: "studio-input", maxlength: "2048", value: config.footer_text || "" })),
      ),
      el("div", { class: "clan-category-heading" }, el("div", {}, el("h4", { text: "تصنيفات الـ Dropdown" }), el("small", { text: "حتى 25 تصنيفاً مع رتبة وفئة قنوات اختيارية." })),
        el("button", { class: "btn ghost", type: "button", text: "＋ إضافة تصنيف", onClick: () => {
          if (state.ticketDropdown.categories.length >= 25) return toast("الحد الأقصى 25 تصنيفاً", "warn");
          state.ticketDropdown.categories.push({ label: "تصنيف جديد", description: "", emoji: "T", role_id: null, category_id: null });
          renderPage();
        } }),
      ),
      ticketDropdownCategoriesEditor(),
      el("div", { class: "form-actions" },
        el("button", { class: "btn ghost", type: "submit", text: "حفظ الإعدادات" }),
        el("button", { class: "btn primary", type: "button", text: "حفظ ونشر اللوحة", onClick: () => saveTicketDropdownConfig(form, true) }),
      ),
    );
    form.elements.channel_id.value = config.channel_id || "";
    form.elements.embed_description.value = config.embed_description || "";
    form.onsubmit = (event) => { event.preventDefault(); saveTicketDropdownConfig(form); };
    return card("Ticket Builder", form);
  }
  function clanOpsView() {
    const applications = el("div", { class: "clan-list" });
    const roleSelect = el("select", { class: "studio-input", "aria-label": "رتبة أعضاء الكلان" }, roleOptions());
    if (!state.clanOps.applications.length) applications.append(el("div", { class: "empty studio-empty", text: "لا توجد طلبات انضمام حالياً" }));
    state.clanOps.applications.forEach((application) => {
      const actions = el("div", { class: "clan-card-actions" });
      if (application.status === "pending") {
        actions.append(
          el("button", { class: "btn primary", type: "button", text: "قبول وإسناد الرتبة", onClick: () => clanApplicationAction(application, "approve", roleSelect.value) }),
          el("button", { class: "btn danger", type: "button", text: "رفض", onClick: () => clanApplicationAction(application, "reject") }),
        );
      }
      applications.append(el("article", { class: "overview-panel clan-item" },
        el("div", { class: "clan-item-head" }, el("div", {}, el("span", { class: "eyebrow", text: `APPLICATION #${application.id}` }), el("h4", { text: application.username })), el("span", { class: `status-tag ${application.status}`, text: application.status })),
        el("p", { text: `K/D: ${application.kd_ratio || "—"} · الجهاز: ${application.device || "—"} · Discord: ${application.user_id}` }),
        el("small", { class: "muted", text: application.notes || "بدون ملاحظات" }),
        actions,
      ));
    });
    const rosterForm = el("form", { class: "clan-ops-form" },
      el("div", { class: "fields clan-form-grid" },
        el("label", {}, el("span", { text: "التشكيلة" }), el("select", { name: "lineup_name" }, el("option", { value: "Lineup A", text: "Lineup A" }), el("option", { value: "Lineup B", text: "Lineup B" }), el("option", { value: "Subs", text: "Subs" }))),
        el("label", {}, el("span", { text: "Discord ID" }), el("input", { name: "player_id", class: "studio-input", inputmode: "numeric", required: true, placeholder: "123456789012345678" })),
        el("label", {}, el("span", { text: "اسم اللاعب" }), el("input", { name: "player_name", class: "studio-input", maxlength: "100", required: true })),
        el("label", {}, el("span", { text: "المركز" }), el("input", { name: "role_title", class: "studio-input", maxlength: "80", placeholder: "IGL / Fragger / Support" })),
        el("label", {}, el("span", { text: "الترتيب" }), el("input", { name: "display_order", class: "studio-input", type: "number", min: "0", max: "999", value: "0" })),
      ),
      el("button", { class: "btn primary", type: "submit", text: "إضافة لاعب للتشكيلة" }),
    );
    rosterForm.onsubmit = (event) => { event.preventDefault(); saveClanRoster(rosterForm); };
    const rosterList = el("div", { class: "clan-roster-grid" });
    ["Lineup A", "Lineup B", "Subs"].forEach((lineup) => {
      const players = state.clanOps.roster.filter((item) => item.lineup_name === lineup);
      rosterList.append(el("section", { class: "clan-lineup" },
        el("div", { class: "panel-heading" }, el("h4", { text: lineup }), el("small", { text: `${players.length} لاعبين` })),
        players.length ? players.map((player) => el("div", { class: "clan-roster-player" },
          el("span", { text: player.player_name }),
          el("small", { text: `${player.role_title || "لاعب"} · ${player.player_id}` }),
          el("button", { class: "icon-action danger", type: "button", text: "×", title: "حذف", onClick: () => deleteClanRosterPlayer(player) }),
        )) : el("div", { class: "empty studio-empty", text: "لا يوجد لاعبون" }),
      ));
    });
    const publishForm = el("form", { class: "clan-ops-form" },
      el("div", { class: "fields clan-form-grid" },
        el("label", {}, el("span", { text: "قناة التشكيلة" }), el("select", { name: "target_channel_id", required: true }, channelOptions())),
        el("label", {}, el("span", { text: "معرف الرسالة (للتحديث)" }), el("input", { name: "message_id", class: "studio-input", inputmode: "numeric" })),
        el("label", {}, el("span", { text: "عنوان النشر" }), el("input", { name: "title", class: "studio-input", value: "AIGES TEAM · Clan Roster" })),
      ),
      el("button", { class: "btn ghost", type: "submit", text: "نشر التشكيلة في Discord" }),
    );
    publishForm.onsubmit = (event) => { event.preventDefault(); publishClanRoster(publishForm); };
    const scrimForm = el("form", { class: "clan-ops-form" },
      el("div", { class: "fields clan-form-grid" },
        el("label", {}, el("span", { text: "الخصم" }), el("input", { name: "opponent_name", class: "studio-input", required: true })),
        el("label", {}, el("span", { text: "نتيجة AIGES" }), el("input", { name: "score_prime", class: "studio-input", type: "number", min: "0", max: "999", required: true })),
        el("label", {}, el("span", { text: "نتيجة الخصم" }), el("input", { name: "score_enemy", class: "studio-input", type: "number", min: "0", max: "999", required: true })),
        el("label", {}, el("span", { text: "الخريطة" }), el("input", { name: "map_name", class: "studio-input", maxlength: "80" })),
        el("label", {}, el("span", { text: "النتيجة" }), el("select", { name: "result" }, el("option", { value: "win", text: "فوز" }), el("option", { value: "loss", text: "خسارة" }), el("option", { value: "draw", text: "تعادل" }))),
      ),
      el("button", { class: "btn primary", type: "submit", text: "حفظ نتيجة السكريم" }),
    );
    scrimForm.onsubmit = (event) => { event.preventDefault(); saveScrimLog(scrimForm); };
    const scrims = el("div", { class: "clan-scrim-list" });
    if (!state.clanOps.scrims.length) scrims.append(el("div", { class: "empty studio-empty", text: "لا توجد نتائج سكريم محفوظة" }));
    state.clanOps.scrims.forEach((scrim) => scrims.append(el("div", { class: "clan-scrim-row" },
      el("strong", { text: `AIGES ${scrim.score_prime} — ${scrim.score_enemy} ${scrim.opponent_name}` }),
      el("span", { class: `status-tag ${scrim.result}`, text: scrim.result }),
      el("small", { text: `${scrim.map_name || "بدون خريطة"} · ${scrim.timestamp || ""}` }),
    )));
    roleSelect.classList.add("clan-application-role");
    return el("section", { id: "view-clan", class: "clan-ops-view" },
      el("div", { class: "section-intro" }, el("div", { class: "eyebrow", text: `${state.guild.name} / CLAN OPS` }), el("h1", { text: "الكلان والتنافس" }), el("p", { text: "راجع طلبات الانضمام، أدر التشكيلات، وسجل تاريخ السكريمات من مركز واحد." })),
      el("div", { class: "pc3-summary-grid" },
        workspaceSummary("طلبات الانضمام", state.clanOps.applications.length),
        workspaceSummary("لاعبو التشكيلات", state.clanOps.roster.length),
        workspaceSummary("نتائج السكريمات", state.clanOps.scrims.length),
      ),
      workspaceSections("clan", [
        ["applications", "طلبات الانضمام", card("طلبات الانضمام", el("div", { class: "clan-panel" }, el("label", { class: "clan-role-picker" }, el("span", { text: "رتبة القبول" }), roleSelect), applications))],
        ["roster", "التشكيلات", card("منشئ التشكيلات", rosterForm, rosterList)],
        ["publish", "النشر", card("نشر التشكيلة", publishForm)],
        ["scrims", "النتائج", card("سجل السكريمات", scrimForm, scrims)],
      ]),
    );
  }
  function broadcastPreview(draft) {
    const bot = state.meta?.bot || { name: "AIGES TEAM", avatar: "" };
    const messageBody = el("div", { class: "broadcast-discord-message" },
      bot.avatar
        ? el("img", { class: "broadcast-avatar", src: bot.avatar, alt: bot.name })
        : el("span", { class: "broadcast-avatar-fallback", text: "✦" }),
      el("div", { class: "broadcast-message-copy" },
        el("div", { class: "broadcast-author" },
          el("strong", { text: bot.name }),
          el("span", { class: "broadcast-bot-badge", text: "BOT" }),
          el("small", { text: "اليوم في 12:00" }),
        ),
        draft.content
          ? el("p", { class: "broadcast-content-preview", text: draft.content })
          : null,
        draft.mode === "embed"
          ? el("article", {
              class: "broadcast-embed-preview",
              style: `--broadcast-color: ${draft.color || "#6366F1"}`,
            },
            draft.title ? el("h4", { text: draft.title }) : null,
            draft.description ? el("p", { text: draft.description }) : null,
            draft.thumbnail_url
              ? el("img", { class: "broadcast-thumb-preview", src: draft.thumbnail_url, alt: "" })
              : null,
            draft.image_url
              ? el("img", { class: "broadcast-image-preview", src: draft.image_url, alt: "" })
              : null,
            draft.footer ? el("small", { class: "broadcast-footer-preview", text: draft.footer }) : null,
          )
          : null,
      ),
    );
    return el("div", { class: "broadcast-preview-shell" },
      el("div", { class: "broadcast-preview-label", text: "LIVE DISCORD PREVIEW" }),
      messageBody,
    );
  }
  async function refreshBroadcastHistory() {
    if (!state.guild?.id) return;
    try {
      const response = await api(`api/guild/${state.guild.id}/broadcast/history`);
      const data = await readJson(response, { history: [] });
      if (response.ok) {
        state.broadcast.history = data.history || [];
        if (state.activeView === "broadcast") renderPage();
      }
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر تحميل سجل الإعلانات", "warn");
    }
  }
  async function sendBroadcast(form) {
    const draft = { ...state.broadcast.draft };
    if (!draft.channel_id) return toast("اختر قناة النشر أولاً", "warn");
    if (draft.mode === "text" && !draft.content.trim()) return toast("اكتب نص الرسالة أولاً", "warn");
    if (draft.mode === "embed" && ![draft.content, draft.title, draft.description].some((value) => String(value || "").trim())) {
      return toast("أضف عنواناً أو وصفاً للإعلان", "warn");
    }
    if (!confirm("هل تريد نشر هذا الإعلان الآن في Discord؟")) return;
    const button = form.querySelector(".broadcast-send-button");
    if (button) {
      button.disabled = true;
      button.textContent = "جارٍ النشر…";
    }
    try {
      const response = await writeApi(`api/guild/${state.guild.id}/broadcast/send`, draft);
      const data = await readJson(response, {});
      if (!response.ok) {
        return toast(data.fields ? Object.values(data.fields)[0] : "تعذر نشر الإعلان", "warn");
      }
      toast("تم نشر الإعلان بنجاح", "success", 3000);
      await refreshBroadcastHistory();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بنشر الإعلان", "warn");
    } finally {
      if (button) {
        button.disabled = false;
        button.textContent = "إرسال الإعلان الآن";
      }
    }
  }
  function saveBroadcastDraft() {
    if (!state.guild?.id) return;
    const key = `prime-broadcast-drafts:${state.guild.id}`;
    const drafts = JSON.parse(localStorage.getItem(key) || "[]");
    drafts.unshift({ ...state.broadcast.draft, saved_at: new Date().toISOString() });
    localStorage.setItem(key, JSON.stringify(drafts.slice(0, 10)));
    toast("تم حفظ المسودة على هذا الجهاز", "success", 2200);
    if (state.activeView === "broadcast") renderPage();
  }
  function loadBroadcastDraft(draft) {
    pc3SectionSelection.set(String(state.guild?.id || "") + ":broadcast", "editor");
    state.broadcast.draft = { ...state.broadcast.draft, ...draft };
    renderPage();
  }
  function broadcastView() {
    const draft = state.broadcast.draft;
    const form = el("form", { class: "broadcast-studio-form" });
    const preview = el("div", { class: "broadcast-preview-slot" });
    const updateDraft = (field, event) => {
      state.broadcast.draft[field] = event.target.value;
      preview.replaceChildren(broadcastPreview(state.broadcast.draft));
      if (field === "mode") form.classList.toggle("broadcast-text-mode", event.target.value === "text");
    };
    const input = (field, label, type = "text", props = {}) => {
      const node = el("input", {
        class: "studio-input",
        type,
        name: field,
        value: draft[field] || "",
        ...props,
      });
      node.addEventListener("input", (event) => updateDraft(field, event));
      return el("label", {}, el("span", { text: label }), node);
    };
    const textarea = (field, label, props = {}) => {
      const node = el("textarea", {
        class: "studio-textarea",
        name: field,
        rows: "4",
        ...props,
      });
      node.value = draft[field] || "";
      node.addEventListener("input", (event) => updateDraft(field, event));
      return el("label", { class: "form-wide" }, el("span", { text: label }), node);
    };
    const mode = el("select", { class: "studio-input", name: "mode" },
      el("option", { value: "embed", text: "إعلان مدمج (Rich Embed)" }),
      el("option", { value: "text", text: "رسالة عادية (Text)" }),
    );
    mode.value = draft.mode;
    mode.addEventListener("change", (event) => updateDraft("mode", event));
    const channel = el("select", { class: "studio-input", name: "channel_id" },
      el("option", { value: "", text: "اختر قناة النشر" }),
      ...(state.meta?.channels || []).map((item) => el("option", { value: item.id, text: `#${item.name}` })),
    );
    channel.value = draft.channel_id || "";
    channel.addEventListener("change", (event) => updateDraft("channel_id", event));
    const mention = el("select", { class: "studio-input", name: "mention_type" },
      el("option", { value: "none", text: "بدون منشن" }),
      el("option", { value: "everyone", text: "@everyone" }),
      el("option", { value: "here", text: "@here" }),
    );
    mention.value = draft.mention_type || "none";
    mention.addEventListener("change", (event) => updateDraft("mention_type", event));
    form.append(
      el("div", { class: "broadcast-form-grid" },
        el("label", {}, el("span", { text: "نوع الرسالة" }), mode),
        el("label", {}, el("span", { text: "قناة النشر" }), channel),
        el("label", {}, el("span", { text: "المنشن" }), mention),
        input("color", "لون الـ Embed", "color", { value: draft.color || "#6366F1" }),
        input("title", "عنوان الإعلان", "text", { maxlength: "256", placeholder: "إعلان مهم من AIGES TEAM" }),
        textarea("description", "الوصف / متن الإعلان", { maxlength: "4096", placeholder: "اكتب تفاصيل الإعلان هنا…" }),
        textarea("content", "نص الرسالة أو محتوى المنشن", { maxlength: "4000", rows: "3", placeholder: "يمكن تركه فارغاً عند استخدام Embed فقط." }),
        input("thumbnail_url", "رابط الصورة المصغرة", "url", { placeholder: "https://..." }),
        input("image_url", "رابط الصورة الرئيسية", "url", { placeholder: "https://..." }),
        input("footer", "التذييل", "text", { maxlength: "2048" }),
      ),
      el("div", { class: "broadcast-actions" },
        el("button", { class: "btn ghost", type: "button", text: "حفظ كمسودة", onClick: saveBroadcastDraft }),
        el("button", { class: "btn primary broadcast-send-button", type: "submit", text: "إرسال الإعلان الآن" }),
      ),
    );
    form.onsubmit = (event) => { event.preventDefault(); sendBroadcast(form); };
    preview.append(broadcastPreview(draft));
    const savedDrafts = (() => {
      try { return JSON.parse(localStorage.getItem(`prime-broadcast-drafts:${state.guild.id}`) || "[]"); }
      catch { return []; }
    })();
    const historyRows = [...(state.broadcast.history || []), ...savedDrafts.map((item) => ({ ...item, message_type: "draft", id: `draft-${item.saved_at}` }))];
    const history = el("div", { class: "broadcast-history-list" });
    if (!historyRows.length) history.append(el("div", { class: "empty studio-empty", text: "لا توجد إعلانات أو مسودات بعد." }));
    historyRows.forEach((item) => history.append(el("article", { class: "broadcast-history-row" },
      el("div", {}, el("strong", { text: item.title || (item.message_type === "text" ? "رسالة عادية" : "إعلان بدون عنوان") }), el("small", { text: `${item.message_type === "draft" ? "مسودة محلية" : item.message_type} · ${item.sent_at || item.saved_at || ""}` })),
      el("button", {
        class: "btn ghost",
        type: "button",
        text: "نسخ إلى المحرر",
        onClick: () => loadBroadcastDraft({
          ...item,
          description: item.description || (item.message_type === "embed" && !item.content ? item.content : ""),
        }),
      }),
    )));
    return el("section", { id: "view-broadcast", class: "broadcast-view" },
      el("div", { class: "section-intro" },
        el("div", { class: "eyebrow", text: `${state.guild.name} / BROADCAST STUDIO` }),
        el("h1", { text: "صانع الرسائل والإعلانات" }),
        el("p", { text: "أنشئ رسالة عادية أو Embed غني، شاهد المعاينة مباشرة، ثم انشرها إلى قناة Discord بصلاحيات آمنة." }),
      ),
      workspaceSections("broadcast", [
        ["editor", "إنشاء ومعاينة", el("div", { class: "broadcast-studio-grid" },
          card("إعداد الإعلان", form),
          el("section", { class: "card broadcast-preview-card" }, preview),
        )],
        ["history", "السجل والمسودات", card("سجل الإعلانات السابقة والمسودات", history)],
      ]),
    );
  }
  let subscriptionMagicHost = null;
  let subscriptionMagicLoad = null;

  function disposeSubscriptionMagic() {
    if (subscriptionMagicHost && window.PrimeAIMagic) {
      window.PrimeAIMagic.dispose(subscriptionMagicHost);
    }
    subscriptionMagicHost = null;
  }

  function enhanceSubscriptionStats(host, stats) {
    subscriptionMagicHost = host;
    requestAnimationFrame(() => {
      if (!host.isConnected || subscriptionMagicHost !== host) return;
      if (!subscriptionMagicLoad || window.PrimeAIMagic) {
        subscriptionMagicLoad = window.PrimeAIMagic
          ? Promise.resolve(window.PrimeAIMagic)
          : new Promise((resolve, reject) => {
            let script = document.querySelector('script[src*="ai-magic-island.js"]');
            const created = !script;
            if (!script) {
              script = document.createElement("script");
              const source = document.querySelector('script[src*="p1-agent.js"]');
              script.src = (source?.src || new URL("static/p1-agent.js", document.baseURI).href)
                .replace("p1-agent.js", "ai-magic-island.js");
              script.async = true;
              script.dataset.primeAiIsland = "1";
            }
            script.addEventListener("load", () => {
              if (window.PrimeAIMagic) resolve(window.PrimeAIMagic);
              else reject(new Error("magic_ui_unavailable"));
            }, { once: true });
            script.addEventListener("error", () => {
              if (created) script.remove();
              reject(new Error("magic_ui_load_failed"));
            }, { once: true });
            if (created) document.head.append(script);
          });
      }
      subscriptionMagicLoad.then((bridge) => {
        if (host.isConnected && subscriptionMagicHost === host) {
          bridge.mount(host, { stats, active: true });
        }
      }).catch(() => {
        // The real, readable static counters remain if the optional island fails.
        subscriptionMagicLoad = null;
      });
    });
  }

  const subscriptionEvents = [
    ["created", "تفعيل الاشتراك"],
    ["renewal", "تجديد الاشتراك"],
    ["expiring", "تذكير قرب الانتهاء"],
    ["expired", "انتهاء الاشتراك"],
  ];
  const subscriptionTabs = [
    ["overview", "نظرة عامة"],
    ["subscriptions", "الاشتراكات"],
    ["settings", "الإعدادات"],
    ["plans", "الخطط"],
    ["reminders", "التذكيرات"],
    ["templates", "القوالب"],
    ["logs", "السجلات والتسليم"],
  ];
  const subscriptionStatuses = {
    active: "نشط",
    expired: "منتهي",
    cancelled: "ملغي",
    pending: "قيد الانتظار",
    sending: "جارٍ الإرسال",
    sent: "تم الإرسال",
    failed: "فشل",
    cancelled_notification: "ملغي",
  };
  const subNumber = (value) => Number(value || 0).toLocaleString("en-US");
  const subDate = (value) => {
    if (!value) return "—";
    const date = new Date(value);
    return Number.isNaN(date.getTime())
      ? String(value)
      : date.toLocaleString("ar", { dateStyle: "medium", timeStyle: "short" });
  };
  function subStatus(value) {
    const status = String(value || "");
    return el("span", {
      class: `sub-status sub-status-${status.replace(/[^a-z_]/g, "")}`,
      text: subscriptionStatuses[status] || status || "—",
    });
  }
  function subButton(label, handler, style = "ghost", disabled = false) {
    return el("button", {
      class: `btn ${style}`,
      type: "button",
      disabled,
      text: label,
      onClick: handler,
    });
  }
  function subField(label, node, hint = "") {
    return el(
      "label",
      { class: "subscription-field" },
      el("span", { text: label }),
      node,
      hint ? el("small", { text: hint }) : null,
    );
  }
  function subInput(name, label, value, type = "text", attrs = {}, hint = "") {
    return subField(
      label,
      el("input", {
        name,
        type,
        value: value == null ? "" : String(value),
        ...attrs,
      }),
      hint,
    );
  }
  function subCheck(name, label, checked) {
    return el(
      "label",
      { class: "subscription-check" },
      el("input", { name, type: "checkbox", checked: !!checked }),
      el("span", { text: label }),
    );
  }
  function subSelect(name, label, options, selected, attrs = {}, hint = "") {
    const select = el("select", { name, ...attrs });
    const hasSelectedOption = selected != null
      && String(selected) !== ""
      && options.some(([value]) => String(value) === String(selected));
    const safeOptions = hasSelectedOption || selected == null || String(selected) === ""
      ? options
      : [...options, [String(selected), `القيمة المحفوظة (${String(selected)})`]];
    safeOptions.forEach(([value, text]) => {
      select.append(el("option", { value: String(value), text }));
    });
    select.value = selected == null ? "" : String(selected);
    return subField(label, select, hint);
  }
  function subChannels() {
    return Object.values(window.guildChannels || {}).map((channel) => [
      String(channel.id),
      `#${channel.name}`,
    ]);
  }
  function subPlans(enabledOnly = false) {
    const plans = state.subscriptionDashboard.data?.plans || [];
    return plans
      .filter((plan) => !enabledOnly || plan.enabled)
      .map((plan) => [plan.plan_id, plan.name]);
  }
  function subTemplates(eventType) {
    return (state.subscriptionDashboard.data?.templates || [])
      .filter((template) => template.enabled && (!eventType || template.event_type === eventType))
      .map((template) => [template.template_id, template.name]);
  }
  function subSelectOptions(options, emptyLabel = "بدون تحديد") {
    return [["", emptyLabel], ...options];
  }
  async function loadSubscriptionDashboard(guildId = state.guild?.id, redraw = true) {
    const viewState = state.subscriptionDashboard;
    if (!guildId || (viewState.loading && viewState.guildId === guildId)) return;
    viewState.loading = true;
    viewState.error = "";
    viewState.guildId = guildId;
    if (redraw && state.activeView === "subscriptions") renderPage();
    try {
      const response = await api(`api/guild/${guildId}/subscriptions`, { cache: "no-store" });
      const data = await readJson(response, {});
      if (!response.ok) throw new Error(data.message || data.error || "تعذر تحميل بيانات الاشتراكات");
      if (state.guild?.id !== guildId) return;
      viewState.data = data;
    } catch (error) {
      if (error.message === "unauth") return;
      if (state.guild?.id === guildId) viewState.error = error.message || "تعذر تحميل بيانات الاشتراكات";
    } finally {
      if (viewState.guildId === guildId) viewState.loading = false;
      if (state.guild?.id === guildId && state.activeView === "subscriptions") renderPage();
    }
  }
  async function subscriptionPost(path, body, successMessage) {
    const guildId = state.guild?.id;
    if (!guildId) return null;
    try {
      const response = await writeApi(`api/guild/${guildId}/subscriptions${path}`, body);
      const data = await readJson(response, {});
      if (response.status === 409) {
        toast("تغيرت إعدادات الاشتراكات في جلسة أخرى. حمّل النسخة الحالية ثم أعد تطبيق تعديلاتك.", "warn", 6000);
        await loadSubscriptionDashboard(guildId, false);
        return null;
      }
      if (!response.ok) {
        toast(data.message || (data.error === "member_verification_unavailable"
          ? "تعذر التحقق من عضوية المستخدم حالياً"
          : "تعذر حفظ التغيير"), "error", 5000);
        return null;
      }
      toast(successMessage, "success", 3000);
      await loadSubscriptionDashboard(guildId, false);
      return data;
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم. لم نغيّر البيانات محلياً.", "warn", 5000);
      return null;
    }
  }
  let subscriptionDialogSequence = 0;
  const subscriptionFocusableSelector = [
    "a[href]",
    "button:not([disabled])",
    "input:not([disabled]):not([type='hidden'])",
    "select:not([disabled])",
    "textarea:not([disabled])",
    "[tabindex]:not([tabindex='-1'])",
  ].join(",");
  function subscriptionDialog(title) {
    const titleId = `subscription-dialog-title-${++subscriptionDialogSequence}`;
    const back = el("div", {
      class: "modal-back",
      role: "dialog",
      "aria-modal": "true",
      "aria-labelledby": titleId,
    });
    const modal = el("div", { class: "modal subscription-modal", tabindex: "-1" },
      el("h2", { id: titleId, text: title }),
    );
    back.append(modal);
    let returnFocus = null;
    let open = false;
    const close = () => {
      if (!open) return;
      open = false;
      document.removeEventListener("keydown", onKeydown, true);
      back.remove();
      if (returnFocus?.isConnected) returnFocus.focus();
    };
    const onKeydown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        close();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = [...modal.querySelectorAll(subscriptionFocusableSelector)]
        .filter((node) => node.getClientRects().length > 0);
      if (!focusable.length) {
        event.preventDefault();
        modal.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && (document.activeElement === first || !modal.contains(document.activeElement))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !modal.contains(document.activeElement))) {
        event.preventDefault();
        first.focus();
      }
    };
    const show = () => {
      returnFocus = document.activeElement;
      document.body.append(back);
      open = true;
      document.addEventListener("keydown", onKeydown, true);
      back.addEventListener("click", (event) => {
        if (event.target === back) close();
      });
      const initialFocus = modal.querySelector(subscriptionFocusableSelector) || modal;
      initialFocus.focus();
    };
    return { back, modal, close, show };
  }
  function subFormModal(title, form, subtitle = "") {
    const dialog = subscriptionDialog(title);
    const { modal, close, show } = dialog;
    form.append(
      el("div", { class: "modal-actions" },
        el("button", { class: "btn primary", type: "submit", text: "تأكيد" }),
        el("button", { class: "btn ghost", type: "button", text: "إلغاء", onClick: close }),
      ),
    );
    modal.append(
      subtitle ? el("p", { text: subtitle }) : null,
      form,
    );
    show();
    return { close, form };
  }
  function subscriptionOperationKey(kind) {
    const nonce = globalThis.crypto?.randomUUID?.()
      || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    return `dashboard:${kind}:${state.guild.id}:${nonce}`;
  }
  function openSubscriptionGrant() {
    const form = el("form", { class: "subscription-form-grid" });
    const planOptions = subSelectOptions(subPlans(true), "الخطة الافتراضية للسيرفر");
    form.append(
      subInput("user_id", "معرّف عضو Discord", "", "text", {
        inputmode: "numeric",
        minlength: "15",
        maxlength: "22",
        pattern: "[0-9]{15,22}",
        required: true,
        dir: "ltr",
        placeholder: "مثال: 123456789012345678",
      }, "يجب أن يكون العضو موجوداً في هذا السيرفر."),
      subSelect("plan_id", "الخطة", planOptions, state.subscriptionDashboard.data?.settings?.default_plan_id),
      subInput("duration_days", "المدة بالأيام", "", "number", {
        min: "1",
        max: "36500",
        step: "1",
        placeholder: "استخدم مدة الخطة أو الافتراضي",
      }, "اتركها فارغة لاستخدام مدة الخطة المختارة أو إعداد السيرفر."),
    );
    const modal = subFormModal("إنشاء اشتراك", form, "سيُسجل XP في محرك المستويات الحالي، مع منع تكرار العملية عند إعادة الطلب.");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = new FormData(form);
      const body = {
        user_id: String(values.get("user_id") || "").trim(),
        idempotency_key: subscriptionOperationKey("grant"),
      };
      const planId = String(values.get("plan_id") || "");
      const days = String(values.get("duration_days") || "").trim();
      if (planId) body.plan_id = planId;
      if (days) body.duration_days = Number(days);
      const result = await subscriptionPost("/grant", body, "تم إنشاء الاشتراك.");
      if (result) {
        modal.close();
        const amount = Number(result.xp?.amount || 0);
        toast(`تم تسجيل ${subNumber(amount)} XP في محرك المستويات`, "success", 3500);
      }
    });
  }
  function openSubscriptionRenew(record) {
    const plan = (state.subscriptionDashboard.data?.plans || [])
      .find((item) => item.plan_id === record.plan_id);
    const form = el("form", { class: "subscription-form-grid" });
    form.append(
      el("p", { class: "subscription-form-note", text: `تجديد اشتراك العضو ${record.user_id} · ${record.subscription_id}` }),
      subInput("duration_days", "المدة المضافة بالأيام", plan?.duration_days || state.subscriptionDashboard.data?.settings?.renewal_duration_days || 30, "number", {
        min: "1",
        max: "36500",
        step: "1",
        required: true,
      }),
    );
    const modal = subFormModal("تجديد الاشتراك", form, "تُضاف المدة بعد تاريخ الانتهاء الحالي إذا كان الاشتراك ما زال سارياً.");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const days = Number(new FormData(form).get("duration_days"));
      const result = await subscriptionPost(
        `/${encodeURIComponent(record.subscription_id)}/renew`,
        { duration_days: days, idempotency_key: subscriptionOperationKey("renew") },
        "تم تجديد الاشتراك.",
      );
      if (result) {
        modal.close();
        toast(`XP التجديد: ${subNumber(result.xp?.amount || 0)}`, "success", 3000);
      }
    });
  }
  function openSubscriptionAdjust(record) {
    const currentDate = new Date(record.end_date);
    const localDate = Number.isNaN(currentDate.getTime())
      ? ""
      : new Date(currentDate.getTime() - currentDate.getTimezoneOffset() * 60000)
        .toISOString().slice(0, 16);
    const form = el("form", { class: "subscription-form-grid" });
    form.append(
      subInput("end_date", "تاريخ الانتهاء الجديد", localDate, "datetime-local"),
      subSelect("status", "الحالة", [
        ["", "بدون تغيير"],
        ["active", "نشط"],
        ["expired", "منتهي"],
        ["cancelled", "ملغي"],
      ], ""),
      subInput("reason", "سبب التعديل", "", "text", { maxlength: "500", required: true }),
    );
    const modal = subFormModal("تصحيح سجل الاشتراك", form, "التصحيح إداري ومسجل في سجل التدقيق. لا تُعدّل هذه القيم إلا لتصحيح سجل غير دقيق.");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = new FormData(form);
      const changes = {};
      const endDate = String(values.get("end_date") || "");
      const status = String(values.get("status") || "");
      if (endDate) changes.end_date = new Date(endDate).toISOString();
      if (status) changes.status = status;
      if (!Object.keys(changes).length) {
        toast("غيّر تاريخ الانتهاء أو الحالة أولاً", "warn");
        return;
      }
      const result = await subscriptionPost(
        `/${encodeURIComponent(record.subscription_id)}/adjust`,
        {
          changes,
          reason: String(values.get("reason") || "").trim(),
          idempotency_key: subscriptionOperationKey("adjust"),
        },
        "تم تصحيح سجل الاشتراك وتسجيل التعديل.",
      );
      if (result) modal.close();
    });
  }
  async function openSubscriptionDetails(record) {
    const dialog = subscriptionDialog(`الاشتراك ${record.subscription_id}`);
    const { modal, close, show } = dialog;
    const body = el("div", { class: "subscription-detail-body" },
      el("p", { class: "subscription-form-note", text: "جارٍ تحميل سجل الاشتراك والتدقيق…" }),
    );
    modal.append(
      el("div", { class: "modal-actions" }, subButton("إغلاق", close)),
      body,
    );
    show();
    try {
      const response = await api(`api/guild/${state.guild.id}/subscriptions/${encodeURIComponent(record.subscription_id)}`, { cache: "no-store" });
      const data = await readJson(response, {});
      if (!response.ok) throw new Error(data.message || "تعذر تحميل السجل");
      const history = data.history || [];
      const audit = data.admin_audit || [];
      body.replaceChildren(
        el("div", { class: "subscription-detail-summary" },
          el("span", { text: `العضو: ${record.user_id}` }),
          subStatus(record.status),
          el("span", { text: `البداية: ${subDate(record.start_date)}` }),
          el("span", { text: `النهاية: ${subDate(record.end_date)}` }),
        ),
        el("h3", { text: "تاريخ الأحداث" }),
        history.length ? el("div", { class: "subscription-audit-list" },
          ...history.map((item) => el("article", { class: "subscription-audit-row" },
            el("strong", { text: item.event_type }),
            el("span", { text: `${subscriptionStatuses[item.status] || item.status || ""} · ${subDate(item.created_at)}` }),
            item.details && Object.keys(item.details).length
              ? el("small", { text: JSON.stringify(item.details) })
              : null,
          )),
        ) : el("p", { class: "empty-row", text: "لا توجد أحداث محفوظة." }),
        el("h3", { text: "تعديلات المسؤولين" }),
        audit.length ? el("div", { class: "subscription-audit-list" },
          ...audit.map((item) => el("article", { class: "subscription-audit-row" },
            el("strong", { text: `${item.event_type || item.operation} · المسؤول ${item.actor_id}` }),
            el("span", { text: subDate(item.created_at) }),
            item.after ? el("small", { text: JSON.stringify(item.after) }) : null,
          )),
        ) : el("p", { class: "empty-row", text: "لا توجد تعديلات إدارية." }),
      );
    } catch (error) {
      body.replaceChildren(el("p", { class: "subscription-error", role: "alert", text: error.message || "تعذر تحميل السجل" }));
    }
  }
  async function cancelSubscription(record) {
    if (!window.confirm(`إلغاء الاشتراك ${record.subscription_id} للعضو ${record.user_id}؟`)) return;
    const reason = window.prompt("سبب الإلغاء (اختياري):", "") ?? null;
    if (reason === null) return;
    await subscriptionPost(
      `/${encodeURIComponent(record.subscription_id)}/cancel`,
      { reason, idempotency_key: subscriptionOperationKey("cancel") },
      "تم إلغاء الاشتراك وتسجيل الإجراء.",
    );
  }
  function subscriptionRecordsView(records) {
    const root = el("section", { class: "subscription-panel" });
    const filterForm = el("form", { class: "subscription-filter-form" });
    const search = el("input", {
      name: "q",
      type: "search",
      value: state.subscriptionDashboard.query,
      placeholder: "ابحث بمعرّف الاشتراك أو العضو أو الخطة",
      "aria-label": "بحث الاشتراكات",
    });
    const status = el("select", { name: "status", "aria-label": "تصفية حسب الحالة" },
      ["all", "active", "expired", "cancelled"].map((value) =>
        el("option", {
          value,
          text: value === "all" ? "كل الحالات" : subscriptionStatuses[value],
        }),
      ),
    );
    status.value = state.subscriptionDashboard.status;
    filterForm.append(search, status,
      el("button", { class: "btn ghost", type: "submit", text: "تصفية" }),
    );
    filterForm.addEventListener("submit", (event) => {
      event.preventDefault();
      state.subscriptionDashboard.query = search.value.trim();
      state.subscriptionDashboard.status = status.value;
      renderPage();
    });
    const q = state.subscriptionDashboard.query.toLocaleLowerCase();
    const filtered = records.filter((record) => {
      if (state.subscriptionDashboard.status !== "all" && record.status !== state.subscriptionDashboard.status) return false;
      return !q || [record.subscription_id, record.user_id, record.plan_id]
        .some((value) => String(value || "").toLocaleLowerCase().includes(q));
    });
    const table = el("div", {
      class: "subscription-table-wrap",
      tabindex: "0",
      role: "region",
      "aria-label": "جدول الاشتراكات؛ مرّر أفقياً لعرض كل الأعمدة",
    });
    if (!filtered.length) {
      table.append(el("div", { class: "empty-row", text: records.length ? "لا توجد نتائج تطابق التصفية." : "لا توجد اشتراكات مسجلة في هذا السيرفر." }));
    } else {
      const body = el("tbody");
      filtered.forEach((record) => {
        const plan = (state.subscriptionDashboard.data?.plans || [])
          .find((item) => item.plan_id === record.plan_id);
        const actions = el("div", { class: "subscription-row-actions" },
          subButton("التفاصيل", () => openSubscriptionDetails(record)),
          record.status !== "cancelled" && record.status !== "expired"
            ? subButton("تجديد", () => openSubscriptionRenew(record), "primary")
            : record.status === "expired"
              ? subButton("تجديد", () => openSubscriptionRenew(record), "primary")
              : null,
          record.status === "active"
            ? subButton("إلغاء", () => cancelSubscription(record), "cancel")
            : null,
          subButton("تصحيح", () => openSubscriptionAdjust(record)),
        );
        body.append(el("tr", {},
          el("td", {}, el("strong", { text: record.subscription_id }), el("small", { class: "sub-cell-meta", text: plan?.name || record.plan_id || "بدون خطة" })),
          el("td", { dir: "ltr", text: String(record.user_id) }),
          el("td", {}, subStatus(record.status)),
          el("td", { text: subDate(record.end_date) }),
          el("td", {}, actions),
        ));
      });
      table.append(el("table", {},
        el("thead", {}, el("tr", {},
          el("th", { text: "الاشتراك / الخطة" }),
          el("th", { text: "العضو" }),
          el("th", { text: "الحالة" }),
          el("th", { text: "ينتهي في" }),
          el("th", { text: "الإجراءات" }),
        )),
        body,
      ));
    }
    root.append(filterForm, table);
    return root;
  }
  function subscriptionSettingsView(data) {
    const settings = data.settings || {};
    const rules = settings.notification_rules || {};
    const form = el("form", { class: "subscription-config-form" });
    const top = el("div", { class: "subscription-form-grid" });
    [
      ["enabled", "تفعيل نظام الاشتراكات"],
      ["new_subscription_enabled", "السماح بالاشتراكات الجديدة"],
      ["renewal_enabled", "السماح بالتجديد"],
      ["xp_enabled", "منح XP عبر محرك المستويات"],
      ["notifications_enabled", "تفعيل الإشعارات"],
      ["expiry_enabled", "تطبيق إجراء انتهاء الاشتراك"],
      ["expiry_detection_enabled", "تشغيل فحص الاشتراكات المستحقة"],
      ["reminders_enabled", "تشغيل التذكيرات"],
    ].forEach(([key, label]) => top.append(subCheck(key, label, settings[key])));
    const fields = el("div", { class: "subscription-form-grid" },
      subInput("new_xp_base", "XP الأساسي عند الإنشاء", settings.new_xp_base, "number", { min: "0", max: "100000", step: "1" }),
      subInput("renewal_xp_base", "XP الأساسي عند التجديد", settings.renewal_xp_base, "number", { min: "0", max: "100000", step: "1" }),
      subInput("level_step_xp", "XP الإضافي لكل مستوى", settings.level_step_xp, "number", { min: "0", max: "100000", step: "1" }),
      subInput("new_xp_jitter", "حد الزيادة العشوائية للإنشاء", settings.new_xp_jitter, "number", { min: "0", max: "100000", step: "1" }),
      subInput("renewal_xp_jitter", "حد الزيادة العشوائية للتجديد", settings.renewal_xp_jitter, "number", { min: "0", max: "100000", step: "1" }),
      subInput("new_xp_cap", "الحد الأعلى لـXP الإنشاء", settings.new_xp_cap, "number", { min: "0", max: "100000", step: "1" }),
      subInput("renewal_xp_cap", "الحد الأعلى لـXP التجديد", settings.renewal_xp_cap, "number", { min: "0", max: "100000", step: "1" }),
      subInput("xp_multiplier", "مضاعف XP", settings.xp_multiplier, "number", { min: "0", max: "100", step: "0.01" }),
      subInput("default_duration_days", "مدة الاشتراك الافتراضية بالأيام", settings.default_duration_days, "number", { min: "1", max: "36500", step: "1" }),
      subInput("renewal_duration_days", "مدة التجديد الافتراضية بالأيام", settings.renewal_duration_days, "number", { min: "1", max: "36500", step: "1" }),
      subInput("notification_claim_timeout_minutes", "مهلة استعادة الإشعار العالق بالدقائق", settings.notification_claim_timeout_minutes, "number", { min: "1", max: "120", step: "1" }),
      subSelect("expiry_action", "إجراء الانتهاء", [
        ["expire", "تغيير الحالة إلى منتهي"],
        ["cancel", "تغيير الحالة إلى ملغي"],
        ["keep_active", "إبقاء الحالة نشطة"],
      ], settings.expiry_action || "expire"),
      subSelect("default_plan_id", "الخطة الافتراضية", subSelectOptions(subPlans(true), "بدون خطة افتراضية"), settings.default_plan_id || ""),
    );
    const routing = el("div", { class: "subscription-routing-list" });
    subscriptionEvents.forEach(([eventType, label]) => {
      const rule = rules[eventType] || {};
      const eventTemplates = subSelectOptions(subTemplates(eventType), "استخدم القالب الافتراضي");
      routing.append(el("article", { class: "subscription-routing-card" },
        el("h3", { text: label }),
        el("div", { class: "subscription-checks" },
          subCheck(`rule_${eventType}_enabled`, "تفعيل الحدث", rule.enabled !== false),
          subCheck(`rule_${eventType}_dm_enabled`, "إرسال DM", rule.dm_enabled !== false),
          subCheck(`rule_${eventType}_channel_enabled`, "إرسال إلى قناة", !!rule.channel_enabled),
        ),
        el("div", { class: "subscription-form-grid" },
          subSelect(`rule_${eventType}_channel_id`, "قناة الإرسال", subSelectOptions(subChannels()), rule.channel_id || ""),
          subSelect(`rule_${eventType}_template_id`, "القالب", eventTemplates, rule.template_id || ""),
        ),
      ));
    });
    form.append(
      el("section", { class: "subscription-panel" },
        el("h3", { text: "حالة النظام ومحرك XP" }),
        top,
        fields,
      ),
      el("section", { class: "subscription-panel" },
        el("h3", { text: "توجيه الإشعارات حسب الحدث" }),
        routing,
      ),
      el("div", { class: "subscription-form-actions" },
        el("button", { class: "btn primary", type: "submit", text: "حفظ إعدادات الاشتراكات" }),
        el("span", { class: "subscription-muted", text: `مراجعة الإعدادات ${settings.revision ?? 0} · الحفظ يرفض التعديلات القديمة تلقائياً` }),
      ),
    );
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = new FormData(form);
      const body = {
        expected_revision: Number(settings.revision || 0),
        notification_rules: {},
      };
      const boolKeys = [
        "enabled", "new_subscription_enabled", "renewal_enabled",
        "xp_enabled", "notifications_enabled", "expiry_enabled",
        "expiry_detection_enabled", "reminders_enabled",
      ];
      boolKeys.forEach((key) => {
        body[key] = form.elements.namedItem(key).checked;
      });
      const intKeys = [
        "new_xp_base", "renewal_xp_base", "level_step_xp", "new_xp_jitter",
        "renewal_xp_jitter", "new_xp_cap", "renewal_xp_cap",
        "default_duration_days", "renewal_duration_days",
        "notification_claim_timeout_minutes",
      ];
      intKeys.forEach((key) => {
        body[key] = Number(values.get(key));
      });
      body.xp_multiplier = Number(values.get("xp_multiplier"));
      body.expiry_action = values.get("expiry_action");
      body.default_plan_id = values.get("default_plan_id") || null;
      subscriptionEvents.forEach(([eventType]) => {
        body.notification_rules[eventType] = {
          enabled: form.elements.namedItem(`rule_${eventType}_enabled`).checked,
          dm_enabled: form.elements.namedItem(`rule_${eventType}_dm_enabled`).checked,
          channel_enabled: form.elements.namedItem(`rule_${eventType}_channel_enabled`).checked,
          channel_id: values.get(`rule_${eventType}_channel_id`) || null,
          template_id: values.get(`rule_${eventType}_template_id`) || null,
        };
      });
      await subscriptionPost("/settings", body, "تم حفظ إعدادات الاشتراكات وتسجيلها في التدقيق.");
    });
    return form;
  }
  function subscriptionPlanForm(plan = null) {
    const form = el("form", { class: "subscription-entity-form" });
    const planOverrides = plan?.notification_overrides || {};
    const globalRules = state.subscriptionDashboard.data?.settings?.notification_rules || {};
    const planRouting = el("div", { class: "subscription-plan-routing" });
    subscriptionEvents.forEach(([eventType, label]) => {
      const override = planOverrides[eventType] || {};
      const globalRule = globalRules[eventType] || {};
      const effective = (key, fallback) =>
        Object.prototype.hasOwnProperty.call(override, key) ? override[key] : fallback;
      planRouting.append(el("article", { class: "subscription-routing-card" },
        el("h4", { text: label }),
        subCheck(`override_${eventType}`, "تخصيص توجيه هذا الحدث لهذه الخطة", Object.keys(override).length > 0),
        el("div", { class: "subscription-checks" },
          subCheck(`override_${eventType}_enabled`, "الإشعار مفعل", effective("enabled", globalRule.enabled !== false)),
          subCheck(`override_${eventType}_dm_enabled`, "إرسال DM", effective("dm_enabled", globalRule.dm_enabled !== false)),
          subCheck(`override_${eventType}_channel_enabled`, "إرسال إلى قناة", !!effective("channel_enabled", globalRule.channel_enabled)),
        ),
        el("div", { class: "subscription-form-grid" },
          subSelect(
            `override_${eventType}_channel_id`,
            "القناة",
            subSelectOptions(subChannels()),
            effective("channel_id", globalRule.channel_id || ""),
          ),
          subSelect(
            `override_${eventType}_template_id`,
            "القالب",
            subSelectOptions(subTemplates(eventType), "استخدم القالب العام"),
            effective("template_id", globalRule.template_id || ""),
          ),
        ),
      ));
    });
    form.append(
      el("input", { type: "hidden", name: "plan_id", value: plan?.plan_id || "" }),
      el("div", { class: "subscription-form-grid" },
        subInput("name", "اسم الخطة", plan?.name || "", "text", { maxlength: "80", required: true }),
        subInput("duration_days", "المدة بالأيام", plan?.duration_days ?? 30, "number", { min: "1", max: "36500", required: true }),
        subInput("description", "الوصف", plan?.description || "", "text", { maxlength: "500" }),
        subInput("price_cents", "السعر بأصغر وحدة نقدية (اختياري)", plan?.price_cents ?? "", "number", { min: "0", max: "1000000000", step: "1" }, "مثال: 499 = 4.99 من العملة المحددة. لا توجد معالجة دفع."),
        subInput("currency", "رمز العملة", plan?.currency || "USD", "text", { minlength: "3", maxlength: "3", pattern: "[A-Za-z]{3}", dir: "ltr" }),
        subInput("new_xp_base", "XP الإنشاء (فارغ = افتراضي السيرفر)", plan?.new_xp_base ?? "", "number", { min: "0", max: "100000", step: "1" }),
        subInput("renewal_xp_base", "XP التجديد (فارغ = افتراضي السيرفر)", plan?.renewal_xp_base ?? "", "number", { min: "0", max: "100000", step: "1" }),
        subInput("xp_multiplier", "مضاعف XP (فارغ = افتراضي السيرفر)", plan?.xp_multiplier ?? "", "number", { min: "0", max: "100", step: "0.01" }),
        subSelect("expiry_action", "إجراء الانتهاء", [
          ["", "افتراضي السيرفر"],
          ["expire", "منتهي"],
          ["cancel", "ملغي"],
          ["keep_active", "إبقاء نشط"],
        ], plan?.expiry_action || ""),
      ),
      el("div", { class: "subscription-checks" },
        subCheck("xp_enabled", "منح XP لهذه الخطة", plan?.xp_enabled !== false),
        subCheck("notifications_enabled", "إشعارات الخطة", plan?.notifications_enabled !== false),
        subCheck("reminders_enabled", "تذكيرات الانتهاء", plan?.reminders_enabled !== false),
        subCheck("enabled", "الخطة متاحة", plan?.enabled !== false),
      ),
      el("section", { class: "subscription-plan-routing-panel" },
        el("h4", { text: "توجيه الإشعارات الخاص بالخطة" }),
        el("p", { class: "subscription-muted", text: "اختياري: فعّل التخصيص للحدث لتجاوز توجيه السيرفر لهذه الخطة فقط." }),
        planRouting,
      ),
      el("div", { class: "subscription-form-actions" },
        el("button", { class: "btn primary", type: "submit", text: plan ? "حفظ الخطة" : "إنشاء الخطة" }),
        plan?.enabled ? subButton("تعطيل", async () => {
          if (!window.confirm(`تعطيل الخطة «${plan.name}»؟ ستبقى الاشتراكات الحالية محفوظة.`)) return;
          const result = await subscriptionPost(`/plans/${encodeURIComponent(plan.plan_id)}/disable`, {}, "تم تعطيل الخطة.");
          if (result) renderPage();
        }, "cancel") : null,
      ),
    );
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = new FormData(form);
      const optionalNumber = (key) => String(values.get(key) || "").trim() === ""
        ? null
        : Number(values.get(key));
      const body = {
        name: String(values.get("name") || "").trim(),
        description: String(values.get("description") || ""),
        duration_days: Number(values.get("duration_days")),
        price_cents: optionalNumber("price_cents"),
        currency: String(values.get("currency") || "USD").trim().toUpperCase(),
        xp_enabled: form.elements.namedItem("xp_enabled").checked,
        new_xp_base: optionalNumber("new_xp_base"),
        renewal_xp_base: optionalNumber("renewal_xp_base"),
        xp_multiplier: optionalNumber("xp_multiplier"),
        notification_overrides: {},
        notifications_enabled: form.elements.namedItem("notifications_enabled").checked,
        reminders_enabled: form.elements.namedItem("reminders_enabled").checked,
        expiry_action: values.get("expiry_action") || null,
        enabled: form.elements.namedItem("enabled").checked,
      };
      subscriptionEvents.forEach(([eventType]) => {
        if (!form.elements.namedItem(`override_${eventType}`).checked) return;
        body.notification_overrides[eventType] = {
          enabled: form.elements.namedItem(`override_${eventType}_enabled`).checked,
          dm_enabled: form.elements.namedItem(`override_${eventType}_dm_enabled`).checked,
          channel_enabled: form.elements.namedItem(`override_${eventType}_channel_enabled`).checked,
          channel_id: values.get(`override_${eventType}_channel_id`) || null,
          template_id: values.get(`override_${eventType}_template_id`) || null,
        };
      });
      const planId = String(values.get("plan_id") || "");
      if (planId) body.plan_id = planId;
      const result = await subscriptionPost("/plans", body, planId ? "تم حفظ الخطة." : "تم إنشاء الخطة.");
      if (result) renderPage();
    });
    return form;
  }
  function subscriptionPlansView(data) {
    const plans = data.plans || [];
    return el("div", { class: "subscription-stack" },
      el("section", { class: "subscription-panel" },
        el("h3", { text: "إضافة خطة" }),
        el("p", { class: "subscription-muted", text: "الخطط تصنيف ومدد ومزايا XP وإشعارات؛ لا تُنشئ عملية دفع أو تحصيل." }),
        subscriptionPlanForm(),
      ),
      el("div", { class: "subscription-entity-grid" },
        ...(plans.length
          ? plans.map((plan) => el("section", { class: `subscription-panel subscription-entity${plan.enabled ? "" : " is-disabled"}` },
            el("div", { class: "subscription-entity-head" },
              el("div", {}, el("h3", { text: plan.name }), el("small", { text: `${plan.duration_days} يوم · ${plan.plan_id}` })),
              subStatus(plan.enabled ? "active" : "disabled"),
            ),
            plan.description ? el("p", { class: "subscription-muted", text: plan.description }) : null,
            subscriptionPlanForm(plan),
          ))
          : [el("div", { class: "empty-row", text: "لا توجد خطط مخصصة؛ يمكن للنظام استخدام المدة الافتراضية." })]),
      ),
    );
  }
  function subscriptionReminderForm(reminder = null) {
    const form = el("form", { class: "subscription-entity-form" });
    const planSelect = el("select", { name: "plan_ids", multiple: true, size: "4" },
      subPlans().map(([id, name]) => el("option", { value: id, text: name })),
    );
    const selectedPlans = new Set(reminder?.conditions?.plan_ids || []);
    [...planSelect.options].forEach((option) => {
      option.selected = selectedPlans.has(option.value);
    });
    form.append(
      el("input", { type: "hidden", name: "reminder_id", value: reminder?.reminder_id || "" }),
      el("div", { class: "subscription-form-grid" },
        subInput("name", "اسم التذكير", reminder?.name || "", "text", { maxlength: "80", required: true }),
        subInput("hours_before", "قبل الانتهاء (ساعات)", reminder?.hours_before ?? 24, "number", { min: "1", max: "876000", step: "1", required: true }),
        subSelect("template_id", "قالب تذكير", subSelectOptions(subTemplates("expiring"), "القالب الافتراضي"), reminder?.template_id || ""),
        subSelect("channel_id", "قناة الإرسال", subSelectOptions(subChannels()), reminder?.channel_id || ""),
        subField("قصر التذكير على الخطط (اختياري)", planSelect, "اترك الكل غير محدد لتطبيقه على جميع الخطط."),
      ),
      el("div", { class: "subscription-checks" },
        subCheck("enabled", "التذكير مفعل", reminder?.enabled !== false),
        subCheck("dm_enabled", "إرسال DM", reminder?.dm_enabled !== false),
        subCheck("channel_enabled", "إرسال إلى القناة", !!reminder?.channel_enabled),
      ),
      el("div", { class: "subscription-form-actions" },
        el("button", { class: "btn primary", type: "submit", text: reminder ? "حفظ التذكير" : "إنشاء التذكير" }),
        reminder?.enabled ? subButton("تعطيل", async () => {
          if (!window.confirm(`تعطيل التذكير «${reminder.name}»؟`)) return;
          const result = await subscriptionPost(`/reminders/${encodeURIComponent(reminder.reminder_id)}/disable`, {}, "تم تعطيل التذكير.");
          if (result) renderPage();
        }, "cancel") : null,
      ),
    );
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = new FormData(form);
      const planIds = [...planSelect.selectedOptions].map((option) => option.value);
      const body = {
        name: String(values.get("name") || "").trim(),
        hours_before: Number(values.get("hours_before")),
        enabled: form.elements.namedItem("enabled").checked,
        dm_enabled: form.elements.namedItem("dm_enabled").checked,
        channel_enabled: form.elements.namedItem("channel_enabled").checked,
        channel_id: values.get("channel_id") || null,
        template_id: values.get("template_id") || null,
        conditions: planIds.length ? { plan_ids: planIds } : {},
      };
      const reminderId = String(values.get("reminder_id") || "");
      if (reminderId) body.reminder_id = reminderId;
      const result = await subscriptionPost("/reminders", body, reminderId ? "تم حفظ التذكير." : "تم إنشاء التذكير.");
      if (result) renderPage();
    });
    return form;
  }
  function subscriptionRemindersView(data) {
    const reminders = data.reminders || [];
    return el("div", { class: "subscription-stack" },
      el("section", { class: "subscription-panel" },
        el("h3", { text: "إضافة قاعدة تذكير" }),
        el("p", { class: "subscription-muted", text: "القواعد محفوظة في قاعدة البيانات وتطبقها مهمة البوت تلقائياً؛ عند التأخر يرسل العامل أقرب تذكير مستحق فقط." }),
        subscriptionReminderForm(),
      ),
      el("div", { class: "subscription-entity-grid" },
        ...(reminders.length
          ? reminders.map((reminder) => el("section", { class: `subscription-panel subscription-entity${reminder.enabled ? "" : " is-disabled"}` },
            el("div", { class: "subscription-entity-head" },
              el("div", {}, el("h3", { text: reminder.name }), el("small", { text: `قبل ${reminder.hours_before} ساعة · ${reminder.reminder_id}` })),
              subStatus(reminder.enabled ? "active" : "disabled"),
            ),
            subscriptionReminderForm(reminder),
          ))
          : [el("div", { class: "empty-row", text: "لا توجد قواعد تذكير." })]),
      ),
    );
  }
  function subscriptionTemplateForm(template = null) {
    const form = el("form", { class: "subscription-entity-form" });
    const eventOptions = subscriptionEvents.map(([value, label]) => [value, label]);
    form.append(
      el("input", { type: "hidden", name: "template_id", value: template?.template_id || "" }),
      el("div", { class: "subscription-form-grid" },
        subInput("name", "اسم القالب", template?.name || "", "text", { maxlength: "80", required: true }),
        subSelect("event_type", "نوع الحدث", eventOptions, template?.event_type || "created", template?.is_default ? { disabled: true } : {}),
      ),
      subField("نص الرسالة",
        el("textarea", { name: "content", rows: "4", maxlength: "1000", required: true, placeholder: "استخدم الحقول مثل {user} و{server} و{end_date} و{xp}." }, template?.content || ""),
        "الحقول المتاحة: {user} {name} {server} {plan} {start_date} {end_date} {days_remaining} {subscription_id} {xp} {level} {message} {remaining}."),
      el("div", { class: "subscription-checks" }, subCheck("enabled", "القالب متاح للاختيار", template?.enabled !== false)),
      el("div", { class: "subscription-form-actions" },
        el("button", { class: "btn primary", type: "submit", text: template ? "حفظ القالب" : "إنشاء القالب" }),
        template?.enabled && !template.is_default
          ? subButton("تعطيل", async () => {
            if (!window.confirm(`تعطيل القالب «${template.name}»؟`)) return;
            const result = await subscriptionPost(`/templates/${encodeURIComponent(template.template_id)}/disable`, {}, "تم تعطيل القالب.");
            if (result) renderPage();
          }, "cancel")
          : null,
      ),
    );
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = new FormData(form);
      const body = {
        name: String(values.get("name") || "").trim(),
        event_type: String(values.get("event_type") || "created"),
        content: String(values.get("content") || ""),
        enabled: form.elements.namedItem("enabled").checked,
      };
      const templateId = String(values.get("template_id") || "");
      if (templateId) body.template_id = templateId;
      const result = await subscriptionPost("/templates", body, templateId ? "تم حفظ القالب." : "تم إنشاء القالب.");
      if (result) renderPage();
    });
    return form;
  }
  function subscriptionTemplatesView(data) {
    const templates = data.templates || [];
    return el("div", { class: "subscription-stack" },
      el("section", { class: "subscription-panel" },
        el("h3", { text: "إنشاء قالب" }),
        subscriptionTemplateForm(),
      ),
      ...subscriptionEvents.map(([eventType, label]) => {
        const entries = templates.filter((template) => template.event_type === eventType);
        return el("section", { class: "subscription-panel" },
          el("h3", { text: label }),
          entries.length
            ? el("div", { class: "subscription-entity-grid" },
              ...entries.map((template) => el("article", { class: `subscription-panel subscription-template-card${template.enabled ? "" : " is-disabled"}` },
                el("div", { class: "subscription-entity-head" },
                  el("div", {}, el("h4", { text: template.name }), el("small", { text: template.is_default ? "قالب افتراضي" : template.template_id })),
                  subStatus(template.enabled ? "active" : "disabled"),
                ),
                subscriptionTemplateForm(template),
              )),
            )
            : el("p", { class: "empty-row", text: "لا توجد قوالب لهذا الحدث." }),
        );
      }),
    );
  }
  function subscriptionLogsView(data) {
    const notifications = data.notifications || [];
    const controlAudit = data.control_audit || [];
    const adminAudit = data.admin_audit || [];
    const rows = (items, renderRow, empty) => items.length
      ? el("div", { class: "subscription-audit-list" }, ...items.map(renderRow))
      : el("p", { class: "empty-row", text: empty });
    return el("div", { class: "subscription-stack" },
      el("section", { class: "subscription-panel" },
        el("h3", { text: "حالة التسليم والإشعارات" }),
        el("p", { class: "subscription-muted", text: "آخر 100 إشعار، مع الوجهة والحالة ورسالة الخطأ عند الفشل." }),
        rows(notifications, (item) => {
          const delivery = item.payload || {};
          const destinations = [
            delivery.dm_enabled ? "DM" : "",
            delivery.channel_enabled
              ? `قناة ${window.guildChannels?.[String(delivery.channel_id)]?.name
                ? `#${window.guildChannels[String(delivery.channel_id)].name}`
                : delivery.channel_id || "غير محددة"}`
              : "",
          ].filter(Boolean).join(" + ");
          return el("article", { class: "subscription-audit-row" },
            el("strong", { text: `${item.event_type} · ${item.subscription_id}` }),
            subStatus(item.status),
            el("span", { text: destinations || "لا توجد وجهة محفوظة" }),
            el("small", { text: `${subDate(item.created_at)}${item.last_error ? ` · ${item.last_error}` : ""}` }),
          );
        }, "لا توجد إشعارات مسجلة."),
      ),
      el("section", { class: "subscription-panel" },
        el("h3", { text: "سجل تعديلات الإعدادات والخطط" }),
        rows(controlAudit, (item) => el("article", { class: "subscription-audit-row" },
          el("strong", { text: `${item.entity_type} · ${item.operation} · ${item.entity_id}` }),
          el("span", { text: `المسؤول ${item.actor_id} · ${subDate(item.created_at)}` }),
        ), "لا توجد تغييرات على عناصر التحكم."),
      ),
      el("section", { class: "subscription-panel" },
        el("h3", { text: "سجل الاشتراكات الإدارية" }),
        rows(adminAudit, (item) => el("article", { class: "subscription-audit-row" },
          el("strong", { text: `${item.event_type || "تعديل"} · ${item.subscription_id}` }),
          el("span", { text: `العضو ${item.user_id} · المسؤول ${item.actor_id}` }),
          el("small", { text: `${subDate(item.created_at)}${item.after?.reason ? ` · ${item.after.reason}` : ""}` }),
        ), "لا توجد إجراءات إدارية مسجلة."),
      ),
    );
  }
  function subscriptionDashboardView() {
    const viewState = state.subscriptionDashboard;
    if (!viewState.data || viewState.guildId !== state.guild?.id) {
      if (!viewState.loading) queueMicrotask(() => loadSubscriptionDashboard(state.guild?.id));
      return el("section", { id: "view-subscriptions", class: "subscription-view" },
        el("div", { class: "section-intro" },
          el("div", { class: "eyebrow", text: `${state.guild?.name || "AIGES"} / SUBSCRIPTION CONTROL` }),
          el("h1", { text: "مركز الاشتراكات" }),
        ),
        viewState.error
          ? el("div", { class: "subscription-error", role: "alert" },
            el("span", { text: viewState.error }),
            subButton("إعادة المحاولة", () => loadSubscriptionDashboard(state.guild?.id), "primary"),
          )
          : el("div", { class: "loading" }, el("div", { class: "skeleton" }), el("p", { text: "جارٍ تحميل بيانات الاشتراكات المحفوظة…" })),
      );
    }
    const data = viewState.data;
    const stats = data.analytics || {};
    const tab = subscriptionTabs.some(([key]) => key === viewState.tab) ? viewState.tab : "overview";
    const tabs = el("nav", { class: "subscription-tabs", "aria-label": "أقسام الاشتراكات" },
      ...subscriptionTabs.map(([key, label]) => el("button", {
        type: "button",
        class: tab === key ? "is-active" : "",
        "aria-pressed": String(tab === key),
        "aria-current": tab === key ? "true" : false,
        text: label,
        onClick: () => {
          viewState.tab = key;
          sessionStorage.setItem("subscription-tab", key);
          renderPage();
        },
      })),
    );
    let panel;
    if (tab === "subscriptions") {
      panel = el("div", { class: "subscription-stack" },
        el("section", { class: "subscription-panel" },
          el("div", { class: "subscription-entity-head" },
            el("div", {}, el("h3", { text: "سجلات الاشتراك" }), el("small", { text: "حتى 100 سجل حديث؛ المعرفات تبقى كنصوص Discord." })),
            subButton("＋ إنشاء اشتراك", openSubscriptionGrant, "primary"),
          ),
          subscriptionRecordsView(data.subscriptions || []),
        ),
      );
    } else if (tab === "settings") {
      panel = subscriptionSettingsView(data);
    } else if (tab === "plans") {
      panel = subscriptionPlansView(data);
    } else if (tab === "reminders") {
      panel = subscriptionRemindersView(data);
    } else if (tab === "templates") {
      panel = subscriptionTemplatesView(data);
    } else if (tab === "logs") {
      panel = subscriptionLogsView(data);
    } else {
      const metricKeys = ["active_subscriptions", "expired_subscriptions", "expiring_soon", "new_subscriptions_today", "renewals_this_month", "total_subscription_xp"];
      const metricLabels = ["اشتراكات نشطة", "اشتراكات منتهية", "تنتهي خلال 7 أيام", "جديدة اليوم", "تجديدات هذا الشهر", "XP الاشتراكات"];
      const metricHost = el("div", { class: "subscription-stat-grid", "data-subscription-stats": "true" },
        ...metricKeys.map((key, index) => el("article", { class: "subscription-stat-card" },
          el("small", { text: metricLabels[index] }),
          el("strong", { text: subNumber(stats[key]) }),
        )),
      );
      enhanceSubscriptionStats(metricHost, metricKeys.map((key, index) => ({
        id: `subscription-${state.guild.id}-${key}`,
        label: metricLabels[index],
        value: Math.max(0, Number(stats[key]) || 0),
      })));
      panel = el("div", { class: "subscription-stack" },
        metricHost,
        el("section", { class: "subscription-panel" },
          el("div", { class: "subscription-entity-head" },
            el("div", {}, el("h3", { text: "أحدث الاشتراكات" }), el("small", { text: "تُحدّث الأرقام بعد كل قراءة للبيانات المحفوظة." })),
            subButton("عرض الاشتراكات", () => { viewState.tab = "subscriptions"; renderPage(); }),
          ),
          subscriptionRecordsView((data.subscriptions || []).slice(0, 8)),
        ),
        el("section", { class: "subscription-panel" },
          el("div", { class: "subscription-entity-head" },
            el("div", {}, el("h3", { text: "آخر الإشعارات" }), el("small", { text: "نتائج التسليم الفعلية من عامل البوت." })),
            subButton("سجل التسليم", () => { viewState.tab = "logs"; renderPage(); }),
          ),
          (data.notifications || []).length
            ? el("div", { class: "subscription-audit-list" },
              ...(data.notifications || []).slice(0, 5).map((item) => el("article", { class: "subscription-audit-row" },
                el("strong", { text: `${item.event_type} · ${item.subscription_id}` }),
                subStatus(item.status),
                el("small", { text: `${subDate(item.created_at)}${item.last_error ? ` · ${item.last_error}` : ""}` }),
              )),
            )
            : el("p", { class: "empty-row", text: "لا توجد إشعارات بعد." }),
        ),
      );
    }
    return el("section", { id: "view-subscriptions", class: "subscription-view" },
      el("div", { class: "section-intro" },
        el("div", { class: "eyebrow", text: `${state.guild?.name || "AIGES"} / SUBSCRIPTION CONTROL` }),
        el("h1", { text: "مركز الاشتراكات" }),
        el("p", { text: "تحكم في الخطط وXP والتذكيرات ورسائل الأعضاء، مع سجل تدقيق موحد فوق قاعدة البيانات ومحرك المستويات الحالي." }),
      ),
      el("div", { class: "subscription-toolbar" },
        tabs,
        subButton(viewState.loading ? "جارٍ التحديث…" : "تحديث البيانات", () => loadSubscriptionDashboard(state.guild?.id), "ghost", viewState.loading),
      ),
      viewState.error ? el("div", { class: "subscription-error", role: "alert", text: viewState.error }) : null,
      panel,
    );
  }
  function economyView() {
    const snapshot = state.economy.settings || { settings: {} };
    const config = snapshot.settings || {};
    const channels = state.meta?.channels || [];
    const roles = state.meta?.roles || [];
    const channelSelect = el(
      "select",
      { name: "leaderboard_channel_id", required: true },
      el("option", { value: "0", text: "لا توجد قناة مثبتة" }),
      channels.map((channel) => el("option", { value: channel.id, text: `#${channel.name}` })),
    );
    channelSelect.value = String(config.leaderboard_channel_id || "0");
    const supportSelect = el(
      "select",
      { name: "economy_support_role_ids", multiple: true, size: "4" },
      roles.map((role) => el("option", { value: role.id, text: role.name })),
    );
    const selectedSupportRoles = new Set((config.economy_support_role_ids || []).map(String));
    supportSelect.querySelectorAll("option").forEach((option) => {
      option.selected = selectedSupportRoles.has(String(option.value));
    });
    const form = el(
      "form",
      { class: "fields economy-config-form" },
      el("label", {}, el("span", { text: "قناة لوحة المتصدرين" }), channelSelect),
      el("label", {}, el("span", { text: "المكافأة اليومية الأساسية" }), el("input", { name: "daily_base_amount", type: "number", min: "0", max: "1000000", value: String(config.daily_base_amount ?? 200) })),
      el("details", { class: "economy-role-multipliers pc31-advanced" },
        el("summary",{},el("strong",{text:"مضاعفات الرتب"}),el("small",{text:String(roles.length)+" رتبة · إعدادات متقدمة"})),
        el("p",{class:"hint",text:"اترك القيمة فارغة لإلغاء المضاعف"}),
        ...roles.map((role) => {
          const input = el("input", { type: "number", min: "0.1", max: "10", step: "0.1", value: state.economy.multipliers[String(role.id)] ?? "", "data-role-multiplier": role.id, placeholder: "1.0×" });
          return el("label", { class: "economy-role-row" }, el("span", { text: role.name }), input);
        }),
      ),
      el("label", {}, el("span", { text: "أدوار دعم الاقتصاد" }), supportSelect),
      el("div",{class:"pc31-form-actions wide"},el("button", { class: "btn primary", type: "submit", text: "حفظ وتثبيت اللوحة 📌" })),
    );
    form.onsubmit = async (event) => {
      event.preventDefault();
      const multipliers = {};
      form.querySelectorAll("[data-role-multiplier]").forEach((input) => {
        if (input.value) multipliers[input.dataset.roleMultiplier] = Number(input.value);
      });
      const body = {
        leaderboard_channel_id: channelSelect.value,
        daily_base_amount: Number(form.elements.daily_base_amount.value),
        role_multipliers: multipliers,
        economy_support_role_ids: [...supportSelect.selectedOptions].map((option) => option.value),
      };
      const response = await writeApi(`api/guild/${state.guild.id}/economy/config`, body);
      const data = await readJson(response, {});
      if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر حفظ إعدادات الاقتصاد");
      toast("✅ تم حفظ إعدادات الاقتصاد وتثبيت اللوحة", "success", 3000);
      await refreshEconomy();
    };
    const openAdjust = (row) => {
      const back = el("div", { class: "modal-back", role: "dialog", "aria-modal": "true" });
      const wallet = el("input", { name: "wallet_delta", type: "number", placeholder: "مثال: 500 أو -250", value: "0" });
      const edit = el("form", { class: "fields" },
        el("label", {}, el("span", { text: "إضافة/خصم رصيد" }), wallet),
        el("button", { class: "btn primary", type: "submit", text: "تنفيذ التعديل فوراً" }),
      );
      edit.onsubmit = async (event) => {
        event.preventDefault();
        const response = await writeApi(`api/guild/${state.guild.id}/economy/adjust`, {
          user_id: row.user_id,
          wallet_delta: Number(wallet.value || 0),
        });
        const data = await readJson(response, {});
        if (!response.ok) return toast(data.fields ? Object.values(data.fields)[0] : "تعذر تعديل الحساب");
        back.remove();
        toast("✅ تم تحديث حساب العضو", "success", 2500);
        await refreshEconomy();
      };
      back.append(el("div", { class: "modal" },
        el("h2", { text: `تعديل حساب ${row.user_id}` }),
        el("p", { text: `الرصيد الحالي: ${(Number(row.balance) + Number(row.bank)).toLocaleString()}` }),
        edit,
        el("button", { class: "btn ghost", type: "button", text: "إلغاء", onClick: () => back.remove() }),
      ));
      document.body.append(back);
    };
    const rows = state.economy.wealth.length
      ? state.economy.wealth.map((row, index) => el("button", { class: "economy-user-row", type: "button", onClick: () => openAdjust(row) },
        el("span", { text: `#${index + 1}` }),
        el("strong", { text: `عضو ${row.user_id}` }),
        el("span", { text: `${Number(row.total).toLocaleString()} AG` }),
      ))
      : [el("div", { class: "empty-row", text: "لا توجد حسابات اقتصادية بعد" })];
    return el("section", { id: "view-economy", class: "economy-view" },
      el("div", { class: "section-intro" }, el("div", { class: "eyebrow", text: `${state.guild.name} / ECONOMY CONTROL` }), el("h1", { text: "اقتصاد آيغون" }), el("p", { text: "محافظ الأعضاء، متجر الألوان والرتب، والمكافآت اليومية." })),
      workspaceSections("economy", [
      ["accounts", "حسابات الأعضاء", el("section", { class: "overview-panel economy-leaderboard-panel" },
        el("div", { class: "panel-heading" }, el("div", { class: "eyebrow", text: "LIVE BALANCE MANAGER" }), el("h2", { text: "أغنى الأعضاء" }), el("small", { text: "اضغط على أي صف لفتح التعديل السريع" })),
        el("div", { class: "economy-user-list" }, rows),
      )],
      ["market", "متجر آيغون", window.aigonMarket({el, api, writeApi, guild:state.guild, channels, roles})],
      ["settings", "الإعدادات والمكافآت", card("إعدادات الاقتصاد واللوحة الحية", form)],
      ]),
    );
  }
  async function refreshEconomy() {
    if (!state.guild?.id) return;
    try {
      const response = await api(`api/guild/${state.guild.id}/economy`);
      if (response.ok) {
        const data = await readJson(response, {});
        state.economy = {
          wealth: data.wealth || [],
          settings: data.settings || { settings: {} },
          multipliers: data.multipliers || {},
        };
        if (state.activeView === "economy") renderPage();
      }
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر تحديث مركز الاقتصاد");
    }
  }
  function analyticsView() {
    const categories = [
      ["log_sanctions", "⚔️", "سجل العقوبات", "الحظر والطرد وTimeout", "#DC2626"],
      ["log_violations", "⚠️", "سجل المخالفات", "الإنذارات وإدارة الدردشة", "#EAB308"],
      ["log_automod", "🛡️", "سجل AutoMod", "الإجراءات وقواعد AutoMod", "#F97316"],
      ["log_ticket", "🎫", "سجل التذاكر", "الفتح والاستلام والإغلاق والتصعيد", "#14B8A6"],
      ["log_channel", "📁", "سجل القنوات", "القنوات والصلاحيات وThreads", "#10B981"],
      ["log_server", "🏰", "سجل السيرفر", "إعدادات السيرفر وEmoji وWebhook", "#3B82F6"],
      ["log_member", "👤", "سجل الأعضاء", "الدخول والمغادرة وتغييرات الملف", "#22C55E"],
      ["log_invites", "🔗", "سجل الدعوات", "الدعوات والاستخدام ونسبة الانضمام", "#38BDF8"],
      ["log_message", "💬", "سجل الرسائل", "الحذف والتعديل والتثبيت", "#EF4444"],
      ["log_voice", "🎙️", "سجل النشاط الصوتي", "الدخول والخروج والتنقل والكتم", "#06B6D4"],
      ["log_react", "👍", "سجل التفاعلات", "إضافة التفاعلات وإزالتها ومسحها", "#EC4899"],
      ["log_roles", "🎭", "سجل الرتب والصلاحيات", "إنشاء الرتب وصلاحياتها وتعيينها", "#8B5CF6"],
      ["log_security", "🛡️", "سجل التدقيق والأمان", "إجراءات المشرفين من Audit Log", "#F97316"],
    ];
    const channels = (state.meta?.channels || []).filter(channel => channel.type === "text");
    const routeState = state.logRouting?.channels || {};
    const hub = state.logRouting?.hub || {};
    const sections = hub.sections || [];
    const configured = Boolean(hub.channel_id && hub.channel_id !== "0");
    const fresh = !configured && !Object.values(routeState).some(id => Number(id));
    const guildId = state.guild.id;
    const discordLink = (path, label) => el("a", {
      href: `https://discord.com/channels/${guildId}/${path}`, text: label, target: "_blank", rel: "noopener",
    });
    const parent = el("select", { class: "analytics-channel-select", "aria-label": "قناة السجلات" },
      el("option", { value: "", text: "اختر قناة نصية خاصة بالإدارة" }),
      ...channels.map(channel => el("option", { value: channel.id,
        text: (channel.category ? channel.category + " / " : "") + "#" + channel.name })));
    if (configured && channels.some(channel => channel.id === hub.channel_id)) parent.value = hub.channel_id;
    const directory = el("div", { class: "log-hub-directory" },
      ...sections.map(section => section.thread_id !== "0"
        ? discordLink(section.thread_id, section.name)
        : el("span", { text: section.name })));
    const savedSettings = state.logRouting?.settings || {};
    const eventOptions = state.logRouting?.event_options || {};
    const statuses = state.logRouting?.statuses || {};
    state.logRouting.settings ||= {};
    const cards = categories.map(([key, icon, title, hint, accent]) => {
      const options = eventOptions[key] || [];
      const defaultEvents = options
        .filter((item) => !["message_delete_content", "message_edit_content", "bot_delete"].includes(item.id))
        .map((item) => item.id);
      const current = savedSettings[key] || {
        enabled: Boolean(routeState[key] && routeState[key] !== "0"),
        events: defaultEvents,
      };
      const setting = {
        enabled: fresh && !state.logRouting.drafted ? true : Boolean(current.enabled),
        events: Array.isArray(current.events) ? [...current.events] : defaultEvents,
      };
      state.logRouting.settings[key] = setting;
      const enabledInput = el("input", { type: "checkbox", "aria-label": `تشغيل ${title}` });
      enabledInput.checked = setting.enabled;
      enabledInput.onchange = () => { setting.enabled = enabledInput.checked; };
      const eventSummary = el("summary", {
        text: `أنواع الأحداث المحددة (${setting.events.length}/${options.length})`,
      });
      const eventChecks = options.map((option) => {
        const checkbox = el("input", { type: "checkbox", "aria-label": option.label });
        checkbox.checked = setting.events.includes(option.id);
        checkbox.onchange = () => {
          const selected = new Set(setting.events);
          if (checkbox.checked) selected.add(option.id);
          else selected.delete(option.id);
          setting.events = [...selected];
          eventSummary.textContent = `أنواع الأحداث المحددة (${setting.events.length}/${options.length})`;
        };
        return el("label", { class: "analytics-event-option" },
          checkbox, el("span", { text: option.label }),
        );
      });
      const status = statuses[key] || {
        state: setting.enabled ? "unconfigured" : "disabled",
        label: setting.enabled ? "اختر قناة" : "متوقف",
        detail: "",
      };
      return el(
        "article",
        { class: "analytics-route-card", style: `--route-accent:${accent}` },
        el("div", { class: "analytics-route-head" },
          el("span", { class: "analytics-route-icon", text: icon }),
          el("div", {}, el("strong", { text: title }), el("small", { text: hint })),
          configured ? el("span", { class: `analytics-status analytics-status-${status.state}`, text: status.label, title: status.detail || status.label }) : null,
        ),
        el("label", { class: "analytics-enabled-toggle" },
          enabledInput,
          el("span", { text: "تسجيل أحداث هذا القسم" }),
        ),
        el("small", { class: "log-hub-target", text: hub.destinations?.[key] || title }),
        el("details", { class: "analytics-event-details" },
          eventSummary,
          el("div", { class: "analytics-event-list" }, ...eventChecks),
        ),
        status.detail ? el("small", { class: "analytics-status-detail", text: status.detail }) : null,
        el("div", { class: "analytics-route-actions" },
          el("button", {
            class: "btn analytics-test-button", type: "button", disabled: !configured,
            text: "اختبار الثريد",
            onClick: async (event) => {
              if (parent.value !== hub.channel_id) return toast("احفظ قناة السجلات أولًا", "warn");
              pulse();
              const button = event.currentTarget;
              button.disabled = true;
              try {
                const response = await writeApi(`api/guild/${state.guild.id}/logs/test/${key}`, {});
                const data = await readJson(response, {});
                const message = {
                  category_unassigned: "اختر قناة السجلات ثم احفظ الفهرس",
                  missing_send_permission: "البوت لا يملك صلاحية إرسال الرسائل في هذه القناة",
                  discord_unavailable: "تعذر الوصول إلى Discord حالياً",
                }[data.error] || "تعذر إرسال التجربة";
                toast(response.ok ? "وصل الاختبار إلى الثريد" : data.fields?.channel || message, response.ok ? "success" : "warn");
              } catch (error) {
                toast("تعذر إرسال رسالة الاختبار", "warn");
              } finally {
                button.disabled = false;
              }
            },
          }),
          el("button", {
            class: "btn analytics-disable-button", type: "button", title: "تعطيل هذا التصنيف",
            text: "✕ إيقاف القسم",
            onClick: () => {
              enabledInput.checked = false;
              setting.enabled = false;
              enabledInput.dispatchEvent(new Event("change", { bubbles: true }));
            },
          }),
        ),
      );
    });
    state.logRouting.drafted = true;
    const grid = el("div", { class: "analytics-route-grid" }, ...cards);
    const search = el("input", { type: "search", class: "pc3-log-search", placeholder: "ابحث عن سجل…", "aria-label": "بحث تصنيفات السجلات" });
    const filter = el("select", { class: "pc3-log-filter", "aria-label": "تصفية السجلات" },
      el("option", { value: "all", text: "كل السجلات" }),
      el("option", { value: "enabled", text: "المفعلة" }),
      el("option", { value: "disabled", text: "المتوقفة" }),
    );
    const result = el("small", { class: "pc3-filter-count", role: "status" });
    const applyFilter = () => {
      const query = search.value.trim().toLocaleLowerCase();
      let shown = 0;
      cards.forEach((node, index) => {
        const key = categories[index][0];
        const enabled = Boolean(state.logRouting.settings[key]?.enabled);
        const visible = (!query || node.textContent.toLocaleLowerCase().includes(query)) &&
          (filter.value === "all" || enabled === (filter.value === "enabled"));
        node.hidden = !visible;
        if (visible) shown++;
      });
      result.textContent = `${shown} من ${cards.length} سجل`;
    };
    search.addEventListener("input", applyFilter);
    filter.addEventListener("change", applyFilter);
    grid.addEventListener("change", applyFilter);
    applyFilter();
    return el("section", { id: "view-analytics", class: "analytics-view" },
      el("div", { class: "studio-hero analytics-hero" },
        el("h2", { text: "سجلات المراقبة" }),
        el("p", { text: "اختر قناة مخفية عن @everyone وراجع الرتب التي تراها. يثبّت البوت فهرسًا فيها، وترث الثريدات صلاحياتها." }),
        el("label", { class: "log-hub-picker" }, "قناة السجلات", parent),
        !configured && !fresh ? el("p", { text: "تعمل الوجهات السابقة حتى تحفظ القناة الموحدة." }) : null,
        el("div", { class: "analytics-permission-note", text: "تسجيل نص الرسائل اختياري من قسم الرسائل. يحتاج البوت صلاحيات إنشاء الثريدات والإرسال فيها والتثبيت وقراءة السجل." }),
        el("button", {
          class: "btn analytics-save-button", type: "button", disabled: !sections.length,
          text: configured ? "حفظ وتحديث الفهرس" : "حفظ وإنشاء الفهرس",
          onClick: async (event) => {
            if (!parent.value) return toast("اختر قناة السجلات أولًا", "warn");
            pulse();
            const button = event.currentTarget;
            const label = button.textContent;
            button.disabled = true;
            button.textContent = "جارٍ تجهيز الثريدات والفهرس…";
            parent.disabled = true;
            grid.inert = true;
            try {
              const response = await writeApi(
                `api/guild/${guildId}/logs/channels`,
                { hub_channel_id: parent.value, settings: state.logRouting.settings },
              );
              const data = await readJson(response, {});
              if (state.guild?.id !== guildId) return;
              if (response.ok) {
                state.logRouting = data;
                toast("تم تثبيت الفهرس وربط السجلات بالثريدات", "success");
                renderPage();
              } else {
                toast(Object.values(data.fields || {})[0] || "تعذر حفظ توزيع السجلات", "warn");
              }
            } catch {
              toast("تعذّر تأكيد الحفظ. أعد الحفظ لاستكمال الفهرس.", "warn");
            } finally {
              button.disabled = false;
              button.textContent = label;
              parent.disabled = false;
              grid.inert = false;
            }
          },
        }),
        sections.length ? el("details", { class: "log-hub-preview", open: configured },
          el("summary", { text: configured ? "ثريدات السجل" : "معاينة الفهرس" }),
          configured && hub.index_id !== "0" ? discordLink(`${hub.channel_id}/${hub.index_id}`, "فتح الفهرس المثبّت ↗") : null,
          directory) : el("p", { text: "تعذّر تحميل أقسام السجلات. حدّث الصفحة للمحاولة مجددًا." }),
      ),
      el("div", { class: "pc3-filter-toolbar" }, search, filter, result),
      grid,
    );
  }
  // ===== Leveling view (Phase 7): frontend-only, guild-scoped local drafts =====
  const LV_TABS = [
    ["general", "عام"], ["public", "اللوحة العامة"], ["points", "النقاط"], ["voice", "الصوت"], ["rewards", "المكافآت"],
    ["card", "البطاقة"], ["messages", "الرسائل"], ["prime", "AIGES TOP"], ["streak", "سلسلة النشاط"], ["data", "البيانات"],
  ];
  const LV_LAYOUTS = { vertical: [560, 900, "عمودية"], stats: [1000, 420, "إحصائيات"], minimal: [900, 230, "مصغّرة"], ring: [620, 680, "حلقة"], classic: [1000, 340, "كلاسيكية"], banner: [1000, 300, "شريطية"], square: [640, 640, "مربّعة"], spotlight: [1000, 500, "كشاف"], showcase: [1100, 460, "استعراضية"] };
  const LV_PARTS = { none: "بدون", sparks: "شرارات", shine: "لمعان", embers: "جمر", snow: "ثلج", petals: "بتلات", neon: "نيون" };
  const LV_CARD_THEMES = [
    { id: "cyberpunk", name: "سايبربنك", description: "Anime cinematic ونيون شفاف", style: { layout: "spotlight", visualStyle: "cyberpunk", color: "#45DDF5", particles: "neon", particleColor: "#AD8BFF", barStyle: "neon", frame: "diamond", glowStrength: 58, particleDensity: 38, bgOverlay: 8, bgBlur: 0, animationEnabled: true, animationStyle: "beam", animationIntensity: 72 } },
    { id: "luxury", name: "ملكي فاخر", description: "ذهب وإطار مزدوج", style: { layout: "stats", visualStyle: "royal", color: "#fbbf24", particles: "shine", particleColor: "#f59e0b", barStyle: "gradient", frame: "gold", glowStrength: 48, particleDensity: 24, bgOverlay: 48, bgBlur: 3, animationEnabled: true, animationStyle: "aurora", animationIntensity: 32 } },
    { id: "cosmic", name: "مجرّي", description: "حلقة XP مضيئة وخلفية فنية ظاهرة", style: { layout: "ring", visualStyle: "cosmic", color: "#AD8BFF", particles: "embers", particleColor: "#45DDF5", barStyle: "neon", frame: "diamond", glowStrength: 58, particleDensity: 30, bgOverlay: 8, bgBlur: 0, animationEnabled: true, animationStyle: "aurora", animationIntensity: 66 } },
    { id: "frost", name: "جليدي", description: "بلّورات وتكوين عريض", style: { layout: "banner", visualStyle: "frost", color: "#7dd3fc", particles: "snow", particleColor: "#e0f2fe", barStyle: "segmented", frame: "silver", glowStrength: 60, particleDensity: 38, bgOverlay: 36, bgBlur: 4, animationEnabled: true, animationStyle: "beam", animationIntensity: 44 } },
    { id: "emerald", name: "زمردي", description: "وصلات هندسية خضراء", style: { layout: "vertical", visualStyle: "emerald", color: "#34d399", particles: "petals", particleColor: "#6ee7b7", barStyle: "solid", frame: "gold", glowStrength: 58, particleDensity: 40, bgOverlay: 34, bgBlur: 3, animationEnabled: true, animationStyle: "burst", animationIntensity: 48 } },
    { id: "obsidian", name: "أوبسيديان", description: "أسود معدني هادئ", style: { layout: "minimal", visualStyle: "obsidian", color: "#cbd5e1", particles: "none", particleColor: "accent", barStyle: "solid", frame: "none", glowStrength: 8, particleDensity: 0, bgOverlay: 20, bgBlur: 0, animationEnabled: false, animationStyle: "beam", animationIntensity: 0 } },
    { id: "inferno", name: "إنفيرنو", description: "لهب وتوهج حاد", style: { layout: "spotlight", visualStyle: "inferno", color: "#fb7185", particles: "embers", particleColor: "#fb923c", barStyle: "neon", frame: "mythic", glowStrength: 88, particleDensity: 78, bgOverlay: 48, bgBlur: 5, animationEnabled: true, animationStyle: "burst", animationIntensity: 90 } },
    { id: "mythic", name: "ميثيك", description: "هوية أسطورية بنفسجية", style: { layout: "square", visualStyle: "royal", color: "#c084fc", particles: "shine", particleColor: "#e9d5ff", barStyle: "neon", frame: "mythic", glowStrength: 86, particleDensity: 60, bgOverlay: 38, bgBlur: 4, animationEnabled: true, animationStyle: "aurora", animationIntensity: 76 } },
    { id: "showcase", name: "عرض النخبة", description: "Anime cinematic عريض مع إحصائيات زجاجية", style: { layout: "showcase", visualStyle: "cosmic", color: "#45DDF5", particles: "neon", particleColor: "#AD8BFF", barStyle: "neon", frame: "mythic", glowStrength: 58, particleDensity: 28, bgOverlay: 8, bgBlur: 0, animationEnabled: true, animationStyle: "aurora", animationIntensity: 72 } },
    { id: "minimal", name: "مينيمال", description: "بساطة نظيفة", style: { layout: "classic", visualStyle: "classic", color: "#f8fafc", particles: "none", particleColor: "accent", barStyle: "solid", frame: "none", glowStrength: 12, particleDensity: 0, bgOverlay: 18, bgBlur: 0, animationEnabled: false, animationStyle: "beam", animationIntensity: 0 } },
  ];
  const LV_STREAK_TEMPLATE_VARS = {
    duplicate: new Set(["user", "username", "mention", "streak", "current_streak", "best", "best_streak", "stage", "stage_name", "next_stage", "remaining", "progress", "time_remaining", "server", "server_rank", "global_rank"]),
    success: new Set(["user", "username", "mention", "streak", "current_streak", "best", "best_streak", "stage", "stage_name", "next_stage", "remaining", "progress", "time_remaining", "server", "server_rank", "global_rank"]),
    stageUp: new Set(["user", "username", "mention", "streak", "current_streak", "best", "best_streak", "stage", "stage_name", "next_stage", "remaining", "progress", "time_remaining", "server", "server_rank", "global_rank"]),
    milestone: new Set(["user", "username", "mention", "streak", "current_streak", "best", "best_streak", "stage", "stage_name", "next_stage", "remaining", "progress", "time_remaining", "server", "server_rank", "global_rank", "threshold"]),
    reminder: new Set(["user", "username", "mention", "streak", "current_streak", "best", "best_streak", "stage", "stage_name", "next_stage", "remaining", "progress", "time_remaining", "server", "server_rank", "global_rank"]),
  };
  const LV_CARD_STYLE_KEYS = ["layout", "visualStyle", "particles", "color", "bg", "backgroundAsset", "animated", "showStats", "glowStrength", "particleDensity", "particleColor", "barStyle", "frame", "bgOverlay", "bgBlur", "animationEnabled", "evolutionEnabled", "animationStyle", "animationIntensity", "outputFormat", "stats"];
  const lvCardStyleSnapshot = (card) => Object.fromEntries(LV_CARD_STYLE_KEYS.map((key) => [key, clone(card[key])]));
  const lvDefaults = () => ({
    public: { enabled: false, slug: "" },
    general: { enabled: true, text: true, reaction: false, streak: true },
    points: { xpMultiplier: 1, minXp: 15, maxXp: 25, cooldown: 60, roleMult: [], chanMult: [], boosts: [], allowedChannels: [], bl: { channels: [], users: [], roles: [] } },
    voice: { enabled: true, xpPerMin: 20, muteBlock: true, deafBlock: true, minMembers: 2, dimEnabled: false, dimThreshold: 60, dimRate: 50, separate: true },
    rewards: { highestOnly: true, list: [] },
    card: { layout: "vertical", visualStyle: "cyberpunk", particles: "none", color: "#45DDF5", bg: "", backgroundAsset: "", animated: true, showStats: true, glowStrength: 54, particleDensity: 36, particleColor: "accent", barStyle: "gradient", frame: "auto", bgOverlay: 8, bgBlur: 0, animationEnabled: true, evolutionEnabled: true, animationStyle: "beam", animationIntensity: 62, outputFormat: "auto", stats: { messages: true, voice: true, streak: true, serverRank: true }, presets: [] },
    messages: {
      levelup: { on: true, channel: "", tpl: "مبروك {user}! وصلت إلى المستوى {level} في {server}." },
      milestone: { on: true, channel: "", tpl: "{user} حقق إنجازاً جديداً عند المستوى {level}." },
      overtake: { on: false, channel: "", tpl: "{passer} تجاوز {passed} وأصبح في المركز {rank}." },
      role_promotion: { on: false, channel: "", tpl: "مبروك {mention}! حصلت على رتبة {role}." },
    },
    streak: {
      enabled: true, channel: "", dailyXp: 50, maxCap: 500,
      timezone: "Asia/Riyadh", resetTime: "00:00",
      progressCardEnabled: true, successReaction: "🔥",
      messages: {
        duplicate: { enabled: true, message: "🔥 تم تسجيل ستريكك اليوم بالفعل.\nستريكك الحالي: {streak} يوم\nأفضل ستريك: {best} يوم\nالمرحلة: {stage_name}\n⏳ الستريك القادم بعد {time_remaining}." },
        success: { enabled: true, message: "🔥 {streak} يوم · {stage_name}" },
        stageUp: { enabled: true, message: "{user} وصل إلى مرحلة {stage_name} بعد {streak} يومًا متواصلًا." },
        milestone: { enabled: true, message: "🎉 {user} حقق إنجازًا جديدًا عند {threshold} يومًا من الستريك." },
        reminder: { enabled: true, time: "21:00", message: "🔥 لا تنسَ تسجيل ستريكك اليوم. ستريكك الحالي: {streak} يوم." },
      },
      stages: [], milestones: [],
    },
  });
  const lvMerge = (base, src) => {
    if (Array.isArray(base)) return Array.isArray(src) ? src : base;
    if (base && typeof base === "object") {
      const o = {};
      Object.keys(base).forEach((k) => { o[k] = lvMerge(base[k], src && typeof src === "object" ? src[k] : undefined); });
      if (src && typeof src === "object") Object.keys(src).forEach((k) => { if (!(k in o)) o[k] = src[k]; });
      return o;
    }
    return typeof src === typeof base ? src : base;
  };
  const lvObjs = (a, fn) => (Array.isArray(a) ? a.filter((x) => x && typeof x === "object" && !Array.isArray(x)).map(fn) : []);
  const lvStrs = (a) => (Array.isArray(a) ? a.filter((x) => typeof x === "string" || typeof x === "number").map(String) : []);
  const lvSan = (d) => {
    d.public = {
      enabled: d.public?.enabled === true,
      slug: typeof d.public?.slug === "string" ? d.public.slug.trim() : "",
    };
    const p = d.points;
    p.roleMult = lvObjs(p.roleMult, (m) => ({ id: String(m.id ?? ""), mult: typeof m.mult === "number" ? m.mult : "" }));
    p.chanMult = lvObjs(p.chanMult, (m) => ({ id: String(m.id ?? ""), mult: typeof m.mult === "number" ? m.mult : "" }));
    p.boosts = lvObjs(p.boosts, (b) => ({
      id: typeof b.id === "string" ? b.id : "",
      label: String(b.label ?? ""),
      mult: typeof b.mult === "number" ? b.mult : "",
      hours: typeof b.hours === "number" ? b.hours : "",
      expiresAt: typeof b.expiresAt === "string" ? b.expiresAt : "",
    }));
    ["channels", "users", "roles"].forEach((k) => { p.bl[k] = lvStrs(p.bl[k]); });
    p.allowedChannels = lvStrs(p.allowedChannels);
    d.rewards.list = lvObjs(d.rewards.list, (r) => ({ level: typeof r.level === "number" ? r.level : "", role: String(r.role ?? ""), type: r.type === "voice" ? "voice" : "text" }));
    const card = d.card;
    card.presets = lvObjs(card.presets, (preset) => {
      const snapshot = lvCardStyleSnapshot(lvMerge(lvDefaults().card, preset));
      return { id: String(preset.id || `preset-${Math.random().toString(36).slice(2, 9)}`).slice(0, 80), name: String(preset.name || "إعداد محفوظ").slice(0, 40), ...snapshot };
    }).slice(0, 8);
    card.stats = lvMerge(lvDefaults().card.stats, card.stats);
    const streakDefaults = lvDefaults().streak;
    const streak = lvMerge(streakDefaults, d.streak);
    streak.enabled = streak.enabled === true;
    streak.channel = typeof streak.channel === "string" ? streak.channel : "";
    streak.dailyXp = typeof streak.dailyXp === "number" ? streak.dailyXp : "";
    streak.maxCap = typeof streak.maxCap === "number" ? streak.maxCap : "";
    streak.timezone = "Asia/Riyadh";
    streak.resetTime = "00:00";
    streak.progressCardEnabled = streak.progressCardEnabled === true;
    streak.successReaction = typeof streak.successReaction === "string" ? streak.successReaction : "";
    streak.messages = lvMerge(streakDefaults.messages, streak.messages);
    Object.keys(streakDefaults.messages).forEach((key) => {
      const item = streak.messages[key];
      streak.messages[key] = {
        enabled: item.enabled === true,
        message: typeof item.message === "string" ? item.message : "",
        ...(key === "reminder" ? { time: typeof item.time === "string" ? item.time : "21:00" } : {}),
      };
    });
    streak.stages = lvObjs(streak.stages, (stage) => ({
      stage_key: String(stage.stage_key ?? ""),
      threshold: typeof stage.threshold === "number" ? stage.threshold : "",
      name: String(stage.name ?? ""),
      message: typeof stage.message === "string" ? stage.message : null,
      image: typeof stage.image === "string" ? stage.image : null,
      color: typeof stage.color === "string" ? stage.color : "#5865f2",
      reaction: typeof stage.reaction === "string" ? stage.reaction : null,
      description: typeof stage.description === "string" ? stage.description : "",
      glow: typeof stage.glow === "number" ? stage.glow : 0,
      particle: typeof stage.particle === "string" ? stage.particle : "none",
      enabled: stage.enabled === true,
    }));
    streak.milestones = lvObjs(streak.milestones, (milestone) => ({
      threshold: typeof milestone.threshold === "number" ? milestone.threshold : "",
      message: typeof milestone.message === "string" ? milestone.message : "",
      image: typeof milestone.image === "string" ? milestone.image : null,
      reaction: typeof milestone.reaction === "string" ? milestone.reaction : null,
      enabled: milestone.enabled === true,
    }));
    d.streak = streak;
    return d;
  };
  function lvState() {
    const gid = state.guild?.id || "none";
    if (!state.leveling || state.leveling.gid !== gid) {
      const defaults = lvDefaults();
      state.leveling = {
        gid, saved: clone(defaults), draft: clone(defaults), revision: 0,
        configured: false, loaded: false, loadError: false, analytics: null,
        leaderboard: null, dataMode: "text",
        tab: sessionStorage.getItem("leveling-tab") || "general", errors: [],
      };
      if (!LV_TABS.some((t) => t[0] === state.leveling.tab)) state.leveling.tab = "general";
    }
    return state.leveling;
  }
  async function loadLevelingData(gid) {
    const previous = state.leveling?.gid === gid ? state.leveling : null;
    const tab = previous?.tab || sessionStorage.getItem("leveling-tab") || "general";
    try {
      const prefix = `api/guild/${gid}/leveling`;
      const [settingsResponse, analyticsResponse, leaderboardResponse] = await Promise.all([
        api(`${prefix}/settings`),
        api(`${prefix}/analytics`),
        api(`${prefix}/leaderboard?mode=text&limit=20&offset=0`),
      ]);
      const snapshot = await readJson(settingsResponse, null);
      if (!settingsResponse.ok || !snapshot?.draft) throw Error("settings");
      const analytics = await readJson(analyticsResponse, null);
      const leaderboard = await readJson(leaderboardResponse, null);
      if (state.guild?.id !== gid) return false;
      const saved = lvSan(lvMerge(lvDefaults(), snapshot.draft));
      state.leveling = {
        gid, saved, draft: clone(saved), revision: snapshot.revision || 0,
        configured: Boolean(snapshot.configured), loaded: true, loadError: false,
        analytics: analyticsResponse.ok ? analytics : null,
        analyticsError: !analyticsResponse.ok,
        leaderboard: leaderboardResponse.ok ? leaderboard : null,
        leaderboardError: !leaderboardResponse.ok,
        dataMode: previous?.dataMode || "text", tab, errors: [],
      };
      return true;
    } catch (error) {
      if (error.message === "unauth") throw error;
      if (state.guild?.id !== gid) return false;
      const defaults = lvDefaults();
      state.leveling = {
        gid, saved: clone(defaults), draft: clone(defaults), revision: 0,
        configured: false, loaded: false, loadError: true,
        analytics: null, leaderboard: null, dataMode: "text", tab, errors: [],
      };
      return false;
    }
  }
  async function lvLoadBoard(mode, offset = 0, append = false) {
    const s = lvState();
    if (mode !== "text" && mode !== "voice") return;
    s.dataMode = mode;
    try {
      const response = await api(
        `api/guild/${s.gid}/leveling/leaderboard?mode=${mode}&limit=20&offset=${offset}`,
      );
      const data = await readJson(response, null);
      if (!response.ok || !data) throw Error("leaderboard");
      if (append && s.leaderboard?.mode === mode) {
        data.rows = [...(s.leaderboard.rows || []), ...(data.rows || [])];
      }
      s.leaderboard = data;
      s.leaderboardError = false;
    } catch (error) {
      if (error.message === "unauth") throw error;
      s.leaderboardError = true;
      if (!append) s.leaderboard = null;
    }
    if ($(".leveling-view")) lvRender();
  }
  const lvDirty = () => { const s = lvState(); return JSON.stringify(s.draft) !== JSON.stringify(s.saved); };
  const LV_CARD_HISTORY_LIMIT = 40;
  let lvCardHistory = { owner: null, entries: [], index: -1 };
  let lvCardUndoButton = null;
  let lvCardRedoButton = null;
  const lvCardHistoryEqual = (left, right) => JSON.stringify(left) === JSON.stringify(right);
  function lvCardHistoryEnsure() {
    const s = lvState();
    if (lvCardHistory.owner !== s || lvCardHistory.index < 0 || !lvCardHistory.entries.length) {
      lvCardHistory = { owner: s, entries: [clone(s.draft.card)], index: 0 };
    }
  }
  function lvCardHistoryCapture() {
    lvCardHistoryEnsure();
    const current = clone(lvState().draft.card);
    if (lvCardHistoryEqual(current, lvCardHistory.entries[lvCardHistory.index])) return;
    const entries = lvCardHistory.entries.slice(0, lvCardHistory.index + 1);
    entries.push(current);
    if (entries.length > LV_CARD_HISTORY_LIMIT) entries.shift();
    lvCardHistory.entries = entries;
    lvCardHistory.index = entries.length - 1;
  }
  function lvCardThemeMatches(card, theme) {
    return Object.entries(theme.style).every(([key, value]) => card?.[key] === value);
  }
  function lvCardHistoryUpdateControls() {
    if (lvCardUndoButton) lvCardUndoButton.disabled = lvCardHistory.index <= 0;
    if (lvCardRedoButton) lvCardRedoButton.disabled = lvCardHistory.index >= lvCardHistory.entries.length - 1;
    const card = lvState().draft.card;
    document.querySelectorAll(".lv-theme-option").forEach((button) => {
      const theme = LV_CARD_THEMES.find((item) => item.id === button.dataset.themeId);
      if (!theme) return;
      const active = lvCardThemeMatches(card, theme);
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
  }
  function lvCardHistoryMove(delta) {
    lvCardHistoryEnsure();
    const next = lvCardHistory.index + delta;
    if (next < 0 || next >= lvCardHistory.entries.length) return;
    lvCardHistory.index = next;
    lvState().draft.card = clone(lvCardHistory.entries[next]);
    lvTouch();
    lvRender();
  }
  function lvCardRestoreSaved() {
    const s = lvState();
    if (!window.confirm("سيتم استبدال تعديلات البطاقة الحالية بآخر تصميم محفوظ على السيرفر. هل تريد المتابعة؟")) return;
    s.draft.card = lvMerge(lvDefaults().card, clone(s.saved.card || lvDefaults().card));
    lvCardHistory = { owner: s, entries: [clone(s.draft.card)], index: 0 };
    lvTouch();
    lvRender();
    toast("تمت استعادة آخر تصميم محفوظ إلى المسودة. احفظ إعدادات المستويات لتطبيقه.", "success");
  }
  function lvTouch() {
    const s = lvState();
    lvCardHistoryCapture();
    lvCardHistoryUpdateControls();
    lvStatus();
    lvPreviews();
    drawLvCard();
  }
  function lvStatus() {
    const n = $(".leveling-state-pill");
    if (!n) return;
    const dirtyNow = lvDirty();
    n.textContent = lvState().loadError
      ? "تعذر تحميل إعدادات نظام المستويات من السيرفر"
      : dirtyNow ? "تعديلات غير محفوظة على السيرفر"
        : lvState().configured ? "الإعدادات متزامنة مع السيرفر" : "إعدادات السيرفر الافتراضية";
    n.classList.toggle("is-dirty", dirtyNow);
  }
  const lvGet = (path) => path.reduce((o, k) => o?.[k], lvState().draft);
  const lvSet = (path, v) => { path.slice(0, -1).reduce((o, k) => o[k], lvState().draft)[path[path.length - 1]] = v; lvTouch(); };
  let lvUid = 0;
  const lvId = () => `lv-${++lvUid}`;
  function lvField(label, control, hint) {
    const target = control.id ? control : control.querySelector?.("input,select,textarea") || control;
    const id = target.id || lvId();
    target.id = id;
    return el("div", { class: "leveling-field" }, el("label", { for: id, text: label }), control, hint ? el("small", { text: hint }) : null);
  }
  function lvSwitch(path, label, hint, onChange) {
    const id = lvId();
    const b = el("button", { class: "leveling-switch", id, type: "button", role: "switch", "aria-checked": String(Boolean(lvGet(path))), "aria-labelledby": `${id}-l` }, el("i"));
    b.addEventListener("click", () => {
      const v = !lvGet(path);
      lvSet(path, v);
      b.setAttribute("aria-checked", String(v));
      onChange?.(v);
    });
    return el("div", { class: "leveling-row" }, el("span", { class: "leveling-row-copy" }, el("b", { id: `${id}-l`, text: label }), hint ? el("small", { text: hint }) : null), b);
  }
  function lvNum(path, label, min, max, hint, slider) {
    const step = path[1] === "xpMultiplier" ? 0.1 : 1;
    const n = el("input", { type: "number", min, max, step, inputmode: "decimal", value: lvGet(path) });
    const cur = lvGet(path);
    const r = slider ? el("input", { type: "range", class: "leveling-range", min, max, step, value: typeof cur === "number" ? cur : min, "aria-label": `${label} (شريط)` }) : null;
    n.addEventListener("input", () => { lvSet(path, n.value === "" ? "" : Number(n.value)); if (r && n.value !== "") r.value = n.value; });
    r?.addEventListener("input", () => { n.value = r.value; lvSet(path, Number(r.value)); });
    return lvField(label, r ? el("div", { class: "leveling-numslider" }, n, r) : n, hint || `من ${min} إلى ${max}`);
  }
  function lvText(path, label, attrs = {}, hint) {
    const n = el("input", { type: "text", maxlength: 300, dir: "auto", value: lvGet(path), ...attrs });
    n.addEventListener("input", () => lvSet(path, n.value));
    return lvField(label, n, hint);
  }
  function lvArea(path, label, hint, onChange) {
    const n = el("textarea", { rows: 3, maxlength: 500, dir: "auto" });
    n.value = lvGet(path);
    n.addEventListener("input", () => {
      lvSet(path, n.value);
      onChange?.(n.value);
    });
    return lvField(label, n, hint);
  }
  function lvSelect(path, label, opts, hint, onChange) {
    const n = el("select", {});
    opts.forEach(([v, t]) => n.append(el("option", { value: v, text: t })));
    n.value = lvGet(path);
    n.addEventListener("change", () => { lvSet(path, n.value); onChange?.(); });
    return lvField(label, n, hint);
  }
  const lvAssignable = (r) => r && !r.managed && r.assignable !== false && String(r.id) !== String(state.guild?.id);
  const lvRoleOpts = (empty) => [["", empty], ...(state.meta?.roles || []).filter(lvAssignable).map((r) => [String(r.id), r.name])];
  const lvChanOpts = (empty) => [["", empty], ...(state.meta?.channels || []).map((c) => [String(c.id), `#${c.name}`])];
  function lvPicker(path, label, kind) {
    const list = kind === "role" ? state.meta?.roles : state.meta?.channels;
    if (!list?.length) return el("div", { class: "leveling-unavail" }, el("b", { text: label }), el("small", { text: "غير متاح: لم تصل قائمة الرتب أو القنوات من بيانات السيرفر." }));
    const wrap = el("div", { class: "leveling-field" });
    const render = () => {
      const cur = lvGet(path);
      const sel = el("select", { "aria-label": `إضافة إلى ${label}` });
      sel.append(el("option", { value: "", text: "اختر للإضافة" }));
      list.filter((x) => !cur.includes(String(x.id))).forEach((x) => sel.append(el("option", { value: String(x.id), text: kind === "role" ? x.name : `#${x.name}` })));
      sel.addEventListener("change", () => { if (sel.value) { lvSet(path, [...cur, sel.value]); render(); } });
      wrap.replaceChildren(el("label", { text: label }), sel, el("div", { class: "leveling-chips" }, ...cur.map((id) => {
        const item = list.find((x) => String(x.id) === id);
        return el("button", { type: "button", class: "leveling-chip", "aria-label": `إزالة ${item?.name || "عنصر غير معروف"}`, onClick: () => { lvSet(path, cur.filter((x) => x !== id)); render(); } }, `${kind === "role" ? "" : "#"}${item?.name || "غير معروف"}  ×`);
      })));
    };
    render();
    return wrap;
  }
  function lvUsers(path, label) {
    const wrap = el("div", { class: "leveling-field" });
    const render = () => {
      const cur = lvGet(path);
      const inp = el("input", { type: "text", inputmode: "numeric", maxlength: 20, placeholder: "معرّف العضو (أرقام)", "aria-label": label });
      const add = el("button", { type: "button", class: "leveling-btn", text: "إضافة", onClick: () => {
        const v = inp.value.trim();
        if (!/^\d{15,20}$/.test(v) || cur.includes(v)) { inp.setAttribute("aria-invalid", "true"); return; }
        lvSet(path, [...cur, v]); render();
      } });
      wrap.replaceChildren(el("label", { text: label }), el("div", { class: "leveling-inline" }, inp, add), el("div", { class: "leveling-chips" }, ...cur.map((id) => el("button", { type: "button", class: "leveling-chip", "aria-label": `إزالة ${id}`, onClick: () => { lvSet(path, cur.filter((x) => x !== id)); render(); } }, `${id}  ×`))));
    };
    render();
    return wrap;
  }
  function lvMultList(path, label, kind) {
    const wrap = el("div", { class: "leveling-field" });
    const render = () => {
      const cur = lvGet(path);
      const opts = kind === "role" ? lvRoleOpts("اختر رتبة") : lvChanOpts("اختر قناة");
      const rows = cur.map((r, i) => {
        const s = el("select", { "aria-label": kind === "role" ? "الرتبة" : "القناة" });
        opts.forEach(([v, t]) => s.append(el("option", { value: v, text: t })));
        s.value = r.id;
        s.addEventListener("change", () => { r.id = s.value; lvTouch(); });
        const m = el("input", { type: "number", min: 0, max: 10, step: 0.1, value: r.mult, "aria-label": "المضاعف" });
        m.addEventListener("input", () => { r.mult = m.value === "" ? "" : Number(m.value); lvTouch(); });
        return el("div", { class: "leveling-inline" }, s, m, el("button", { type: "button", class: "leveling-btn ghost", text: "حذف", onClick: () => { cur.splice(i, 1); lvTouch(); render(); } }));
      });
      const disabled = opts.length < 2;
      wrap.replaceChildren(el("label", { text: label }), ...rows, disabled ? el("small", { text: "غير متاح: قائمة الرتب أو القنوات غير محملة." }) : null,
        el("button", { type: "button", class: "leveling-btn", disabled, text: "إضافة مضاعف", onClick: () => { cur.push({ id: "", mult: 1.5 }); lvTouch(); render(); } }));
    };
    render();
    return wrap;
  }
  function lvBoosts() {
    const wrap = el("div", { class: "leveling-field" });
    const render = () => {
      const cur = lvGet(["points", "boosts"]);
      const rows = cur.map((b, i) => {
        const n = el("input", { type: "text", maxlength: 40, value: b.label, "aria-label": "اسم التعزيز", dir: "auto" });
        n.addEventListener("input", () => { b.label = n.value; lvTouch(); });
        const m = el("input", { type: "number", min: 1, max: 10, step: 0.1, value: b.mult, "aria-label": "المضاعف" });
        m.addEventListener("input", () => { b.mult = m.value === "" ? "" : Number(m.value); lvTouch(); });
        const h = el("input", { type: "number", min: 1, max: 168, step: 1, value: b.hours, "aria-label": "المدة بالساعات" });
        h.addEventListener("input", () => { b.hours = h.value === "" ? "" : Number(h.value); lvTouch(); });
        return el("div", { class: "leveling-inline" }, n, m, h, el("button", { type: "button", class: "leveling-btn ghost", text: "حذف", onClick: () => { cur.splice(i, 1); lvTouch(); render(); } }));
      });
      wrap.replaceChildren(el("label", { text: "تعزيزات مؤقتة (الاسم / المضاعف / الساعات)" }), ...rows,
        el("button", { type: "button", class: "leveling-btn", text: "إضافة تعزيز", onClick: () => { cur.push({ label: "تعزيز نهاية الأسبوع", mult: 2, hours: 24 }); lvTouch(); render(); } }));
    };
    render();
    return wrap;
  }
  const lvCard = (title, sub, ...kids) => el("section", { class: "leveling-card" }, el("header", {}, el("h3", { text: title }), sub ? el("small", { text: sub }) : null), ...kids);
  const lvGrid = (...k) => el("div", { class: "leveling-grid" }, ...k);
  const lvDemoTag = (t = "بيانات توضيحية") => el("span", { class: "leveling-demo", text: t });
  const lvFmt = (n) => new Intl.NumberFormat("ar-EG").format(n);
  const lvSeconds = (seconds) => lvMin(Math.floor((Number(seconds) || 0) / 60));
  function lvChart(rows, label) {
    const NS = "http://www.w3.org/2000/svg", W = 420, H = 150, pad = 18, mx = Math.max(...rows.map((r) => r[1]));
    const mk = (t, a) => { const n = document.createElementNS(NS, t); Object.entries(a).forEach(([k, v]) => n.setAttribute(k, v)); return n; };
    const svg = mk("svg", { viewBox: `0 0 ${W} ${H + 20}`, class: "leveling-chart", role: "img", "aria-label": label, preserveAspectRatio: "xMidYMid meet" });
    const gid = lvId();
    const defs = mk("defs", {}), lg = mk("linearGradient", { id: gid, x1: 0, y1: 0, x2: 0, y2: 1 });
    [["0", "#22d3ee", .55], ["1", "#6366f1", .04]].forEach(([o, c, op]) => lg.append(mk("stop", { offset: o, "stop-color": c, "stop-opacity": op })));
    const sg = mk("linearGradient", { id: `${gid}s`, x1: 0, y1: 0, x2: 1, y2: 0 });
    [["0", "#22d3ee"], ["0.55", "#6366f1"], ["1", "#a855f7"]].forEach(([o, c]) => sg.append(mk("stop", { offset: o, "stop-color": c })));
    defs.append(lg, sg); svg.append(defs);
    const pts = rows.map((r, i) => [pad + i * (W - 2 * pad) / (rows.length - 1), H - pad - (r[1] / mx) * (H - 2 * pad)]);
    const line = pts.map((q, i) => `${i ? "L" : "M"}${q[0].toFixed(1)} ${q[1].toFixed(1)}`).join(" ");
    svg.append(mk("path", { d: `${line} L${pts[pts.length - 1][0]} ${H - pad} L${pts[0][0]} ${H - pad} Z`, fill: `url(#${gid})` }), mk("path", { d: line, fill: "none", stroke: `url(#${gid}s)`, "stroke-width": 3, "stroke-linecap": "round", "stroke-linejoin": "round" }));
    pts.forEach((q, i) => { svg.append(mk("circle", { cx: q[0], cy: q[1], r: 4, fill: "#030712", stroke: "#22d3ee", "stroke-width": 2 })); const t = mk("text", { x: q[0], y: H + 12, "text-anchor": "middle", fill: "#8aa4c8", "font-size": 11 }); t.textContent = rows[i][0]; svg.append(t); });
    return el("div", { class: "leveling-chart-wrap" }, svg);
  }
  function lvDist(rows = []) {
    const list = Array.isArray(rows) ? rows : [];
    if (!list.length) return el("p", { class: "leveling-unavail", text: "لا توجد بيانات توزيع مستويات محفوظة بعد." });
    const max = Math.max(1, ...list.map((row) => Number(row.members) || 0));
    return el("div", { class: "leveling-dist" }, ...list.map((row) => {
      const level = Number(row.level) || 0, members = Number(row.members) || 0;
      return el("div", { class: "leveling-dist-row" },
        el("span", { text: `المستوى ${lvFmt(level)}` }),
        el("div", { class: "leveling-meter", role: "img", "aria-label": `${lvFmt(members)} أعضاء في المستوى ${lvFmt(level)}` },
          el("i", { style: `width:${(members / max * 100).toFixed(1)}%` })),
        el("b", { text: lvFmt(members) }));
    }));
  }
  function lvIdentity() {
    const name = state.session?.username, av = state.session?.avatar;
    return el("div", { class: "leveling-avatar-status", role: "status" }, avatar(av, name || "?"),
      el("small", { text: name ? `المعاينة تستخدم حساب المسؤول المسجّل: ${name}${av ? "" : " (بدون صورة، تظهر صورة افتراضية)"}.` : "تتطلب معاينة البطاقة حساب مسؤول مصرحاً به في السيرفر." }));
  }
  function lvPreviews() {
    const d = lvState().draft, me = state.session?.username || "عضو تجريبي";
    const vars = {
      user: me, username: me, mention: `<@${state.session?.id || "123"}>`,
      level: "12", old_level: "11", xp: "1,250", required_xp: "2,000",
      progress: "62", rank: "3", total_members: "250", messages: "84",
      voice_time: "3.5 س", streak: "7", server: state.guild?.name || "السيرفر",
      period: "weekly", role: "Elite", passer: me, passed: "ياسر",
    };
    document.querySelectorAll(".leveling-msg-preview").forEach((box) => {
      const m = d.messages[box.dataset.msgKey];
      if (!m) return;
      const ch = (state.meta?.channels || []).find((c) => String(c.id) === m.channel);
      const text = String(m.tpl).replace(/\{(\w+)\}/g, (all, k) => (k in vars ? vars[k] : all));
      box.replaceChildren(
        el("small", { class: "leveling-mock-tag", text: "معاينة وهمية محلية، لا تُرسل إلى ديسكورد" }),
        el("div", { class: `leveling-discord${m.on ? "" : " is-off"}` }, avatar(state.session?.avatar, "A"),
          el("div", {}, el("div", { class: "leveling-discord-head" }, el("b", { text: "AIGES" }), el("span", { text: "BOT" }), el("small", { text: ch ? `#${ch.name}` : "القناة الحالية" })),
            el("p", { text: m.on ? text : "هذا الإشعار معطل حالياً." }))));
    });
    document.querySelectorAll(".leveling-prime-preview").forEach((box) => {
      const kind = box.dataset.preview;
      const cfg = d.prime || {};
      let title = "معاينة محلية";
      let body = "لن تُرسل هذه المعاينة إلى Discord.";
      if (kind === "levelup") {
        title = cfg.levelup?.embedTitle || "Level Up";
        body = String(d.messages?.levelup?.tpl || "")
          .replace(/\{(\w+)\}/g, (all, key) => key in vars ? vars[key] : all);
      } else if (kind === "top") {
        title = cfg.top?.embedTitle || "AIGES TOP";
        body = cfg.top?.embedMessage || "";
      } else if (kind.startsWith("periodic-")) {
        const period = kind.slice("periodic-".length);
        const item = cfg.periodic?.[period] || {};
        title = item.embedTitle || `AIGES ${period.toUpperCase()}`;
        body = String(item.message || "").replace(/\{(\w+)\}/g, (all, key) => (
          key === "message" ? all : key in vars ? vars[key] : all
        ));
      }
      box.replaceChildren(
        el("small", { class: "leveling-mock-tag", text: "معاينة محلية فقط — لم تُرسل" }),
        el("div", { class: "leveling-discord" },
          avatar(state.session?.avatar, "A"),
          el("div", {}, el("div", { class: "leveling-discord-head" },
            el("b", { text: "AIGES" }), el("span", { text: "BOT" })),
          el("strong", { text: title }), el("p", { text: body })),
        ),
      );
    });
  }
  function lvTabGeneral() {
    const st = state.stats || {};
    const analytics = lvState().analytics;
    const totals = analytics?.totals || {};
    const members = [st.guild?.members, state.meta?.guild?.members, state.guild?.members].find((v) => typeof v === "number" ? Number.isFinite(v) : (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v))));
    const cell = (l, v) => el("div", { class: "leveling-stat" }, el("small", { text: l }), el("b", { text: v }));
    return el("div", { class: "leveling-stack" },
      lvCard("بيانات السيرفر الحقيقية", "من بيانات لوحة التحكم الحالية",
        lvGrid(cell("السيرفر", state.guild?.name || "غير متاح"), cell("الأعضاء", members != null ? lvFmt(Number(members)) : "غير متاح"),
          cell("القنوات", state.meta?.channels ? lvFmt(state.meta.channels.length) : "غير متاح"), cell("الرتب", state.meta?.roles ? lvFmt(state.meta.roles.length) : "غير متاح"))),
      lvCard("حالة الأنظمة", "إعدادات محفوظة فعلياً في قاعدة بيانات نظام المستويات",
        lvSwitch(["general", "enabled"], "تفعيل نظام المستويات"), lvSwitch(["general", "text"], "نقاط الرسائل"),
        lvSwitch(["voice", "enabled"], "نقاط الصوت"), lvSwitch(["general", "reaction"], "نقاط التفاعلات"), lvSwitch(["general", "streak"], "مكافأة التواصل اليومي")),
      lvCard("إعدادات سريعة", "تُحفظ مع إعدادات النظام الحقيقية",
        lvGrid(lvNum(["points", "minXp"], "أقل نقاط للرسالة", 0, 1000, "", true), lvNum(["points", "maxXp"], "أعلى نقاط للرسالة", 0, 1000, "", true), lvNum(["points", "cooldown"], "فترة التهدئة بالثواني", 0, 3600))),
      lvCard("نشاط المستويات الفعلي", analytics ? "إجماليات من سجلات XP الحالية؛ لا توجد بيانات يومية تاريخية." : "تعذر تحميل إحصاءات المستويات.",
        analytics ? lvGrid(
          cell("أعضاء لديهم نقاط", lvFmt(Number(totals.participants) || 0)),
          cell("نقاط الرسائل", lvFmt(Number(totals.text_xp) || 0)),
          cell("نقاط الصوت", lvFmt(Number(totals.voice_xp) || 0)),
          cell("الرسائل المسجلة", lvFmt(Number(totals.total_messages) || 0)),
          cell("وقت الصوت المسجل", lvSeconds(totals.total_voice_seconds)),
          cell("نشطون خلال 7 أيام", lvFmt(Number(totals.active_members_7d) || 0)),
        ) : el("p", { class: "leveling-unavail", text: "حاول إعادة تحميل إعدادات هذا السيرفر." })));
  }
  function lvTabPublic() {
    const pub = lvState().draft.public;
    const shareUrl = pub.slug ? `${location.origin}${urlMountPrefix}/lb/${encodeURIComponent(pub.slug)}` : "";
    const url = el("code", { class: "leveling-public-url", dir: "ltr", text: shareUrl || "أدخل معرّفاً لإنشاء رابط المشاركة" });
    const copy = el("button", {
      type: "button", class: "leveling-btn leveling-public-copy", disabled: !shareUrl || !pub.enabled, text: "نسخ الرابط",
      onClick: async () => {
        if (!pub.slug || !pub.enabled) return;
        try {
          await navigator.clipboard.writeText(
            `${location.origin}${urlMountPrefix}/lb/${encodeURIComponent(pub.slug)}`,
          );
          toast("تم نسخ رابط لوحة الترتيب.", "success");
        } catch (_) {
          toast("تعذر النسخ تلقائياً. انسخ الرابط الظاهر يدوياً.", "warn");
        }
      },
    });
    const slug = el("input", {
      type: "text", dir: "ltr", autocomplete: "off", spellcheck: "false",
      maxlength: "40", placeholder: "aiges-arena", value: pub.slug,
      "aria-label": "معرّف رابط لوحة الترتيب",
      onInput: (event) => {
        const clean = event.currentTarget.value.toLowerCase().replace(/[^a-z0-9-]/g, "");
        if (clean !== event.currentTarget.value) event.currentTarget.value = clean;
        pub.slug = clean;
        url.textContent = clean ? `${location.origin}${urlMountPrefix}/lb/${clean}` : "أدخل معرّفاً لإنشاء رابط المشاركة";
        copy.disabled = !clean || !pub.enabled;
        lvTouch();
      },
    });
    return el("div", { class: "leveling-stack" },
      lvCard("لوحة AIGES العامة", "انشر ترتيب الأعضاء برابط مستقل قابل للمشاركة. لا يتطلب الزوار تسجيل الدخول.",
        lvSwitch(["public", "enabled"], "إتاحة لوحة الترتيب للعامة", "يمكن للزوار مشاهدة ترتيب النص أو الصوت والملخص العام."),
        el("label", { class: "leveling-field leveling-public-field" },
          el("span", { class: "leveling-label", text: "معرّف الرابط" }),
          slug,
          el("small", { class: "leveling-hint", text: "من 3 إلى 40 حرفاً: أحرف إنجليزية صغيرة وأرقام وشرطة مفردة بين الكلمات." })),
        el("div", { class: "leveling-public-share" },
          el("span", { class: "leveling-label", text: "رابط المشاركة" }), url, copy),
      el("p", { class: "leveling-public-note", text: "يعمل الرابط بعد تفعيل اللوحة وحفظ الإعدادات. تعطيل اللوحة لا يمسح المعرّف." })));
  }
  function lvTabPoints() {
    return el("div", { class: "leveling-stack" },
      lvCard("نقاط الرسائل", "هذه القيم تتحكم في نقاط الرسائل المباشرة", lvGrid(lvNum(["points", "minXp"], "أقل نقاط", 0, 1000, "", true), lvNum(["points", "maxXp"], "أعلى نقاط", 0, 1000, "", true), lvNum(["points", "cooldown"], "التهدئة (ثانية)", 0, 3600)),
        lvSwitch(["general", "text"], "تفعيل نقاط الرسائل")),
      lvCard("المضاعفات", "عام وللرتب والقنوات", lvNum(["points", "xpMultiplier"], "المضاعف العام (xp_multiplier)", 0, 10, "من 0 إلى 10، الافتراضي 1 (يقبل كسوراً)", true), lvMultList(["points", "roleMult"], "مضاعفات الرتب", "role"), lvMultList(["points", "chanMult"], "مضاعفات القنوات", "channel"), lvBoosts()),
      lvCard("القنوات المسموحة", "اتركها فارغة للسماح بكل القنوات. عند التحديد تُحتسب النقاط في هذه القنوات فقط", lvPicker(["points", "allowedChannels"], "قنوات مسموحة", "channel")),
      lvCard("القائمة السوداء", "عناصر لا تكسب نقاطاً (منفصلة عن القنوات المسموحة)", lvGrid(lvPicker(["points", "bl", "channels"], "قنوات محظورة", "channel"), lvPicker(["points", "bl", "roles"], "رتب محظورة", "role"), lvUsers(["points", "bl", "users"], "أعضاء محظورون"))));
  }
  function lvTabVoice() {
    return el("div", { class: "leveling-stack" },
      lvCard("نقاط الصوت", "إعدادات نظام الصوت الفعلية", lvSwitch(["voice", "enabled"], "تفعيل نقاط الصوت"), lvSwitch(["voice", "separate"], "مستويات صوتية منفصلة", "مستوى الصوت مستقل عن مستوى الرسائل"),
        lvGrid(lvNum(["voice", "xpPerMin"], "نقاط في الدقيقة", 0, 500), lvNum(["voice", "minMembers"], "أقل عدد أعضاء بالغرفة", 1, 99))),
      lvCard("الحماية", "", lvSwitch(["voice", "muteBlock"], "منع النقاط عند الكتم"), lvSwitch(["voice", "deafBlock"], "منع النقاط عند الصمم")),
      lvCard("تناقص العائد", "تقليل النقاط بعد مدة طويلة", lvSwitch(["voice", "dimEnabled"], "تفعيل تناقص العائد"), lvGrid(lvNum(["voice", "dimThreshold"], "العتبة بالدقائق", 0, 1440), lvNum(["voice", "dimRate"], "نسبة النقاط بعد العتبة %", 0, 100))));
  }
  function lvTabRewards() {
    const wrap = el("div", { class: "leveling-stack" });
    const body = el("div", { class: "leveling-reward-list" });
    const render = () => {
      const cur = lvGet(["rewards", "list"]);
      body.replaceChildren(...cur.map((r, i) => {
        const lv = el("input", { type: "number", min: 1, max: 1000, value: r.level, "aria-label": "المستوى" });
        lv.addEventListener("input", () => { r.level = lv.value === "" ? "" : Number(lv.value); lvTouch(); });
        const role = el("select", { "aria-label": "الرتبة" });
        lvRoleOpts("اختر رتبة").forEach(([v, t]) => role.append(el("option", { value: v, text: t })));
        role.value = r.role;
        role.addEventListener("change", () => { r.role = role.value; lvTouch(); });
        const type = el("select", { "aria-label": "النوع" });
        [["text", "نصي"], ["voice", "صوتي"]].forEach(([v, t]) => type.append(el("option", { value: v, text: t })));
        type.value = r.type;
        type.addEventListener("change", () => { r.type = type.value; lvTouch(); });
        return el("div", { class: "leveling-reward" }, el("span", { class: "leveling-lvl", text: `المستوى` }), lv, role, type, el("button", { type: "button", class: "leveling-btn ghost", text: "حذف", onClick: () => { cur.splice(i, 1); lvTouch(); render(); } }));
      }));
      if (!cur.length) body.append(el("p", { class: "leveling-empty", text: "لا توجد مكافآت بعد. أضف أول مكافأة." }));
    };
    render();
     wrap.append(lvCard("مكافآت المستويات", "تُحفظ وتُطبّق على ترقيات الرتب", lvSwitch(["rewards", "highestOnly"], "الاحتفاظ بأعلى رتبة فقط", "تُزال الرتب الأقل عند الوصول لرتبة أعلى"),
      body, el("button", { type: "button", class: "leveling-btn", text: "إضافة مكافأة", onClick: () => { lvGet(["rewards", "list"]).push({ level: 5, role: "", type: "text" }); lvTouch(); render(); } })));
    if (!state.meta?.roles?.length) wrap.append(el("p", { class: "leveling-unavail", text: "قائمة الرتب غير متاحة حالياً، لذلك لا يمكن اختيار رتبة للمكافأة." }));
    return wrap;
  }
  const lvBgOk = (v) => { if (!v) return true; try { const u = new URL(v); return u.protocol === "https:" && v.length <= 400; } catch (_) { return false; } };
  function lvTabCard() {
    lvCardHistoryEnsure();
    const cv = el("img", {
      class: "leveling-canvas", role: "img", alt: "معاينة بطاقة المستوى الحقيقية",
      tabindex: "0", title: "اضغط على البطاقة لعرضها بالحجم الكبير",
    });
    const openCardZoom = () => {
      if (cv.dataset.ready !== "true" || !cv.src) return;
      const overlay = el("div", {
        class: "lv-card-zoom", role: "dialog", "aria-modal": "true",
        "aria-label": "معاينة بطاقة المستوى بالحجم الكبير",
      });
      const panel = el("section", { class: "lv-card-zoom-panel" });
      const viewport = el("div", {
        class: "lv-card-zoom-viewport",
        "aria-label": "يمكن تمرير البطاقة المكبرة أفقياً ورأسياً",
      });
      const full = el("img", {
        class: "lv-card-zoom-image", src: cv.src,
        alt: "بطاقة المستوى كاملة الدقة",
      });
      let zoom = 1;
      const scaleLabel = el("span", { class: "lv-card-zoom-scale", text: "100%" });
      const setZoom = (value) => {
        zoom = Math.max(1, Math.min(2.5, Math.round(value * 100) / 100));
        full.style.width = `${zoom * 100}%`;
        scaleLabel.textContent = `${Math.round(zoom * 100)}%`;
      };
      let closeZoom = () => {};
      const closeButton = el("button", {
        type: "button", class: "lv-card-zoom-close", text: "إغلاق",
        "aria-label": "إغلاق معاينة البطاقة المكبرة",
        onClick: () => closeZoom(),
      });
      const controls = el("div", { class: "lv-card-zoom-controls", "aria-label": "تحكم في حجم البطاقة" },
        el("button", {
          type: "button", text: "−", "aria-label": "تصغير البطاقة",
          onClick: () => setZoom(zoom - 0.25),
        }),
        scaleLabel,
        el("button", {
          type: "button", text: "+", "aria-label": "تكبير البطاقة",
          onClick: () => setZoom(zoom + 0.25),
        }),
        closeButton,
      );
      const keyHandler = (event) => {
        if (event.key === "Escape") closeZoom();
      };
      closeZoom = () => {
        overlay.remove();
        document.removeEventListener("keydown", keyHandler);
        cv.focus({ preventScroll: true });
      };
      viewport.append(full);
      panel.append(
        controls,
        viewport,
        el("p", { class: "lv-card-zoom-hint", text: "كبّر البطاقة لقراءة التفاصيل، واسحب للتمرير عند الحاجة." }),
      );
      overlay.append(panel);
      overlay.addEventListener("click", (event) => {
        if (event.target === overlay) closeZoom();
      });
      document.addEventListener("keydown", keyHandler);
      document.body.append(overlay);
      closeButton.focus({ preventScroll: true });
    };
    cv.addEventListener("click", openCardZoom);
    cv.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openCardZoom();
      }
    });
    const color = el("input", { type: "color", value: /^#[0-9a-f]{6}$/i.test(lvGet(["card", "color"])) ? lvGet(["card", "color"]) : "#38bdf8" });
    color.addEventListener("input", () => lvSet(["card", "color"], color.value));
    const particleColor = el("input", { type: "color", value: /^#[0-9a-f]{6}$/i.test(lvGet(["card", "particleColor"])) ? lvGet(["card", "particleColor"]) : (lvGet(["card", "color"]) || "#38bdf8") });
    particleColor.addEventListener("input", () => lvSet(["card", "particleColor"], particleColor.value));
    const particleColorControl = el("div", { class: "lv-particle-color-control" }, lvField("لون الجزيئات المخصص", particleColor),
      el("button", { type: "button", class: "leveling-btn", text: "استخدام لون التمييز", onClick: () => lvSet(["card", "particleColor"], "accent") }));
    const bg = lvText(["card", "bg"], "رابط خلفية خارجي (HTTPS)", { type: "text", dir: "ltr", placeholder: "https://" }, "اختياري؛ أو ارفع ملفًا مباشرة أدناه.");
    bg.querySelector("input").addEventListener("input", (e) => {
      e.target.setAttribute("aria-invalid", String(!lvBgOk(e.target.value.trim())));
      if (e.target.value.trim() && lvGet(["card", "backgroundAsset"])) {
        lvState().draft.card.backgroundAsset = "";
        lvTouch();
      }
    });
    const bgFile = el("input", {
      type: "file",
      accept: "image/png,image/jpeg,image/webp,image/gif,video/mp4,video/webm,video/quicktime,.mov",
      "aria-label": "رفع خلفية بطاقة المستوى",
    });
    const bgUploadStatus = el("p", {
      class: "lv-gif-status", role: "status", "aria-live": "polite",
      text: "ارفع صورة أو GIF حتى 15 ميغابايت، أو فيديو MP4/WEBM/MOV حتى 20 ميغابايت؛ الفيديو يتحول إلى GIF قصير.",
    });
    const bgUploadButton = el("button", {
      type: "button", class: "leveling-btn",
      text: "رفع الصورة أو GIF أو الفيديو",
      onClick: () => bgFile.click(),
    });
    const bgClearButton = el("button", {
      type: "button", class: "leveling-btn",
      text: "إزالة الخلفية",
      onClick: () => {
        lvState().draft.card.backgroundAsset = "";
        lvState().draft.card.bg = "";
        const external = bg.querySelector("input");
        if (external) external.value = "";
        bgUploadStatus.textContent = "تمت إزالة الخلفية من المسودة؛ احفظ الإعداد لتطبيق التغيير.";
        lvTouch();
      },
    });
    bgFile.addEventListener("change", async () => {
      const file = bgFile.files?.[0];
      if (!file) return;
      const isVideo = /^video\//i.test(file.type) || /\.(mp4|webm|mov)$/i.test(file.name);
      const maxBytes = (isVideo ? 20 : 15) * 1024 * 1024;
      if (file.size > maxBytes) {
        bgUploadStatus.textContent = isVideo
          ? "حجم الفيديو يتجاوز 20 ميغابايت."
          : "حجم الصورة أو GIF يتجاوز 15 ميغابايت.";
        bgFile.value = "";
        return;
      }
      const form = new FormData();
      form.append("file", file, file.name);
      const endpoint = `api/guild/${state.guild.id}/leveling/card-background`;
      const headers = { "X-CSRF-Token": state.session?.csrf || "" };
      bgFile.disabled = true;
      bgUploadButton.disabled = true;
      bgUploadStatus.textContent = isVideo
        ? "يجري رفع الفيديو وتحويله إلى GIF قصير…"
        : "يجري رفع الخلفية والتحقق منها…";
      try {
        let response = await api(endpoint, { method: "POST", headers, body: form });
        if (response.status === 403) {
          const denied = await readJson(response, {});
          if (denied.error !== "csrf" || !(await refreshSession())) {
            throw Error(denied.message || denied.error || "upload_forbidden");
          }
          headers["X-CSRF-Token"] = state.session.csrf;
          response = await api(endpoint, { method: "POST", headers, body: form });
        }
        const payload = await readJson(response, {});
        if (!response.ok || !payload.backgroundAsset) {
          throw Error(payload.message || payload.error || "upload_failed");
        }
        const card = lvState().draft.card;
        card.backgroundAsset = payload.backgroundAsset;
        card.bg = "";
        const external = bg.querySelector("input");
        if (external) external.value = "";
        bgUploadStatus.textContent = payload.transcodedVideo
          ? "تم تحويل الفيديو إلى GIF متحرك مدته حتى 2.4 ثانية؛ احفظ الإعداد لتطبيق الخلفية."
          : payload.animated
            ? "تم رفع GIF والتحقق من الحركة؛ احفظ الإعداد لتطبيق الخلفية."
            : "تم رفع الصورة ومعالجتها؛ احفظ الإعداد لتطبيق الخلفية.";
        lvTouch();
      } catch (error) {
        bgUploadStatus.textContent = error.message === "unauth"
          ? "انتهت الجلسة؛ سجّل الدخول مجددًا."
          : (error.message && !/upload_failed|upload_forbidden/.test(error.message)
            ? error.message
            : "تعذر رفع الخلفية؛ تحقق من الصيغة والحجم ثم أعد المحاولة.");
      } finally {
        bgFile.disabled = false;
        bgUploadButton.disabled = false;
        bgFile.value = "";
      }
    });
    const bgUploadControls = el("div", { class: "lv-bg-upload-controls" },
      lvField("رفع خلفية من جهازك", bgFile,
        "PNG / JPG / WEBP / GIF حتى 15 MiB، أو MP4 / WEBM / MOV حتى 20 MiB."),
      el("div", { class: "lv-actions-row" }, bgUploadButton, bgClearButton),
      bgUploadStatus,
    );
    const gallery = el("div", { class: "lv-template-gallery", role: "group", "aria-label": "قوالب بطاقات الرتب" },
      ...Object.entries(LV_LAYOUTS).map(([key, value], index) => el("button", {
        type: "button", class: `lv-template${lvGet(["card", "layout"]) === key ? " is-active" : ""}`,
      "aria-pressed": String(lvGet(["card", "layout"]) === key), onClick: (event) => {
        lvSet(["card", "layout"], key);
        gallery.querySelectorAll(".lv-template").forEach((button) => {
          const selected = button === event.currentTarget;
          button.classList.toggle("is-active", selected);
          button.setAttribute("aria-pressed", String(selected));
        });
      },
      }, el("span", { class: `lv-template-art lv-art-${key}`, "aria-hidden": "true" }, el("i"), el("b", { text: index < 4 ? "AI" : "A" }), el("em"), el("small", { text: "LEVEL 28" })),
      el("span", { class: "lv-template-copy" }, el("b", { text: value[2] }), el("small", { text: `${value[0]} × ${value[1]}` })))));
    const themeGallery = el("div", { class: "lv-theme-gallery", role: "group", "aria-label": "ثيمات بطاقة المستوى" },
      ...LV_CARD_THEMES.map((theme) => el("button", {
        type: "button",
        class: "lv-theme-option" + (lvCardThemeMatches(lvGet(["card"]), theme) ? " is-active" : ""),
        "data-theme-id": theme.id,
        "aria-pressed": String(lvCardThemeMatches(lvGet(["card"]), theme)),
        onClick: () => {
          Object.assign(lvState().draft.card, clone(theme.style));
          lvTouch();
          lvRender();
        },
      },
        el("span", { class: "lv-theme-swatch lv-theme-swatch-" + theme.id, "aria-hidden": "true" }),
        el("span", { class: "lv-theme-copy" }, el("b", { text: theme.name }), el("small", { text: theme.description })),
        el("span", { class: "lv-theme-apply-mark", "aria-hidden": "true", text: "✓" }),
      )));
    const presetName = el("input", { type: "text", maxlength: 40, placeholder: "اسم الإعداد المحفوظ", "aria-label": "اسم الإعداد المحفوظ" });
    const LV_CARD_PRESET_FORMAT = "prime-level-card-presets";
    const LV_CARD_PRESET_VERSION = 1;
    const lvPortableCardStyle = (source) => {
      const style = lvCardStyleSnapshot(lvMerge(lvDefaults().card, source || {}));
      // Uploaded backgrounds are guild-scoped references, not portable file data.
      style.backgroundAsset = "";
      const stats = style.stats && typeof style.stats === "object" && !Array.isArray(style.stats)
        ? style.stats : {};
      style.stats = {
        messages: stats.messages === true,
        voice: stats.voice === true,
        streak: stats.streak === true,
        serverRank: stats.serverRank === true,
      };
      return style;
    };
    const lvPresetFilename = (name) => {
      const slug = String(name || "preset").normalize("NFKD")
        .replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 32);
      return "aiges-card-" + (slug || "preset") + ".json";
    };
    const lvDownloadPresetPackage = (name, items) => {
      const payload = {
        format: LV_CARD_PRESET_FORMAT,
        version: LV_CARD_PRESET_VERSION,
        exportedAt: new Date().toISOString(),
        presets: items.map((item) => ({
          name: String(item.name || "").trim(),
          style: lvPortableCardStyle(item.style || item),
        })),
      };
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = lvPresetFilename(name);
      link.rel = "noopener";
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast("تم تجهيز ملف إعدادات البطاقات للتنزيل.", "success");
    };
    const lvDownloadJson = (name, style) => lvDownloadPresetPackage(name, [{ name: name, style: style }]);
    const lvImportedPresetStyle = (rawStyle) => {
      if (!rawStyle || typeof rawStyle !== "object" || Array.isArray(rawStyle)) {
        throw Error("بيانات تصميم البطاقة داخل الملف غير صالحة.");
      }
      const stringKeys = ["layout", "visualStyle", "particles", "color", "bg", "particleColor", "barStyle", "frame", "animationStyle"];
      for (const key of stringKeys) {
        if (key in rawStyle && typeof rawStyle[key] !== "string") {
          throw Error("قيمة " + key + " يجب أن تكون نصاً.");
        }
      }
      for (const key of ["animated", "showStats", "animationEnabled", "evolutionEnabled"]) {
        if (key in rawStyle && typeof rawStyle[key] !== "boolean") {
          throw Error("إعداد " + key + " يجب أن يكون true أو false.");
        }
      }
      for (const key of ["glowStrength", "particleDensity", "bgOverlay", "bgBlur", "animationIntensity"]) {
        if (key in rawStyle && (typeof rawStyle[key] !== "number" || !Number.isFinite(rawStyle[key]))) {
          throw Error("قيمة " + key + " يجب أن تكون رقماً.");
        }
      }
      if ("stats" in rawStyle && (!rawStyle.stats || typeof rawStyle.stats !== "object" || Array.isArray(rawStyle.stats))) {
        throw Error("خيارات الإحصاءات داخل الملف غير صالحة.");
      }
      if (rawStyle.stats && typeof rawStyle.stats === "object" && !Array.isArray(rawStyle.stats)) {
        for (const key of ["messages", "voice", "streak", "serverRank"]) {
          if (key in rawStyle.stats && typeof rawStyle.stats[key] !== "boolean") {
            throw Error("خيار إحصاءات " + key + " يجب أن يكون true أو false.");
          }
        }
      }
      const defaults = lvDefaults().card;
      const merged = lvMerge(defaults, rawStyle);
      const style = lvPortableCardStyle(merged);
      if (!LV_LAYOUTS[style.layout]) throw Error("القالب داخل الملف غير معروف.");
      if (!Object.prototype.hasOwnProperty.call(LV_PARTS, style.particles)) throw Error("تأثير الجزيئات داخل الملف غير صالح.");
      if (!/^#[0-9a-f]{6}$/i.test(String(style.color || ""))) throw Error("لون البطاقة داخل الملف غير صالح.");
      if (style.particleColor !== "accent" && !/^#[0-9a-f]{6}$/i.test(String(style.particleColor || ""))) {
        throw Error("لون الجزيئات داخل الملف غير صالح.");
      }
      if (typeof style.bg !== "string" || style.bg.length > 400 || !lvBgOk(style.bg.trim())) {
        throw Error("رابط الخلفية يجب أن يكون HTTPS صالحاً وألا يتجاوز 400 حرف.");
      }
      if (!["gradient", "solid", "segmented", "neon"].includes(style.barStyle)) throw Error("أسلوب شريط التقدم داخل الملف غير صالح.");
      if (!["auto", "none", "bronze", "silver", "gold", "diamond", "mythic"].includes(style.frame)) throw Error("إطار البطاقة داخل الملف غير صالح.");
      if (!["beam", "aurora", "burst"].includes(style.animationStyle)) throw Error("نمط الحركة داخل الملف غير صالح.");
      if (!["png", "gif", "auto"].includes(style.outputFormat || "auto")) throw Error("صيغة إخراج البطاقة داخل الملف غير صالحة.");
      if (!["cyberpunk", "cosmic", "royal", "frost", "emerald", "obsidian", "inferno", "classic"].includes(style.visualStyle)) throw Error("الهوية البصرية داخل الملف غير صالحة.");
      const ranges = [
        ["glowStrength", 0, 100], ["particleDensity", 0, 100],
        ["bgOverlay", 0, 85], ["bgBlur", 0, 18], ["animationIntensity", 0, 100],
      ];
      for (const [key, min, max] of ranges) {
        if (!Number.isInteger(style[key]) || style[key] < min || style[key] > max) {
          throw Error("القيمة " + key + " خارج النطاق المسموح.");
        }
      }
      for (const key of ["animated", "showStats", "animationEnabled"]) {
        if (typeof style[key] !== "boolean") throw Error("إعداد " + key + " يجب أن يكون true أو false.");
      }
      if (!style.stats || typeof style.stats !== "object" || Array.isArray(style.stats)) {
        throw Error("خيارات الإحصاءات داخل الملف غير صالحة.");
      }
      for (const key of ["messages", "voice", "streak", "serverRank"]) {
        if (typeof style.stats[key] !== "boolean") throw Error("خيار إحصاءات " + key + " غير صالح.");
      }
      style.bg = style.bg.trim();
      style.backgroundAsset = "";
      return style;
    };
    const lvPresetImportFile = el("input", {
      type: "file", accept: ".json,application/json", hidden: true,
      "aria-label": "استيراد ملف إعدادات بطاقات AIGES",
    });
    const lvPresetExportCurrent = el("button", {
      type: "button", class: "leveling-btn",
      text: "تصدير الإعداد الحالي",
      onClick: () => lvDownloadJson("current-style", lvState().draft.card),
    });
    const lvPresetExportAll = el("button", {
      type: "button", class: "leveling-btn",
      text: "تصدير جميع الإعدادات",
      onClick: () => {
        const items = Array.isArray(lvState().draft.card.presets) ? lvState().draft.card.presets : [];
        if (!items.length) {
          toast("لا توجد إعدادات محفوظة للتصدير؛ يمكنك تصدير الإعداد الحالي.", "warn");
          return;
        }
        lvDownloadPresetPackage("saved-presets", items);
      },
    });
    const lvPresetImportButton = el("button", {
      type: "button", class: "leveling-btn",
      text: "استيراد إعداد JSON",
      onClick: () => lvPresetImportFile.click(),
    });
    lvPresetImportFile.addEventListener("change", async () => {
      const file = lvPresetImportFile.files && lvPresetImportFile.files[0];
      if (!file) return;
      try {
        if (file.size > 64 * 1024) throw Error("حجم ملف الإعدادات يتجاوز 64 كيلوبايت.");
        const parsed = JSON.parse(await file.text());
        if (!parsed || parsed.format !== LV_CARD_PRESET_FORMAT || parsed.version !== LV_CARD_PRESET_VERSION) {
          throw Error("صيغة الملف غير مدعومة. استخدم ملف AIGES لتصدير إعدادات البطاقات.");
        }
        if (!Array.isArray(parsed.presets) || !parsed.presets.length || parsed.presets.length > 8) {
          throw Error("يجب أن يحتوي الملف على إعداد واحد إلى 8 إعدادات.");
        }
        const existing = Array.isArray(lvState().draft.card.presets) ? lvState().draft.card.presets : [];
        if (existing.length + parsed.presets.length > 8) {
          throw Error("المجموع يتجاوز 8 إعدادات. احذف إعداداً محفوظاً أولاً.");
        }
        const seen = new Set(existing.map((item) => String(item.name || "").trim().toLocaleLowerCase()));
        const imported = parsed.presets.map((item) => {
          if (!item || typeof item !== "object" || Array.isArray(item)) throw Error("أحد الإعدادات داخل الملف غير صالح.");
          if (typeof item.name !== "string" || item.name.trim().length < 1 || item.name.trim().length > 40 || /[\\u0000-\\u001f\\u007f]/.test(item.name)) {
            throw Error("اسم كل إعداد يجب أن يكون من حرف واحد إلى 40 حرفاً.");
          }
          const name = item.name.trim();
          const key = name.toLocaleLowerCase();
          if (seen.has(key)) throw Error("يوجد إعداد بالاسم نفسه: " + name + ". غيّر الاسم أو احذف النسخة الموجودة.");
          seen.add(key);
          const style = lvImportedPresetStyle(item.style);
          return {
            id: "card-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 8),
            name: name,
            ...style,
          };
        });
        lvSet(["card", "presets"], existing.concat(imported));
        lvTouch();
        lvRender();
        toast("تم استيراد " + imported.length + " إعداد. راجعها ثم احفظ تغييرات المستوى لتطبيقها.", "success");
      } catch (error) {
        toast(error.message || "تعذر استيراد ملف الإعدادات.", "warn");
      } finally {
        lvPresetImportFile.value = "";
      }
    });
    const presets = Array.isArray(lvGet(["card", "presets"])) ? lvGet(["card", "presets"]) : [];
    const presetList = presets.length ? el("div", { class: "lv-preset-list" }, ...presets.map((preset) => el("div", { class: "lv-preset-row" },
      el("button", { type: "button", class: "lv-preset-apply", text: preset.name, title: "تطبيق الإعداد", onClick: () => {
        Object.assign(lvState().draft.card, lvCardStyleSnapshot(lvMerge(lvDefaults().card, preset))); lvRender();
      } }),
      el("button", { type: "button", class: "lv-preset-export", text: "تصدير", title: "تنزيل هذا الإعداد كملف JSON", "aria-label": "تصدير الإعداد " + preset.name, onClick: () => {
        lvDownloadJson(preset.name, preset);
      } }),
      el("button", { type: "button", class: "lv-preset-delete", text: "حذف", "aria-label": "حذف الإعداد " + preset.name, onClick: () => {
        lvSet(["card", "presets"], lvState().draft.card.presets.filter((item) => item.id !== preset.id)); lvRender();
      } })))) : el("p", { class: "leveling-empty", text: "لا توجد إعدادات محفوظة بعد. احفظ توليفة مناسبة لتطبيقها لاحقاً." });
    const savePreset = el("button", { type: "button", class: "leveling-btn", text: "حفظ كإعداد", onClick: () => {
      const name = presetName.value.trim();
      if (!name) { presetName.focus(); toast("اكتب اسماً للإعداد المحفوظ", "warn"); return; }
      if (lvState().draft.card.presets.length >= 8) { toast("يمكن حفظ 8 إعدادات كحد أقصى. احذف إعداداً قبل إضافة آخر.", "warn"); return; }
      lvState().draft.card.presets.push({ id: "card-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 7), name, ...lvCardStyleSnapshot(lvState().draft.card) });
      lvTouch(); lvRender();
    } });
    const gif = el("img", { class: "lv-gif-image", alt: "اختبار متحرك لانتقال المستوى", hidden: true });
    const gifStatus = el("p", { class: "lv-gif-status", role: "status", "aria-live": "polite", text: "اختبار مستقل لتأثير الإضاءة المتحرك؛ لا يحفظ الإعدادات ولا ينفّذ عمليات Discord." });
    const gifButton = el("button", { type: "button", class: "leveling-btn lv-gif-button", text: "اختبار ترقية متحرك · GIF", onClick: async () => {
      gifButton.disabled = true; gifStatus.textContent = "يجري إنشاء حركة الترقية من معاينة السيرفر…";
      try {
        const params = lvBuildCardPreviewParams(lvState().draft.card, "gif");
        const response = await api(`api/guild/${state.guild.id}/leveling/card-preview?${params.toString()}`);
        if (!response.ok) { const problem = await readJson(response, {}); throw Error(problem.error || "preview"); }
        const next = URL.createObjectURL(await response.blob()), previous = gif.dataset.objectUrl;
        gif.src = next; gif.dataset.objectUrl = next; gif.hidden = false;
        if (previous) URL.revokeObjectURL(previous);
        gifStatus.textContent = "هذه حركة ترقية فعلية من مولّد AIGES؛ المعاينة لا تحفظ ولا تغيّر إعدادات السيرفر.";
      } catch (error) {
        gifStatus.textContent = error.message === "unauth" ? "انتهت الجلسة؛ سجّل الدخول مجدداً." : "تعذر إنشاء حركة الترقية. أعد المحاولة بعد التحقق من إعدادات البطاقة.";
      } finally { gifButton.disabled = false; }
    } });
    lvCardUndoButton = el("button", {
      type: "button", class: "leveling-btn lv-card-undo", text: "↶ تراجع",
      title: "التراجع عن آخر تعديل للبطاقة", "aria-label": "التراجع عن آخر تعديل للبطاقة",
      disabled: lvCardHistory.index <= 0, onClick: () => lvCardHistoryMove(-1),
    });
    lvCardRedoButton = el("button", {
      type: "button", class: "leveling-btn lv-card-redo", text: "إعادة ↷",
      title: "إعادة التعديل الذي تم التراجع عنه", "aria-label": "إعادة التعديل الذي تم التراجع عنه",
      disabled: lvCardHistory.index >= lvCardHistory.entries.length - 1, onClick: () => lvCardHistoryMove(1),
    });
    const restoreCard = el("button", {
      type: "button", class: "leveling-btn lv-card-restore", text: "استرجاع المحفوظ",
      title: "استرجاع آخر تصميم محفوظ على السيرفر", onClick: () => lvCardRestoreSaved(),
    });
    const previewRefresh = el("button", {
      type: "button",
      class: "leveling-btn lv-preview-refresh",
      text: "تحديث المعاينة",
      onClick: () => drawLvCard(),
    });
    const previewDownload = el("button", {
      type: "button",
      class: "leveling-btn lv-preview-download",
      text: "تنزيل البطاقة",
      disabled: true,
      onClick: () => {
        if (!lvCardPreviewUrl) {
          toast("انتظر اكتمال معاينة البطاقة أولاً.", "warn");
          return;
        }
        const image = $(".leveling-canvas");
        const mime = String(image?.dataset.mimeType || "image/png").toLowerCase();
        const extension = mime.includes("gif") ? "gif" : "png";
        const link = document.createElement("a");
        link.href = lvCardPreviewUrl;
        link.download = `aiges-level-card-${state.guild?.id || "preview"}.${extension}`;
        link.rel = "noopener";
        document.body.append(link);
        link.click();
        link.remove();
      },
    });
    return el("div", { class: "lv-card-editor" },
      lvCard("معرض القوالب", "تسعة تخطيطات عملية؛ اختر القالب ثم اضبط تفاصيله أدناه.", gallery),
      el("div", { class: "leveling-split" },
        el("div", { class: "leveling-stack" },
          lvCard("القوالب الجاهزة", "كل قالب يغيّر التكوين والهوية البصرية والإطار والمؤثرات معاً؛ وتقدر تعدّل أي تفصيل بعد تطبيقه.", themeGallery),
          lvCard("الهوية والتكوين", "تُحفظ هذه القيم ضمن إعدادات المستوى الحالية.",
            lvGrid(lvSelect(["card", "particles"], "أثر الجزيئات", Object.entries(LV_PARTS)), lvSelect(["card", "barStyle"], "أسلوب شريط التقدم", [["gradient", "متدرّج"], ["solid", "مصمت"], ["segmented", "مقسّم"], ["neon", "مضيء"]])),
            el("div", { class: "lv-color-row" }, lvField("لون التمييز", color), particleColorControl),
            lvSelect(["card", "frame"], "إطار الرتبة والمستوى", [["auto", "تلقائي حسب المستوى"], ["none", "بلا إطار"], ["bronze", "برونزي"], ["silver", "فضي"], ["gold", "ذهبي"], ["diamond", "ماسي"], ["mythic", "ميثيك"]]),
            lvSelect(["card", "visualStyle"], "الهوية البصرية الفعلية", [["cyberpunk", "سايبربنك"], ["cosmic", "مجرّي"], ["royal", "ملكي"], ["frost", "جليدي"], ["emerald", "زمردي"], ["obsidian", "أوبسيديان"], ["inferno", "إنفيرنو"], ["classic", "كلاسيكي"]]),
            lvSwitch(["card", "evolutionEnabled"], "تطور البطاقة حسب المستوى"),
            el("div", { class: "lv-evolution-track", role: "img", "aria-label": "مراحل تطور البطاقة: برونزي من المستوى 0، فضي من 10، ذهبي من 25، ماسي من 50، وميثيك من 100" },
              ...[{ key: "bronze", label: "برونزي", level: "0+", color: "#c88754" }, { key: "silver", label: "فضي", level: "10+", color: "#d3d9e6" }, { key: "gold", label: "ذهبي", level: "25+", color: "#ffd166" }, { key: "diamond", label: "ماسي", level: "50+", color: "#77e4f2" }, { key: "mythic", label: "ميثيك", level: "100+", color: "#c084fc" }].map((stage) => el("div", { class: "lv-evolution-stage lv-evolution-" + stage.key }, el("i", { "aria-hidden": "true", style: "background:" + stage.color }), el("b", { text: stage.label }), el("small", { text: "LV " + stage.level })))), 
            lvSwitch(["card", "showStats"], "عرض الإحصاءات"), lvSwitch(["card", "animated"], "لمعان شريط التقدم"), lvIdentity(), bg,
            el("p", { class: "leveling-bg-status", role: "status", "aria-live": "polite" }),
            bgUploadControls,
            lvGrid(lvNum(["card", "glowStrength"], "قوة التوهج", 0, 100, "0 هادئ · 100 قوي", true), lvNum(["card", "particleDensity"], "كثافة الجزيئات", 0, 100, "", true), lvNum(["card", "bgOverlay"], "طبقة تعتيم الخلفية", 0, 85, "تحافظ على وضوح النص.", true), lvNum(["card", "bgBlur"], "تمويه الخلفية", 0, 18, "بالبكسل.", true))),
          lvCard("الإحصاءات المعروضة", "تحكم مستقل بكل معلومة تظهر على البطاقة.", lvSwitch(["card", "stats", "messages"], "الرسائل"), lvSwitch(["card", "stats", "voice"], "الوقت الصوتي"), lvSwitch(["card", "stats", "streak"], "سلسلة النشاط"), lvSwitch(["card", "stats", "serverRank"], "ترتيب السيرفر")),
          lvCard("حركة الترقية", "اختر صيغة الإخراج؛ GIF يحافظ على الحركة، وPNG أسرع وأخف.", 
          lvSelect(["card", "outputFormat"], "صيغة البطاقة", [["png", "PNG ثابتة · أسرع وأخف"], ["gif", "GIF متحركة · مؤثرات الحركة"], ["auto", "تلقائي حسب الخلفية"]]),
          lvSwitch(["card", "animationEnabled"], "تفعيل حركة الترقية"),
            lvGrid(lvSelect(["card", "animationStyle"], "نمط الحركة", [["beam", "شعاع"], ["aurora", "شفق"], ["burst", "اندفاع"]]), lvNum(["card", "animationIntensity"], "شدّة الحركة", 0, 100, "", true))),
          lvCard("إعدادات قابلة لإعادة الاستخدام", "احفظ حتى 8 توليفات، وانقلها بين السيرفرات بملف JSON. الخلفيات المرفوعة محلية للسيرفر ولا تنتقل مع الملف.", el("div", { class: "lv-preset-create" }, presetName, savePreset), el("div", { class: "lv-preset-portability" }, lvPresetExportCurrent, lvPresetExportAll, lvPresetImportButton), lvPresetImportFile, presetList)),
        el("div", { class: "leveling-stack lv-preview-column" },
           lvCard("معاينة بطاقة الرتبة", "معاينة من مولّد AIGES الفعلي. يمكنك التراجع عن التعديلات، إعادتها، أو استرجاع التصميم المحفوظ.", el("div", { class: "lv-card-history-actions", role: "group", "aria-label": "سجل تعديلات تصميم البطاقة" }, lvCardUndoButton, lvCardRedoButton, restoreCard), el("div", { class: "lv-preview-actions" }, previewRefresh, previewDownload), el("div", { class: "leveling-canvas-wrap" }, cv), el("p", { class: "leveling-render-status", role: "status", "aria-live": "polite", text: "جارٍ تحميل بطاقة AIGES…" })),
          lvCard("اختبار حركة المستوى", "معاينة GIF مستقلة تعرض تأثير الإضاءة المتحرك على بطاقة المستوى؛ لا تحفظ الإعداد.", gifButton, el("div", { class: "lv-gif-wrap" }, gif), gifStatus))));
  }
  let lvBgImg = { url: "", img: null, failed: false };
  function lvBgStatus() {
    const n = $(".leveling-bg-status");
    if (!n) return;
    const card = lvState().draft.card;
    const u = String(card.bg || "").trim();
    const asset = String(card.backgroundAsset || "").trim();
    let t = "", warn = false;
    if (asset) {
      t = asset.endsWith(".gif")
        ? "خلفية GIF مرفوعة ومحفوظة؛ ستُدمج مع بيانات المستوى عند إنشاء البطاقة."
        : "خلفية مرفوعة ومحفوظة؛ ستُدمج مع بيانات المستوى عند إنشاء البطاقة.";
    } else if (!u) t = "لا توجد خلفية مخصصة.";
    else if (!lvBgOk(u)) { t = "تحذير: الرابط غير صالح، يلزم رابط https://."; warn = true; }
    else t = "يحمّل الخادم الخلفية بعد التحقق من أن عنوانها عام وآمن.";
    n.textContent = t;
    n.classList.toggle("is-warn", warn);
  }
  // Artwork is generated offline by the original Phase 5 Pillow renderer.
  // Embedded base/mask assets avoid adding a preview endpoint in Phase 7.
  const LV_GEOMETRY = {
    vertical: { avatar: [164, 110, 232], name: [280, 372, 30, 475, "center"], handle: [280, 417, 465], bar: [56, 579, 448, 12], stats: [[30, 657, 242, 94], [288, 657, 242, 94], [30, 763, 242, 94]] },
    stats: { avatar: [45, 85, 190], name: [276, 75, 32, 470, "left"], handle: [278, 122, 430], bar: [278, 252, 685, 14], stats: [[32, 302, 302, 94], [349, 302, 302, 94], [666, 302, 302, 94]] },
    minimal: { avatar: [36, 48, 128], name: [195, 33, 26, 445, "left"], bar: [196, 164, 655, 10] },
    ring: { avatar: [185, 94, 250], name: [310, 401, 30, 530, "center"], handle: [310, 447, 530] },
    classic: { avatar: [58, 85, 165], name: [260, 89, 31, 490, "left"], handle: [261, 135, 455], bar: [262, 251, 675, 17] },
  };
  const lvImageCache = new Map();
  let lvDrawToken = 0, lvAnimation = 0;
  let lvAvatarImage = { url: "", image: null, failed: false };
  function lvAsset(cv, key) {
    const raw = getComputedStyle(cv).getPropertyValue(`--prime-card-${key}`).trim();
    const match = /^url\(["']?(data:image\/png;base64,[A-Za-z0-9+/=]+)["']?\)$/.exec(raw);
    if (!match) return Promise.reject(new Error(`Missing Phase 5 artwork: ${key}`));
    if (!lvImageCache.has(key)) {
      const promise = new Promise((resolve, reject) => {
        const image = new Image();
        image.onload = () => resolve(image);
        image.onerror = () => reject(new Error("Unable to decode Phase 5 artwork"));
        image.src = match[1];
      });
      lvImageCache.set(key, promise);
      // Bound decoded-image memory on phones; the embedded URLs stay in CSS.
      while (lvImageCache.size > 12) lvImageCache.delete(lvImageCache.keys().next().value);
    }
    return lvImageCache.get(key);
  }
  function lvPixels(image, width, height) {
    const canvas = document.createElement("canvas");
    canvas.width = width; canvas.height = height;
    const context = canvas.getContext("2d");
    context.drawImage(image, 0, 0, width, height);
    return context.getImageData(0, 0, width, height);
  }
  function lvLoadIdentity() {
    const raw = state.session?.avatar;
    let url = "";
    try {
      const parsed = new URL(raw);
      if (parsed.protocol === "https:" && ["cdn.discordapp.com", "media.discordapp.net", "cdn.discordapp.net"].includes(parsed.hostname)) url = parsed.href;
    } catch (_) { /* A missing Discord avatar is reported below. */ }
    if (url && lvAvatarImage.url !== url) {
      const image = new Image();
      lvAvatarImage = { url, image: null, failed: false };
      image.crossOrigin = "anonymous";
      image.referrerPolicy = "no-referrer";
      image.onload = () => { if (lvAvatarImage.url === url) { lvAvatarImage.image = image; drawLvCard(); } };
      image.onerror = () => { if (lvAvatarImage.url === url) { lvAvatarImage.failed = true; drawLvCard(); } };
      image.src = url;
    }
    const status = $(".leveling-avatar-status small");
    if (status) {
      const name = state.session?.username || "الحساب";
      status.textContent = url && lvAvatarImage.image ? `تُستخدم صورة Discord الفعلية لحساب ${name}.`
        : url && !lvAvatarImage.failed ? "جارٍ تحميل صورة حساب Discord الفعلية…"
        : `صورة Discord غير متاحة لحساب ${name}؛ تُعرض صورة مولد Phase 5 الافتراضية، وليست صورة عضو وهمي.`;
    }
    return url && lvAvatarImage.url === url ? lvAvatarImage.image : null;
  }
  async function drawLvCardLegacy() {
    cancelAnimationFrame(lvAnimation);
    const cv = $(".leveling-canvas");
    if (!cv) return;
    const token = ++lvDrawToken, d = { ...lvState().draft.card };
    const layout = LV_LAYOUTS[d.layout] ? d.layout : "vertical";
    const mode = LV_PARTS[d.particles] ? d.particles : "none";
    const [W, H] = LV_LAYOUTS[layout], geometry = LV_GEOMETRY[layout];
    const color = /^#[0-9a-f]{6}$/i.test(d.color) ? d.color : "#38bdf8";
    const rgb = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
    const avatarImage = lvLoadIdentity();
    const bgUrl = String(d.bg || "").trim();
    if (bgUrl && lvBgOk(bgUrl) && lvBgImg.url !== bgUrl) {
      const image = new Image();
      lvBgImg = { url: bgUrl, img: null, failed: false };
      image.referrerPolicy = "no-referrer";
      image.onload = () => { if (lvBgImg.url === bgUrl) { lvBgImg.img = image; drawLvCard(); } };
      image.onerror = () => { if (lvBgImg.url === bgUrl) { lvBgImg.failed = true; lvBgStatus(); } };
      image.src = bgUrl;
    }
    lvBgStatus();
    cv.dataset.ready = "false";
    try {
      const hidden = !d.showStats && geometry.stats;
      const sources = await Promise.all([
        lvAsset(cv, `${layout}-${mode}-base`), lvAsset(cv, `${layout}-${mode}-mask`),
        hidden ? lvAsset(cv, `${layout}-hidden-base`) : null,
        hidden ? lvAsset(cv, `${layout}-hidden-mask`) : null,
        bgUrl && lvBgImg.img && lvBgImg.url === bgUrl ? lvAsset(cv, `${layout}-background`) : null,
      ]);
      if (token !== lvDrawToken || !cv.isConnected) return;
      const base = lvPixels(sources[0], W, H), mask = lvPixels(sources[1], W, H);
      if (hidden) {
        const bare = lvPixels(sources[2], W, H), bareMask = lvPixels(sources[3], W, H);
        geometry.stats.forEach(([x, y, w, h]) => {
          for (let row = y; row < y + h; row++) {
            const start = (row * W + x) * 4, end = start + w * 4;
            base.data.set(bare.data.subarray(start, end), start);
            mask.data.set(bareMask.data.subarray(start, end), start);
          }
        });
      }
      // Reconstruct the original generator's accent pixels, not a new card design.
      for (let i = 0; i < base.data.length; i += 4) {
        for (let channel = 0; channel < 3; channel++) base.data[i + channel] += mask.data[i + channel] * rgb[channel] / 255;
      }
      const scene = document.createElement("canvas");
      scene.width = W; scene.height = H;
      const c = scene.getContext("2d");
      c.putImageData(base, 0, 0);
      if (sources[4]) {
        const matte = lvPixels(sources[4], W, H);
        for (let i = 0; i < matte.data.length; i += 4) {
          matte.data[i + 3] = Math.max(matte.data[i], matte.data[i + 1], matte.data[i + 2]);
          matte.data[i] = matte.data[i + 1] = matte.data[i + 2] = 255;
        }
        const alpha = document.createElement("canvas"), photo = document.createElement("canvas");
        alpha.width = photo.width = W; alpha.height = photo.height = H;
        alpha.getContext("2d").putImageData(matte, 0, 0);
        const pc = photo.getContext("2d"), image = lvBgImg.img;
        const scale = Math.max(W / image.width, H / image.height);
        pc.filter = "blur(8px) saturate(0.65)";
        pc.drawImage(image, (W - image.width * scale) / 2, (H - image.height * scale) / 2, image.width * scale, image.height * scale);
        pc.filter = "none"; pc.globalCompositeOperation = "destination-in"; pc.drawImage(alpha, 0, 0);
        c.drawImage(photo, 0, 0);
      }
      if (avatarImage) {
        const [x, y, diameter] = geometry.avatar;
        const crop = Math.min(avatarImage.width, avatarImage.height);
        c.save(); c.beginPath(); c.arc(x + diameter / 2, y + diameter / 2, diameter / 2, 0, Math.PI * 2); c.clip();
        c.drawImage(avatarImage, (avatarImage.width - crop) / 2, (avatarImage.height - crop) / 2, crop, crop, x, y, diameter, diameter); c.restore();
      }
      const [x, y, size, maxWidth, align] = geometry.name;
      c.direction = "ltr"; c.textAlign = align; c.textBaseline = "top";
      c.font = `700 ${size}px "DejaVu Sans", system-ui, sans-serif`; c.fillStyle = "#f8f5fc";
      c.fillText(String(state.session?.username || "حساب غير متاح").replace(/[\r\n]/g, " ").slice(0, 80), x, y, maxWidth);
      if (geometry.handle) {
        c.font = '15px "DejaVu Sans", system-ui, sans-serif'; c.fillStyle = "#aaa5ba";
        c.fillText(`@${String(state.session?.username || "member").replace(/[\r\n]/g, " ").slice(0, 80)}`, geometry.handle[0], geometry.handle[1], geometry.handle[2]);
      }
      cv.width = W; cv.height = H;
      const context = cv.getContext("2d");
      let lastFrame = -Infinity;
      const animate = Boolean(d.animated && geometry.bar && !matchMedia("(prefers-reduced-motion: reduce)").matches);
      const paint = (time) => {
        if (token !== lvDrawToken || !cv.isConnected) return;
        if (time - lastFrame >= 40) {
          context.clearRect(0, 0, W, H); context.drawImage(scene, 0, 0); lastFrame = time;
          if (animate) {
            const [bx, by, bw, bh] = geometry.bar, fill = bw * 640 / 1420;
            const offset = ((time % 2200) / 2200) * (fill + 70) - 35;
            context.save(); context.beginPath(); context.roundRect(bx, by, fill, bh, bh / 2); context.clip();
            context.fillStyle = "#fff0fb55"; context.beginPath();
            context.moveTo(bx + offset, by); context.lineTo(bx + offset + 22, by);
            context.lineTo(bx + offset + 5, by + bh); context.lineTo(bx + offset - 17, by + bh); context.fill(); context.restore();
          }
        }
        if (animate) lvAnimation = requestAnimationFrame(paint);
      };
      paint(performance.now());
      cv.dataset.renderer = "phase5"; cv.dataset.layout = layout; cv.dataset.particles = mode;
      cv.dataset.statistics = String(d.showStats); cv.dataset.ready = "true";
      const status = $(".leveling-render-status");
      if (status) status.textContent = "تم تحميل تصميم مولد AIGES Phase 5 الأصلي. الهوية من Discord، والنقاط والترتيب بيانات توضيحية.";
    } catch (error) {
      if (token !== lvDrawToken || !cv.isConnected) return;
      const status = $(".leveling-render-status");
      if (status) status.textContent = "تعذر تحميل أصول بطاقة Phase 5. حدّث الصفحة وحاول مجدداً؛ لم يُستخدم تصميم بديل.";
      cv.dataset.ready = "error";
    }
  }
  let lvDrawTimer = null, lvCardPreviewUrl = "";
  function lvBuildCardPreviewParams(card, format) {
    const params = new URLSearchParams({
      layout: card.layout, particles: card.particles, color: card.color, bg: String(card.bg || "").trim(),
      backgroundAsset: String(card.backgroundAsset || ""),
      animated: String(Boolean(card.animated)), showStats: String(Boolean(card.showStats)),
      glowStrength: String(card.glowStrength ?? 54), particleDensity: String(card.particleDensity ?? 46),
      particleColor: String(card.particleColor || "accent"), barStyle: String(card.barStyle || "gradient"),
      frame: String(card.frame || "auto"), visualStyle: String(card.visualStyle || "cyberpunk"), bgOverlay: String(card.bgOverlay ?? 28), bgBlur: String(card.bgBlur ?? 4),
      animationEnabled: String(Boolean(card.animationEnabled)), evolutionEnabled: String(card.evolutionEnabled !== false), animationStyle: String(card.animationStyle || "beam"),
      outputFormat: String(card.outputFormat || "auto"),
      animationIntensity: String(card.animationIntensity ?? 62),
      showMessages: String(Boolean(card.stats?.messages)), showVoice: String(Boolean(card.stats?.voice)),
      showStreak: String(Boolean(card.stats?.streak)), showServerRank: String(Boolean(card.stats?.serverRank)),
    });
    if (format) params.set("format", format);
    return params;
  }
  function drawLvCard() {
    clearTimeout(lvDrawTimer);
    lvDrawTimer = setTimeout(async () => {
      const image = $(".leveling-canvas");
      if (!image) return;
      const token = ++lvDrawToken, card = { ...lvState().draft.card };
      const status = $(".leveling-render-status");
      image.dataset.ready = "false";
      const downloadButton = $(".lv-preview-download");
      if (downloadButton) downloadButton.disabled = true;
      if (status) status.textContent = "ينشئ الخادم معاينة بطاقة بحسابك ونقاطك الحقيقية…";
      lvBgStatus();
      try {
        const params = lvBuildCardPreviewParams(card, card.outputFormat || "auto");
        const response = await api(
          `api/guild/${state.guild.id}/leveling/card-preview?${params.toString()}`,
        );
        if (!response.ok) {
          const problem = await readJson(response, {});
          throw Error(problem.error || "preview");
        }
        const previewBlob = await response.blob();
        const nextUrl = URL.createObjectURL(previewBlob);
        if (token !== lvDrawToken || !image.isConnected) {
          URL.revokeObjectURL(nextUrl);
          return;
        }
        const previousUrl = lvCardPreviewUrl;
        lvCardPreviewUrl = nextUrl;
        image.src = nextUrl;
        image.dataset.ready = "true";
        image.dataset.mimeType = previewBlob.type || "image/png";
        const downloadButton = $(".lv-preview-download");
        if (downloadButton) downloadButton.disabled = false;
        if (previousUrl) URL.revokeObjectURL(previousUrl);
        if (status) status.textContent = "اكتملت المعاينة. يمكنك تنزيل الناتج الحالي أو تعديل الإعدادات لإعادة إنشائه.";
      } catch (error) {
        if (token !== lvDrawToken || !image.isConnected) return;
        image.dataset.ready = "error";
        const downloadButton = $(".lv-preview-download");
        if (downloadButton) downloadButton.disabled = true;
        if (status) status.textContent = error.message === "unauth"
          ? "انتهت الجلسة؛ سجّل الدخول مجدداً."
          : "تعذر إنشاء المعاينة الحقيقية. تحقق من إعدادات البطاقة ثم أعد المحاولة.";
      }
    }, 300);
  }
  const LV_TEMPLATE_VARS = [
    "{user}", "{username}", "{mention}", "{level}", "{old_level}", "{xp}",
    "{required_xp}", "{progress}", "{rank}", "{total_members}", "{messages}",
    "{voice_time}", "{streak}", "{server}", "{period}", "{role}", "{passer}", "{passed}",
  ];
  const LV_DEFAULT_MESSAGE_TEXTS = {
    levelup: "مبروك {mention}! وصلت إلى المستوى {level} في {server}.",
    milestone: "{mention} حقق إنجازاً جديداً عند المستوى {level}.",
    overtake: "{mention} تجاوز {passed} وأصبح في المركز {rank}.",
    role_promotion: "مبروك {mention}! حصلت على رتبة {role}.",
  };
  const lvPrimeMessageConfig = (key) => {
    const s = lvState();
    s.draft.prime ||= {};
    const cfg = key === "levelup"
      ? (s.draft.prime.levelup ||= {})
      : ((s.draft.prime.notifications ||= {})[key] ||= {});
    const fallback = LV_DEFAULT_MESSAGE_TEXTS[key] || "{message}";
    cfg.message = typeof cfg.message === "string" ? cfg.message : fallback;
    cfg.messages = Array.isArray(cfg.messages) && cfg.messages.length
      ? cfg.messages : [{ id: "default", name: "الافتراضي", template: cfg.message }];
    cfg.activeMessageId = cfg.activeMessageId || cfg.messages[0]?.id || "default";
    return cfg;
  };
  const lvSyncActiveMessage = (key) => {
    const cfg = lvPrimeMessageConfig(key);
    let active = cfg.messages.find((item) => String(item.id) === String(cfg.activeMessageId));
    if (!active) {
      active = cfg.messages[0];
      cfg.activeMessageId = active.id;
    }
    cfg.message = String(active.template || "");
    const s = lvState();
    if (!s.draft.messages[key]) s.draft.messages[key] = { on: false, channel: "", tpl: "" };
    s.draft.messages[key].tpl = cfg.message;
  };
  const lvMessageSet = (key, field, value) => {
    const s = lvState();
    if (!s.draft.messages[key]) s.draft.messages[key] = { on: false, channel: "", tpl: "" };
    s.draft.messages[key][field] = value;
    const cfg = lvPrimeMessageConfig(key);
    if (field === "on") {
      if (key === "levelup") cfg.sendNotification = Boolean(value);
      else cfg.enabled = Boolean(value);
    }
    if (field === "channel") cfg.channel = String(value || "");
    if (field === "tpl") {
      cfg.message = String(value || "");
      const active = cfg.messages.find((item) => String(item.id) === String(cfg.activeMessageId));
      if (active) active.template = cfg.message;
    }
    lvTouch();
  };
  const lvMessageManager = (key) => {
    const cfg = lvPrimeMessageConfig(key);
    const currentId = String(cfg.activeMessageId || cfg.messages[0]?.id || "default");
    const select = el("select", {});
    cfg.messages.forEach((item) => {
      select.append(el("option", { value: String(item.id), text: String(item.name || item.id) }));
    });
    select.value = currentId;
    select.addEventListener("change", () => {
      cfg.activeMessageId = select.value;
      lvSyncActiveMessage(key);
      lvTouch();
    });
    const button = (label, handler, title) => el("button", {
      type: "button", class: "btn leveling-msg-manager-btn", text: label, title,
      onClick: handler,
    });
    return el("div", { class: "leveling-message-manager" },
      el("div", { class: "leveling-manager-row" },
        el("strong", { text: "مدير الرسائل" }),
        select,
        button("＋ إضافة", () => {
          const name = window.prompt("اسم الرسالة الجديدة:");
          if (!name?.trim()) return;
          const template = window.prompt("نص الرسالة:", cfg.message || LV_DEFAULT_MESSAGE_TEXTS[key]);
          if (template === null || !template.trim()) return;
          if (cfg.messages.length >= 20) {
            toast("الحد الأقصى 20 رسالة محفوظة.", "warn");
            return;
          }
          const id = `m-${Date.now()}-${Math.floor(Math.random() * 10000)}`;
          cfg.messages.push({ id, name: name.trim().slice(0, 80), template: template.trim().slice(0, 500) });
          cfg.activeMessageId = id;
          lvSyncActiveMessage(key);
          lvTouch();
        }, "إضافة رسالة محفوظة"),
        button("✎ تعديل الاسم", () => {
          const active = cfg.messages.find((item) => String(item.id) === String(select.value));
          if (!active) return;
          const name = window.prompt("الاسم الجديد:", active.name || "");
          if (!name?.trim()) return;
          active.name = name.trim().slice(0, 80);
          lvTouch();
        }, "تعديل اسم الرسالة الحالية"),
        button("🗑 حذف", () => {
          if (select.value === "default") {
            toast("لا يمكن حذف الرسالة الافتراضية.", "warn");
            return;
          }
          if (!window.confirm("حذف الرسالة المحفوظة؟")) return;
          cfg.messages = cfg.messages.filter((item) => String(item.id) !== String(select.value));
          cfg.activeMessageId = cfg.messages[0]?.id || "default";
          lvSyncActiveMessage(key);
          lvTouch();
        }, "حذف الرسالة الحالية"),
        button("↩ الافتراضي", () => {
          const defaultText = LV_DEFAULT_MESSAGE_TEXTS[key];
          let active = cfg.messages.find((item) => String(item.id) === "default");
          if (!active) {
            active = { id: "default", name: "الافتراضي", template: defaultText };
            cfg.messages.unshift(active);
          }
          active.template = defaultText;
          cfg.activeMessageId = "default";
          lvSyncActiveMessage(key);
          lvTouch();
        }, "استعادة الرسالة الافتراضية"),
      ),
    );
  };
  function lvTabMessages() {
    const mk = (key, title, vars) => {
      const primePath = key === "levelup"
        ? ["prime", "levelup"]
        : ["prime", "notifications", key];
      const advanced = key === "levelup"
        ? null
        : el("div", { class: "leveling-stack" },
            lvSwitch([...primePath, "sendAsEmbed"], "إرسال كـ Embed"),
            lvSwitch([...primePath, "mentionUser"], "منشن العضو"),
            lvSelect([...primePath, "mentionRole"], "منشن رتبة إضافية", lvRoleOpts("بدون رتبة")),
            lvGrid(
              lvText([...primePath, "embedTitle"], "عنوان الإمبد"),
              lvText([...primePath, "embedColor"], "لون الإمبد", { type: "color" }),
            ),
            lvArea([...primePath, "embedDescription"], "وصف الإمبد", "يمكن استخدام {message} وباقي متغيرات AIGES"),
            lvGrid(
              lvText([...primePath, "embedFooter"], "تذييل الإمبد"),
              lvText([...primePath, "embedImage"], "رابط صورة الإمبد", { dir: "ltr", placeholder: "https://..." }),
            ),
            lvSwitch([...primePath, "timestamp"], "إضافة توقيت"),
          );
      return lvCard(
        title,
        `يدعم: ${vars}`,
        el("div", { class: "leveling-message-toolbar" },
          lvSwitch(["messages", key, "on"], "تفعيل الإشعار", "يتزامن مع إعداد AIGES الفعلي", (value) => lvMessageSet(key, "on", value)),
        ),
        lvMessageManager(key),
        lvSelect(["messages", key, "channel"], "القناة", lvChanOpts("القناة الحالية / غير محددة"),
          state.meta?.channels?.length ? "" : "غير متاح: قائمة القنوات لم تصل.", () => lvMessageSet(key, "channel", lvGet(["messages", key, "channel"]))),
        lvArea(["messages", key, "tpl"], "القالب", "الحد الأقصى 500 حرف", (value) => lvMessageSet(key, "tpl", value)),
        el("div", { class: "leveling-template-vars" }, ...LV_TEMPLATE_VARS.map((token) =>
          el("button", { type: "button", class: "leveling-chip", text: token, title: "نسخ المتغير",
            onClick: async () => {
              await navigator.clipboard?.writeText(token);
              toast(`تم نسخ ${token}`, "info", 1600);
            } }))),
        advanced,
        el("div", { class: "leveling-msg-preview", "data-msg-key": key }),
      );
    };
    return el(
      "div",
      { class: "leveling-stack" },
      lvDemoTag("الإعدادات هنا تُكتب إلى AIGES runtime وتبقى متوافقة مع الحقول القديمة"),
      mk("levelup", "إشعار رفع المستوى", "{user} {mention} {level} {old_level} {xp} {server}"),
      mk("milestone", "إشعار الإنجاز", "{user} {level} {xp} {progress}"),
      mk("overtake", "إشعار التجاوز", "{passer} {passed} {rank} {user}"),
      mk("role_promotion", "إشعار ترقية الرتبة", "{mention} {role} {level} {old_level}"),
    );
  }
  function lvTabPrime() {
    const periodicPanel = (period, title, defaults) => {
      const key = ["prime", "periodic", period];
      return lvCard(title, "إعداد مستقل؛ المدة تحسب من سجل XP الجديد فقط ولا تصفّر XP الدائم.",
        lvSwitch([...key, "enabled"], "تفعيل النشر الدوري"),
        lvGrid(
          lvSelect([...key, "channel"], "قناة النشر", lvChanOpts("اختر قناة")),
          lvSelect([...key, "rewardRole"], "رتبة الفائزين", lvRoleOpts("بدون مكافأة")),
          lvSelect([...key, "mode"], "مصدر XP للفترة", [["both", "النص + الصوت"], ["text", "النص فقط"], ["voice", "الصوت فقط"]]),
          lvText([...key, "time"], "وقت النشر", { type: "time" }),
          lvText([...key, "timezone"], "المنطقة الزمنية", { dir: "ltr", placeholder: "UTC" }),
          lvNum([...key, "winners"], "عدد الفائزين", 1, 20),
        ),
        period === "weekly" ? lvNum([...key, "weekday"], "يوم النشر (0 الاثنين، 6 الأحد)", 0, 6) : null,
        period === "monthly" ? lvNum([...key, "dayOfMonth"], "يوم النشر الشهري", 1, 28) : null,
        lvArea([...key, "message"], "رسالة الفائزين", "متغيرات: {user} {mention} {username} {xp} {rank} {period}"),
        lvSwitch([...key, "embed"], "إرسال كـ Embed"),
        lvGrid(
          lvText([...key, "embedTitle"], "عنوان الإمبد"),
          lvText([...key, "embedColor"], "لون الإمبد", { type: "color" }),
        ),
        lvArea([...key, "embedDescription"], "وصف الإمبد", "يمكن استخدام {message}"),
        lvGrid(
          lvSwitch([...key, "mentionWinners"], "منشن الفائزين"),
          lvSwitch([...key, "showXp"], "عرض XP المكتسب"),
          lvSwitch([...key, "showRank"], "عرض المركز"),
        ),
        el("div", { class: "leveling-prime-preview", "data-preview": `periodic-${period}` }),
      );
    };
    const p = ["prime"];
    return el("div", { class: "leveling-stack" },
      lvCard("إعدادات /rank", "الافتراضي صورة PNG واحدة فقط. إعدادات الرتبة اليدوية مستقلة عن إشعار الارتقاء.",
        lvSwitch([...p, "rank", "enabled"], "تفعيل أمر الرتبة"),
        lvPicker([...p, "rank", "channels"], "تقييد القنوات (فارغ = كل القنوات)", "channel"),
        lvSwitch([...p, "rank", "imageOnly"], "صورة فقط (تتجاوز النص والإمبد)"),
        lvSwitch([...p, "rank", "showCard"], "عرض بطاقة AIGES"),
        lvSelect([...p, "rank", "cardFormat"], "صيغة البطاقة", [["png", "صورة PNG ثابتة · أسرع"], ["gif", "GIF متحرك · حجم محسّن"]]),
        lvSwitch([...p, "rank", "showCustomMessage"], "عرض رسالة مخصصة"),
        lvArea([...p, "rank", "customMessage"], "الرسالة المخصصة", "متغيرات: {user} {username} {mention} {level} {xp} {required_xp} {progress} {rank} {total_members} {messages} {voice_time} {streak} {server}"),
        lvSwitch([...p, "rank", "sendEmbed"], "إرسال الرسالة داخل Embed"),
      ),
      lvCard("إشعار الارتقاء", "لا يتأثر هذا القسم بطريقة إرسال /rank.",
        lvSwitch([...p, "levelup", "sendNotification"], "إرسال إشعار الارتقاء"),
        lvSwitch([...p, "levelup", "sendAsEmbed"], "إرسال كـ Embed"),
        lvSwitch([...p, "levelup", "showRankCard"], "إرفاق بطاقة الرتبة"),
        lvSwitch([...p, "levelup", "mentionUser"], "منشن العضو"),
        lvSelect([...p, "levelup", "mentionRole"], "منشن رتبة إضافية", lvRoleOpts("بدون رتبة")),
        lvText([...p, "levelup", "embedTitle"], "عنوان الإمبد"),
        lvGrid(
          lvText([...p, "levelup", "embedColor"], "لون الإمبد", { type: "color" }),
          lvText([...p, "levelup", "embedFooter"], "تذييل الإمبد"),
        ),
        lvGrid(
          lvText([...p, "levelup", "embedThumbnail"], "رابط الصورة المصغرة", { dir: "ltr" }),
          lvText([...p, "levelup", "embedImage"], "رابط صورة الإمبد", { dir: "ltr" }),
        ),
        lvSwitch([...p, "levelup", "timestamp"], "إضافة توقيت"),
        el("div", { class: "leveling-prime-preview", "data-preview": "levelup" }),
      ),
      lvCard("إعدادات /top", "قائمة واحدة للنص والصوت والفترات، دون تعديل رصيد XP الدائم.",
        lvSwitch([...p, "top", "enabled"], "تفعيل /top"),
        lvGrid(
          lvSelect([...p, "top", "defaultMode"], "النمط الافتراضي", [["text", "نص"], ["voice", "صوت"]]),
          lvNum([...p, "top", "count"], "عدد النتائج (1–20)", 1, 20),
          lvText([...p, "top", "embedTitle"], "عنوان الترتيب"),
          lvText([...p, "top", "embedColor"], "لون الترتيب", { type: "color" }),
        ),
        lvArea([...p, "top", "embedMessage"], "رسالة الترتيب"),
        lvSwitch([...p, "top", "showAvatar"], "عرض صور الأعضاء"),
        lvSwitch([...p, "top", "showProgress"], "عرض شريط التقدم"),
        lvSwitch([...p, "top", "embed"], "إرسال كـ Embed"),
        el("div", { class: "leveling-prime-preview", "data-preview": "top" }),
      ),
      periodicPanel("daily", "TOP اليومي", {}),
      periodicPanel("weekly", "TOP الأسبوعي", {}),
      periodicPanel("monthly", "TOP الشهري", {}),
      el("p", { class: "leveling-unavail", text: "تُحفظ الإعدادات كوحدة واحدة عبر REST API، وتُطبق مباشرة بعد الحفظ." }),
    );
  }
  function lvTabStreak() {
    const streak = () => lvGet(["streak"]);
    const set = (path, value) => {
      const target = path.slice(0, -1).reduce((o, key) => o[key], streak());
      target[path[path.length - 1]] = value;
      lvTouch();
    };
    const field = (label, control, hint = "") => {
      const id = control.id || lvId();
      control.id = id;
      return el("div", { class: "leveling-field streak-field" },
        el("label", { for: id, text: label }), control,
        hint ? el("small", { text: hint }) : null);
    };
    const textInput = (label, path, attrs = {}, hint = "") => {
      const input = el("input", { type: "text", dir: "auto", ...attrs });
      input.value = path.reduce((o, key) => o?.[key], streak()) ?? "";
      input.addEventListener("input", () => set(path, input.value));
      return field(label, input, hint);
    };
    const numberInput = (label, path, min, max, hint = "") => {
      const input = el("input", { type: "number", min, max, step: "1", inputmode: "numeric" });
      const value = path.reduce((o, key) => o?.[key], streak());
      input.value = value ?? "";
      input.addEventListener("input", () => set(path, input.value === "" ? "" : Number(input.value)));
      return field(label, input, hint || `من ${min} إلى ${max}`);
    };
    const area = (label, path, hint = "") => {
      const input = el("textarea", { rows: 3, maxlength: 500, dir: "auto" });
      input.value = path.reduce((o, key) => o?.[key], streak()) ?? "";
      input.addEventListener("input", () => {
        const value = input.value;
        const target = path.slice(0, -1).reduce((o, key) => o[key], streak());
        target[path[path.length - 1]] = value;
        const preview = input.closest(".streak-message")?.querySelector(".streak-preview-copy");
        if (preview) preview.textContent = previewTemplate(value) || "لا يوجد نص للمعاينة.";
        lvTouch();
      });
      return field(label, input, hint);
    };
    const select = (label, path, options, hint = "") => {
      const input = el("select", {});
      options.forEach(([value, title]) => input.append(el("option", { value, text: title })));
      input.value = path.reduce((o, key) => o?.[key], streak()) ?? "";
      input.addEventListener("change", () => set(path, input.value));
      return field(label, input, hint);
    };
    const toggle = (label, path, hint = "") => {
      const id = lvId();
      const button = el("button", {
        class: "leveling-switch", type: "button", role: "switch",
        "aria-checked": String(Boolean(path.reduce((o, key) => o?.[key], streak()))),
        "aria-label": label,
      }, el("i"));
      button.addEventListener("click", () => {
        const value = !Boolean(path.reduce((o, key) => o?.[key], streak()));
        set(path, value);
        button.setAttribute("aria-checked", String(value));
      });
      return el("div", { class: "leveling-row streak-toggle-row" },
        el("span", { class: "leveling-row-copy" }, el("b", { id: `${id}-label`, text: label }), hint ? el("small", { text: hint }) : null),
        button);
    };
    const previewValues = {
      user: "عضو تجريبي", username: "عضو تجريبي", mention: "@عضو",
      streak: "7", current_streak: "7", best: "12", best_streak: "12",
      stage: "spark", stage_name: "شرارة", next_stage: "جمر",
      remaining: "2", progress: "71%", time_remaining: "12س 30د",
      server: "AIGES", server_rank: "8", global_rank: "120", threshold: "30",
    };
    const previewTemplate = (value) => String(value || "").replace(
      /\{(\w+)\}/g,
      (token, key) => (key in previewValues ? previewValues[key] : token),
    );
    const preview = (value) => el("div", { class: "streak-preview", role: "note" },
      el("span", { class: "streak-preview-label", text: "معاينة محلية · لا تُرسل إلى Discord" }),
      el("p", { class: "streak-preview-copy", text: previewTemplate(value) || "لا يوجد نص للمعاينة." }));
    const messageCard = (key, title, hint, toggleLabel = "تفعيل هذه الرسالة") => {
      const msg = streak().messages[key];
      return lvCard(title, hint,
        el("div", { class: "streak-message" },
          toggle(toggleLabel, ["messages", key, "enabled"]),
          area("نص الرسالة", ["messages", key, "message"], "تُعرض المعاينة محلياً فقط."),
          preview(msg.message)));
    };
    const archivedMessageCard = (key, title) => {
      const item = streak().messages[key] || {};
      return el("div", { class: "streak-archive-row", "data-testid": `streak-archived-message-${key}` },
        el("div", {},
          el("strong", { text: title }),
          el("p", { text: item.message || "لا يوجد قالب محفوظ." })),
        el("span", { class: "streak-archive-state", text: "محفوظ · لا يُرسل في التدفق الحالي" }));
    };
    const deliveryItem = (label, value, detail, testId) => el("div", {
      class: "streak-policy",
      "data-testid": testId,
    },
    el("span", { text: label }),
    el("strong", { text: value }),
    el("small", { text: detail }));
    const stageRows = el("div", { class: "streak-rows" });
    const renderStages = () => {
      const rows = Array.isArray(streak().stages) ? streak().stages : [];
      stageRows.replaceChildren(...(rows.length ? rows.map((stage, index) => {
        const basePath = ["stages", index];
        const card = el("article", { class: "streak-entity" });
        const title = el("h4", { text: stage.name || `مرحلة ${index + 1}` });
        const remove = el("button", { type: "button", class: "leveling-btn ghost streak-remove", text: "إزالة المرحلة", onClick: () => {
          streak().stages.splice(index, 1); lvTouch(); renderStages();
        } });
        const makeText = (label, key, attrs = {}) => textInput(label, [...basePath, key], attrs);
        const makeNumber = (label, key, min, max) => numberInput(label, [...basePath, key], min, max);
        const nullableText = (label, key, attrs = {}) => {
          const input = el("input", { type: "text", dir: "auto", ...attrs });
          input.value = stage[key] ?? "";
          input.addEventListener("input", () => set([...basePath, key], input.value || null));
          return field(label, input);
        };
        const color = el("input", { type: "color", value: /^#[0-9a-f]{6}$/i.test(stage.color || "") ? stage.color : "#5865f2", "aria-label": "لون المرحلة" });
        color.addEventListener("input", () => set([...basePath, "color"], color.value));
         const particleChoices = [["none", "بدون"], ["sparks", "شرارات"], ["shine", "لمعان"], ["embers", "جمر"], ["snow", "ثلج"], ["petals", "بتلات"], ["neon", "نيون"]];
        const particleSelect = select("تأثير الجزيئات", [...basePath, "particle"], particleChoices);
        const header = el("div", { class: "streak-entity-head" },
          el("div", {}, title, el("small", { text: `المعرّف الثابت: ${stage.stage_key}` })),
          toggle("تفعيل المرحلة", [...basePath, "enabled"]),
          remove);
        card.append(header,
          lvGrid(makeNumber("عتبة السلسلة", "threshold", 1, 2147483647), makeText("اسم المرحلة", "name", { maxlength: 80 })),
          lvGrid(makeText("الوصف", "description", { maxlength: 400 }), makeNumber("قوة التوهج", "glow", 0, 100)),
          lvGrid(field("اللون", color), particleSelect),
           lvGrid(makeText("التفاعل", "reaction", { maxlength: 100 }), nullableText("رابط الصورة", "image", { dir: "ltr", maxlength: 4096, placeholder: "https://" })),
           stage.message ? el("p", { class: "streak-archive-state", text: "قالب رسالة المرحلة محفوظ للتوافق، لكن لا يُرسل مع بطاقة PNG." }) : null);
        return card;
      }) : [el("p", { class: "leveling-empty", text: "لا توجد مراحل محفوظة حالياً. أضف مرحلة عند الحاجة." })]));
    };
    const milestoneRows = el("div", { class: "streak-rows" });
    const renderMilestones = () => {
      const rows = Array.isArray(streak().milestones) ? streak().milestones : [];
      milestoneRows.replaceChildren(...(rows.length ? rows.map((milestone, index) => {
        const savedState = milestone.enabled ? "مفعّل سابقاً" : "معطّل سابقاً";
        return el("div", {
          class: "streak-archive-row",
          "data-testid": `streak-archived-milestone-${index}`,
        },
        el("div", {},
          el("strong", { text: `إنجاز عند ${milestone.threshold} يوم` }),
          el("p", { text: `الحالة المحفوظة: ${savedState}` })),
        el("span", { class: "streak-archive-state", text: "محفوظ · لا ينتج عنه إشعار في التدفق الحالي" }));
      }) : [el("p", { class: "leveling-empty", text: "لا توجد إنجازات محفوظة." })]));
    };
    const channelOpts = lvChanOpts("بدون قناة محددة");
    const main = lvCard("إعدادات السلسلة", "تحكم في قناة التسجيل وحدود نقاط مكافأة الستريك ضمن إعدادات هذا السيرفر.",
      lvGrid(select("قناة تسجيل السلسلة", ["channel"], channelOpts, "يُحتسب النشاط هنا، وتُرسل ردود التكرار في القناة نفسها."),
         numberInput("نقاط النشاط اليومية", ["dailyXp"], 0, 100000),
         numberInput("الحد الأعلى للسلسلة", ["maxCap"], 0, 10000000)),
      lvGrid(
        el("div", { class: "streak-policy" }, el("span", { text: "المنطقة الزمنية" }), el("strong", { dir: "ltr", text: streak().timezone || "Asia/Riyadh" }), el("small", { text: "سياسة منصة ثابتة · للعرض فقط" })),
        el("div", { class: "streak-policy" }, el("span", { text: "وقت إعادة الضبط" }), el("strong", { dir: "ltr", text: streak().resetTime || "00:00" }), el("small", { text: "سياسة منصة ثابتة · للعرض فقط" })),
      ),
      textInput("تفاعل النجاح", ["successReaction"], { maxlength: 100, placeholder: "رمز التفاعل" }, "اسم أو رمز التفاعل المعتمد في بيانات السيرفر."));
    const delivery = lvCard("سلوك الإرسال الحالي", "يعرض هذا الملخص السلوك المنفّذ فعلياً بواسطة البوت.",
      el("div", { class: "streak-delivery-grid" },
        deliveryItem("التسجيل الناجح", "تفاعل ثم بطاقة PNG", "لا تُرسل رسالة نصية أو Embed؛ البطاقة مستقلة.", "streak-success-delivery"),
        deliveryItem("تكرار اليوم", "رد مع وقت إعادة الضبط", "يُحذف الرد والرسالة المكررة بعد 10 ثوانٍ.", "streak-duplicate-delivery"),
        deliveryItem("التذكير اليومي", "رسالة خاصة اختيارية", "يصل فقط لمن فعّل التذكير، وفق الوقت والقالب أدناه.", "streak-reminder-delivery")));
    const messages = lvCard("رسائل السلسلة", "يمكن تخصيص رد التكرار وتذكير المستخدمين الذين اختاروا الاشتراك. المعاينة محلية ولا ترسل إلى Discord.",
      el("div", { class: "streak-message-grid" },
        messageCard("duplicate", "نشاط مكرر", "الرد إلزامي؛ عند إيقاف القالب المخصص يستخدم البوت الرد القياسي مع العدّاد.", "استخدام القالب المخصص"),
        lvCard("تذكير النشاط", "رسالة خاصة يومية للمستخدمين الذين فعّلوا التذكير؛ التوقيت وفق المنطقة الزمنية الثابتة.",
          el("div", { class: "streak-message" },
            toggle("تفعيل التذكير", ["messages", "reminder", "enabled"]),
            lvGrid(textInput("وقت التذكير", ["messages", "reminder", "time"], { type: "time", dir: "ltr" }),
              area("نص التذكير", ["messages", "reminder", "message"])),
            preview(streak().messages.reminder.message))),
      ));
    const archivedMessages = lvCard("قوالب محفوظة للتوافق", "هذه القوالب تبقى محفوظة عند حفظ الإعدادات، لكنها لا تُرسل في مسار النشاط الذي يرسل بطاقة PNG فقط.",
      el("div", { class: "streak-archive-list" },
        archivedMessageCard("success", "قالب التسجيل الناجح"),
        archivedMessageCard("stageUp", "قالب الانتقال بين المراحل"),
        archivedMessageCard("milestone", "قالب الإنجاز")));
    const stages = lvCard("مراحل السلسلة", "تظهر هذه المراحل على بطاقة PNG. رسائل المراحل القديمة تبقى محفوظة ولا تُرسل.",
      el("div", { class: "streak-list-head" },
        el("span", { class: "streak-count", text: `${streak().stages.length} مرحلة` }),
        el("button", { type: "button", class: "leveling-btn", text: "إضافة مرحلة", onClick: () => {
          const used = new Set(streak().stages.map((item) => String(item.stage_key)));
          let key = `stage-${Date.now().toString(36)}`;
          while (used.has(key)) key += "-1";
          streak().stages.push({ stage_key: key, threshold: "", name: "", message: null, image: null, color: "#5865f2", reaction: null, description: "", glow: 0, particle: "none", enabled: true });
          lvTouch(); lvRender();
        } }), ),
      stageRows);
    const milestones = lvCard("إنجازات محفوظة", "تُعرض للرجوع إليها فقط؛ لا تُرسل إشعارات إنجاز في تدفق البطاقة الحالي.",
      el("div", { class: "streak-list-head" },
        el("span", { class: "streak-count", text: `${streak().milestones.length} إنجاز محفوظ` })),
      milestoneRows);
    renderStages(); renderMilestones();
    return el("div", { class: "leveling-stack streak-panel", dir: "rtl" },
      el("div", { class: "streak-intro" },
        el("span", { class: "leveling-kicker", text: "AIGES / STREAK CONTROL" }),
        el("h2", { text: "سلسلة النشاط" }),
        el("p", { text: "تُحفظ إعدادات القناة والتفاعل والبطاقة وقوالب التكرار والتذكير ضمن المسودة المشتركة حتى تستخدم حفظ إعدادات السيرفر." })),
      delivery, main, messages, archivedMessages, stages, milestones);
  }
  const lvMin = (m) => `${lvFmt(Math.floor(m / 60))} س ${lvFmt(Math.floor(m % 60))} د`;
  function lvTabData() {
    const s = lvState(), analytics = s.analytics, totals = analytics?.totals || {};
    const board = s.leaderboard, mode = s.dataMode;
    const voice = mode === "voice";
    const rows = (board?.rows || []).map((row) => el("tr", {},
      el("td", { text: lvFmt(row.rank) }),
      el("th", { scope: "row", text: row.name || `عضو ${String(row.user_id).slice(-4)}` }),
      el("td", { text: lvFmt(row.level) }),
      el("td", { text: lvFmt(row.xp) }),
      el("td", { text: voice ? lvSeconds(row.activity_total) : lvFmt(row.activity_total) }),
    ));
    const tableHead = ["#", "العضو", "المستوى", voice ? "نقاط الصوت" : "نقاط الرسائل", voice ? "وقت الصوت" : "الرسائل"];
    const modeSelect = el("select", { "aria-label": "ترتيب المتصدرين" },
      el("option", { value: "text", text: "ترتيب الرسائل" }),
      el("option", { value: "voice", text: "ترتيب الصوت" }));
    modeSelect.value = mode;
    modeSelect.addEventListener("change", () => lvLoadBoard(modeSelect.value, 0, false));
    const summary = analytics ? lvGrid(
      el("div", { class: "leveling-stat" }, el("small", { text: "الأعضاء المشاركون" }), el("b", { text: lvFmt(Number(totals.participants) || 0) })),
      el("div", { class: "leveling-stat" }, el("small", { text: "إجمالي نقاط الرسائل" }), el("b", { text: lvFmt(Number(totals.text_xp) || 0) })),
      el("div", { class: "leveling-stat" }, el("small", { text: "إجمالي نقاط الصوت" }), el("b", { text: lvFmt(Number(totals.voice_xp) || 0) })),
      el("div", { class: "leveling-stat" }, el("small", { text: "الرسائل المسجلة" }), el("b", { text: lvFmt(Number(totals.total_messages) || 0) })),
      el("div", { class: "leveling-stat" }, el("small", { text: "وقت الصوت المسجل" }), el("b", { text: lvSeconds(totals.total_voice_seconds) })),
      el("div", { class: "leveling-stat" }, el("small", { text: "أعضاء نشطون خلال 7 أيام" }), el("b", { text: lvFmt(Number(totals.active_members_7d) || 0) })),
    ) : el("p", { class: "leveling-unavail", text: "تعذر تحميل إحصاءات المستويات الحقيقية." });
    const table = el("div", { class: "leveling-table-wrap", tabindex: "0", role: "region", "aria-label": "ترتيب أعضاء السيرفر الحقيقي" },
      el("table", { class: "leveling-table" },
        el("thead", {}, el("tr", {}, ...tableHead.map((h) => el("th", { scope: "col", text: h })))),
        el("tbody", {}, ...rows)));
    const pagination = board?.nextOffset != null
      ? el("button", { type: "button", class: "leveling-btn", text: "تحميل المزيد", onClick: () => lvLoadBoard(mode, board.nextOffset, true) })
      : null;
    const resetCard = lvCard("إعادة ضبط بيانات التقدم",
      "تحذف مستويات ونقاط ونشاط أعضاء هذا السيرفر وسجل نقاطهم التاريخي فقط. تبقى إعدادات المستويات ومكافآتها كما هي، ولا تتغير الرتب الموجودة في Discord. لا يمكن التراجع عن الحذف.",
      state.session?.local_development
        ? el("p", { class: "leveling-unavail", role: "status", text: "إعادة الضبط معطلة في جلسة التطوير المحلية؛ استخدم حساب مسؤول من Discord في بيئة الإنتاج." })
        : null,
      el("button", {
        type: "button",
        class: "leveling-btn danger",
        text: "إعادة ضبط التقدم والسجل",
        disabled: Boolean(state.session?.local_development),
        onClick: async (event) => {
          if (!window.confirm(
            "تحذير: سيُحذف تقدم الرسائل والصوت، المستويات، النشاط، وسجل نقاط هذا السيرفر فقط. ستبقى الإعدادات ومكافآت الرتب محفوظة، ولن تتغير الرتب الممنوحة حالياً. لا يمكن التراجع. هل تريد المتابعة؟"
          )) return;
          const button = event.currentTarget;
          button.disabled = true;
          try {
            const response = await writeApi(
              `api/guild/${s.gid}/leveling/reset-progress`,
              { confirmation: "RESET_LEVEL_PROGRESS" },
            );
            const data = await response.json().catch(() => ({}));
            if (!response.ok || !data.ok) {
              const message = data.error === "level_admin_required"
                ? "إعادة الضبط متاحة لمالك السيرفر أو المسؤولين فقط."
                : data.error === "production_session_required"
                  ? "إعادة الضبط غير متاحة في جلسة التطوير المحلية."
                  : "تعذر إعادة ضبط تقدم المستويات.";
              toast(message, "error");
              return;
            }
            const analyticsResponse = await api(
              `api/guild/${s.gid}/leveling/analytics`,
            );
            s.analytics = await readJson(analyticsResponse, null);
            s.analyticsError = !analyticsResponse.ok;
            await lvLoadBoard(s.dataMode, 0, false);
            toast(
              `تمت إعادة ضبط التقدم. أُعيد ضبط ${lvFmt(data.members_reset || 0)} سجل عضو.`,
              "success",
              6000,
            );
          } catch (error) {
            if (error.message !== "unauth") toast("تعذر الاتصال بخادم إعدادات المستويات.", "error");
          } finally {
            button.disabled = Boolean(state.session?.local_development);
          }
        },
      }));
    return el("div", { class: "leveling-stack" },
      resetCard,
      lvCard("ترتيب الأعضاء الحقيقي", "مصدره سجلات نقاط السيرفر. الصفحات تستخدم ترتيباً مفهرساً للنص أو الصوت.", modeSelect,
        s.leaderboardError ? el("p", { class: "leveling-unavail", text: "تعذر تحميل ترتيب الأعضاء." }) : null,
        table, pagination),
      lvCard("ملخص النشاط الحقيقي", "إجماليات مباشرة من SQLite؛ نشاط آخر 7 أيام هو عدد الأعضاء ذوي آخر رسالة حديثة.", summary),
      lvCard("توزيع مستويات الرسائل", "أعلى 20 مستوى موجوداً في السجلات المحفوظة", lvDist(analytics?.distribution || [])),
      lvCard("السجل التاريخي", "لا يحتفظ النظام الحالي بتاريخ يومي أو بسجل أحداث مستوى قابل للرسم.",
        el("p", { class: "leveling-unavail", text: "الرسم اليومي والأحداث الأخيرة غير متاحين من قاعدة البيانات الحالية؛ لم تُنشأ بيانات تقديرية." })));
  }
  function lvValidate() {
    const d = lvState().draft, e = [];
    const int = (v, a, b) => typeof v === "number" && Number.isInteger(v) && v >= a && v <= b;
    const fin = (v, a, b) => typeof v === "number" && Number.isFinite(v) && v >= a && v <= b;
    if (!fin(d.points.xpMultiplier, 0, 10)) e.push("المضاعف العام يجب أن يكون رقماً بين 0 و10.");
    if (!int(d.points.minXp, 0, 1000) || !int(d.points.maxXp, 0, 1000)) e.push("نقاط الرسائل يجب أن تكون أعداداً صحيحة بين 0 و1000.");
    else if (d.points.minXp > d.points.maxXp) e.push("أقل نقاط للرسالة أكبر من الأعلى.");
    if (d.points.allowedChannels.some((c) => d.points.bl.channels.includes(c))) e.push("قناة موجودة في المسموحة وفي القائمة السوداء معاً.");
    if (!int(d.points.cooldown, 0, 3600)) e.push("فترة التهدئة بين 0 و3600 ثانية.");
    [...d.points.roleMult, ...d.points.chanMult].forEach((m) => { if (!m.id || !fin(m.mult, 0, 10)) e.push("كل مضاعف يحتاج عنصراً ومضاعفاً رقمياً بين 0 و10."); });
    d.points.boosts.forEach((b) => { if (!String(b.label).trim() || !fin(b.mult, 1, 10) || !int(b.hours, 1, 168)) e.push("التعزيز يحتاج اسماً ومضاعفاً 1-10 ومدة 1-168 ساعة."); });
    if (!int(d.voice.xpPerMin, 0, 500) || !int(d.voice.minMembers, 1, 99) || !int(d.voice.dimThreshold, 0, 1440) || !int(d.voice.dimRate, 0, 100)) e.push("قيم الصوت خارج النطاق المسموح.");
    const roles = state.meta?.roles || [];
    const seen = new Set();
    d.rewards.list.forEach((r) => {
      if (!int(r.level, 1, 1000)) e.push("مستوى المكافأة بين 1 و1000.");
      if (r.type !== "text" && r.type !== "voice") e.push("نوع المكافأة يجب أن يكون نصي أو صوتي.");
      if (!r.role || !lvAssignable(roles.find((x) => String(x.id) === r.role))) e.push("كل مكافأة تحتاج رتبة معروفة وقابلة للإسناد.");
      const k = `${r.level}:${r.type}`;
      if (seen.has(k)) e.push("لا يمكن تكرار المستوى والنوع نفسهما."); seen.add(k);
    });
    if (!/^#[0-9a-f]{6}$/i.test(d.card.color)) e.push("لون البطاقة غير صالح.");
    if (!LV_LAYOUTS[d.card.layout]) e.push("قالب بطاقة المستوى غير صالح.");
    if (!Number.isInteger(d.card.glowStrength) || d.card.glowStrength < 0 || d.card.glowStrength > 100) e.push("قوة التوهج يجب أن تكون عدداً صحيحاً من 0 إلى 100.");
    if (!Number.isInteger(d.card.particleDensity) || d.card.particleDensity < 0 || d.card.particleDensity > 100) e.push("كثافة الجزيئات يجب أن تكون عدداً صحيحاً من 0 إلى 100.");
    if (!Number.isInteger(d.card.bgOverlay) || d.card.bgOverlay < 0 || d.card.bgOverlay > 85) e.push("تعتيم الخلفية يجب أن يكون عدداً صحيحاً من 0 إلى 85.");
    if (!Number.isInteger(d.card.bgBlur) || d.card.bgBlur < 0 || d.card.bgBlur > 18) e.push("تمويه الخلفية يجب أن يكون عدداً صحيحاً من 0 إلى 18.");
    if (!Number.isInteger(d.card.animationIntensity) || d.card.animationIntensity < 0 || d.card.animationIntensity > 100) e.push("شدة الحركة يجب أن تكون عدداً صحيحاً من 0 إلى 100.");
    if (d.card.particleColor !== "accent" && !/^#[0-9a-f]{6}$/i.test(String(d.card.particleColor))) e.push("لون الجزيئات يجب أن يكون لون التمييز أو قيمة RGB سداسية.");
    if (!["gradient", "solid", "segmented", "neon"].includes(d.card.barStyle)) e.push("أسلوب شريط التقدم غير صالح.");
    if (!["auto", "none", "bronze", "silver", "gold", "diamond"].includes(d.card.frame)) e.push("إطار الرتبة غير صالح.");
    if (!["beam", "aurora", "burst"].includes(d.card.animationStyle)) e.push("نمط الحركة غير صالح.");
    if (d.public.slug && !PUBLIC_SLUG_RE.test(d.public.slug)) e.push("أدخل معرّف رابط من 3 إلى 40 حرفاً: أحرف إنجليزية صغيرة وأرقام وشرطة مفردة بين الكلمات.");
    if (d.public.enabled && !d.public.slug) e.push("أدخل معرّف الرابط قبل إتاحة اللوحة للعامة.");
    if (!lvBgOk(String(d.card.bg).trim())) e.push("رابط الخلفية يجب أن يبدأ بـ https://.");
    const allowed = new Set(LV_TEMPLATE_VARS.map((token) => token.slice(1, -1)));
    Object.entries(d.messages).forEach(([k, m]) => {
      if (!String(m.tpl).trim() || m.tpl.length > 500) e.push("قوالب الرسائل مطلوبة وبحد أقصى 500 حرف.");
      (String(m.tpl).match(/\{[^{}]*\}/g) || []).forEach((t) => { if (!allowed.has(t.slice(1, -1))) e.push(`متغير غير مدعوم ${t} في قالب ${k}.`); });
    });
    if (d.streak) {
      const streakInt = (value, min, max) => typeof value === "number" && Number.isInteger(value) && value >= min && value <= max;
      const validStreakTemplate = (value, key, label) => {
        const text = String(value ?? "");
        if (!text.trim() || text.length > 500) {
          e.push(`قالب ${label} مطلوب وبحد أقصى 500 حرف.`);
          return;
        }
        if ((text.match(/{/g) || []).length !== (text.match(/}/g) || []).length) {
          e.push(`الأقواس في قالب ${label} غير مكتملة.`);
        }
        const allowed = LV_STREAK_TEMPLATE_VARS[key] || new Set();
        (text.match(/\{[^{}]*\}/g) || []).forEach((token) => {
          if (!allowed.has(token.slice(1, -1))) e.push(`متغير غير مدعوم ${token} في قالب ${label}.`);
        });
      };
      if (!streakInt(d.streak.dailyXp, 0, 100000) || !streakInt(d.streak.maxCap, 0, 10000000)) e.push("إعدادات نقاط السلسلة يجب أن تكون أعداداً صحيحة ضمن النطاق المحدد.");
      if (d.streak.timezone !== "Asia/Riyadh" || d.streak.resetTime !== "00:00") e.push("المنطقة الزمنية ووقت إعادة الضبط ثابتان على توقيت الرياض ومنتصف الليل.");
      if (typeof d.streak.successReaction !== "string" || d.streak.successReaction.length > 100) e.push("تفاعل نجاح السلسلة مطلوب وبحد أقصى 100 حرف.");
      const stageKeys = new Set(), stageThresholds = new Set();
      (Array.isArray(d.streak.stages) ? d.streak.stages : []).forEach((stage) => {
        const label = stage.name || stage.stage_key;
        const key = String(stage.stage_key || "");
        if (!/^[a-z0-9][a-z0-9_-]{0,47}$/.test(key) || stageKeys.has(key)) e.push(`معرّف المرحلة ${label} غير صالح أو مكرر.`);
        stageKeys.add(key);
        if (!streakInt(stage.threshold, 1, 2147483647) || stageThresholds.has(stage.threshold)) e.push(`أدخل عتبة صحيحة وغير مكررة للمرحلة ${label}.`);
        stageThresholds.add(stage.threshold);
        if (!String(stage.name || "").trim() || stage.name.length > 80) e.push(`اسم المرحلة ${label} مطلوب وبحد أقصى 80 حرفاً.`);
        if (!streakInt(stage.glow, 0, 100) || !/^#[0-9a-f]{6}$/i.test(String(stage.color || ""))) e.push(`راجع قوة التوهج واللون للمرحلة ${label}.`);
        if (!Object.hasOwn(LV_PARTS, stage.particle)) e.push(`تأثير الجزيئات للمرحلة ${label} غير صالح.`);
        if (String(stage.description || "").length > 400 || String(stage.reaction || "").length > 100) e.push(`الوصف أو التفاعل في المرحلة ${label} أطول من المسموح.`);
        if (stage.image && !/^https:\/\//i.test(stage.image)) e.push(`رابط صورة المرحلة ${label} يجب أن يبدأ بـ https://.`);
        if (stage.message) validStreakTemplate(stage.message, "stageUp", `المرحلة ${label}`);
      });
      const milestoneThresholds = new Set();
      (Array.isArray(d.streak.milestones) ? d.streak.milestones : []).forEach((milestone, index) => {
        if (!streakInt(milestone.threshold, 1, 2147483647) || milestoneThresholds.has(milestone.threshold)) e.push(`أدخل عتبة صحيحة وغير مكررة للإنجاز ${index + 1} قبل الحفظ.`);
        milestoneThresholds.add(milestone.threshold);
        if (String(milestone.reaction || "").length > 100) e.push(`تفاعل الإنجاز ${index + 1} أطول من المسموح.`);
        if (milestone.image && !/^https:\/\//i.test(milestone.image)) e.push(`رابط صورة الإنجاز ${index + 1} يجب أن يبدأ بـ https://.`);
        if (milestone.message) validStreakTemplate(milestone.message, "milestone", `الإنجاز ${index + 1}`);
      });
      Object.entries(d.streak.messages || {}).forEach(([key, item]) => {
        if (!LV_STREAK_TEMPLATE_VARS[key]) return;
        validStreakTemplate(item?.message, key, key);
      });
      const reminderTime = String(d.streak.messages?.reminder?.time || "");
      if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(reminderTime)) e.push("وقت تذكير السلسلة غير صالح.");
    }
    return [...new Set(e)];
  }
  function lvActions() {
    const box = el("div", { class: "leveling-errors", role: "alert" });
    const show = (errs) => box.replaceChildren(...errs.map((x) => el("p", { text: x })));
    return el("div", { class: "leveling-actions" },
      el("button", { type: "button", class: "leveling-btn gold", text: "حفظ إعدادات السيرفر", onClick: async (event) => {
        const errs = lvValidate(); show(errs);
        if (errs.length) return toast("أصلح الأخطاء قبل حفظ إعدادات السيرفر", "warn");
        const s = lvState();
        if (!s.loaded) return toast("تعذر الحفظ قبل تحميل إعدادات السيرفر", "error");
        s.draft.card.bg = String(s.draft.card.bg).trim();
        const button = event.currentTarget;
        button.disabled = true;
        try {
          const response = await writeApi(
            `api/guild/${s.gid}/leveling/settings`,
            { revision: s.revision, draft: s.draft },
          );
          const data = await readJson(response, {});
          if (response.status === 409) {
            await loadLevelingData(s.gid);
            toast("تغيّرت إعدادات المستويات على السيرفر. حُمّلت النسخة الأحدث؛ راجع تعديلاتك ثم احفظ مجدداً.", "warn", 6000);
            lvRender();
          } else if (!response.ok || !data.draft) {
            const fieldError = Object.values(data.fields || {})[0];
            const errorMessage = fieldError
              || (data.error === "invalid_json"
                ? "وصلت بيانات الحفظ ناقصة أو غير صالحة؛ أعد تحميل الصفحة ثم جرّب مجدداً."
                : data.error === "request_too_large"
                  ? "حجم إعدادات الحفظ تجاوز الحد المسموح."
                  : data.error === "leveling_unavailable"
                    ? "تعذر حفظ إعدادات المستويات في قاعدة البيانات؛ راجع سجلات الخادم."
                    : `تعذر حفظ إعدادات المستويات (HTTP ${response.status})`);
            toast(errorMessage, "error");
          } else {
            s.revision = data.revision;
            s.configured = data.configured;
            s.saved = lvSan(lvMerge(lvDefaults(), data.draft));
            s.draft = clone(s.saved);
            s.loaded = true;
            s.loadError = false;
            lvStatus();
            lvPreviews();
            drawLvCard();
            toast("تم حفظ إعدادات المستويات وتحديث النظام الفعلي.", "success");
          }
        } catch (error) {
          if (error.message !== "unauth") toast("تعذر الاتصال بخادم إعدادات المستويات.", "error");
        } finally {
          button.disabled = false;
        }
      } }),
      el("button", { type: "button", class: "leveling-btn", text: "إعادة ضبط", onClick: () => {
        const s = lvState();
        s.draft = clone(s.saved); show([]); lvRender();
        toast("أُعيدت التعديلات إلى آخر إعدادات محمّلة من السيرفر", "info");
      } }), box);
  }
  const LV_PANELS = { general: lvTabGeneral, public: lvTabPublic, points: lvTabPoints, voice: lvTabVoice, rewards: lvTabRewards, card: lvTabCard, messages: lvTabMessages, prime: lvTabPrime, streak: lvTabStreak, data: lvTabData };
  function lvRender() {
    const root = $(".leveling-view");
    if (!root) return;
    const s = lvState();
    const tabs = $(".leveling-tabs", root), panel = $(".leveling-panel", root);
    [...tabs.children].forEach((b) => { const on = b.dataset.tab === s.tab; b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1; });
    panel.setAttribute("aria-labelledby", `leveling-tab-${s.tab}`);
    panel.replaceChildren(LV_PANELS[s.tab]());
    lvStatus();
    lvPreviews();
    drawLvCard();
  }
  function levelingView() {
    const s = lvState();
    const tabs = el("div", { class: "leveling-tabs", role: "tablist", "aria-label": "أقسام المستويات" }, ...LV_TABS.map(([k, t]) => el("button", {
      type: "button", role: "tab", id: `leveling-tab-${k}`, "data-tab": k, "data-leveling-tab": k, "aria-controls": "leveling-panel", "aria-selected": "false", tabindex: "-1", text: t,
      onClick: () => { s.tab = k; sessionStorage.setItem("leveling-tab", k); lvRender(); },
      onKeydown: (ev) => {
        const i = LV_TABS.findIndex((x) => x[0] === k), dir = ev.key === "ArrowLeft" ? 1 : ev.key === "ArrowRight" ? -1 : 0;
        if (!dir && ev.key !== "Home" && ev.key !== "End") return;
        ev.preventDefault();
        const n = ev.key === "Home" ? 0 : ev.key === "End" ? LV_TABS.length - 1 : (i + dir + LV_TABS.length) % LV_TABS.length;
        s.tab = LV_TABS[n][0]; sessionStorage.setItem("leveling-tab", s.tab); lvRender(); $(`#leveling-tab-${s.tab}`)?.focus();
      },
    })));
    const root = el("div", { class: "leveling-view" },
      el("header", { class: "leveling-hero" },
        el("div", {}, el("span", { class: "leveling-kicker", text: "AIGES / LEVELS" }), el("h1", { text: "المستويات" }), el("p", { text: `إدارة المستويات لسيرفر ${state.guild?.name || ""}. باقي أقسام البوت متاحة من القائمة الجانبية.` })),
        el("span", { class: "leveling-state-pill" })),
      s.loadError
        ? el("div", { class: "leveling-notice", role: "alert" },
          "تعذر تحميل إعدادات المستويات من السيرفر. لن تُعرض بيانات تجريبية مكانها. ",
          el("button", { type: "button", class: "leveling-btn", text: "إعادة المحاولة", onClick: async () => {
            await loadLevelingData(s.gid);
            renderPage();
          } }))
        : el("div", { class: "leveling-notice", role: "note", text: "تُحمّل الإعدادات والتحليلات من بيانات السيرفر، وتحفظ التغييرات إلى قاعدة البيانات مباشرةً." }),
      tabs, el("div", { class: "leveling-panel", role: "tabpanel", id: "leveling-panel" }), lvActions());
    queueMicrotask(lvRender);
    return root;
  }
  function syncThemeEditor() {
    const theme = state.themeDraft || systemDashboardTheme();
    THEME_COLOR_FIELDS.forEach(([key]) => {
      const input = $(`#theme-color-${key}`);
      if (input && theme[key]) input.value = theme[key];
      const value = $(`[data-theme-color-value="${key}"]`);
      if (value) value.textContent = theme[key] || "";
    });
    document.querySelectorAll("[data-theme-preset]").forEach((button) => {
      const selected = button.dataset.themePreset === theme.preset;
      button.classList.toggle("is-selected", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
    document.querySelectorAll("[data-theme-button-style]").forEach((button) => {
      const selected = button.dataset.themeButtonStyle === theme.buttonStyle;
      button.classList.toggle("is-selected", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
    const save = $(".theme-save");
    if (save) {
      save.disabled = !state.themeDirty || state.themeSaving || !state.online;
      save.textContent = state.themeSaving ? "جارٍ الحفظ…" : "حفظ المظهر";
    }
    const status = $(".theme-save-status");
    if (status) {
      status.textContent = state.themeSaving
        ? "جارٍ حفظ المظهر في حسابك…"
        : state.themeDirty
          ? "معاينة مؤقتة — احفظ لتثبيت التغييرات لحسابك"
          : state.themeSaved
            ? "المظهر محفوظ لحساب Discord الخاص بك"
            : "المظهر الحالي هو الافتراضي؛ لن يتغير للمستخدمين الآخرين";
      status.classList.toggle("is-dirty", state.themeDirty);
    }
  }
  function setThemeDraft(nextTheme, event) {
    state.themeDraft = nextTheme;
    state.themeDirty = true;
    motion.themeChange(event, nextTheme);
    syncThemeEditor();
  }
  async function saveDashboardTheme() {
    if (!state.themeDirty || state.themeSaving || !state.themeDraft) return;
    state.themeSaving = true;
    syncThemeEditor();
    try {
      const response = await writeApi("api/user/theme", { theme: state.themeDraft });
      const data = await readJson(response, {});
      if (response.status === 429) {
        toast(`جرّب حفظ المظهر بعد ${data.retry_after} ثانية.`, "warn");
        return;
      }
      if (!response.ok || !data.ok || !data.theme) {
        toast(data.error === "validation" ? "تحقق من ألوان المظهر ثم حاول مجدداً" : "تعذر حفظ المظهر");
        return;
      }
      state.themeSaved = clone(data.theme);
      state.themeDraft = clone(data.theme);
      state.themeDirty = false;
      toast("تم حفظ المظهر لحسابك فقط", "success", 3200);
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال لحفظ المظهر");
    } finally {
      state.themeSaving = false;
      syncThemeEditor();
    }
  }
  async function resetDashboardTheme() {
    if (state.themeSaving) return;
    state.themeSaving = true;
    syncThemeEditor();
    try {
      const response = await writeApi("api/user/theme", { theme: null });
      const data = await readJson(response, {});
      if (!response.ok || !data.ok) {
        toast("تعذر استعادة المظهر الافتراضي");
        return;
      }
      state.themeSaved = null;
      state.themeDraft = systemDashboardTheme();
      state.themeDirty = false;
      applyDashboardTheme(null);
      toast("تمت استعادة مظهر AIGES الافتراضي", "success", 3200);
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال لاستعادة المظهر");
    } finally {
      state.themeSaving = false;
      syncThemeEditor();
    }
  }
  function appearanceView() {
    if (state.themeError || !state.themeTokens) {
      return el("section", { class: "theme-settings-view" },
        el("div", { class: "theme-settings-heading" },
          el("span", { class: "theme-kicker", text: "AIGES / PERSONAL STYLE" }),
          el("h1", { text: "المظهر الشخصي" })),
        el("div", { class: "theme-error", role: "alert" },
          el("strong", { text: "تعذر تحميل خيارات المظهر" }),
          el("p", { text: "تعذر قراءة رموز AIGES أو إعدادات حسابك. لم يتم تطبيق إعدادات بديلة." }),
          el("button", { type: "button", class: "btn primary", text: "إعادة المحاولة", onClick: async () => {
            state.themeError = "";
            try {
              await loadDashboardTheme();
              renderPage();
            } catch (_) {
              state.themeError = "theme_load_failed";
              renderPage();
            }
          } })));
    }
    const currentTheme = state.themeDraft || systemDashboardTheme();
    if (!state.themeDraft) state.themeDraft = currentTheme;
    const presets = dashboardThemePresets();
    const presetGrid = el("div", { class: "theme-preset-grid", "aria-label": "المظاهر الجاهزة" },
      ...presets.map(({ id, label, theme }) => el("button", {
        type: "button",
        class: "theme-preset",
        "data-theme-preset": id,
        "aria-pressed": String(currentTheme.preset === id),
        style: `--swatch-primary:${theme.primary};--swatch-secondary:${theme.secondary};--swatch-bg:${theme.background}`,
        onClick: event => setThemeDraft(clone(theme), event),
      },
        el("span", { class: "theme-preset-swatches", "aria-hidden": "true" },
          el("i"), el("i"), el("i")),
        el("span", { class: "theme-preset-copy" },
          el("strong", { text: label }),
          el("small", { text: id.startsWith("aiges-") ? "AIGES · SIGNATURE" : "AIGES · CLASSIC" })))));
    const colorControls = el("div", { class: "theme-color-grid" },
      ...THEME_COLOR_FIELDS.map(([key, label]) => {
        const input = el("input", {
          id: `theme-color-${key}`,
          type: "color",
          value: currentTheme[key],
          "aria-label": label,
        });
        input.addEventListener("input", () => {
          const base = state.themeDraft || systemDashboardTheme();
          setThemeDraft({ ...base, preset: "custom", [key]: input.value });
        });
        return el("label", { class: "theme-color-control", for: `theme-color-${key}` },
          el("span", { class: "theme-color-chip", "aria-hidden": "true" }, input),
          el("span", { class: "theme-color-copy" },
            el("strong", { text: label }),
            el("code", { "data-theme-color-value": key, text: currentTheme[key] })));
      }));
    const buttonStyles = el("div", {
      class: "theme-button-options",
      role: "group",
      "aria-label": "نمط الأزرار",
    },
      ...[
        ["solid", "ممتلئ", "زر بارز"],
        ["soft", "هادئ", "زر بلون مخفف"],
        ["outline", "محدد", "زر بإطار"],
      ].map(([id, label, hint]) => el("button", {
        type: "button",
        class: "theme-button-option",
        "data-theme-button-style": id,
        "aria-pressed": String(currentTheme.buttonStyle === id),
        onClick: () => setThemeDraft({
          ...(state.themeDraft || systemDashboardTheme()),
          buttonStyle: id,
        }),
      },
        el("span", { class: `theme-button-sample theme-button-${id}`, text: "AIGES" }),
        el("strong", { text: label }),
        el("small", { text: hint }))));
    const preview = el("section", {
      class: "theme-preview-panel",
      "aria-label": "معاينة مباشرة للمظهر",
    },
      el("div", { class: "theme-preview-heading" },
        el("div", {}, el("span", { class: "theme-kicker", text: "LIVE PREVIEW" }),
          el("h2", { text: "معاينة لوحة AIGES" })),
        el("span", { class: "theme-live-pill", text: "مباشر" })),
      el("div", { class: "theme-preview-shell" },
        el("aside", { class: "theme-preview-sidebar" },
          el("strong", { text: "AIGES" }),
          el("span", { class: "theme-preview-nav is-active", text: "نظرة عامة" }),
          el("span", { class: "theme-preview-nav", text: "التذاكر" }),
          el("span", { class: "theme-preview-nav", text: "الأوامر" })),
        el("div", { class: "theme-preview-main" },
          el("div", { class: "theme-preview-topline" },
            el("span", { text: "مركز القيادة" }),
            el("span", { class: "theme-preview-avatar", text: "A" })),
          el("div", { class: "theme-preview-stats" },
            el("div", {}, el("small", { text: "الأعضاء" }), el("strong", { text: analyticsNumber(state.guild?.members ?? state.stats?.counts?.members) })),
            el("div", {}, el("small", { text: "حالة البوت" }),
              el("strong", { class: "theme-preview-online", text: state.session.bot_ready ? "متصل" : "—" }))),
          el("div", { class: "theme-preview-card" },
            el("span", { class: "theme-preview-accent" }),
            el("div", {}, el("strong", { text: "أدوات السيرفر" }),
              el("small", { text: "إدارة AIGES من مساحة واحدة" })),
            el("span", { class: "theme-preview-action", text: "زر أساسي" })))));
    const page = el("section", { class: "theme-settings-view" },
      el("header", { class: "theme-settings-heading" },
        el("div", {},
          el("span", { class: "theme-kicker", text: "AIGES / PERSONAL STYLE" }),
          el("h1", { text: "المظهر الشخصي" }),
          el("p", { text: "تخصيص الألوان والأزرار لحسابك فقط." })),
        el("span", { class: "theme-account-badge", text: "خاص بحسابك" })),
      el("div", { class: "theme-settings-layout" },
        el("div", { class: "theme-settings-main" },
          el("section", { class: "theme-editor-panel" },
            el("div", { class: "theme-section-heading" },
              el("div", {}, el("h2", { text: "المظاهر الجاهزة" }),
                el("p", { text: "اختر مظهرًا لمعاينته قبل الحفظ." })),
              el("span", { class: "theme-count", text: String(presets.length) })),
            presetGrid),
          el("section", { class: "theme-editor-panel" },
            el("div", { class: "theme-section-heading" },
              el("div", {}, el("h2", { text: "تخصيص الألوان" }),
                el("p", { text: "غيّر الألوان التي تريدها؛ سيظهر التعديل مباشرة على اللوحة." }))),
            colorControls),
          el("section", { class: "theme-editor-panel" },
            el("div", { class: "theme-section-heading" },
              el("div", {}, el("h2", { text: "شكل الأزرار" }),
                el("p", { text: "اختر طريقة عرض الأزرار الأساسية." }))),
            buttonStyles)),
        el("div", { class: "theme-settings-aside" },
          el("details",{class:"pc31-theme-preview",open:!isMobileWorkspace()},el("summary",{text:"المعاينة المباشرة للمظهر"}),preview),
          el("div", { class: "theme-save-panel" },
            el("div", { class: "theme-save-status", role: "status", "aria-live": "polite" }),
            el("div", { class: "theme-save-actions" },
              el("button", { type: "button", class: "theme-reset", text: "استعادة الافتراضي", onClick: resetDashboardTheme }),
              el("button", { type: "button", class: "theme-save btn primary", text: "حفظ المظهر", disabled: !state.themeDirty, onClick: saveDashboardTheme }))))));
    const themeMain=page.querySelector(".theme-settings-main");
    if(themeMain && themeMain.children.length===3){
      const [presetsPanel,colorsPanel,buttonsPanel]=Array.from(themeMain.children);
      themeMain.replaceChildren(workspaceSections("appearance",[["presets","الثيمات",presetsPanel],["colors","الألوان",colorsPanel],["buttons","الأزرار",buttonsPanel]]));
    }
    queueMicrotask(syncThemeEditor);
    return page;
  }
  function renderPage() {
    const main = $("#main");
    disposeSubscriptionMagic();
    if (typeof state.dmBroadcastCleanup === "function") {
      state.dmBroadcastCleanup();
      state.dmBroadcastCleanup = null;
    }
    if (typeof state.announcementCleanup === "function") {
      state.announcementCleanup();
      state.announcementCleanup = null;
    }
    if (typeof state.interactiveInfoCleanup === "function") {
      state.interactiveInfoCleanup();
      state.interactiveInfoCleanup = null;
    }
    if (typeof state.tempVoiceCleanup === "function") {
      state.tempVoiceCleanup();
      state.tempVoiceCleanup = null;
    }
    if (typeof state.aiControlCleanup === "function") {
      state.aiControlCleanup();
      state.aiControlCleanup = null;
    }
    if (typeof state.communityApplicationsCleanup === "function") {
      state.communityApplicationsCleanup();
      state.communityApplicationsCleanup = null;
    }
    if (typeof state.adminCenterCleanup === "function") {
      state.adminCenterCleanup();
      state.adminCenterCleanup = null;
    }
    if (typeof state.reputationCleanup === "function") {
      state.reputationCleanup();
      state.reputationCleanup = null;
    }
    main.replaceChildren();
    if (state.newer) {
      const n = el("div", {
        class: "notice",
        text: "توجد نسخة أحدث من الإعدادات. تعديلاتك ما زالت محفوظة محلياً. ",
      });
      n.append(
        el("button", {
          type: "button",
          text: "تحميل الإصدار الأحدث",
          onClick: () => {
            state.draft = clone(state.baseline);
            state.newer = false;
            renderPage();
          },
        }),
      );
      main.append(n);
    }
    const view = state.activeView;
    // Animate only section changes. Keep form redraws still.
    const entering = main.dataset.primeSection !== view;
    if (entering) {
      main.dataset.primeSection = view;
      if (main.animate && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        main.animate([{ opacity: .55 }, { opacity: 1 }], { duration: 210, easing: "ease-out" });
        queueMicrotask(() => {
          const heading = main.querySelector(".section-intro, h1");
          heading?.animate([{ translate: "0 7px" }, { translate: "0 0" }],
            { duration: 320, easing: "cubic-bezier(.2,.8,.2,1)" });
        });
      }
    }
    document.body.classList.toggle("leveling-route", view === "leveling");
    if (viewLabels[view]) main.append(workspaceToolbar(view));
    if (view === "overview") main.append(enhancedOverviewView());
    else if (view === "studio") {
      const host = el("section", { class: "prime-os", dir: "rtl" });
      main.append(host);
      if (state.guild && window.PrimeStudio) window.PrimeStudio(host, { guildId: String(state.guild.id), api, writeApi, readJson, toast, navigate: navigateView, views: viewLabels });
      else host.textContent = "اختر سيرفرًا ثم أعد تحميل الاستوديو.";
    }
    else if (view === "controlCenter") {
      const host = el("section", { id: "view-control-center" });
      main.append(host);
      if (!state.guild) host.append(el("div", { class: "notice", text: "اختر سيرفرًا لفتح مركز الإدارة." }));
      else if (!window.PrimeAdminCenter?.mount) host.append(el("div", { class: "notice", text: "تعذر تحميل مركز الإدارة." }));
      else state.adminCenterCleanup = window.PrimeAdminCenter.mount(host, { guildId: String(state.guild.id), api, writeApi, readJson, toast });
    }
    else if (view === "reputation") {
      const host = el("section", { id: "view-member-reputation" });
      main.append(host);
      if (!state.guild) host.append(el("div", { class: "notice", text: "اختر سيرفرًا لإدارة سمعة الأعضاء." }));
      else if (!window.PrimeMemberReputation?.mount) host.append(el("div", { class: "notice", text: "تعذر تحميل وحدة سمعة الأعضاء." }));
      else state.reputationCleanup = window.PrimeMemberReputation.mount(host, { guildId: String(state.guild.id), api, writeApi, readJson, toast });
    }
    else if (view === "tickets") main.append(ticketsViewNextGen());
    else if (view === "commands") main.append(commandsView());
    else if (view === "gaming") main.append(gamingView());
    else if (view === "subscriptions") main.append(subscriptionDashboardView());
    else if (view === "clan") main.append(clanOpsView());
    else if (view === "broadcast") main.append(broadcastView());
    else if (view === "dmBroadcast") {
      const host = el("section", { id: "view-dm-broadcast" });
      main.append(host);
      if (state.guild && window.PrimeDMBroadcast) {
        state.dmBroadcastCleanup = window.PrimeDMBroadcast.mount(host, {
          guildId: String(state.guild.id), api, readJson, writeApi, navigate: navigateView,
        });
      } else host.append(el("p", { class: "notice", text: "تعذر فتح البث بالخاص. اختر سيرفرًا وأعد تحميل اللوحة." }));
    }
    else if (view === "announcements") {
      const host = el("section", { id: "view-announcements" });
      main.append(host);
      if (state.guild && window.PrimeAnnouncements) {
        state.announcementCleanup = window.PrimeAnnouncements.mount(host, {
          guildId: String(state.guild.id), api, writeApi, readJson, toast,
          getCsrf: () => state.session?.csrf || "", refreshSession,
        });
      } else {
        host.append(el("p", { class: "notice", text: "اختر سيرفرًا لفتح المساحة الإعلانية." }));
      }
    }
    else if (view === "interactiveInfo") {
      const host = el("section", { id: "view-interactive-info" });
      main.append(host);
      if (!state.guild) {
        host.append(el("div", { class: "notice", role: "status" },
          el("strong", { text: "اختر سيرفرًا أولًا" }),
          el("p", { text: "اختر سيرفر AIGES من القائمة العلوية حتى نحمّل قنواته وإعدادات لوحة الأزرار." })
        ));
      } else if (!window.PrimeInteractiveInfoPanel?.mount) {
        host.append(el("div", { class: "notice", role: "alert" },
          el("strong", { text: "تعذّر تحميل منشئ لوحة الأزرار" }),
          el("p", { text: "ملف الواجهة التفاعلية لم يُحمّل. حدّث الصفحة؛ إذا استمرت المشكلة، افحص استجابة /static/interactive-info-panel.js." })
        ));
      } else {
        state.interactiveInfoCleanup = window.PrimeInteractiveInfoPanel.mount(host, {
          guildId: String(state.guild.id), api, writeApi, readJson, toast, getCsrf: () => state.session?.csrf || "", refreshSession,
        });
      }
    }
    else if (view === "tempVoice") {
      const host = el("section", { id: "view-temp-voice" });
      main.append(host);
      if (state.guild && window.PrimeTempVoice) {
        state.tempVoiceCleanup = window.PrimeTempVoice.mount(host, {
          guildId: String(state.guild.id), api, writeApi, toast, getCsrf: () => state.session?.csrf || "", refreshSession,
        });
      } else {
        host.append(el("p", { class: "notice", text: "اختر سيرفرًا لفتح إعدادات الرومات المؤقتة." }));
      }
    }
    else if (view === "applications") {
      const host = el("section", { id: "view-community-applications", class: "prime-applications-view" });
      main.append(host);
      if (!state.guild) {
        host.append(el("div", { class: "notice", role: "status", text: "اختر سيرفرًا أولًا حتى تتمكن من إدارة التقديمات." }));
      } else if (!window.PrimeCommunityApplications?.mount) {
        host.append(el("div", { class: "notice", role: "alert", text: "تعذّر تحميل وحدة إدارة التقديمات. حدّث الصفحة وحاول مجدداً." }));
      } else {
        state.communityApplicationsCleanup = window.PrimeCommunityApplications.mount(host, {
          guildId: String(state.guild.id),
          api,
          writeApi,
          readJson,
          toast,
          channels: Array.isArray(state.meta?.channels) ? state.meta.channels : [],
          roles: Array.isArray(state.meta?.roles) ? state.meta.roles : [],
        });
      }
    }
    else if (view === "onboarding") main.append(onboardingView());
    else if (view === "security") main.append(securityView());
    else if (view === "analytics") main.append(analyticsView());
    else if (view === "economy") main.append(economyView());
    else if (view === "leveling") main.append(levelingView());
    else if (view === "ai") {
      const panel = el("div", { class: "prime-ai-host" });
      main.append(panel);
      if (window.PrimeP1Agent?.mount) {
        state.aiControlCleanup = window.PrimeP1Agent.mount(panel, {
          guildId: state.guild.id,
          request: primeAIRequest,
          guardNavigation: guard => { state.aiGuard = guard; },
          toast,
        });
      } else {
        panel.append(
          el("div", {
            class: "notice",
            role: "alert",
            text: "تعذر تحميل وحدة A1. أعد تحميل لوحة التحكم.",
          }),
        );
      }
    }
    else if (view === "appearance") main.append(appearanceView());
    else if (view === "backup") main.append(backupView());
    else if (["moderation", "community", "system"].includes(view)) main.append(operationsView(view));
    else main.append(settingsView());
    renderDock();
    renderDynamic();
    if(view==="overview")pc3ArrangeOverview();
    drawDashboardCharts();
    motion.page(main, entering);
  }
  function renderDynamic() {
    Object.keys(state.fields).forEach((k) => {
      const x = $(`#err-${k}`);
      if (x) x.textContent = state.fields[k];
    });
    document.querySelectorAll(".pc3-section-panel").forEach(panel => {
      const invalid = [...panel.querySelectorAll(".field-error")].some(node => node.textContent.trim());
      const tab = document.querySelector(`[aria-controls="${panel.id}"]`);
      tab?.classList.toggle("pc3-has-errors", invalid);
    });
    pc31SyncSaveDock();
    const onboardingSave = $(".onboarding-save");
    if (onboardingSave) onboardingSave.disabled = !onboardingDirty() || state.saving || !state.online;
    document.querySelectorAll(".onboarding-test").forEach((button) => {
      button.disabled = !state.online || state.saving || Boolean(state.onboardingTesting);
    });
    document.querySelectorAll("[data-role-matrix-key]").forEach((node) => {
      node.textContent = roleName(state.draft[node.dataset.roleMatrixKey]);
    });
    refreshEmbedPreview();
  }
  function pc31SyncSaveDock() {
    const d=$(".dock");if(!d)return;
    const pending=dirty()||onboardingDirty();
    if(pending)d.classList.remove("prime-saved");
    d.classList.toggle("show",pending||state.saving);
    d.setAttribute("aria-busy",String(Boolean(state.saving)));
    const label=d.querySelector(".dock-text");
    const button=d.querySelector(".primary"),cancel=d.querySelector(".cancel");
    if(label)label.textContent=state.saving?"جارٍ حفظ التغييرات…":!state.online?"الاتصال غير متاح — تعديلاتك محفوظة محليًا":"لديك تعديلات غير محفوظة";
    if(button){button.disabled=state.saving||!state.online||!pending;if(!state.saving)button.textContent="حفظ التغييرات";}
    if(cancel)cancel.disabled=Boolean(state.saving);
  }
  function pc31PendingAfterSave(keys, draft, sent, equal) {
    return Object.fromEntries(keys.filter(k=>!equal(draft[k],sent[k])).map(k=>[k,draft[k]]));
  }
  async function saveAll() {
    if(state.saving||!state.online)return;
    if (dirty()) await save();
    if (onboardingDirty() && !dirty()) await saveOnboarding();
  }
  let pc3DockResizeObserver;
  function pc3MeasureSaveDock(nav, dock, style) {
    for (const [node, key] of [[nav, "--pc3-mobile-nav-height"], [dock, "--pc3-save-dock-height"]]) {
      const height = Math.ceil(node?.getBoundingClientRect().height || 0);
      if (height > 0) style.setProperty(key, height + "px");
      else style.removeProperty(key);
    }
  }
  function pc3ObserveSaveDock(dock) {
    pc3DockResizeObserver?.disconnect();
    const nav = $(".mobile-nav-wrap");
    const measure = () => pc3MeasureSaveDock(nav, dock, document.body.style);
    measure();
    if (typeof ResizeObserver !== "undefined") {
      pc3DockResizeObserver = new ResizeObserver(measure);
      if (nav) pc3DockResizeObserver.observe(nav);
      pc3DockResizeObserver.observe(dock);
    }
  }
  function renderDock() {
    let d = $(".dock");
    if (d) d.remove();
    d = el(
      "div",
      { class: "dock pc3-save-dock",role:"region","aria-label":"حفظ إعدادات السيرفر" },
      el("div", { class: "dock-text", role:"status",text: "لديك تعديلات غير محفوظة" }),
      el("button", {
        class: "btn primary",
        type: "button",
        text: "حفظ التغييرات",
         onClick: saveAll,
      }),
      el("button", {
        class: "btn cancel",
        type: "button",
        text: "إلغاء",
        onClick: () => {
          state.draft = clone(state.baseline);
          state.fields = {};
          renderPage();
        },
      }),
    );
    document.body.append(d);
    renderDynamic();
    pc3ObserveSaveDock(d);
  }
  // Saving and conflict handling
  async function save() {
    if (state.saving || !dirty() || !state.online) return;
    const guildId = state.guild.id,
      snap = changes(),
      sent = { ...clone(state.baseline), ...clone(snap) };
    state.saving = true;
    pc31SyncSaveDock();
    const b = $(".dock .primary");
    b.disabled = true;
    b.replaceChildren(el("span", { class: "spinner" }));
    try {
      const r = await writeApi(`api/guild/${guildId}/settings`, {
        revision: state.revision,
        changes: snap,
      });
      if (guildId !== state.guild.id) return;
      const data = await readJson(r, {});
      if (r.status === 200 && data.ok) {
        // تعديلات أُجريت أثناء الحفظ فقط هي التي تبقى غير محفوظة
        const later = pc31PendingAfterSave(keys,state.draft,sent,sameValue);
        if (data.revision >= state.revision) {
          state.baseline = clone(data.settings);
          state.revision = data.revision;
          state.updated = data.updated_at;
        }
        state.draft = { ...clone(state.baseline), ...later };
        state.newer = false;
        state.fields = {};
        navigator.vibrate?.([15, 30, 15]);
        toast("✅ تم تطبيق التحديثات فورياً على السيرفر", "success", 3500);
        renderPage();
        motion.saved();
      } else if (r.status === 400) {
        state.fields = data.fields || {};
        toast("يرجى مراجعة الحقول المعلّمة");
        renderDynamic();
      } else if (r.status === 403) {
        const reason = data.error === "csrf"
          ? "انتهت جلسة الحماية. أعد تحميل الصفحة ثم جرّب الحفظ."
          : "لا تملك صلاحية تعديل هذا السيرفر";
        toast(reason);
      }
      else if (r.status === 409) conflict(data);
      else if (r.status === 429)
        toast(`تم تجاوز الحد، حاول بعد ${data.retry_after} ثانية`, "warn", 5000);
      else toast("تعذر حفظ الإعدادات. حاول مجدداً");
    } catch (e) {
      if (e.message !== "unauth")
        toast("تعذر الاتصال بالخادم. احتفظنا بتعديلاتك");
    } finally {
      state.saving = false;
      pc31SyncSaveDock();
    }
  }
  async function saveOnboarding() {
    if (state.saving || !onboardingDirty() || !state.online) return false;
    const guildId = state.guild.id;
    const snap = onboardingChanges();
    const sent = { ...clone(state.baseline), ...clone(snap) };
    state.saving = true;
    pc31SyncSaveDock();
    const button = $(".onboarding-save");
    if (button) {
      button.disabled = true;
      button.replaceChildren(el("span", { class: "spinner" }), document.createTextNode(" جارٍ الحفظ…"));
    }
    try {
      const r = await writeApi(`api/guild/${guildId}/onboarding`, {
        revision: state.revision,
        changes: snap,
      });
      if (guildId !== state.guild.id) return false;
      const data = await readJson(r, {});
      if (r.ok && data.revision != null) {
        const later = pc31PendingAfterSave(keys,state.draft,sent,sameValue);
        state.baseline = { ...state.baseline, ...(data.settings || {}) };
        state.revision = data.revision;
        state.updated = data.updated_at;
        state.draft = { ...clone(state.baseline), ...later };
        state.onboarding = { ...state.onboarding, ...data, settings: data.settings || state.onboarding?.settings || {} };
        state.newer = false;
        state.fields = {};
        navigator.vibrate?.([15, 30, 15]);
        toast("✅ تم حفظ إعدادات الدخول وتطبيقها فورياً", "success", 3500);
        renderPage();
        motion.saved();
        return true;
      }
      if (r.status === 400) {
        state.fields = data.fields || {};
        toast("يرجى مراجعة حقول onboarding");
        renderDynamic();
      } else if (r.status === 403) {
        const reason = data.error === "csrf"
          ? "انتهت جلسة الحماية. أعد تحميل الصفحة ثم جرّب الحفظ."
          : "لا تملك صلاحية تعديل هذا السيرفر";
        toast(reason);
      }
      else if (r.status === 409) onboardingConflict(data);
      else if (r.status === 429) toast(`تم تجاوز الحد، حاول بعد ${data.retry_after || 5} ثانية`, "warn", 5000);
      else toast("تعذر حفظ إعدادات onboarding");
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال بالخادم. احتفظنا بتعديلاتك");
    } finally {
      state.saving = false;
      renderDynamic();
    }
    return false;
  }
  function onboardingConflict(data) {
    const back = el("div", { class: "modal-back", role: "dialog", "aria-modal": "true" });
    const modal = el(
      "div",
      { class: "modal" },
      el("h2", { text: "تعارض في إعدادات الدخول" }),
      el("p", { text: "تم تعديل استوديو onboarding من جلسة أخرى. اختر النسخة التي تريد اعتمادها." }),
    );
    const actions = el("div", { class: "modal-actions" });
    const adoptOnboarding = (keepLocal) => {
      const local = keepLocal ? onboardingChanges() : {};
      state.baseline = { ...state.baseline, ...(data.settings || {}) };
      state.revision = data.revision;
      state.updated = data.updated_at;
      state.draft = { ...clone(state.baseline), ...local };
      state.onboarding = { ...state.onboarding, ...data };
      state.newer = keepLocal && Object.keys(local).length > 0;
      back.remove();
      renderPage();
    };
    actions.append(
      el("button", { type: "button", text: "تحميل الأحدث", onClick: () => adoptOnboarding(false) }),
      el("button", { type: "button", text: "مراجعة تعديلي", onClick: () => adoptOnboarding(true) }),
    );
    modal.append(actions);
    back.append(modal);
    document.body.append(back);
  }
  async function refreshOnboardingLogs() {
    if (!state.guild) return;
    try {
      const response = await api(`api/guild/${state.guild.id}/onboarding`);
      const payload = await readJson(response, {});
      if (!response.ok) {
        toast("تعذر تحديث سجل الإرسال");
        return;
      }
      state.onboarding = { ...state.onboarding, ...payload };
      renderPage();
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال لتحديث سجل الإرسال");
    }
  }
  async function sendTestDelivery(deliveryType) {
    if (!state.online || state.saving) return;
    // A welcome test must exercise the same generated PNG delivered to members,
    // even when image generation had not been enabled before opening this editor.
    if (deliveryType === "welcome" && state.draft) {
      state.draft.welcome_generated_image_enabled = true;
    }
    if (onboardingDirty()) {
      const saved = await saveOnboarding();
      if (!saved) {
        toast("تعذر حفظ التعديلات؛ أُوقف الاختبار حتى لا يرسل إعداداً قديماً", "warn");
        return;
      }
    }
    const channelKey = deliveryType === "leave" ? "leave_channel_id" : "welcome_channel_id";
    const channelId = deliveryType === "dm" ? null : state.draft?.[channelKey];
    const button = $(`.onboarding-test[data-delivery-type="${deliveryType}"]`);
    const originalText = button?.textContent || "";
    state.onboardingTesting = deliveryType;
    if (button) {
      button.disabled = true;
      button.textContent = "جارٍ الإرسال…";
    }
    renderDynamic();
    try {
      const body = { delivery_type: deliveryType };
      if (channelId) body.target_channel_id = String(channelId);
      const r = await api(`api/guild/${state.guild.id}/onboarding/test`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": state.session.csrf,
        },
        body: JSON.stringify(body),
      });
      const data = await readJson(r, {});
      if (r.ok && data.ok) {
        toast("قبل Discord إرسال تجربة " + (
          deliveryType === "welcome" ? "الترحيب" :
          deliveryType === "leave" ? "الوداع" : "الرسالة الخاصة"
        ), "success", 3500);
        await refreshOnboardingLogs();
      } else {
        const reason = data.fields?.target_channel_id || data.error;
        const messages = {
          channel_not_found: "لم تُضبط قناة متاحة لهذه الرسالة",
          forbidden: "Discord رفض الإرسال بسبب الصلاحيات أو إعدادات الرسائل الخاصة",
          user_unavailable: "تعذر الوصول إلى حسابك لإرسال الرسالة الخاصة",
          welcome_image_generation_failed: "تعذر تجهيز صورة معاينة الترحيب؛ تحقق من الصورة المحفوظة ثم أعد التجربة.",
        };
        toast(messages[reason] || "لم يقبل Discord إرسال التجربة");
      }
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال لإرسال رسالة التجربة");
    } finally {
      state.onboardingTesting = null;
      if (button?.isConnected) button.textContent = originalText;
      renderDynamic();
    }
  }
  async function sendTestWelcome() {
    return sendTestDelivery("welcome");
  }
  async function deploySelfRoles() {
    const builder = ensureSelfRoleBuilder();
    if (!state.online || state.saving) return;
    if (!builder.target_channel_id) {
      toast("اختر قناة لوحة الرتب أولاً", "warn");
      return;
    }
    if (!builder.roles.length || builder.roles.length > 25) {
      toast("أضف من رتبة إلى 25 رتبة قابلة للإسناد", "warn");
      return;
    }
    const button = $(".builder-deploy");
    if (button) {
      button.disabled = true;
      button.replaceChildren(el("span", { class: "spinner" }), document.createTextNode(" جارٍ النشر…"));
    }
    try {
      const r = await api(`api/guild/${state.guild.id}/onboarding/self-roles`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": state.session.csrf,
        },
        body: JSON.stringify({
          target_channel_id: String(builder.target_channel_id),
          title: builder.title,
          description: builder.description,
          color: normalizePanelColor(builder.color),
          emoji: builder.emoji || "🏷️",
          roles: builder.roles.map((role) => ({
            id: String(role.id),
            label: String(role.label || roleName(role.id)).slice(0, 100),
            emoji: String(role.emoji || "").slice(0, 100),
          })),
        }),
      });
      const data = await readJson(r, {});
      if (r.ok && data.ok && data.panel) {
        state.onboarding = {
          ...state.onboarding,
          self_roles: [data.panel, ...(state.onboarding?.self_roles || [])],
        };
        navigator.vibrate?.([15, 30, 15]);
        toast("✅ نُشرت لوحة الرتب وحُفظت للاستعادة بعد إعادة التشغيل", "success", 4000);
        renderPage();
      } else toast(data.error === "role_not_assignable" ? "إحدى الرتب أعلى من رتبة البوت أو مُدارة" : "تعذر نشر لوحة الرتب");
    } catch (error) {
      if (error.message !== "unauth") toast("تعذر الاتصال لنشر لوحة الرتب");
    } finally {
      renderDynamic();
    }
  }
  function conflict(data) {
    const back = el("div", {
        class: "modal-back",
        role: "dialog",
        "aria-modal": "true",
      }),
      m = el(
        "div",
        { class: "modal" },
        el("h2", { text: "تعارض في الإعدادات" }),
        el("p", {
          text: "تم تعديل الإعدادات من جلسة أخرى. اختر كيف تريد المتابعة.",
        }),
      );
    const actions = el("div", { class: "modal-actions" });
    actions.append(
      el("button", {
        text: "تحميل الإصدار الأحدث",
        onClick: () => {
          adopt(data, false);
          back.remove();
          renderPage();
        },
      }),
      el("button", {
        text: "مراجعة",
        onClick: () => {
          adopt(data, true);
          back.remove();
          renderPage();
        },
      }),
    );
    m.append(actions);
    back.append(m);
    document.body.append(back);
  }
  // Guild loading and live events
  function stopIncidentRefresh() {
    if (state.incidentTimer) {
      clearInterval(state.incidentTimer);
      state.incidentTimer = null;
    }
  }
  async function refreshIncidents(id, redraw = false) {
    if (state.guild?.id !== id) return;
    try {
      const r = await api(`api/guild/${id}/security/incidents`);
      const data = await readJson(r, {});
      if (!r.ok || !data) return;
      if (state.guild?.id !== id) return;
      const lockChanged = state.lockdown !== Boolean(data.locked);
      state.incidents = data.incidents || [];
      state.whitelist = data.whitelist || [];
      state.lockdown = Boolean(data.locked);
      state.protectedChannels = data.protected_channels || [];
      if (redraw) {
        if (lockChanged) {
          const view = $("#view-security");
          if (view) view.replaceWith(securityView());
        } else {
          refreshIncidentBody();
        }
      }
    } catch (error) {
      if (error.message !== "unauth") updatePing("wait");
    }
  }
  async function refreshDashboardStats(id, redraw = false) {
    if (state.guild?.id !== id) return;
    const results = await Promise.allSettled([
      optionalJson(`api/guild/${id}/stats`, { counts: {}, series: [] }),
      optionalJson(`api/guild/${id}/actions`, { actions: [] }),
      optionalJson(
        `api/guilds/${id}/analytics?range=${encodeURIComponent(state.analyticsRange || "7d")}`,
        {},
      ),
    ]);
    try {
      const authFailure = results.find(
        (result) => result.status === "rejected" && result.reason?.message === "unauth",
      );
      if (authFailure) throw authFailure.reason;
      if (state.guild?.id !== id) return;
      if (results[0].status === "fulfilled") state.stats = results[0].value;
      if (results[1].status === "fulfilled") state.actions = results[1].value.actions || [];
      if (results[2].status === "fulfilled" && results[2].value?.summary) {
        state.analytics = results[2].value;
      }
      if (redraw && state.activeView === "overview") renderPage();
      else if (redraw) refreshLiveActionPanels();
    } catch (error) {
      if (error.message !== "unauth") updatePing("wait");
    }
  }
  async function fetchGuildAnalytics(id, range = state.analyticsRange, redraw = false) {
    if (state.guild?.id !== id) return null;
    const safeRange = ["today", "7d", "30d", "3m", "90d", "year"].includes(range)
      ? range
      : "7d";
    state.analyticsLoading = true;
    if (redraw && state.activeView === "overview") renderPage();
    try {
      const payload = await optionalJson(
        `api/guilds/${id}/analytics?range=${encodeURIComponent(safeRange)}`,
        {},
      );
      if (state.guild?.id !== id) return null;
      state.analyticsRange = safeRange;
      if (payload?.summary) state.analytics = payload;
      return payload;
    } finally {
      state.analyticsLoading = false;
      if (redraw && state.activeView === "overview") renderPage();
    }
  }
  function startIncidentRefresh(id) {
    stopIncidentRefresh();
    state.incidentTimer = setInterval(() => refreshIncidents(id, true), 15000);
  }
  async function fetchGuildMeta(id) {
    const meta = await optionalJson(`api/guild/${id}/meta`, {
      guild: state.guild || { id, name: "السيرفر" },
      channels: [],
      categories: [],
      roles: [],
      members: [],
      stickers: [],
      emojis: [],
    });
    if (state.guild?.id !== id) return meta;
    applyGuildMeta(meta);
    if (meta.stats) state.stats = meta.stats;
    state.commandStudio = {
      ...(state.commandStudio || {}),
      roles: meta.roles || [],
      channels: meta.channels || [],
    };
    state.autoResponderMeta = {
      roles: meta.roles || [],
      emojis: meta.emojis || [],
      members: meta.members || [],
    };
    return meta;
  }
  async function loadGuild(id) {
    const g = state.session.guilds.find((x) => x.id === id);
    if (!g) return;
    state.guild = g;
    sessionStorage.setItem("dashboard-guild", id);
    state.meta = state.baseline = state.draft = null;
    state.stats = null;
    state.analytics = null;
    state.analyticsLoading = false;
    state.actions = [];
    state.drawerOpen = false;
    state.onboarding = null;
    state.commandStudio = { commands: [], roles: [], channels: [] };
    state.commandRegistry = { categories: [], commands: [], policies: {}, byKey: {} };
    state.autoResponses = [];
    state.commandSearch = "";
    state.tickets = { active: [], archive: [], kpis: [], canned: [] };
    state.gaming = [];
    state.gameSessions = [];
    state.arcadeRooms = [];
    state.arcadeSettings = [];
    state.arcadeStudio = [];
    state.arcadeAI = [];
    state.arcadeRanked = {season:"",rows:[]};
    state.arcadeMissions = {};
    state.arcadeParty = {};
    state.arcadeGeo = {};
    state.arcadePartyGames = [];
    state.arcadePartyRank = [];
    state.arcadeShop = [];
    state.arcadeWorldEnabled = false;
    state.arcadeBrackets = [];
    state.arcadeLeaderboard = [];
    state.clanOps = { applications: [], roster: [], scrims: [], dropdown: { config: {}, categories: [] } };
    state.broadcast = {
      history: [],
      draft: {
        ...state.broadcast.draft,
        channel_id: "",
        content: "",
        title: "",
        description: "",
        thumbnail_url: "",
        image_url: "",
      },
    };
    state.ticketDropdown = {
      config: {
        embed_title: "مركز الدعم والتذاكر",
        embed_description: "",
        embed_color: "#5865F2",
        footer_text: "",
        channel_id: null,
        message_id: null,
      },
      categories: [],
    };
    state.economy = { wealth: [], settings: null, multipliers: {} };
    state.subscriptionDashboard = {
      ...state.subscriptionDashboard,
      data: null,
      loading: false,
      error: "",
      guildId: id,
      query: "",
      status: "all",
    };
    state.ticketSearch = "";
    state.ticketStatusFilter = "all";
    state.selfRoleBuilder = null;
    state.fields = {};
    renderShell();
    closeSSE();
    stopIncidentRefresh();
    try {
      const fallbacks = [
        {
          guild: state.guild,
          channels: [],
          categories: [],
          roles: [],
          members: [],
          stickers: [],
          emojis: [],
        },
        { revision: 0, updated_at: null, settings: {} },
        { incidents: [], whitelist: [], locked: false },
        { revision: 0, updated_at: null, settings: {} },
        { commands: [], roles: [], channels: [] },
        { categories: [], commands: [], policies: {} },
        { rules: [], channels: [], roles: [], emojis: [], members: [] },
        { tickets: [] },
        { tickets: [] },
        { kpis: [] },
        { responses: [] },
        { counts: {}, series: [] },
        { actions: [] },
        { scrims: [] },
        { wealth: [], settings: { settings: {} }, multipliers: {} },
        { channels: {} },
        { applications: [] },
        { roster: [] },
        { scrims: [] },
        { config: {}, categories: [] },
        { history: [] },
      ];
      const urls = [
        null,
        `api/guild/${id}/settings`,
        `api/guild/${id}/security/incidents`,
        `api/guild/${id}/onboarding`,
        `api/guild/${id}/commands`,
        `api/guild/${id}/commands/registry`,
        `api/guild/${id}/auto-responses`,
        `api/guild/${id}/tickets/active`,
        `api/guild/${id}/tickets/archive`,
        `api/guild/${id}/tickets/kpis`,
        `api/guild/${id}/tickets/canned`,
        `api/guild/${id}/stats`,
        `api/guild/${id}/actions`,
        `api/guild/${id}/gaming`,
        `api/guild/${id}/economy`,
        `api/guild/${id}/logs/channels`,
        `api/guild/${id}/clan/applications?status=all`,
        `api/guild/${id}/clan/roster`,
        `api/guild/${id}/clan/scrims`,
        `api/guild/${id}/tickets/dropdown-config`,
        `api/guild/${id}/broadcast/history`,
      ];
      const results = await Promise.allSettled(
        urls.map((url, index) =>
          index === 0
            ? fetchGuildMeta(id)
            : optionalJson(url, fallbacks[index]),
        ),
      );
      const authFailure = results.find(
        (result) => result.status === "rejected" && result.reason?.message === "unauth",
      );
      if (authFailure) throw authFailure.reason;
      const payload = (index) =>
        results[index].status === "fulfilled"
          ? results[index].value
          : fallbacks[index];
      if (state.guild.id !== id) return;
      const [
        meta,
        settings,
        incidents,
        onboarding,
        commands,
        registry,
        autoResponses,
        activeTickets,
        archiveTickets,
        ticketKpis,
        canned,
        stats,
        actions,
        gaming,
        economy,
        logRouting,
        clanApplications,
        clanRoster,
        clanScrims,
        ticketDropdown,
        broadcastHistory,
      ] = urls.map((_, index) => payload(index));
      if (state.guild.id !== id) return;
      applyGuildMeta(meta);
      state.broadcast.history = broadcastHistory.history || [];
      state.commandStudio = {
        commands: commands.commands || [],
        roles: commands.roles || meta.roles || [],
        channels: commands.channels || meta.channels || [],
      };
      state.commandRegistry = {
        categories: registry.categories || [],
        commands: registry.commands || [],
        policies: registry.policies || {},
        byKey: Object.fromEntries((registry.commands || []).map((item) => [String(item.key).toLowerCase(), item])),
      };
      state.selectedCommandIds = [];
      state.commandSearch = "";
      state.commandCogFilter = "all";
      state.commandStatusFilter = "all";
      state.commandRoleFilter = "all";
      state.commandDetail = null;
       state.autoResponses = autoResponses.rules || [];
      state.autoResponderMeta = {
        roles: autoResponses.roles || meta.roles || [],
        emojis: autoResponses.emojis || meta.emojis || [],
        members: autoResponses.members || meta.members || [],
      };
      state.tickets = {
        active: activeTickets.tickets || [],
        archive: archiveTickets.tickets || [],
        kpis: ticketKpis.kpis || [],
        canned: canned.responses || [],
      };
      state.incidents = incidents.incidents || [];
      state.whitelist = incidents.whitelist || [];
      state.lockdown = Boolean(incidents.locked);
      state.protectedChannels = incidents.protected_channels || [];
      state.stats = stats?.counts ? stats : meta.stats || stats;
      state.actions = actions.actions || [];
      state.gaming = gaming.scrims || [];
      state.gameSessions = gaming.games || [];
      state.arcadeRooms = gaming.arcade_rooms || [];
      state.arcadeSettings = gaming.arcade_settings || [];
      state.arcadeStudio = gaming.arcade_studio || [];
      state.arcadeAI = gaming.arcade_ai || [];
      state.arcadeRanked = gaming.arcade_ranked || {season:"",rows:[]};
      state.arcadeMissions = gaming.arcade_missions || {};
      state.arcadeParty = gaming.arcade_party || {};
      state.arcadeGeo = gaming.arcade_geo || {};
      state.arcadePartyGames = gaming.arcade_party_games || [];
      state.arcadePartyRank = gaming.arcade_party_rank || [];
      state.arcadeShop = gaming.arcade_shop || [];
      state.arcadeWorldEnabled = Boolean(gaming.arcade_world_enabled);
      state.arcadeBrackets = gaming.arcade_brackets || [];
      state.arcadeLeaderboard = gaming.arcade_leaderboard || [];
      state.clanOps = {
        applications: clanApplications.applications || [],
        roster: clanRoster.roster || [],
        scrims: clanScrims.scrims || [],
        dropdown: {
          config: ticketDropdown.config || {},
          categories: ticketDropdown.categories || [],
        },
      };
      state.economy = {
        wealth: economy.wealth || [],
        settings: economy.settings || { settings: {} },
        multipliers: economy.multipliers || {},
      };
      state.logRouting = logRouting || { channels: {} };
      state.baseline = clone(settings.settings);
      state.onboarding = onboarding;
      state.baseline = { ...state.baseline, ...(onboarding.settings || {}) };
      state.draft = clone(state.baseline);
      state.revision = onboarding.revision ?? settings.revision;
      state.updated = onboarding.updated_at ?? settings.updated_at;
      const ticketConfigData = await optionalJson(
        `api/guild/${id}/tickets/config`,
        { config: {}, categories: [] },
      );
      state.ticketConfig = { ...state.ticketConfig, ...(ticketConfigData.config || {}) };
      if (Array.isArray(ticketConfigData.categories) && ticketConfigData.categories.length) {
        state.ticketCategories = ticketConfigData.categories;
      }
      state.ticketDropdown = {
        config: { ...state.ticketDropdown.config, ...(ticketDropdown.config || {}) },
        categories: Array.isArray(ticketDropdown.categories) && ticketDropdown.categories.length
          ? ticketDropdown.categories
          : state.ticketCategories.map((item) => ({ ...item })),
      };
      await fetchGuildAnalytics(id, state.analyticsRange, false);
      await loadLevelingData(id);
      renderPage();
      await loadAndHydratePermissions(id);
      openSSE(id);
      startIncidentRefresh(id);
    } catch (e) {
      if (e.message !== "unauth" && state.guild.id === id) {
        $("#main").replaceChildren(
          el(
            "div",
            { class: "empty" },
            el("strong", { text: "تعذر تحميل الإعدادات" }),
            el("button", {
              class: "btn primary",
              text: "إعادة المحاولة",
              onClick: () => loadGuild(id),
            }),
          ),
        );
      }
    }
  }
  function chooseGuild(id) {
    if (id === state.guild.id) return;
    $(".pc3-notice-dialog")?.close();
    if (dirty() || onboardingDirty()) {
      const back = el("div", {
          class: "modal-back",
          role: "dialog",
          "aria-modal": "true",
        }),
        m = el(
          "div",
          { class: "modal" },
          el("h2", { text: "لديك تعديلات غير محفوظة" }),
          el("p", { text: "ماذا تريد قبل الانتقال إلى سيرفر آخر؟" }),
        ),
        a = el("div", { class: "modal-actions" });
      a.append(
        el("button", {
          class: "save",
          text: "حفظ",
          onClick: async () => {
            await saveAll();
            if (!dirty() && !onboardingDirty()) {
              back.remove();
              loadGuild(id);
            }
          },
        }),
        el("button", {
          text: "تجاهل",
          onClick: () => {
            back.remove();
            loadGuild(id);
          },
        }),
        el("button", { text: "البقاء", onClick: () => back.remove() }),
      );
      m.append(a);
      back.append(m);
      document.body.append(back);
    } else loadGuild(id);
  }
  function openSSE(id) {
    state.source = new EventSource(`api/guild/${id}/events`);
    state.source.addEventListener("settings", (e) => {
      if (state.guild?.id !== id) return;
      const d = JSON.parse(e.data);
      if (state.revision != null && d.revision <= state.revision) return;
      const wasDirty = dirty();
      adopt(d, true);
      renderPage();
      if (!wasDirty) toast("تم تحديث الإعدادات من جلسة أخرى", "info", 2600);
    });
    state.source.addEventListener("ping", (e) => {
      const d = JSON.parse(e.data);
      updatePing(d.online ? "online" : "offline", d.latency_ms);
    });
    state.source.addEventListener("expired", redirect);
    state.source.addEventListener("action", (e) => {
      if (state.guild?.id !== id) return;
      const payload = JSON.parse(e.data);
      state.actions = [{ ...payload, timestamp: new Date().toISOString() }, ...(state.actions || [])].slice(0, 100);
      refreshLiveActionPanels();
    });
    state.source.onerror = () => {
      updatePing("wait");
      setOffline(true);
    };
  }
  // Network and lifecycle events
  function closeSSE() {
    state.source?.close();
    state.source = null;
  }
  function setOffline(check = false) {
    if (!navigator.onLine || check) {
      state.online = false;
      let x = $(".net-banner");
      if (!x) {
        x = el("div", {
          class: "net-banner",
          text: "⚠️ انقطع الاتصال بالشبكة — الحفظ معطّل مؤقتاً",
        });
        document.body.append(x);
      }
      pc31SyncSaveDock();
    }
  }
  let pc3HealthPending = false;
  async function health() {
    if (pc3HealthPending || document.hidden) return;
    if (!navigator.onLine) {
      setOffline(true);
      return;
    }
    pc3HealthPending = true;
    try {
      const r = await api("api/health");
      if (!r.ok) throw Error();
      state.failures = 0;
      state.online = true;
      $(".net-banner")?.remove();
      pc31SyncSaveDock();
      if (["overview","analytics","moderation","community","system"].includes(state.activeView)) await refreshDashboardStats(state.guild?.id, false);
    } catch (e) {
      state.failures++;
      if (state.failures >= 2) setOffline(true);
    } finally { pc3HealthPending = false; }
  }
  async function start() {
    try {
      const r = await api("api/me"),
        me = await readJson(r, {});
      if (!me.auth) return redirect();
      state.session = me.session;
      try {
        await loadDashboardTheme();
      } catch (error) {
        if (error.message === "unauth") throw error;
        state.themeError = "theme_load_failed";
      }
      const connectedGuilds = (state.session.guilds || []).filter(
        (guild) => guild.bot_present !== false,
      );
      const pendingGuilds = (state.session.guilds || []).filter(
        (guild) => guild.bot_present === false,
      );
      if (!connectedGuilds.length && pendingGuilds.length) {
        const canInvite = state.session.bot_identity_matches_client === true;
        app.replaceChildren(
          el(
            "main",
            { class: "page" },
            el(
              "div",
              { class: "empty access-empty" },
              el("strong", { text: "سيرفراتك جاهزة لإضافة AIGES" }),
              el("span", {
                text: "وجدنا السيرفرات التي تملك فيها صلاحية الإدارة. أضف AIGES إلى السيرفر الذي تريد إدارة إعداداته.",
              }),
              el(
                "div",
                { class: "empty-actions" },
                ...pendingGuilds.map((guild) =>
                  canInvite && guild.invite_url
                    ? el(
                        "a",
                        {
                          class: "invite-button",
                          href: guild.invite_url,
                          target: "_blank",
                          rel: "noopener noreferrer",
                        },
                        `إضافة AIGES إلى ${guild.name}`,
                      )
                    : el("span", {
                        class: "empty-hint",
                        text: guild.name,
                      }),
                ),
                el("button", {
                  class: "btn secondary",
                  type: "button",
                  text: "إعادة فحص السيرفرات",
                  onClick: () => window.location.reload(),
                }),
              ),
              !canInvite
                ? el("small", {
                    class: "empty-hint",
                    text: "تعذر تأكيد هوية البوت الحالية. تحقق من CLIENT_ID قبل إرسال دعوات التثبيت.",
                  })
                : null,
            ),
          ),
        );
        return;
      }
      if (!connectedGuilds.length) {
        const inviteUrl = state.session.invite_url;
        const botReady = state.session.bot_ready === true;
        const guildsChecked = state.session.bot_guilds_checked === true;
        const botGuildCount = Number(state.session.connected_guilds_count || 0);
        const botIdentityMatches = state.session.bot_identity_matches_client;
        const identityMismatch = botIdentityMatches === false;
        const confirmedNoBotGuilds = guildsChecked && botGuildCount === 0;
        const canInvite = confirmedNoBotGuilds && botIdentityMatches === true && Boolean(inviteUrl);
        const statusText = identityMismatch
          ? "إعداد CLIENT_ID لا يطابق معرّف البوت الذي يعمل فعلياً. صحّح إعدادات Discord Developer Portal ومتغيرات Discloud؛ لا تدعُ رابطاً قد يشغّل بوتاً مختلفاً."
          : !guildsChecked
            ? "تعذر تأكيد قائمة سيرفرات البوت من Discord حالياً. لا تعِد دعوة البوت لمجرد ظهور هذه الرسالة؛ تأكد من أن خدمة البوت تعمل ثم أعد الفحص."
            : confirmedNoBotGuilds && botIdentityMatches !== true
              ? "قائمة سيرفرات البوت فارغة، لكن تعذر تأكيد أن CLIENT_ID يطابق هوية البوت العامل. تحقق من إعدادات التطبيق والرمز قبل إعادة الدعوة."
              : confirmedNoBotGuilds
                ? "تم التحقق من Discord، لكن هوية البوت الحالية لا تظهر ضمن أي سيرفر. تأكد من تشغيل النسخة الصحيحة من البوت قبل إعادة الدعوة."
                : botReady
                  ? "البوت متصل، لكن حسابك لا يملك صلاحية الإدارة في السيرفرات المشتركة معه. سجّل الدخول بحساب مالك السيرفر أو حساب لديه Administrator أو Manage Server."
                  : "تم العثور على البوت ضمن سيرفرات، لكن اتصال Discord Gateway لم يكتمل بعد. لا تحتاج إلى دعوة البوت مجدداً؛ أعد الفحص بعد استقرار الاتصال.";
        app.replaceChildren(
          el(
            "main",
            { class: "page" },
            el(
              "div",
              { class: "empty access-empty" },
              el("strong", { text: "تعذر العثور على سيرفر قابل للإدارة" }),
              el("span", { text: statusText }),
              el(
                "div",
                { class: "empty-actions" },
                canInvite
                  ? el(
                      "a",
                      {
                        class: "invite-button",
                        href: inviteUrl,
                        target: "_blank",
                        rel: "noopener noreferrer",
                      },
                      "دعوة البوت إلى سيرفر",
                    )
                  : null,
                el("button", {
                  class: "btn secondary",
                  type: "button",
                  text: "إعادة فحص اتصال البوت",
                  onClick: () => window.location.reload(),
                }),
                (!guildsChecked || botIdentityMatches !== true)
                  ? el("small", {
                      class: "empty-hint",
                      text: "إذا استمرت المشكلة، راجع سجلات تشغيل البوت في Discloud وتأكد أن DISCORD_TOKEN وCLIENT_ID يعودان إلى التطبيق نفسه.",
                    })
                  : null,
              ),
            ),
          ),
        );
        return;
      }
      const id = sessionStorage.getItem("dashboard-guild");
      loadGuild(
        connectedGuilds.some((g) => g.id === id)
          ? id
          : connectedGuilds[0].id,
      );
    } catch (e) {
      if (e.message !== "unauth")
        app.replaceChildren(
          el(
            "main",
            { class: "page" },
            el("div", {
              class: "empty",
              text: "تعذر التحقق من الجلسة. أعد تحميل الصفحة.",
            }),
          ),
        );
    }
  }
  const publicLeaderboardPath = /^\/(?:api\/)?lb\/([^/]+)\/?$/.exec(location.pathname);
  async function renderPublicLeaderboard() {
    document.body.classList.add("public-lb-route");
    const appRoot = $("#app");
    const slug = publicLeaderboardPath ? decodeURIComponent(publicLeaderboardPath[1]) : "";
    const view = { mode: "text", page: 1, userId: "", data: null, loading: true, error: "", request: 0 };
    const fmt = (value) => Number.isFinite(Number(value)) ? new Intl.NumberFormat("ar").format(Number(value)) : "—";
    const initials = (name) => String(name || "؟").trim().slice(0, 1) || "؟";
    const safeDate = (value) => {
      if (!value) return "غير متاح";
      const date = new Date(value);
      return Number.isNaN(date.getTime()) ? String(value) : new Intl.DateTimeFormat("ar", { dateStyle: "medium", timeStyle: "short" }).format(date);
    };
    const avatarNode = (url, name) => {
      const fallback = el("span", { class: "public-lb-avatar-fallback", text: initials(name), "aria-hidden": "true" });
      if (!url) return el("span", { class: "public-lb-avatar" }, fallback);
      const img = el("img", { src: url, alt: "", loading: "lazy" });
      img.addEventListener("error", () => img.replaceWith(fallback), { once: true });
      return el("span", { class: "public-lb-avatar" }, img);
    };
    const heading = () => el("header", { class: "public-lb-top" },
      el("a", { class: "public-lb-brand", href: "/", "aria-label": "AIGES" }, el("span", { class: "public-lb-mark", text: "A" }), el("span", { text: "AIGES" })),
      el("span", { class: "public-lb-tag", text: "COMMUNITY RANKING" }));
    const request = async () => {
      const requestId = ++view.request;
      view.loading = true;
      view.error = "";
      draw();
      const query = new URLSearchParams({ mode: view.mode, page: String(view.page) });
      if (view.userId) query.set("user_id", view.userId);
      try {
        if (!PUBLIC_SLUG_RE.test(slug)) throw Object.assign(new Error("invalid-slug"), { status: 400 });
        const response = await fetch(`${urlMountPrefix}/lb/${encodeURIComponent(slug)}/data?${query}`, {
          method: "GET", headers: { Accept: "application/json" }, credentials: "omit", cache: "no-store",
        });
        let data = null;
        try { data = await response.json(); } catch (_) {}
        if (!response.ok) throw Object.assign(new Error("unavailable"), { status: response.status, data });
        if (!data || !Array.isArray(data.rows)) throw Object.assign(new Error("invalid-response"), { status: 502 });
        if (requestId !== view.request) return;
        view.data = data;
      } catch (error) {
        if (requestId !== view.request) return;
        view.data = null;
        view.error = error.status === 404 || error.status === 400 || error.message === "invalid-slug"
          ? "تعذر العثور على لوحة عامة بهذا الرابط. قد يكون الرابط غير صالح أو أن اللوحة غير متاحة."
          : "تعذر تحميل الترتيب الآن. تحقق من اتصالك وحاول مرة أخرى.";
      } finally {
        if (requestId === view.request) {
          view.loading = false;
          draw();
        }
      }
    };
    const draw = () => {
      if (!appRoot) return;
      const data = view.data;
      const title = data?.server?.name || "لوحة الترتيب";
      const icon = data?.server?.iconUrl
        ? el("img", { src: data.server.iconUrl, alt: "", class: "public-lb-server-icon" })
        : el("span", { class: "public-lb-server-icon public-lb-server-fallback", text: initials(title) });
      const hero = el("section", { class: "public-lb-hero" },
        el("div", { class: "public-lb-orbit public-lb-orbit-one", "aria-hidden": "true" }),
        el("div", { class: "public-lb-orbit public-lb-orbit-two", "aria-hidden": "true" }),
        el("div", { class: "public-lb-server" }, icon,
          el("div", {}, el("span", { class: "public-lb-eyebrow", text: "AIGES / LEADERBOARD" }),
            el("h1", { text: title }), el("p", { text: "الترتيب يُحسم بالنقاط. ابدأ التحدي." }))),
        el("div", { class: "public-lb-hero-index" }, el("span", { text: "RANK" }), el("b", { text: "01—10" })));
      const mode = el("div", { class: "public-lb-modes", role: "tablist", "aria-label": "نوع الترتيب" },
        ...[["text", "النص"], ["voice", "الصوت"]].map(([value, label]) => el("button", {
          type: "button", role: "tab", "aria-selected": String(view.mode === value),
          class: view.mode === value ? "is-active" : "",
          text: label,
          onClick: () => { if (view.mode !== value) { view.mode = value; view.page = 1; request(); } },
        })));
      const summary = data ? el("section", { class: "public-lb-summary", "aria-label": "ملخص السيرفر" },
        ...[
          ["الأعضاء", fmt(data.server?.memberCount)],
          ["حسابات لديها نقاط", fmt(data.summary?.activeMembers)],
          ["إجمالي XP", fmt(data.summary?.totalXp)],
          ["آخر تحديث", safeDate(data.summary?.lastUpdated)],
        ].map(([label, value], i) => el("div", { class: `public-lb-stat public-lb-stat-${i + 1}` },
          el("span", { text: label }), el("b", { text: value })))) : null;
      const controls = el("div", { class: "public-lb-controls" },
        mode,
        el("span", { class: "public-lb-page-caption", text: data ? `صفحة ${fmt(data.page)} من ${fmt(data.totalPages)}` : "أفضل اللاعبين" }));
      const body = view.loading
        ? el("div", { class: "public-lb-loading", role: "status", "aria-label": "جارٍ تحميل الترتيب" },
          ...Array.from({ length: 5 }, (_, i) => el("div", { class: "public-lb-skeleton", style: `--row:${i}` })))
        : view.error
          ? el("div", { class: "public-lb-state public-lb-error", role: "alert" },
            el("span", { class: "public-lb-state-mark", text: "!" }),
            el("h2", { text: "الترتيب غير متاح" }),
            el("p", { text: view.error }),
            el("button", { type: "button", class: "public-lb-retry", text: "إعادة المحاولة", onClick: request }))
          : !data?.rows?.length
            ? el("div", { class: "public-lb-state", role: "status" },
              el("span", { class: "public-lb-state-mark", text: "—" }),
              el("h2", { text: "لا يوجد ترتيب بعد" }),
              el("p", { text: "ستظهر هنا أسماء الأعضاء عند بدء اكتساب النقاط." }))
            : el("div", { class: "public-lb-table-wrap" },
              el("table", { class: "public-lb-table" },
                el("thead", {}, el("tr", {},
                  ...["المركز", "العضو", "المستوى", "XP", "التقدم", view.mode === "text" ? "الرسائل" : "وقت الصوت", "التواصل"].map((label) => el("th", { scope: "col", text: label })))),
                el("tbody", {}, ...data.rows.map((row) => {
                  const removed = row.removed === true;
                  const userName = removed ? "عضو غير متاح" : (row.name || "عضو");
                  const rankTone = Number(row.rank) <= 3 ? ` rank-${row.rank}` : "";
                  const progress = row.progress || {};
                  const percent = Math.max(0, Math.min(100, Number(progress.percentage) || 0));
                  return el("tr", { class: `${removed ? "is-removed" : ""}${rankTone}` },
                    el("td", {}, el("span", { class: "public-lb-rank", text: `#${fmt(row.rank)}` })),
                    el("td", {}, el("div", { class: "public-lb-member" }, avatarNode(removed ? null : row.avatarUrl, userName),
                      el("span", { class: "public-lb-member-name", text: userName }))),
                    el("td", { class: "public-lb-level", "data-label": "المستوى" }, removed ? "—" : fmt(row.level)),
                    el("td", { class: "public-lb-xp", "data-label": "XP" }, removed ? "—" : fmt(row.xp)),
                    el("td", { class: "public-lb-progress-cell", "data-label": "التقدم" },
                      removed ? "—" : el("div", { class: "public-lb-progress" },
                        el("span", { class: "public-lb-progress-track" }, el("i", { style: `width:${percent}%` })),
                        el("small", { text: `${fmt(progress.current)} / ${fmt(progress.required)}` }))),
                    el("td", { class: "public-lb-activity", "data-label": view.mode === "text" ? "الرسائل" : "وقت الصوت" }, removed ? "—" : fmt(row.activityTotal)),
                    el("td", { class: "public-lb-streak", "data-label": "التواصل" }, removed ? "—" : `${fmt(row.streak)} يوم`));
                }))));
      const pages = data && data.totalPages > 1 ? el("nav", { class: "public-lb-pagination", "aria-label": "صفحات الترتيب" },
        el("button", { type: "button", disabled: view.page <= 1 || view.loading, text: "السابق", onClick: () => { view.page--; request(); } }),
        el("span", { text: `${fmt(view.page)} / ${fmt(data.totalPages)}` }),
        el("button", { type: "button", disabled: view.page >= data.totalPages || view.loading, text: "التالي", onClick: () => { view.page++; request(); } })) : null;
      const viewer = el("form", {
        class: "public-lb-lookup",
        onSubmit: (event) => {
          event.preventDefault();
          const input = $("input", event.currentTarget);
          const id = input.value.trim();
          if (!/^\d{17,20}$/.test(id)) {
            input.setAttribute("aria-invalid", "true");
            $(".public-lb-lookup-message", event.currentTarget).textContent = "أدخل معرّف Discord رقميّاً صالحاً.";
            return;
          }
          input.removeAttribute("aria-invalid");
          $(".public-lb-lookup-message", event.currentTarget).textContent = "";
          view.userId = id;
          view.page = 1;
          request();
        },
      },
        el("div", {}, el("span", { class: "public-lb-eyebrow", text: "YOUR POSITION" }), el("h2", { text: "أين ترتيبك؟" }), el("p", { text: "أدخل معرّف Discord الخاص بك للبحث عن مركزك." })),
        el("div", { class: "public-lb-lookup-input" },
          el("input", { type: "text", inputmode: "numeric", dir: "ltr", autocomplete: "off", maxlength: "20", placeholder: "معرّف Discord", value: view.userId, "aria-label": "معرّف Discord الخاص بك" }),
          el("button", { type: "submit", disabled: view.loading, text: "اعثر على ترتيبي" }),
          el("small", { class: "public-lb-lookup-message", role: "status", "aria-live": "polite" })),
        data?.viewerRank ? el("div", { class: "public-lb-viewer-result" },
          avatarNode(data.viewerRank.avatarUrl, data.viewerRank.name),
          el("span", { text: data.viewerRank.name || "عضو" }),
          el("b", { text: `#${fmt(data.viewerRank.rank)}` }),
          el("small", { text: `المستوى ${fmt(data.viewerRank.level)} · ${fmt(data.viewerRank.xp)} XP` })) : null,
        view.userId && data && !data.viewerRank ? el("p", { class: "public-lb-lookup-message", text: "لم يظهر هذا الحساب في ترتيب السيرفر." }) : null);
      appRoot.replaceChildren(el("main", { class: "public-lb-page", dir: "rtl" },
        heading(),
        hero,
        summary,
        el("section", { class: "public-lb-board" },
          el("div", { class: "public-lb-board-heading" },
            el("div", {}, el("span", { class: "public-lb-eyebrow", text: "THE LEADERS" }), el("h2", { text: "المتصدرون" })),
            controls),
          body,
          pages),
        viewer,
        el("footer", { class: "public-lb-footer" }, el("span", {}, "AIGES", el("i", { text: " / " }), "الطموح يبدأ من هنا"), el("span", { text: "لوحة ترتيب مجتمعية" }))));
    };
    await request();
  }
  addEventListener("keydown", (e) => {
    if (publicLeaderboardPath) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s" && state.guild && app.classList.contains("pc3-shell") && (dirty() || onboardingDirty()) && !document.querySelector("dialog[open]")) {
      e.preventDefault(); saveAll(); return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openCommandPalette();
      return;
    }
    if (e.key === "Escape") {
      const palette = $(".command-palette-back");
      if (palette?.open) { palette.close(); return; }
      if ($(".pc3-notice-dialog")?.open) return;
      toggleDrawer(false);
    }
    if (e.key !== "Escape") return;
    document.querySelectorAll(".popover:not([hidden])").forEach((p) => {
      p.hidden = true;
      const trigger = p.parentElement?.querySelector("button");
      trigger?.setAttribute("aria-expanded", "false");
      trigger?.focus();
    });
  });
  addEventListener("pointerdown", (e) => {
    if (publicLeaderboardPath) return;
    document.querySelectorAll(".popover:not([hidden])").forEach((p) => {
      if (!p.parentElement.contains(e.target)) {
        p.hidden = true;
        p.parentElement.querySelector("button")?.setAttribute("aria-expanded", "false");
      }
    });
  });
  if (!publicLeaderboardPath) {
    window.matchMedia("(max-width: 720px)").addEventListener("change", () => {
      if (!isMobileWorkspace()) closeNavigationOverlays();
      syncWorkspaceNavAccessibility();
    });
    document.addEventListener("visibilitychange",()=>{if(!document.hidden)health();});
    addEventListener("online", health);
    addEventListener("offline", () => setOffline(true));
    addEventListener("beforeunload", (e) => {
      closeSSE();
      if (dirty() || onboardingDirty() || state.themeDirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    });
  }
  if (publicLeaderboardPath) {
    renderPublicLeaderboard().catch(() => {
      document.body.classList.add("public-lb-route");
      app?.replaceChildren(el("main", { class: "public-lb-page public-lb-state", role: "alert" },
        el("h1", { text: "تعذر فتح لوحة الترتيب" }),
        el("p", { text: "أعد تحميل الصفحة أو تحقق من الرابط." })));
    });
  } else {
    setInterval(health, 15000);
    setupPwa();
    start();
  }
})();

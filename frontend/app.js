(() => {
  // ---- DOM Elements ----
  const loginView = document.getElementById("login-view");
  const appShell = document.getElementById("app-shell");
  const appMain = document.getElementById("app-main");
  const userBadge = document.getElementById("user-badge");

  const btnAccessQuick = document.getElementById("btn-access-quick");
  const btnNormalQuick = document.getElementById("btn-normal-quick");
  const btnAnnounceLogin = document.getElementById("btn-announce-login");
  const formAccessAuth = document.getElementById("form-access-auth");
  const formNormalAuth = document.getElementById("form-normal-auth");
  const btnAccRegister = document.getElementById("btn-acc-register");
  const btnNormRegister = document.getElementById("btn-norm-register");
  const accErr = document.getElementById("acc-auth-err");
  const normErr = document.getElementById("norm-auth-err");

  const a11yVoiceBar = document.getElementById("a11y-voice-bar");
  const btnA11yMic = document.getElementById("btn-a11y-mic");
  const btnA11yPhoto = document.getElementById("btn-a11y-photo");
  const btnNormalMic = document.getElementById("btn-normal-mic");
  const btnPhotoSearch = document.getElementById("btn-photo-search");
  const photoInput = document.getElementById("photo-input");
  const btnRepeat = document.getElementById("btn-repeat");
  const btnStopSpeak = document.getElementById("btn-stop-speak");
  const voiceLangSel = document.getElementById("voice-lang");
  const voiceSimForm = document.getElementById("voice-sim-form");
  const voiceSimInput = document.getElementById("voice-sim-input");
  const heardLive = document.getElementById("heard-live");
  const spokenLive = document.getElementById("spoken-live");

  const navBtns = document.querySelectorAll(".nav-btn[data-view]");
  const btnLogout = document.getElementById("btn-logout");
  const cartCountEl = document.getElementById("cart-count");
  const notifBadgeEl = document.getElementById("notif-badge");

  const views = {
    search: document.getElementById("view-search"),
    cart: document.getElementById("view-cart"),
    orders: document.getElementById("view-orders"),
    notifications: document.getElementById("view-notifications"),
    admin: document.getElementById("view-admin"),
    demo: document.getElementById("view-demo"),
  };
  const adminStockList = document.getElementById("admin-stock-list");
  const adminOnlyOos = document.getElementById("admin-only-oos");
  const btnOpenDemoFromLogin = document.getElementById("btn-open-demo-from-login");
  const btnDemoBackLogin = document.getElementById("btn-demo-back-login");
  const demoWordInput = document.getElementById("demo-word-input");
  const btnDemoMic = document.getElementById("btn-demo-mic");
  const btnDemoStream = document.getElementById("btn-demo-stream");
  const btnDemoFinish = document.getElementById("btn-demo-finish");
  const btnDemoReset = document.getElementById("btn-demo-reset");
  const demoConfVal = document.getElementById("demo-conf-val");
  const demoConfFill = document.getElementById("demo-conf-fill");
  const demoSearchesVal = document.getElementById("demo-searches-val");
  const demoCommitVal = document.getElementById("demo-commit-val");
  const demoTimeline = document.getElementById("demo-timeline");
  const demoFiltersGrid = document.getElementById("demo-filters-grid");
  const demoProductBox = document.getElementById("demo-product-box");
  const demoProductCard = document.getElementById("demo-product-card");

  const input = document.getElementById("search-input");
  const form = document.getElementById("search-form");
  const suggestList = document.getElementById("suggest-list");
  const spellingBanner = document.getElementById("spelling-banner");
  const filtersBar = document.getElementById("filters-bar");
  const statusLine = document.getElementById("status-line");
  const resultsGrid = document.getElementById("results-grid");
  const similarSection = document.getElementById("similar-section");
  const similarNote = document.getElementById("similar-note");
  const similarGrid = document.getElementById("similar-grid");

  const cartList = document.getElementById("cart-list");
  const cartSummary = document.getElementById("cart-summary");
  const cartTotalText = document.getElementById("cart-total-text");
  const btnPlaceOrder = document.getElementById("btn-place-order");
  const confirmBox = document.getElementById("checkout-confirm-box");
  const confirmMsg = document.getElementById("checkout-confirm-msg");
  const btnConfirmYes = document.getElementById("btn-confirm-yes");
  const btnConfirmNo = document.getElementById("btn-confirm-no");

  const ordersList = document.getElementById("orders-list");
  const notificationsList = document.getElementById("notifications-list");
  const btnMarkRead = document.getElementById("btn-mark-read");

  const modal = document.getElementById("product-modal");
  const modalBody = document.getElementById("modal-body");
  const modalClose = document.getElementById("modal-close");

  const FALLBACK_IMG_DATA =
    "data:image/svg+xml;utf8," +
    encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240"><rect width="320" height="240" rx="12" fill="#edf1f7"/><text x="160" y="125" text-anchor="middle" font-family="sans-serif" font-size="14" fill="#64748b">Product Preview</text></svg>'
    );

  // ---- App State ----
  let authToken = localStorage.getItem("ac_token") || "";
  let currentUser = null;
  let suggestions = [];
  let activeSuggestIdx = -1;
  let suggestTimer = null;
  let lastSpokenText = "";
  let activeSpokenText = "";
  let speechQueue = [];
  let isSpeaking = false;
  let speechEndedAt = 0;
  let seenNotifIds = new Set();
  let notifPollTimer = null;
  let a11yRecognition = null;
  let a11yListeningEnabled = false;
  let a11yRestartTimer = null;

  const BARGE_IN_CMD_RE = /\b(stop|quiet|pause|ruko|chup|repeat|help|next|continue|select|choose|open|add|remove|delete|cart|place|order|checkout|confirm|cancel|yes|no|haan|nahi|search|find|show|notification|notifications)\b/i;
  let voiceState = {
    view: "search",
    results: [],
    selected_index: null,
    selected_product_id: null,
    selected_size: null,
    pending_checkout: false,
    last_spoken: "",
  };

  function isA11y() {
    return currentUser && currentUser.interface_type === "accessibility";
  }

  // ---- Central Speech Synthesis Queue ----
  function stopSpeaking() {
    speechQueue = [];
    isSpeaking = false;
    activeSpokenText = "";
    speechEndedAt = Date.now();
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  }

  function pumpSpeechQueue() {
    if (isSpeaking || !speechQueue.length) return;
    const nextText = speechQueue.shift();
    if (!nextText) {
      pumpSpeechQueue();
      return;
    }
    lastSpokenText = nextText;
    activeSpokenText = nextText;
    if (spokenLive) spokenLive.textContent = nextText;

    if (!("speechSynthesis" in window)) {
      activeSpokenText = "";
      speechEndedAt = Date.now();
      pumpSpeechQueue();
      return;
    }
    try {
      isSpeaking = true;
      const utter = new SpeechSynthesisUtterance(nextText);
      utter.lang = (voiceLangSel && voiceLangSel.value) || "en-IN";
      utter.rate = 1.0;
      utter.onend = () => {
        isSpeaking = false;
        activeSpokenText = "";
        speechEndedAt = Date.now();
        pumpSpeechQueue();
      };
      utter.onerror = () => {
        isSpeaking = false;
        activeSpokenText = "";
        speechEndedAt = Date.now();
        pumpSpeechQueue();
      };
      window.speechSynthesis.speak(utter);
    } catch {
      isSpeaking = false;
      activeSpokenText = "";
      speechEndedAt = Date.now();
    }
  }

  function speak(text, { interrupt = false } = {}) {
    const clean = String(text || "").trim();
    if (!clean) return;
    if (interrupt) {
      stopSpeaking();
    } else if (clean === activeSpokenText || speechQueue.includes(clean)) {
      return;
    }
    speechQueue.push(clean);
    pumpSpeechQueue();
  }

  function enqueueSpeech(text, interrupt = false) {
    speak(text, { interrupt: !!interrupt });
  }

  function speakIfA11y(text, interrupt = true) {
    if (isA11y()) {
      speak(text, { interrupt: !!interrupt });
    }
  }

  // ---- API Helpers ----
  async function apiFetch(url, options = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
    const res = await fetch(url, Object.assign({}, options, { headers }));
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return data;
  }

  // ---- Auth & Routing ----
  function showLoginView() {
    currentUser = null;
    document.body.className = "mode-login";
    loginView.classList.remove("hidden");
    appShell.classList.add("hidden");
    const msg =
      "Welcome to Anticipatory Commerce. Press Tab to reach Enter Accessibility Mode for blind, disabled, or senior citizen shoppers, or choose Normal User.";
    enqueueSpeech(msg, true);
    if (btnAccessQuick) btnAccessQuick.focus();
  }

  async function enterApp(user) {
    currentUser = user;
    loginView.classList.add("hidden");
    appShell.classList.remove("hidden");
    const a11y = isA11y();
    document.body.className = a11y ? "mode-accessibility" : "mode-normal";
    userBadge.textContent = `${user.username} · ${a11y ? "Accessibility Mode (Voice-First)" : "Normal Mode"}`;
    a11yVoiceBar.classList.toggle("hidden", !a11y);

    switchView("search", false);
    await refreshCart();
    // On initial load, populate seenNotifIds silently so existing notifications don't auto-read
    await refreshNotifications(false, false);
    await runSearch("", "typed", true, false);
    if (notifPollTimer) clearInterval(notifPollTimer);
    notifPollTimer = setInterval(() => {
      if (currentUser) refreshNotifications(true, false).catch(() => {});
    }, 4000);

    if (a11y) {
      speak("Welcome to accessibility mode. Say search followed by a product name, or say help.", { interrupt: true });
      startA11yContinuousMic();
      btnA11yMic.focus();
    } else {
      stopA11yContinuousMic();
      input.focus();
    }
  }

  async function doAuth(endpoint, payload, errEl) {
    if (errEl) errEl.textContent = "";
    try {
      const data = await apiFetch(endpoint, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      authToken = data.token;
      localStorage.setItem("ac_token", authToken);
      if (data.redirect_to && window.history && window.history.replaceState) {
        window.history.replaceState({}, "", data.redirect_to);
      }
      await enterApp(data.user);
    } catch (err) {
      if (errEl) errEl.textContent = err.message;
      enqueueSpeech(`Login error: ${err.message}`, true);
    }
  }

  btnAccessQuick.addEventListener("click", () => {
    doAuth("/api/auth/login", { username: "access_demo", password: "demo123" }, accErr);
  });
  btnNormalQuick.addEventListener("click", () => {
    doAuth("/api/auth/login", { username: "normal_demo", password: "demo123" }, normErr);
  });
  btnAnnounceLogin.addEventListener("click", () => {
    enqueueSpeech(
      "Press Tab then Enter on Enter Accessibility Mode for blind, disabled, or senior citizen voice-first shopping, or sign in under Normal User.",
      true
    );
  });

  formAccessAuth.addEventListener("submit", (e) => {
    e.preventDefault();
    doAuth(
      "/api/auth/login",
      {
        username: document.getElementById("acc-user").value,
        password: document.getElementById("acc-pass").value,
      },
      accErr
    );
  });
  btnAccRegister.addEventListener("click", () => {
    doAuth(
      "/api/auth/register",
      {
        username: document.getElementById("acc-user").value,
        password: document.getElementById("acc-pass").value,
        interface_type: "accessibility",
      },
      accErr
    );
  });

  formNormalAuth.addEventListener("submit", (e) => {
    e.preventDefault();
    doAuth(
      "/api/auth/login",
      {
        username: document.getElementById("norm-user").value,
        password: document.getElementById("norm-pass").value,
      },
      normErr
    );
  });
  btnNormRegister.addEventListener("click", () => {
    doAuth(
      "/api/auth/register",
      {
        username: document.getElementById("norm-user").value,
        password: document.getElementById("norm-pass").value,
        interface_type: "normal",
      },
      normErr
    );
  });

  btnLogout.addEventListener("click", async () => {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
    } catch {
      // ignore
    }
    authToken = "";
    localStorage.removeItem("ac_token");
    seenNotifIds = new Set();
    if (notifPollTimer) {
      clearInterval(notifPollTimer);
      notifPollTimer = null;
    }
    stopA11yContinuousMic();
    stopSpeaking();
    if (window.history && window.history.replaceState) {
      window.history.replaceState({}, "", "/login");
    }
    showLoginView();
  });

  // ---- View Switching & Focus Management ----
  function switchView(name, announce = true) {
    Object.entries(views).forEach(([k, el]) => {
      el.classList.toggle("hidden", k !== name);
    });
    navBtns.forEach((b) => b.classList.toggle("active", b.dataset.view === name));
    voiceState.view = name;
    const heading = views[name] ? views[name].querySelector(".view-heading") : null;
    if (heading) {
      heading.setAttribute("tabindex", "-1");
      heading.focus();
      if (announce) speakIfA11y(heading.textContent, true);
    }
  }

  navBtns.forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = btn.dataset.view;
      switchView(target, true);
      if (target === "cart") await refreshCart(true);
      if (target === "orders") await refreshOrders(true);
      if (target === "notifications") await refreshNotifications(true, true);
      if (target === "admin") await refreshAdminStock();
    });
  });

  // ---- Autocomplete ----
  function hideSuggestions() {
    suggestList.classList.add("hidden");
    input.setAttribute("aria-expanded", "false");
    activeSuggestIdx = -1;
  }

  function renderSuggestions(items) {
    suggestions = items || [];
    activeSuggestIdx = -1;
    suggestList.innerHTML = "";
    if (!suggestions.length) {
      hideSuggestions();
      return;
    }
    suggestions.forEach((s, idx) => {
      const li = document.createElement("li");
      li.className = "suggest-item";
      li.setAttribute("role", "option");
      li.dataset.index = String(idx);

      const textSpan = document.createElement("span");
      textSpan.textContent = s.text;
      const kindSpan = document.createElement("span");
      kindSpan.className = "suggest-kind";
      kindSpan.textContent = s.kind;

      li.appendChild(textSpan);
      li.appendChild(kindSpan);
      li.addEventListener("mousedown", (e) => {
        e.preventDefault();
        selectSuggestion(idx);
      });
      suggestList.appendChild(li);
    });
    suggestList.classList.remove("hidden");
    input.setAttribute("aria-expanded", "true");
    if (isA11y() && input.value.trim()) {
      const preview = suggestions.slice(0, 5).map((s) => s.text).join(", ");
      enqueueSpeech(`${suggestions.length} suggestions: ${preview}`, true);
    }
  }

  function highlightSuggestion() {
    const nodes = suggestList.querySelectorAll(".suggest-item");
    nodes.forEach((n, idx) => n.classList.toggle("active", idx === activeSuggestIdx));
    if (isA11y() && activeSuggestIdx >= 0 && suggestions[activeSuggestIdx]) {
      enqueueSpeech(suggestions[activeSuggestIdx].text, true);
    }
  }

  function selectSuggestion(idx) {
    if (idx < 0 || idx >= suggestions.length) return;
    input.value = suggestions[idx].text;
    hideSuggestions();
    runSearch(input.value, "typed", true, true);
  }

  async function fetchSuggestions(q) {
    if (!q.trim()) {
      hideSuggestions();
      return;
    }
    try {
      const data = await apiFetch(`/api/suggest?q=${encodeURIComponent(q)}&limit=8`);
      renderSuggestions(data.suggestions || []);
    } catch {
      hideSuggestions();
    }
  }

  input.addEventListener("input", () => {
    clearTimeout(suggestTimer);
    suggestTimer = setTimeout(() => fetchSuggestions(input.value), 110);
  });

  input.addEventListener("keydown", (e) => {
    if (suggestList.classList.contains("hidden") || !suggestions.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      activeSuggestIdx = (activeSuggestIdx + 1) % suggestions.length;
      highlightSuggestion();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      activeSuggestIdx = activeSuggestIdx <= 0 ? suggestions.length - 1 : activeSuggestIdx - 1;
      highlightSuggestion();
    } else if (e.key === "Enter" && activeSuggestIdx >= 0) {
      e.preventDefault();
      selectSuggestion(activeSuggestIdx);
    } else if (e.key === "Escape") {
      hideSuggestions();
    }
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".input-wrap")) hideSuggestions();
  });

  // ---- Search Rendering ----
  function renderFilters(filters) {
    filtersBar.innerHTML = "";
    const entries = Object.entries(filters || {}).filter(([, v]) => v !== null && v !== undefined);
    if (!entries.length) {
      filtersBar.classList.add("hidden");
      return;
    }
    entries.forEach(([k, v]) => {
      const pill = document.createElement("span");
      pill.className = "filter-pill";
      pill.textContent = k === "max_price" ? `max_price <= ₹${v}` : `${k}: ${v}`;
      filtersBar.appendChild(pill);
    });
    filtersBar.classList.remove("hidden");
  }

  function createProductCard(p, indexOneBased) {
    const card = document.createElement("article");
    card.className = "product-card";
    card.setAttribute("aria-label", `Option ${indexOneBased}: ${p.title}`);
    if (p.speech_text) card.dataset.speechText = p.speech_text;

    let selectedId = p.product_id;
    let selectedSize = p.selected_size || "";
    const variants = p.variants || [{ product_id: p.product_id, size: selectedSize, in_stock: p.in_stock !== false, subscribed: !!p.subscribed }];
    let activeVar = variants[0];

    const top = document.createElement("div");
    const imgSrc = p.image_url || FALLBACK_IMG_DATA;
    const imgAlt = p.image_alt || `${p.title}, ${p.colour} ${p.category}`;
    top.innerHTML = `
      <div class="product-img-wrap">
        <img class="product-img" src="${escapeHtml(imgSrc)}" alt="${escapeHtml(imgAlt)}" loading="lazy" decoding="async" />
      </div>
      <div class="card-top">
        <span class="cat-badge">${escapeHtml(p.category)}</span>
        <span class="badge-group">
          ${p.is_similar ? '<span class="similar-badge">Similar</span>' : ""}
          <span class="oos-badge ${activeVar.in_stock !== false ? "hidden" : ""}">Out of stock</span>
        </span>
      </div>
      <div class="product-use">${escapeHtml(p.use || "")}</div>
      <h3 class="card-title">${escapeHtml(p.title)}</h3>
      <div class="card-meta">${escapeHtml(p.brand)} · ${escapeHtml(p.colour)}</div>
      <p class="card-desc">${escapeHtml(p.description)}</p>
    `;
    const oosBadge = top.querySelector(".oos-badge");
    const imgEl = top.querySelector("img.product-img");
    if (imgEl) {
      imgEl.addEventListener("error", () => {
        if (imgEl.src !== FALLBACK_IMG_DATA) imgEl.src = FALLBACK_IMG_DATA;
      });
    }

    const bottom = document.createElement("div");
    bottom.style.display = "flex";
    bottom.style.flexDirection = "column";
    bottom.style.gap = "8px";

    const priceRow = document.createElement("div");
    priceRow.className = "card-price-row";
    const priceSpan = document.createElement("span");
    priceSpan.className = "price";
    priceSpan.textContent = `₹${Number(p.price).toLocaleString("en-IN")}`;
    const pidSpan = document.createElement("span");
    pidSpan.className = "pid-tag";
    pidSpan.textContent = selectedId;
    priceRow.appendChild(priceSpan);
    priceRow.appendChild(pidSpan);
    bottom.appendChild(priceRow);

    const restockBar = document.createElement("div");
    restockBar.className = "restock-bar hidden";
    const restockText = document.createElement("span");
    const restockBtn = document.createElement("button");
    restockBtn.type = "button";
    restockBtn.className = "restock-btn";
    restockBar.appendChild(restockText);
    restockBar.appendChild(restockBtn);

    const addBtn = document.createElement("button");
    addBtn.type = "button";
    addBtn.className = "add-cart-btn";

    function syncStockUI() {
      const inStk = activeVar.in_stock !== false;
      oosBadge.classList.toggle("hidden", inStk);
      addBtn.disabled = !inStk;
      addBtn.textContent = inStk ? "Add to Cart" : "Out of Stock";
      if (inStk) {
        restockBar.classList.add("hidden");
      } else {
        restockBar.classList.remove("hidden");
        if (activeVar.subscribed) {
          restockText.textContent = "Notify me when available (Active)";
          restockBtn.textContent = "Opt out";
        } else {
          restockText.textContent = "Restock alert off";
          restockBtn.textContent = "Notify me when available";
        }
      }
    }

    restockBtn.addEventListener("click", async () => {
      const endpoint = activeVar.subscribed ? "/api/restock/unsubscribe" : "/api/restock/subscribe";
      try {
        const resp = await apiFetch(endpoint, {
          method: "POST",
          body: JSON.stringify({ product_id: selectedId }),
        });
        activeVar.subscribed = !!resp.subscribed;
        syncStockUI();
        speakIfA11y(
          activeVar.subscribed
            ? `Subscribed to restock alerts for ${p.title}.`
            : `Opted out of restock alerts for ${p.title}.`,
          true
        );
      } catch (err) {
        speakIfA11y(`Restock error: ${err.message}`, true);
      }
    });

    const sizedVariants = variants.filter((v) => v.size);
    if (sizedVariants.length) {
      const sizeRow = document.createElement("div");
      sizeRow.className = "size-row";
      const lbl = document.createElement("span");
      lbl.className = "size-label";
      lbl.textContent = "Size:";
      sizeRow.appendChild(lbl);

      sizedVariants.forEach((v, idx) => {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = "size-pill" + (idx === 0 ? " active" : "");
        pill.textContent = v.size + (v.in_stock === false ? " (OOS)" : "");
        pill.setAttribute("aria-label", `Select size ${v.size}${v.in_stock === false ? ", out of stock" : ""}`);
        pill.addEventListener("click", () => {
          sizeRow.querySelectorAll(".size-pill").forEach((b) => b.classList.remove("active"));
          pill.classList.add("active");
          activeVar = v;
          selectedId = v.product_id;
          selectedSize = v.size;
          pidSpan.textContent = selectedId;
          syncStockUI();
          speakIfA11y(
            `Selected size ${v.size} for ${p.title}${v.in_stock === false ? ", currently out of stock" : ""}`,
            true
          );
        });
        sizeRow.appendChild(pill);
      });
      bottom.appendChild(sizeRow);
    }

    bottom.appendChild(restockBar);
    syncStockUI();

    const actions = document.createElement("div");
    actions.className = "card-actions";
    addBtn.addEventListener("click", () => addToCart(selectedId, p.title, selectedSize));

    const detailBtn = document.createElement("button");
    detailBtn.type = "button";
    detailBtn.className = "detail-btn";
    detailBtn.textContent = "Details";
    detailBtn.addEventListener("click", () => openProductModal(selectedId));

    actions.appendChild(addBtn);
    actions.appendChild(detailBtn);
    bottom.appendChild(actions);

    card.appendChild(top);
    card.appendChild(bottom);
    return card;
  }

  function renderSearchResponse(data, announce = true) {
    if (data.was_corrected) {
      spellingBanner.innerHTML = "";
      const txt1 = document.createTextNode("Showing results for ");
      const strong = document.createElement("strong");
      strong.textContent = data.corrected_query;
      const txt2 = document.createTextNode(". Search instead for ");
      const origBtn = document.createElement("button");
      origBtn.type = "button";
      origBtn.textContent = data.original_query;
      origBtn.addEventListener("click", () => runSearch(data.original_query, data.source, false, true));
      const qm = document.createTextNode("?");
      spellingBanner.append(txt1, strong, txt2, origBtn, qm);
      spellingBanner.classList.remove("hidden");
    } else {
      spellingBanner.classList.add("hidden");
    }

    renderFilters(data.filters);
    statusLine.textContent = `[${data.source}] ${data.message}`;

    resultsGrid.innerHTML = "";
    (data.products || []).forEach((p, idx) => resultsGrid.appendChild(createProductCard(p, idx + 1)));

    similarGrid.innerHTML = "";
    if (!data.exact_match && data.similar_products && data.similar_products.length) {
      similarNote.textContent = data.relaxed_filters.length ? `Relaxed: ${data.relaxed_filters.join(", ")}` : "";
      data.similar_products.forEach((p, idx) => similarGrid.appendChild(createProductCard(p, idx + 1)));
      similarSection.classList.remove("hidden");
    } else {
      similarSection.classList.add("hidden");
    }

    const activeItems = data.exact_match ? (data.products || []) : (data.similar_products || []);
    voiceState.results = activeItems;
    voiceState.selected_index = activeItems.length === 1 ? 0 : null;
    voiceState.selected_product_id = activeItems.length === 1 ? activeItems[0].product_id : null;
    voiceState.selected_size = activeItems.length === 1 ? (activeItems[0].selected_size || "") : null;

    if (announce && isA11y()) {
      const ordWords = ["First", "Second", "Third"];
      const parts = [];
      if (data.was_corrected) parts.push(`Showing results for ${data.corrected_query}.`);
      parts.push(`I found ${activeItems.length} product${activeItems.length === 1 ? "" : "s"}.`);
      activeItems.slice(0, 3).forEach((p, i) => parts.push(`${ordWords[i]}, Option ${i + 1}: ${p.speech_text}.`));
      if (activeItems.length > 3) {
        parts.push("Say 'next' for more, or 'select first' to choose one.");
      } else if (activeItems.length > 0) {
        parts.push("Say 'select first' to choose one.");
      }
      speak(parts.join(" "), { interrupt: true });
    }
  }

  async function runSearch(query, source = "typed", useSpelling = true, announce = true) {
    try {
      const data = await apiFetch("/api/search", {
        method: "POST",
        body: JSON.stringify({ query, source, use_spelling: useSpelling, limit: 24 }),
      });
      renderSearchResponse(data, announce);
    } catch (err) {
      statusLine.textContent = `Search error: ${err.message}`;
      speakIfA11y(`Search error: ${err.message}`, true);
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    hideSuggestions();
    runSearch(input.value, "typed", true, true);
  });

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      input.value = chip.dataset.q;
      hideSuggestions();
      runSearch(input.value, "typed", true, true);
    });
  });

  // ---- Modal ----
  async function openProductModal(productId) {
    try {
      const item = await apiFetch(`/api/product/${encodeURIComponent(productId)}`);
      const sizesText = item.sizes && item.sizes.length ? item.sizes.join(", ") : "One size";
      const imgSrc = item.image_url || FALLBACK_IMG_DATA;
      const imgAlt = item.image_alt || `${item.title}, ${item.colour} ${item.category}`;
      modalBody.innerHTML = `
        <div class="product-img-wrap" style="margin-bottom:12px;">
          <img class="product-img" src="${escapeHtml(imgSrc)}" alt="${escapeHtml(imgAlt)}" loading="lazy" />
        </div>
        <span class="cat-badge">${escapeHtml(item.category)}</span>
        <div class="product-use" style="margin-top:6px;">${escapeHtml(item.use || "")}</div>
        <h2 id="modal-title" style="margin:6px 0 4px;">${escapeHtml(item.title)}</h2>
        <p class="card-meta" style="margin-top:0;">${escapeHtml(item.brand)} · ${escapeHtml(item.colour)} · ID: <code>${escapeHtml(item.product_id)}</code></p>
        <p class="price">₹${Number(item.price).toLocaleString("en-IN")}</p>
        <p>${escapeHtml(item.description)}</p>
        <p class="card-meta"><strong>Available sizes:</strong> ${escapeHtml(sizesText)}</p>
      `;
      modal.classList.remove("hidden");
      modalClose.focus();
      speakIfA11y(item.speech_text, true);
    } catch {
      // ignore
    }
  }

  modalClose.addEventListener("click", () => modal.classList.add("hidden"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.add("hidden");
  });

  // ---- Cart / Checkout / Orders / Notifications ----
  async function addToCart(productId, title, size) {
    try {
      const cart = await apiFetch("/api/cart/add", {
        method: "POST",
        body: JSON.stringify({ product_id: productId, quantity: 1 }),
      });
      renderCart(cart);
      const msg = `Added ${title}${size ? `, size ${size}` : ""} to cart. Cart total ${cart.total_price} rupees.`;
      statusLine.textContent = msg;
      speakIfA11y(msg, true);
    } catch (err) {
      speakIfA11y(`Could not add to cart: ${err.message}`, true);
    }
  }

  function renderCart(cart) {
    cartCountEl.textContent = String(cart.total_quantity || 0);
    cartList.innerHTML = "";
    const items = cart.items || [];
    if (!items.length) {
      cartList.innerHTML = '<div class="list-card">Your cart is empty.</div>';
      cartSummary.classList.add("hidden");
      confirmBox.classList.add("hidden");
      return;
    }
    items.forEach((it) => {
      const row = document.createElement("div");
      row.className = "list-card";
      row.innerHTML = `
        <div>
          <strong>${escapeHtml(it.title)}</strong>
          <div class="card-meta">${escapeHtml(it.colour)}${it.size ? ` · Size ${escapeHtml(it.size)}` : ""} · ₹${Number(it.price).toLocaleString("en-IN")} × ${it.quantity}</div>
        </div>
        <div class="auth-actions">
          <button type="button" class="ghost-btn" data-act="dec">-</button>
          <button type="button" class="ghost-btn" data-act="inc">+</button>
          <button type="button" class="ghost-btn" data-act="rm">Remove</button>
        </div>
      `;
      row.querySelector('[data-act="dec"]').addEventListener("click", () => updateCartItem(it.cart_item_id, it.quantity - 1));
      row.querySelector('[data-act="inc"]').addEventListener("click", () => updateCartItem(it.cart_item_id, it.quantity + 1));
      row.querySelector('[data-act="rm"]').addEventListener("click", () => removeCartItem(it.cart_item_id));
      cartList.appendChild(row);
    });
    cartTotalText.textContent = `Total (${cart.total_quantity} item${cart.total_quantity === 1 ? "" : "s"}): ₹${Number(cart.total_price).toLocaleString("en-IN")}`;
    cartSummary.classList.remove("hidden");
  }

  async function refreshCart(announce = false) {
    const cart = await apiFetch("/api/cart");
    renderCart(cart);
    if (announce && isA11y()) {
      const msg = cart.items.length
        ? `Your cart has ${cart.total_quantity} items totaling ${cart.total_price} rupees.`
        : "Your cart is empty.";
      enqueueSpeech(msg, false);
    }
    return cart;
  }

  async function updateCartItem(itemId, qty) {
    const cart = await apiFetch("/api/cart/update", {
      method: "POST",
      body: JSON.stringify({ item_id: itemId, quantity: qty }),
    });
    renderCart(cart);
    speakIfA11y(`Cart updated. Total ${cart.total_price} rupees.`, true);
  }

  async function removeCartItem(itemId) {
    const cart = await apiFetch(`/api/cart/${itemId}`, { method: "DELETE" });
    renderCart(cart);
    speakIfA11y(`Item removed from cart. Total ${cart.total_price} rupees.`, true);
  }

  async function completeCheckout() {
    try {
      const order = await apiFetch("/api/orders/checkout", { method: "POST" });
      confirmBox.classList.add("hidden");
      voiceState.pending_checkout = false;
      await refreshCart();
      await refreshOrders();
      await refreshNotifications(true);
      switchView("orders", false);
      const msg = `Order confirmed! Order ID ${order.order_id} placed for ${order.total_price} rupees.`;
      speakIfA11y(msg, true);
    } catch (err) {
      speakIfA11y(`Checkout error: ${err.message}`, true);
    }
  }

  btnPlaceOrder.addEventListener("click", () => {
    if (isA11y()) {
      const msg = `${cartTotalText.textContent}. Say yes to confirm or click Yes, Confirm Order.`;
      confirmMsg.textContent = msg;
      confirmBox.classList.remove("hidden");
      voiceState.pending_checkout = true;
      btnConfirmYes.focus();
      enqueueSpeech(msg, true);
    } else {
      completeCheckout();
    }
  });
  btnConfirmYes.addEventListener("click", completeCheckout);
  btnConfirmNo.addEventListener("click", () => {
    confirmBox.classList.add("hidden");
    voiceState.pending_checkout = false;
    speakIfA11y("Order cancelled.", true);
  });

  async function refreshOrders(announce = false) {
    const data = await apiFetch("/api/orders");
    const orders = data.orders || [];
    ordersList.innerHTML = "";
    if (!orders.length) {
      ordersList.innerHTML = '<div class="list-card">No orders placed yet.</div>';
      if (announce && isA11y()) enqueueSpeech("You have no orders yet.", false);
      return;
    }
    orders.forEach((o) => {
      const card = document.createElement("div");
      card.className = "list-card";
      const itemsSummary = (o.items || []).map((i) => `${i.title}${i.size ? ` (${i.size})` : ""} × ${i.quantity}`).join(", ");
      card.innerHTML = `
        <div>
          <strong>Order ${escapeHtml(o.order_id)}</strong> · <span class="similar-badge">${escapeHtml(o.status)}</span>
          <div class="card-meta">${escapeHtml(itemsSummary)}</div>
          <div class="card-meta">${escapeHtml(o.created_at)}</div>
        </div>
        <div class="price">₹${Number(o.total_price).toLocaleString("en-IN")}</div>
      `;
      ordersList.appendChild(card);
    });
    if (announce && isA11y()) {
      enqueueSpeech(`You have ${orders.length} order(s). Latest order ${orders[0].order_id} for ${orders[0].total_price} rupees.`, false);
    }
  }

  async function refreshNotifications(speakNew = false, announceAll = false) {
    const data = await apiFetch("/api/notifications");
    const list = data.notifications || [];
    notifBadgeEl.textContent = String(data.unread_count || 0);
    notificationsList.innerHTML = "";
    if (!list.length) {
      notificationsList.innerHTML = '<div class="list-card">No notifications.</div>';
    } else {
      list.forEach((n) => {
        const card = document.createElement("div");
        card.className = "list-card" + (n.is_read ? "" : " unread");
        card.innerHTML = `
          <div>
            <strong>${escapeHtml(n.title)}</strong>
            <div>${escapeHtml(n.message)}</div>
            <div class="card-meta">${escapeHtml(n.created_at)}</div>
          </div>
          <span class="cat-badge">${n.is_read ? "Read" : "Unread"}</span>
        `;
        notificationsList.appendChild(card);
      });
    }

    if (isA11y()) {
      if (announceAll && list.length) {
        const summary = list.slice(0, 5).map((n, i) => `Notification ${i + 1}: ${n.title}. ${n.message}`).join(" ");
        enqueueSpeech(`You have ${data.unread_count} unread notifications. ${summary}`, false);
      } else if (speakNew) {
        list
          .filter((n) => !n.is_read && !seenNotifIds.has(n.id))
          .forEach((n) => {
            seenNotifIds.add(n.id);
            enqueueSpeech(`Notification: ${n.title}. ${n.message}`, false);
          });
      }
    }
    list.forEach((n) => seenNotifIds.add(n.id));
  }

  btnMarkRead.addEventListener("click", async () => {
    await apiFetch("/api/notifications/read", { method: "POST" });
    await refreshNotifications(false, false);
    speakIfA11y("All notifications marked as read.", true);
  });

  // ---- Photo Search ----
  async function runPhotoSearch(file) {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    const headers = {};
    if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
    try {
      const res = await fetch("/api/photo-search", { method: "POST", headers, body: fd });
      const data = await res.json();
      switchView("search", false);
      if (!data.recognised) {
        statusLine.textContent = data.message || "Could not recognise this photo.";
        resultsGrid.innerHTML = "";
        similarSection.classList.add("hidden");
        speakIfA11y(data.speak_text || data.message, true);
        return;
      }
      renderSearchResponse(data, false);
      statusLine.textContent = `[photo · ${data.method}] ${data.message}`;
      if (isA11y()) {
        enqueueSpeech(data.speak_text || data.message, true);
      }
    } catch (err) {
      statusLine.textContent = `Photo search error: ${err.message}`;
      speakIfA11y(`Photo search error: ${err.message}`, true);
    } finally {
      photoInput.value = "";
    }
  }

  btnPhotoSearch.addEventListener("click", () => photoInput.click());
  if (btnA11yPhoto) btnA11yPhoto.addEventListener("click", () => photoInput.click());
  photoInput.addEventListener("change", () => {
    if (photoInput.files && photoInput.files[0]) {
      runPhotoSearch(photoInput.files[0]);
    }
  });

  // ---- Admin / Demo Stock Panel ----
  async function refreshAdminStock() {
    if (!adminStockList) return;
    const onlyOos = !!(adminOnlyOos && adminOnlyOos.checked);
    const data = await apiFetch(`/api/admin/stock?limit=40&only_oos=${onlyOos}`);
    const items = data.items || [];
    adminStockList.innerHTML = "";
    items.forEach((it) => {
      const row = document.createElement("div");
      row.className = "list-card";
      row.innerHTML = `
        <div>
          <strong>${escapeHtml(it.title)}</strong> <span class="pid-tag">${escapeHtml(it.product_id)}</span>
          <div class="card-meta">${escapeHtml(it.category)} · ${escapeHtml(it.colour)}${it.size ? ` · Size ${escapeHtml(it.size)}` : ""} · ₹${it.price} · Subscribers: ${it.subscriber_count}</div>
        </div>
        <div class="auth-actions">
          <span class="${it.in_stock ? "similar-badge" : "oos-badge"}">${it.in_stock ? "In Stock" : "Out of Stock"}</span>
          <button type="button" class="ghost-btn">${it.in_stock ? "Mark Out of Stock" : "Restock Now"}</button>
        </div>
      `;
      row.querySelector("button").addEventListener("click", async () => {
        await apiFetch("/api/admin/stock/toggle", {
          method: "POST",
          body: JSON.stringify({ product_id: it.product_id }),
        });
        await refreshAdminStock();
        await refreshNotifications(true, false);
      });
      adminStockList.appendChild(row);
    });
  }
  if (adminOnlyOos) adminOnlyOos.addEventListener("change", refreshAdminStock);

  // ---- Voice Command & Web Speech Recognition ----
  function stopA11yContinuousMic() {
    a11yListeningEnabled = false;
    if (a11yRestartTimer) {
      clearTimeout(a11yRestartTimer);
      a11yRestartTimer = null;
    }
    if (a11yRecognition) {
      try {
        a11yRecognition.onend = null;
        a11yRecognition.stop();
      } catch {
        // ignore
      }
      a11yRecognition = null;
    }
    if (btnA11yMic) btnA11yMic.classList.remove("listening");
  }

  function handleA11yRecognitionChunk(transcript, isFinal) {
    const clean = (transcript || "").trim();
    if (!clean) return;
    if (heardLive) heardLive.textContent = `Heard: ${clean}`;

    // Echo guard: ignore speaker echo while speaking or within 350ms cooldown unless a known command word is heard
    const inSpeechOrCooldown = isSpeaking || (Date.now() - speechEndedAt < 350);
    if (inSpeechOrCooldown && !BARGE_IN_CMD_RE.test(clean)) {
      return;
    }

    // Immediate barge-in silence as soon as user starts speaking a real command/utterance
    stopSpeaking();
    const isInstantStop = /^(?:stop|stop speaking|quiet|pause|ruko|chup)$/i.test(clean);
    if (isFinal || isInstantStop) {
      if (voiceSimInput) voiceSimInput.value = clean;
      sendVoiceTranscript(clean);
    }
  }

  function startA11yContinuousMic() {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) return;
    stopA11yContinuousMic();
    a11yListeningEnabled = true;

    const launch = (langOverride) => {
      if (!a11yListeningEnabled || !isA11y()) return;
      const rec = new SpeechRec();
      rec.lang = langOverride || (voiceLangSel && voiceLangSel.value) || "en-IN";
      rec.continuous = true;
      rec.interimResults = true;
      rec.maxAlternatives = 1;
      a11yRecognition = rec;
      btnA11yMic.classList.add("listening");

      rec.onspeechstart = () => {
        // Barge-in: immediately silence TTS when user begins speaking
        stopSpeaking();
      };

      rec.onresult = (event) => {
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const r = event.results[i];
          const text = r?.[0]?.transcript || "";
          handleA11yRecognitionChunk(text, !!r.isFinal);
        }
      };

      rec.onerror = (ev) => {
        if (ev && ev.error === "language-not-supported" && rec.lang !== "hi-IN") {
          a11yRecognition = null;
          launch("hi-IN");
          return;
        }
        if (ev && (ev.error === "not-allowed" || ev.error === "service-not-allowed")) {
          a11yListeningEnabled = false;
          btnA11yMic.classList.remove("listening");
        }
      };

      rec.onend = () => {
        btnA11yMic.classList.remove("listening");
        if (a11yListeningEnabled && isA11y()) {
          a11yRestartTimer = setTimeout(() => launch(), 180);
        }
      };

      try {
        rec.start();
      } catch {
        btnA11yMic.classList.remove("listening");
      }
    };

    launch();
  }

  async function sendVoiceTranscript(transcript) {
    if (!transcript || !transcript.trim()) return;
    if (heardLive) heardLive.textContent = `Heard: ${transcript.trim()}`;
    try {
      const res = await apiFetch("/api/voice/command", {
        method: "POST",
        body: JSON.stringify({ transcript, state: voiceState }),
      });
      voiceState = res.state || voiceState;

      if (res.action === "stop") {
        stopSpeaking();
        return;
      }
      if (res.action === "repeat") {
        speak(res.speak_text, { interrupt: true });
        return;
      }
      if (res.search) {
        input.value = res.search.original_query || transcript;
        renderSearchResponse(res.search, false);
      }
      if (res.cart) renderCart(res.cart);
      if (res.notifications) await refreshNotifications(false, false);
      if (res.action === "order_placed") await refreshOrders(false);

      if (res.view && views[res.view]) {
        switchView(res.view, false);
      }
      if (res.action === "confirm_checkout") {
        confirmMsg.textContent = res.speak_text;
        confirmBox.classList.remove("hidden");
      } else if (res.action === "checkout_cancelled" || res.action === "order_placed") {
        confirmBox.classList.add("hidden");
      }

      if (res.speak_text) {
        speak(res.speak_text, { interrupt: true });
      }
    } catch (err) {
      speak(`Voice command error: ${err.message}`, { interrupt: true });
    }
  }

  function startSpeechRecognition(btnEl, onTranscript) {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      const typedFallback = window.prompt("SpeechRecognition unavailable in this browser. Enter voice transcript:");
      if (typedFallback) onTranscript(typedFallback);
      return;
    }
    const rec = new SpeechRec();
    rec.lang = (voiceLangSel && voiceLangSel.value) || "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    btnEl.classList.add("listening");
    rec.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript || "";
      onTranscript(transcript);
    };
    rec.onerror = (ev) => {
      speakIfA11y(`Voice input error: ${ev.error || "microphone unavailable"}`, true);
    };
    rec.onend = () => {
      btnEl.classList.remove("listening");
    };
    rec.start();
  }

  btnNormalMic.addEventListener("click", () => {
    startSpeechRecognition(btnNormalMic, (transcript) => {
      input.value = transcript;
      runSearch(transcript, "voice", true, true);
    });
  });

  btnA11yMic.addEventListener("click", () => {
    stopSpeaking();
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      const typedFallback = window.prompt("SpeechRecognition unavailable in this browser. Enter voice transcript:");
      if (typedFallback) {
        voiceSimInput.value = typedFallback;
        sendVoiceTranscript(typedFallback);
      }
      return;
    }
    startA11yContinuousMic();
  });

  // Expose testable Accessibility voice controller hooks without altering Normal UI
  window.__a11yVoice = {
    speak,
    stopSpeaking,
    getSpeechState: () => ({ isSpeaking, queueLength: speechQueue.length, lastSpokenText }),
    simulateUserSpeechStart: () => stopSpeaking(),
    simulateRecognitionResult: (text, isFinal = true) => handleA11yRecognitionChunk(text, isFinal),
  };

  voiceSimForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const txt = voiceSimInput.value.trim();
    if (!txt) return;
    voiceSimInput.value = "";
    sendVoiceTranscript(txt);
  });

  btnRepeat.addEventListener("click", () => {
    enqueueSpeech(lastSpokenText || "Nothing to repeat yet.", true);
  });
  btnStopSpeak.addEventListener("click", stopSpeaking);

  // Global keyboard shortcuts in Accessibility Mode
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      stopSpeaking();
      if (!modal.classList.contains("hidden")) modal.classList.add("hidden");
    }
    if (isA11y() && e.altKey && e.key.toLowerCase() === "r") {
      e.preventDefault();
      enqueueSpeech(lastSpokenText || "Nothing to repeat yet.", true);
    }
    if (isA11y() && e.altKey && e.key.toLowerCase() === "m") {
      e.preventDefault();
      btnA11yMic.click();
    }
  });

  function escapeHtml(s) {
    return String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  // ---- Judge Demo Panel (Live Streaming Word-by-Word Agent) ----
  let demoSessionId = null;
  let demoObservedCount = 0;
  let demoWordsSent = [];
  let demoStreamTimer = null;

  function renderDemoFilters(filters, confs) {
    const keys = ["category", "colour", "size", "brand", "max_price"];
    demoFiltersGrid.innerHTML = "";
    keys.forEach((k) => {
      const val = filters ? filters[k] : null;
      const conf = confs && confs[k] ? Math.round(confs[k] * 100) : 0;
      const tile = document.createElement("div");
      tile.className = "demo-filter-tile" + (val !== null && val !== undefined ? " active" : "");
      tile.innerHTML = `
        <div class="metric-label">${k}</div>
        <div style="font-weight:700;font-size:1.05rem;">${val !== null && val !== undefined ? escapeHtml(String(val)) : "—"}</div>
        <div class="card-meta">conf: ${conf}%</div>
      `;
      demoFiltersGrid.appendChild(tile);
    });
  }

  async function resetDemoSession() {
    if (demoStreamTimer) {
      clearTimeout(demoStreamTimer);
      demoStreamTimer = null;
    }
    const resp = await apiFetch("/api/demo/start", { method: "POST" });
    demoSessionId = resp.session_id;
    demoObservedCount = 0;
    demoWordsSent = [];
    demoTimeline.innerHTML = '<span class="subtitle">Ready. Type words or click Stream Word-by-Word.</span>';
    demoConfVal.textContent = "0%";
    demoConfFill.style.width = "0%";
    demoSearchesVal.textContent = "0";
    demoCommitVal.textContent = "Waiting...";
    demoProductBox.classList.add("hidden");
    demoProductCard.innerHTML = "";
    renderDemoFilters({}, {});
  }

  async function sendDemoWord(word) {
    const clean = (word || "").trim();
    if (!clean) return;
    if (!demoSessionId) await resetDemoSession();
    const res = await apiFetch("/api/demo/word", {
      method: "POST",
      body: JSON.stringify({ session_id: demoSessionId, word: clean }),
    });
    demoObservedCount = res.step;
    demoWordsSent.push(res);

    if (demoWordsSent.length === 1) demoTimeline.innerHTML = "";
    const pill = document.createElement("span");
    pill.className = "word-pill" + (res.commit ? " committed" : "");
    pill.textContent = res.commit ? `${res.word} [COMMIT ${res.commit}]` : res.word;
    demoTimeline.appendChild(pill);

    const pct = Math.round((res.confidence || 0) * 100);
    demoConfVal.textContent = `${pct}%`;
    demoConfFill.style.width = `${pct}%`;
    demoSearchesVal.textContent = String(res.searches);
    renderDemoFilters(res.filters, res.filter_confidences);

    if (res.commit) {
      demoCommitVal.textContent = `Committed ${res.commit} at word #${res.step} ("${res.word}")`;
      if (res.product) {
        demoProductBox.classList.remove("hidden");
        demoProductCard.innerHTML = "";
        demoProductCard.appendChild(createProductCard(res.product, 1));
      }
    }
  }

  async function finishDemoSession() {
    if (!demoSessionId) return;
    const res = await apiFetch("/api/demo/finish", {
      method: "POST",
      body: JSON.stringify({ session_id: demoSessionId }),
    });
    demoSearchesVal.textContent = String(res.searches);
    if (res.final_product_id) {
      demoCommitVal.textContent = res.committed_at
        ? `Committed ${res.committed_id} @ word #${res.committed_at} · Final: ${res.final_product_id}`
        : `Final at finish(): ${res.final_product_id}`;
    } else {
      demoCommitVal.textContent = "No matching product";
    }
    if (res.product) {
      demoProductBox.classList.remove("hidden");
      demoProductCard.innerHTML = "";
      demoProductCard.appendChild(createProductCard(res.product, 1));
    }
  }

  async function openStandaloneDemo() {
    loginView.classList.add("hidden");
    appShell.classList.remove("hidden");
    if (!currentUser) {
      document.body.className = "mode-normal";
      userBadge.textContent = "Judge Demo Mode (Standalone)";
      a11yVoiceBar.classList.add("hidden");
      btnDemoBackLogin.classList.remove("hidden");
    }
    switchView("demo", false);
    await resetDemoSession();
    demoWordInput.focus();
  }

  if (btnOpenDemoFromLogin) {
    btnOpenDemoFromLogin.addEventListener("click", openStandaloneDemo);
  }
  if (btnDemoBackLogin) {
    btnDemoBackLogin.addEventListener("click", showLoginView);
  }

  // Live word-by-word feeding while typing (triggered on Space)
  demoWordInput.addEventListener("input", async () => {
    const val = demoWordInput.value;
    if (!val.endsWith(" ")) return;
    const words = val.trim().split(/\s+/).filter(Boolean);
    while (demoObservedCount < words.length) {
      await sendDemoWord(words[demoObservedCount]);
    }
  });

  btnDemoStream.addEventListener("click", async () => {
    const words = demoWordInput.value.trim().split(/\s+/).filter(Boolean);
    if (!words.length) return;
    await resetDemoSession();
    let idx = 0;
    async function stepNext() {
      if (idx >= words.length) {
        await finishDemoSession();
        return;
      }
      await sendDemoWord(words[idx]);
      idx += 1;
      demoStreamTimer = setTimeout(stepNext, 220);
    }
    stepNext();
  });

  btnDemoFinish.addEventListener("click", async () => {
    const words = demoWordInput.value.trim().split(/\s+/).filter(Boolean);
    while (demoObservedCount < words.length) {
      await sendDemoWord(words[demoObservedCount]);
    }
    await finishDemoSession();
  });

  btnDemoReset.addEventListener("click", async () => {
    demoWordInput.value = "";
    await resetDemoSession();
  });

  document.querySelectorAll(".demo-preset").forEach((btn) => {
    btn.addEventListener("click", () => {
      demoWordInput.value = btn.dataset.q;
      btnDemoStream.click();
    });
  });

  // Voice Demo Mic: feeds each recognised word as it is spoken (interim + final results)
  btnDemoMic.addEventListener("click", async () => {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      const typed = window.prompt("SpeechRecognition unavailable. Enter spoken request to stream:");
      if (typed) {
        demoWordInput.value = typed;
        btnDemoStream.click();
      }
      return;
    }
    await resetDemoSession();
    const rec = new SpeechRec();
    rec.lang = (voiceLangSel && voiceLangSel.value) || "en-IN";
    rec.interimResults = true;
    rec.continuous = false;
    btnDemoMic.classList.add("listening");

    rec.onresult = async (ev) => {
      const transcript = Array.from(ev.results).map((r) => r[0].transcript).join(" ").trim();
      demoWordInput.value = transcript;
      const words = transcript.split(/\s+/).filter(Boolean);
      const isFinal = ev.results[ev.results.length - 1].isFinal;
      // Feed completed words immediately; wait for final on the trailing in-progress word
      const limit = isFinal ? words.length : Math.max(0, words.length - 1);
      while (demoObservedCount < limit) {
        await sendDemoWord(words[demoObservedCount]);
      }
      if (isFinal) {
        await finishDemoSession();
      }
    };
    rec.onend = () => btnDemoMic.classList.remove("listening");
    rec.onerror = () => btnDemoMic.classList.remove("listening");
    rec.start();
  });

  // ---- Boot ----
  (async function boot() {
    if (window.location.pathname === "/demo") {
      await openStandaloneDemo();
      return;
    }
    if (authToken) {
      try {
        const me = await apiFetch("/api/auth/me");
        await enterApp(me.user);
        return;
      } catch {
        authToken = "";
        localStorage.removeItem("ac_token");
      }
    }
    showLoginView();
  })();
})();

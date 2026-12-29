/* =====================================================================
   AI Product Experience — Customer / Kiosk Controller (/)
   - Public, zero-clutter showroom experience (no Admin links!)
   - Language selection ONLY (English / हिन्दी)
   - Real product photos + real-time product view tracking
   - Hybrid STT (Gemini Audio STT + browser Web Speech fallback)
   - Parallel demo_action switching + barge-in interrupt + idle auto-reset
   ===================================================================== */

(() => {
  const state = {
    lang: "en",
    categories: [],
    products: [],
    activeCategory: "all",
    activeProduct: null,
    activeStageIdx: 0,
    sessionId: null,
    ws: null,
    isPaused: false,
    pausedAudio: false,
    walkthroughActive: false,
    walkthroughAudioUrl: null,
    walkthroughNarration: "",
    resumeBookmark: null,
    answeringQuestion: false,
    startDelayTimer: null,
    demoSeqId: 0,
    isRecording: false,
    mediaRecorder: null,
    recordedChunks: [],
    speechRec: null,
    liveTranscript: "",
    vadTimer: null,
    vadCtx: null,
    vadStream: null,
    hasSpoken: false,
    lastSpeechAt: 0,
    activeAudio: null,
    activeVideo: null,
    useDidAvatar: false,
    echoEnabled: false,
    echoActive: false,
    didCreditsExhausted: false,
    avatarPromises: new Map(),
    audioCtx: null,
    rafId: null,
    demoTimer: null,
    idleTimer: null,
    idleSeconds: 120,
    gender: "female",
  };

  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  function toast(msg) {
    const t = $("k-toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => t.classList.add("hidden"), 3200);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
    return data;
  }

  const LANG_META = {
    en: { label: "English", speech: "en-IN" },
    hi: { label: "हिन्दी", speech: "hi-IN" },
    de: { label: "Deutsch", speech: "de-DE" },
    fr: { label: "Français", speech: "fr-FR" },
    es: { label: "Español", speech: "es-ES" },
  };

  const I18N = {
    en: {
      wTitle: "Welcome!",
      wSub: "Tap to explore &<br/>talk to our AI Product Expert",
      wCta: "Start Exploring",
      all: "All",
      viewDemo: "Talk with Our Agent →",
      chatTitle: "Live Conversation",
      askMe: "Ask Me",
      tapPrompt: "Tap the mic and ask anything",
      listening: "Listening... Speak now",
      thinking: "Thinking...",
      speaking: "Speaking...",
      presenting: "Presenting...",
      resuming: "Resuming demo...",
      autoSend: (s) => `Auto-sending in ${s}s...`,
      startingIn: (s) => `Starting demo in ${s}s...`,
      stopped: "Stopped — click Resume to continue",
      stopBtn: "⏸ Pause Demo",
      resumeBtn: "▶ Resume",
      typePlaceholder: "Type a question...",
      welcomeDemo: (name) => `Welcome! Here is the live demo of ${name}.`,
    },
    hi: {
      wTitle: "स्वागत है!",
      wSub: "प्रोडक्ट देखने के लिए टैप करें और<br/>हमारे AI एक्सपर्ट से बात करें",
      wCta: "खोजना शुरू करें",
      all: "सभी",
      viewDemo: "हमारे एजेंट से बात करें →",
      chatTitle: "लाइव बातचीत",
      askMe: "मुझसे पूछें",
      tapPrompt: "माइक दबाएं और कुछ भी पूछें",
      listening: "सुन रहे हैं... अभी बोलें",
      thinking: "सोच रहे हैं...",
      speaking: "बोल रहे हैं...",
      presenting: "प्रस्तुत कर रहे हैं...",
      resuming: "वापस डेमो जारी कर रहे हैं...",
      autoSend: (s) => `चुप हैं — ${s} सेकंड में भेज रहे हैं...`,
      startingIn: (s) => `${s} सेकंड में डेमो शुरू हो रहा है...`,
      stopped: "रोका गया — जारी रखने के लिए Resume दबाएं",
      stopBtn: "■ रोकें",
      resumeBtn: "▶ जारी रखें",
      typePlaceholder: "हिन्दी या अंग्रेज़ी में सवाल लिखें...",
      welcomeDemo: (name) => `नमस्ते! ${name} के लाइव डेमो में आपका स्वागत है।`,
    },
    de: {
      wTitle: "Willkommen!",
      wSub: "Tippen Sie, um zu entdecken &<br/>mit unserem KI-Produktexperten zu sprechen",
      wCta: "Jetzt entdecken",
      all: "Alle",
      viewDemo: "Mit unserem Agenten sprechen →",
      chatTitle: "Live-Gespräch",
      askMe: "Frag mich",
      tapPrompt: "Mikrofon tippen und fragen",
      listening: "Ich höre zu... Sprechen Sie jetzt",
      thinking: "Ich überlege...",
      speaking: "Spricht...",
      presenting: "Präsentiert...",
      resuming: "Demo wird fortgesetzt...",
      autoSend: (s) => `Sende in ${s}s...`,
      startingIn: (s) => `Demo startet in ${s}s...`,
      stopped: "Gestoppt — Weiter zum Fortsetzen",
      stopBtn: "■ Stopp",
      resumeBtn: "▶ Weiter",
      typePlaceholder: "Frage auf Deutsch eingeben...",
      welcomeDemo: (name) => `Willkommen zur Live-Demo von ${name}.`,
    },
    fr: {
      wTitle: "Bienvenue !",
      wSub: "Touchez pour explorer &<br/>parler à notre expert produit IA",
      wCta: "Commencer",
      all: "Tous",
      viewDemo: "Parler à notre agent →",
      chatTitle: "Conversation en direct",
      askMe: "Demandez-moi",
      tapPrompt: "Appuyez sur le micro pour poser une question",
      listening: "Écoute en cours... Parlez maintenant",
      thinking: "Réflexion...",
      speaking: "Parle...",
      presenting: "Présentation...",
      resuming: "Reprise de la démo...",
      autoSend: (s) => `Envoi dans ${s}s...`,
      startingIn: (s) => `La démo commence dans ${s}s...`,
      stopped: "Arrêté — cliquez sur Reprendre",
      stopBtn: "■ Arrêter",
      resumeBtn: "▶ Reprendre",
      typePlaceholder: "Tapez une question en français...",
      welcomeDemo: (name) => `Bienvenue dans la démo en direct de ${name}.`,
    },
    es: {
      wTitle: "¡Bienvenido!",
      wSub: "Toca para explorar y<br/>hablar con nuestro experto IA",
      wCta: "Empezar a explorar",
      all: "Todos",
      viewDemo: "Hablar con nuestro agente →",
      chatTitle: "Conversación en vivo",
      askMe: "Pregúntame",
      tapPrompt: "Toca el micrófono y pregunta lo que quieras",
      listening: "Escuchando... Habla ahora",
      thinking: "Pensando...",
      speaking: "Hablando...",
      presenting: "Presentando...",
      resuming: "Reanudando la demo...",
      autoSend: (s) => `Enviando en ${s}s...`,
      startingIn: (s) => `La demo comienza en ${s}s...`,
      stopped: "Detenido — pulsa Reanudar",
      stopBtn: "■ Detener",
      resumeBtn: "▶ Reanudar",
      typePlaceholder: "Escribe una pregunta en español...",
      welcomeDemo: (name) => `¡Bienvenido a la demostración en vivo de ${name}!`,
    },
  };

  function closeAllLangMenus() {
    document.querySelectorAll(".lang-dd-menu").forEach((m) => m.classList.add("hidden"));
  }

  function applyLang(lang) {
    state.lang = LANG_META[lang] ? lang : "en";
    const meta = LANG_META[state.lang];
    document.querySelectorAll(".lang-dd-label").forEach((el) => (el.textContent = meta.label));
    document.querySelectorAll(".lang-dd-item").forEach((b) => b.classList.toggle("active", b.dataset.lang === state.lang));
    closeAllLangMenus();

    const t = I18N[state.lang];
    $("w-title").textContent = t.wTitle;
    $("w-subtitle").innerHTML = t.wSub;
    $("w-cta").textContent = t.wCta;
    $("d-chat-title").textContent = t.chatTitle;
    if ($("ask-fab-label")) $("ask-fab-label").textContent = t.askMe || "Ask Me";
    $("d-type-input").placeholder = t.typePlaceholder;
    setStopButtonState(state.isPaused);
    if (!state.isRecording && !state.activeAudio) $("d-status-text").textContent = t.tapPrompt;
    renderCategoryPills();
    renderCatalogue();
    if (state.activeProduct) {
      renderActiveStage(false);
    }
  }

  function showScreen(name) {
    ["welcome", "catalogue", "demo"].forEach((s) => $(`screen-${s}`).classList.toggle("active", s === name));
    if (name !== "demo") {
      toggleChatDrawer(false);
      if (state.isRecording) {
        state.isRecording = false;
        cleanupVAD();
        $("btn-d-mic").classList.remove("recording");
        try { state.mediaRecorder?.stop(); } catch {}
      }
      stopAllAudio();
    }
    resetIdleTimer();
  }

  function resetIdleTimer() {
    clearTimeout(state.idleTimer);
    if (!state.idleSeconds || state.idleSeconds <= 0) return;
    state.idleTimer = setTimeout(() => {
      if (!$("screen-welcome").classList.contains("active") && !state.isRecording && !state.activeAudio) {
        stopAllAudio();
        showScreen("welcome");
      }
    }, state.idleSeconds * 1000);
  }

  async function init() {
    bindEvents();
    const updateClock = () => {
      const el = $("d-clock");
      if (el) el.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    };
    updateClock();
    setInterval(updateClock, 30000);
    try {
      const [cfg, prods] = await Promise.all([api("/api/public/config"), api("/api/products")]);
      state.categories = cfg.categories || [];
      state.products = prods.products || [];
      state.gender = cfg.settings?.default_presenter_gender || "female";
      state.idleSeconds = Number(cfg.settings?.idle_reset_seconds ?? 120);
      state.useDidAvatar = Boolean(cfg.settings?.use_did_avatar);
      state.echoEnabled = Boolean(cfg.settings?.echo_enabled);
      if (cfg.settings?.default_language && LANG_META[cfg.settings.default_language]) {
        applyLang(cfg.settings.default_language);
      } else {
        applyLang("en");
      }
    } catch (err) {
      toast(err.message);
    }
  }

  function bindEvents() {
    document.addEventListener("pointerdown", (e) => {
      resetIdleTimer();
      if (!e.target.closest(".lang-dd-wrap")) closeAllLangMenus();
    });
    document.addEventListener("keydown", resetIdleTimer);

    document.querySelectorAll("[data-lang-dd-toggle]").forEach((btn) =>
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const menu = btn.closest(".lang-dd-wrap").querySelector(".lang-dd-menu");
        const wasOpen = !menu.classList.contains("hidden");
        closeAllLangMenus();
        if (!wasOpen) menu.classList.remove("hidden");
      })
    );
    document.querySelectorAll(".lang-dd-item").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        applyLang(b.dataset.lang);
        if (state.activeProduct && $("screen-demo").classList.contains("active")) {
          playWalkthroughStage(state.activeStageIdx, state.activeStageIdx === 0);
        }
      })
    );
    $("btn-start-exploring").addEventListener("click", () => showScreen("catalogue"));
    $("btn-cat-home").addEventListener("click", () => showScreen("welcome"));
    $("cat-brand-home").addEventListener("click", () => showScreen("welcome"));
    $("btn-demo-home").addEventListener("click", () => { window.VoxDemoEcho?.close(); state.echoActive = false; showScreen("welcome"); });
    $("btn-demo-back").addEventListener("click", () => { window.VoxDemoEcho?.close(); state.echoActive = false; showScreen("catalogue"); });

    $("k-search-input").addEventListener("input", () => renderCatalogue());

    $("btn-d-stop").addEventListener("click", toggleStopResume);
    $("btn-d-mic").addEventListener("click", toggleMic);
    $("btn-d-compare").addEventListener("click", openCompare);
    $("btn-d-specs").addEventListener("click", openSpecs);

    $("btn-d-send").addEventListener("click", submitTyped);
    $("avatar-play-btn")?.addEventListener("click", () => {
      const vid = $("d-avatar-video");
      if (!vid || !vid.getAttribute("src")) return;
      state.isPaused = false;
      state.pausedAudio = false;
      setStopButtonState(false);
      $("avatar-play-btn")?.classList.add("hidden");
      vid.muted = false;
      vid.play()
        .then(() => setStatus(I18N[state.lang]?.speaking || "Speaking...", true))
        .catch(() => {});
    });
    $("d-avatar-video")?.addEventListener("click", () => {
      if (state.activeVideo) toggleStopResume();
    });
    $("btn-toggle-chat").addEventListener("click", () => toggleChatDrawer());
    $("btn-close-chat").addEventListener("click", () => toggleChatDrawer(false));
    const subToggle = $("toggle-subtitles");
    if (subToggle) {
      subToggle.addEventListener("change", () => {
        $("d-subtitle-wrap")?.classList.toggle("hidden", !subToggle.checked);
      });
    }
    $("d-type-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); submitTyped(); }
    });

    document.querySelectorAll("[data-close]").forEach((b) =>
      b.addEventListener("click", () => $(b.dataset.close).classList.add("hidden"))
    );
  }

  // -------------------------------------------------------------------
  // Catalogue
  // -------------------------------------------------------------------
  function renderCategoryPills() {
    const wrap = $("k-category-pills");
    const list = [{ key: "all", name: I18N[state.lang].all }, ...state.categories];
    wrap.innerHTML = list
      .map((c) => `<button type="button" class="k-cat-pill ${c.key === state.activeCategory ? "active" : ""}" data-cat="${esc(c.key)}">${esc(c.name)}</button>`)
      .join("");
    wrap.querySelectorAll(".k-cat-pill").forEach((b) =>
      b.addEventListener("click", () => {
        state.activeCategory = b.dataset.cat;
        renderCategoryPills();
        renderCatalogue();
      })
    );
  }

  function renderCatalogue() {
    const grid = $("k-product-grid");
    const q = ($("k-search-input")?.value || "").trim().toLowerCase();
    const filtered = state.products.filter((p) => {
      const catOk = state.activeCategory === "all" || p.category_key === state.activeCategory;
      const qOk = !q || p.name.toLowerCase().includes(q) || (p.tagline || "").toLowerCase().includes(q) || (p.brand || "").toLowerCase().includes(q);
      return catOk && qOk;
    });
    if (!filtered.length) {
      grid.innerHTML = `<p style="color:#64748b;grid-column:1/-1;text-align:center;padding:30px;">No matching products found.</p>`;
      return;
    }
    grid.innerHTML = filtered
      .map(
        (p) => `
      <article class="k-prod-card">
        <div class="k-prod-img-wrap">
          <img src="${esc(p.image_url || "/static/assets/prod_smart_tv.jpg")}" alt="${esc(p.name)}" loading="lazy" />
        </div>
        <h3>${esc(p.name)}</h3>
        <p class="k-prod-sub">${esc((p.tagline || p.category_name || "").slice(0, 68))}</p>
        <div class="k-prod-price">${esc(p.price_display || "Explore")}</div>
        <button type="button" class="btn-view-demo" data-open="${esc(p.key)}">${I18N[state.lang].viewDemo}</button>
      </article>`
      )
      .join("");
    grid.querySelectorAll("[data-open]").forEach((b) =>
      b.addEventListener("click", () => openProductDemo(b.dataset.open))
    );
  }

  // -------------------------------------------------------------------
  // Live Interactive Demo & Voice Room
  // -------------------------------------------------------------------
  async function openProductDemo(key) {
    try {
      stopAllAudio();
      if (!state.useDidAvatar) {
        api("/api/public/config")
          .then((cfg) => { state.useDidAvatar = Boolean(cfg.settings?.use_did_avatar); })
          .catch(() => {});
      }
      const prodRes = await api(`/api/products/${key}`);
      state.activeProduct = prodRes.product;
      state.activeStageIdx = 0;
      state.isPaused = false;
      state.resumeBookmark = null;
      state.walkthroughAudioUrl = null;
      state.walkthroughNarration = "";
      state.answeringQuestion = false;

      const sessRes = await api("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product_key: key, preferred_lang: state.lang, presenter_gender: state.gender }),
      });
      state.sessionId = sessRes.session.session_id;
      // Record real product view for Admin Daily/Monthly/Yearly analytics
      api("/api/views", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product_key: key, session_id: state.sessionId, language: state.lang }),
      }).catch(() => {});

      connectWS(state.sessionId);
      // Connect real-time D-ID Echo LiveKit room if configured (falls back cleanly to cached Talks MP4!)
      state.echoActive = false;
      if (state.echoEnabled && window.VoxDemoEcho) {
        window.VoxDemoEcho.connect(state.sessionId, key, $("d-avatar-video"), () => {
          state.echoActive = false;
        }).then((ok) => { state.echoActive = Boolean(ok); });
      }

      $("d-product-name").textContent = state.activeProduct.name;
      $("d-product-price").textContent = state.activeProduct.price_display || "";

      const chips = state.activeProduct.suggested_questions || [];
      $("d-suggested-chips").innerHTML = chips
        .map((c) => `<button type="button" class="d-chip" data-q="${esc(c.text)}">${esc(c.text)}</button>`)
        .join("");
      $("d-suggested-chips").querySelectorAll(".d-chip").forEach((c) =>
        c.addEventListener("click", () => askQuestion(c.dataset.q))
      );

      $("d-chat-list").innerHTML = `
        <div class="c-msg bot">
          ${state.lang === "hi"
            ? `नमस्ते! <strong>${esc(state.activeProduct.name)}</strong> के लाइव डेमो में आपका स्वागत है। माइक दबाएं और कोई भी सवाल पूछें!`
            : `Welcome to <strong>${esc(state.activeProduct.name)}</strong>! Tap the mic and ask anything in English or Hindi.`}
        </div>`;

      renderStagePills();
      renderActiveStage(false);
      setStopButtonState(false);
      toggleChatDrawer(false);
      showScreen("demo");
      scheduleAutoStartDemo();
    } catch (err) {
      toast(err.message);
    }
  }

  function setStopButtonState(isStopped) {
    const btn = $("btn-d-stop");
    if (!btn) return;
    const t = I18N[state.lang] || I18N.en;
    if (isStopped) {
      btn.textContent = t.resumeBtn;
      btn.style.background = "linear-gradient(90deg, #059669, #10b981)";
      btn.style.borderColor = "transparent";
      btn.style.color = "#fff";
    } else {
      btn.textContent = t.stopBtn;
      btn.style.background = "";
      btn.style.borderColor = "";
      btn.style.color = "";
    }
  }

  function scheduleAutoStartDemo() {
    clearInterval(state.startDelayTimer);
    state.demoSeqId += 1;
    const mySeq = state.demoSeqId;
    state.isPaused = false;
    state.pausedAudio = false;
    state.walkthroughActive = true;
    setStopButtonState(false);

    let secs = 3;
    const t = I18N[state.lang] || I18N.en;
    setStatus(t.startingIn(secs), true);
    // Start prefetching Slide 1 immediately during the 3s countdown!
    prefetchAvatarSlide(0, true);

    state.startDelayTimer = setInterval(() => {
      if (mySeq !== state.demoSeqId || state.isPaused || state.isRecording) {
        clearInterval(state.startDelayTimer);
        state.startDelayTimer = null;
        return;
      }
      secs -= 1;
      if (secs <= 0) {
        clearInterval(state.startDelayTimer);
        state.startDelayTimer = null;
        playWalkthroughStage(0, true);
      } else {
        setStatus((I18N[state.lang] || I18N.en).startingIn(secs), true);
      }
    }, 1000);
  }

  function buildSlideNarration(idx, includeWelcome = false) {
    const scenes = state.activeProduct?.scenes || [];
    const sc = scenes[idx];
    if (!sc) return { narration: "", needsTranslate: false };
    const lang = state.lang;
    const t = I18N[lang] || I18N.en;
    let narration = (lang === "hi" ? sc.narration_hi : sc.narration_en) || sc.narration_en || "";
    const needsTranslate = lang === "de" || lang === "fr" || lang === "es";
    const wantWelcome = idx === 0 && (includeWelcome || !needsTranslate);
    if (wantWelcome && !needsTranslate) {
      const hasWelcome = /welcome|नमस्ते|स्वागत/i.test(narration);
      if (!hasWelcome) {
        narration = `${t.welcomeDemo(state.activeProduct.name)} ${narration}`;
      }
    } else if (includeWelcome && idx === 0 && needsTranslate) {
      narration = `Welcome! Here is the live demo of ${state.activeProduct.name}. ${narration}`;
    }
    return { narration: narration.slice(0, 640), needsTranslate };
  }

  function requestAvatarTalk(text, lang) {
    const srcImg = state.gender === "male" ? "presenter_male.jpg" : "presenter_showroom_waist.jpg";
    const clean = String(text || "").trim().slice(0, 640);
    const cacheKey = `${srcImg}|${lang}|${state.gender}|${clean}`;
    if (state.avatarPromises.has(cacheKey)) return state.avatarPromises.get(cacheKey);
    const prom = api("/api/avatar/talk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: clean,
        language: lang,
        presenter_gender: state.gender,
        source_image: srcImg,
      }),
    }).catch((err) => {
      state.avatarPromises.delete(cacheKey);
      return { ok: false, error: err?.message || "Network error" };
    });
    // Remove failed entries so future retries work; keep successful entries instant!
    prom.then((res) => { if (!res?.ok) state.avatarPromises.delete(cacheKey); });
    state.avatarPromises.set(cacheKey, prom);
    return prom;
  }

  function prefetchAvatarSlide(idx, includeWelcome = false) {
    if (!state.useDidAvatar || state.didCreditsExhausted) return;
    const scenes = state.activeProduct?.scenes || [];
    if (idx < 0 || idx >= scenes.length) return;
    const { narration, needsTranslate } = buildSlideNarration(idx, includeWelcome);
    if (!narration || needsTranslate) return;
    requestAvatarTalk(narration, state.lang);
  }

  async function playWalkthroughStage(idx, includeWelcome = false) {
    const scenes = state.activeProduct?.scenes || [];
    if (!scenes.length || idx >= scenes.length) {
      state.walkthroughActive = false;
      setStatus(I18N[state.lang].tapPrompt, false);
      return;
    }

    const mySeq = ++state.demoSeqId;
    state.activeStageIdx = idx;
    state.isPaused = false;
    state.pausedAudio = false;
    state.walkthroughActive = true;
    setStopButtonState(false);
    renderActiveStage(true);

    const sc = scenes[idx];
    const lang = state.lang;
    const t = I18N[lang] || I18N.en;
    const { narration, needsTranslate } = buildSlideNarration(idx, includeWelcome);

    $("d-caption-text").textContent = narration;
    setStatus(t.presenting, true);

    const onStageFinished = () => {
      if (mySeq !== state.demoSeqId || state.isPaused || !state.walkthroughActive || state.isRecording) return;
      if (idx + 1 < scenes.length) {
        state.demoTimer = setTimeout(() => playWalkthroughStage(idx + 1, false), 650);
      } else {
        state.walkthroughActive = false;
        setStatus(I18N[state.lang].tapPrompt, false);
      }
    };

    // When Real-Time D-ID Echo is connected, stream Edge TTS MP3 straight to LiveKit!
    if (state.echoActive && window.VoxDemoEcho) {
      try {
        const res = await api("/api/tts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text: narration,
            language: lang,
            presenter_gender: state.gender,
            translate: needsTranslate,
            cache_key: `${state.activeProduct.key}:${sc.stage_key}:${lang}:${state.gender}:${includeWelcome ? "w" : "s"}`,
          }),
        });
        if (mySeq !== state.demoSeqId || state.isPaused || state.isRecording) return;
        if (res.spoken_text) $("d-caption-text").textContent = res.spoken_text;
        state.walkthroughAudioUrl = res.audio_url;
        state.walkthroughNarration = res.spoken_text || narration;
        state.answeringQuestion = false;
        if (res.audio_url) {
          const streamed = await window.VoxDemoEcho.streamAudio(res.audio_url, true);
          if (streamed) {
            const estMs = Math.max(3000, Math.min(22000, (res.spoken_text || narration).split(/\s+/).length * 360));
            setStatus(I18N[lang]?.speaking || "Speaking...", true);
            state.demoTimer = setTimeout(onStageFinished, estMs);
            return;
          }
        }
      } catch (err) {
        console.warn("[Echo] Stream fallback to Talks/TTS:", err);
      }
    }

    // Play D-ID real-human lip-sync video on ALL demo slides (always checks local cache first!)
    if (state.useDidAvatar && !needsTranslate) {
      setStatus(lang === "hi" ? "लाइव प्रेज़ेंटर तैयार हो रहा है..." : "Activating live presenter...", true);
      try {
        const av = await requestAvatarTalk(narration, lang);
        if (mySeq !== state.demoSeqId || state.isPaused || state.isRecording) return;
        if (av.ok && av.video_url) {
          state.walkthroughAudioUrl = av.video_url;
          state.walkthroughNarration = narration;
          state.answeringQuestion = false;
          // Look-ahead prefetch: render NEXT slide while THIS slide plays -> 0s gap!
          prefetchAvatarSlide(idx + 1, false);
          playTalkingAvatarVideo(av.video_url, lang, onStageFinished);
          return;
        }
        if (!state.didCreditsExhausted && (av.status_code === 402 || /exhausted/i.test(String(av.error || "")))) {
          state.didCreditsExhausted = true;
          toast("Playing cached presenter clips — uncached slides use fast AI voice.");
        }
        console.warn("[Avatar] D-ID unavailable:", av.error);
      } catch (err) {
        console.warn("[Avatar] D-ID request failed:", err);
      }
    }

    try {
      const res = await api("/api/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: narration,
          language: lang,
          presenter_gender: state.gender,
          translate: needsTranslate,
          cache_key: `${state.activeProduct.key}:${sc.stage_key}:${lang}:${state.gender}:${includeWelcome ? "w" : "s"}`,
        }),
      });
      if (mySeq !== state.demoSeqId || state.isPaused || state.isRecording) return;
      if (res.spoken_text) $("d-caption-text").textContent = res.spoken_text;
      state.walkthroughAudioUrl = res.audio_url;
      state.walkthroughNarration = res.spoken_text || narration;
      state.answeringQuestion = false;
      playReplyAudio(res.audio_url, lang, onStageFinished);
    } catch {
      if (mySeq !== state.demoSeqId || state.isPaused || state.isRecording) return;
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(narration);
        u.lang = (LANG_META[lang] || LANG_META.en).speech;
        u.onend = onStageFinished;
        u.onerror = onStageFinished;
        window.speechSynthesis.speak(u);
      } else {
        state.demoTimer = setTimeout(onStageFinished, 3500);
      }
    }
  }

  function renderStagePills() {
    // Top slide pills removed for a cleaner full-screen showroom TV header.
    const wrap = $("d-stage-pills");
    if (wrap) wrap.innerHTML = "";
  }

  function renderFeatureRail() {
    const rail = $("d-feature-rail");
    if (!rail || !state.activeProduct) return;
    const scenes = (state.activeProduct.scenes || []).slice(1, 5);
    const icons = ["🖥️", "🔊", "🎮", "📶", "⚡", "✨"];
    rail.innerHTML = scenes
      .map((sc, i) => {
        const realIdx = i + 1;
        const label = state.lang === "hi" ? (sc.title_hi || sc.title_en) : sc.title_en;
        const ico = sc.stage_key.includes("sound") || sc.stage_key.includes("anc") || sc.stage_key.includes("audio") ? "🔊"
          : sc.stage_key.includes("game") ? "🎮"
          : sc.stage_key.includes("connect") || sc.stage_key.includes("smart") ? "📶"
          : sc.stage_key.includes("cool") ? "❄️"
          : sc.stage_key.includes("eco") || sc.stage_key.includes("battery") ? "⚡"
          : sc.stage_key.includes("camera") ? "📷"
          : icons[i % icons.length];
        return `<button type="button" class="fgr-item ${state.activeStageIdx === realIdx ? "active" : ""}" data-rail-idx="${realIdx}">
                  <span class="fgr-ico">${ico}</span>
                  <span>${esc(label)}</span>
                </button>`;
      })
      .join("");
    rail.querySelectorAll(".fgr-item").forEach((b) =>
      b.addEventListener("click", () => {
        const idx = Number(b.dataset.railIdx);
        stopAllAudio();
        playWalkthroughStage(idx, false);
      })
    );
  }

  function renderActiveStage(pulse = false) {
    const sc = (state.activeProduct?.scenes || [])[state.activeStageIdx];
    if (!sc) return;
    const lang = state.lang;
    const presenterImg = $("d-presenter-img");
    const photoEl = $("d-product-photo");
    const moodEl = $("d-mood-overlay");
    const sceneEl = $("showroom-scene");

    if (presenterImg && !state.activeVideo) {
      presenterImg.src = state.gender === "male"
        ? "/static/assets/presenter_male.jpg"
        : "/static/assets/presenter_showroom_waist.jpg";
    }

    const stageImg = sc.image_url || "";
    let displayImg = stageImg || state.activeProduct.image_url || "/static/assets/prod_smart_tv.jpg";
    const isGamingScene = stageImg.includes("showroom_tv_gaming");
    // Use cropped TV-only gaming panel (never a second woman!) & transparent PNG cutouts
    const cutoutMap = {
      "/static/assets/prod_smart_tv.jpg": "/static/assets/prod_smart_tv_cut.png",
      "/static/assets/prod_smartphone.jpg": "/static/assets/prod_smartphone_cut.png",
      "/static/assets/prod_smart_ac.jpg": "/static/assets/prod_smart_ac_cut.png",
      "/static/assets/prod_earbuds.jpg": "/static/assets/prod_earbuds_cut.png",
      "/static/assets/showroom_tv_gaming.jpg": "/static/assets/prod_tv_gaming_panel.jpg",
    };
    displayImg = cutoutMap[displayImg] || displayImg;
    photoEl.src = displayImg;
    photoEl.classList.toggle("panel-framed", isGamingScene);

    const cat = state.activeProduct.category_key || "";
    const moodClass =
      cat === "home_appliances" ? "mood-bedroom_ac"
      : cat === "audio_wearables" ? "mood-audio_lounge"
      : cat === "smartphones" ? "mood-tech_studio"
      : "";
    moodEl.className = `showroom-mood-overlay ${moodClass}`;

    $("d-stage-badge").textContent = (sc.badge || "FEATURE").toUpperCase();
    $("d-stage-metric").textContent = sc.metric || state.activeProduct.price_display || "";
    $("d-caption-text").textContent = (lang === "hi" ? sc.narration_hi : sc.narration_en) || sc.narration_en;
    renderFeatureRail();

    if (pulse && sceneEl) {
      sceneEl.classList.remove("pulse");
      void sceneEl.offsetWidth;
      sceneEl.classList.add("pulse");
      setTimeout(() => sceneEl.classList.remove("pulse"), 900);
    }
  }

  function toggleStopResume() {
    if (!state.isPaused) {
      // STOP: pause right where she is speaking (keep currentTime!)
      state.isPaused = true;
      clearInterval(state.startDelayTimer);
      state.startDelayTimer = null;
      clearTimeout(state.demoTimer);
      if (state.activeVideo && !state.activeVideo.paused && !state.activeVideo.ended) {
        state.activeVideo.pause();
        state.pausedAudio = true;
      } else if (state.activeAudio && !state.activeAudio.paused && !state.activeAudio.ended) {
        state.activeAudio.pause();
        state.pausedAudio = true;
      } else if ("speechSynthesis" in window && window.speechSynthesis.speaking) {
        window.speechSynthesis.pause();
        state.pausedAudio = true;
      } else {
        state.pausedAudio = false;
      }
      if (state.rafId) { cancelAnimationFrame(state.rafId); state.rafId = null; }
      const pc = $("showroom-scene");
      if (pc) {
        pc.style.setProperty("--lvl", "0");
        pc.classList.remove("speaking");
      }
      setStopButtonState(true);
      setStatus(state.lang === "hi" ? "रोका गया — जारी रखने के लिए Resume दबाएं" : "Stopped — click Resume to continue", false);
      if (state.ws && state.ws.readyState === WebSocket.OPEN) {
        state.ws.send(JSON.stringify({ type: "set_paused", paused: true }));
      }
    } else {
      // RESUME: continue right where she stopped!
      state.isPaused = false;
      setStopButtonState(false);
      if (state.ws && state.ws.readyState === WebSocket.OPEN) {
        state.ws.send(JSON.stringify({ type: "set_paused", paused: false }));
      }
      if (state.pausedAudio && state.activeVideo && state.activeVideo.paused && !state.activeVideo.ended) {
        state.pausedAudio = false;
        $("avatar-play-btn")?.classList.add("hidden");
        setStatus(state.lang === "hi" ? "बोल रहे हैं..." : "Speaking...", true);
        state.activeVideo.play().catch(() => playWalkthroughStage(state.activeStageIdx, state.activeStageIdx === 0));
      } else if (state.pausedAudio && state.activeAudio && state.activeAudio.paused && !state.activeAudio.ended) {
        state.pausedAudio = false;
        setStatus(state.lang === "hi" ? "बोल रहे हैं..." : "Speaking...", true);
        startOrbLoop();
        state.activeAudio.play().catch(() => playWalkthroughStage(state.activeStageIdx, false));
      } else if (state.pausedAudio && "speechSynthesis" in window && window.speechSynthesis.paused) {
        state.pausedAudio = false;
        setStatus(state.lang === "hi" ? "बोल रहे हैं..." : "Speaking...", true);
        window.speechSynthesis.resume();
      } else if (state.walkthroughActive || state.activeProduct) {
        playWalkthroughStage(state.activeStageIdx, state.activeStageIdx === 0);
      }
    }
  }

  // -------------------------------------------------------------------
  // WebSocket & Voice
  // -------------------------------------------------------------------
  function connectWS(sessionId) {
    if (state.ws) { try { state.ws.close(); } catch {} }
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/voice/${sessionId}`);
    state.ws = ws;
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.event === "thinking") setStatus(I18N[state.lang].thinking, true);
      if (msg.event === "turn_result") handleTurn(msg.data);
      if (msg.event === "error") { setStatus(I18N[state.lang].tapPrompt, false); toast(msg.message); }
    };
  }

  function setStatus(text, animating) {
    $("d-status-text").textContent = state.isRecording ? text : (text || (I18N[state.lang] || I18N.en).tapPrompt);
    $("d-mini-waves").classList.toggle("active", Boolean(animating));
  }

  function stopAllAudio() {
    clearInterval(state.startDelayTimer);
    state.startDelayTimer = null;
    clearTimeout(state.demoTimer);
    state.pausedAudio = false;
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    if (state.activeVideo) {
      try { state.activeVideo.pause(); state.activeVideo.classList.remove("playing"); state.activeVideo.classList.add("hidden"); state.activeVideo.removeAttribute("src"); state.activeVideo.load(); } catch {}
      state.activeVideo = null;
    }
    $("avatar-play-btn")?.classList.add("hidden");
    if (state.activeAudio) {
      try { state.activeAudio.pause(); state.activeAudio.src = ""; } catch {}
      state.activeAudio = null;
    }
    if (state.rafId) { cancelAnimationFrame(state.rafId); state.rafId = null; }
    const pc = $("showroom-scene");
    if (pc) {
      pc.style.setProperty("--lvl", "0");
      pc.classList.remove("speaking");
    }
    setStatus(I18N[state.lang].tapPrompt, false);
  }

  function saveResumeBookmarkIfWalking() {
    // Only capture bookmark when interrupting an active walkthrough (not overwriting during follow-up Q&A)
    if (!state.walkthroughActive || state.answeringQuestion) return;
    const activeMedia = state.activeVideo || state.activeAudio;
    const savedTime =
      activeMedia && state.walkthroughAudioUrl && activeMedia.currentTime > 0.2
        ? Math.max(0, activeMedia.currentTime - 0.25)
        : 0;
    state.resumeBookmark = {
      stageIdx: state.activeStageIdx,
      audioUrl: state.walkthroughAudioUrl,
      isEcho: Boolean(state.echoActive),
      isVideo: Boolean(state.activeVideo || String(state.walkthroughAudioUrl || "").toLowerCase().includes(".mp4")),
      completedSentenceIndex: 0,
      currentTime: state.echoActive ? 0 : savedTime,
      narration: state.walkthroughNarration,
      lang: state.lang,
    };
  }

  function resumeFromBookmark() {
    const bm = state.resumeBookmark;
    if (!bm || state.isPaused || state.isRecording) return;
    state.resumeBookmark = null;
    state.answeringQuestion = false;
    state.walkthroughActive = true;
    state.activeStageIdx = bm.stageIdx;
    state.walkthroughAudioUrl = bm.audioUrl;
    state.walkthroughNarration = bm.narration;

    renderActiveStage(true);
    if (bm.narration) $("d-caption-text").textContent = bm.narration;

    const mySeq = ++state.demoSeqId;
    const scenes = state.activeProduct?.scenes || [];
    const onFinished = () => {
      if (mySeq !== state.demoSeqId || state.isPaused || !state.walkthroughActive || state.isRecording) return;
      if (bm.stageIdx + 1 < scenes.length) {
        state.demoTimer = setTimeout(() => playWalkthroughStage(bm.stageIdx + 1, false), 1100);
      } else {
        state.walkthroughActive = false;
        setStatus(I18N[state.lang].tapPrompt, false);
      }
    };

    if (!bm.isEcho && bm.audioUrl && bm.currentTime > 0.1) {
      setStatus(bm.lang === "hi" ? "डेमो फिर से जारी कर रहे हैं..." : "Continuing demo where we stopped...", true);
      if (bm.isVideo || String(bm.audioUrl).toLowerCase().includes(".mp4")) {
        playTalkingAvatarVideo(bm.audioUrl, bm.lang, onFinished, bm.currentTime);
      } else {
        playReplyAudio(bm.audioUrl, bm.lang, onFinished, bm.currentTime);
      }
    } else {
      // Safe segment boundary resume for live Echo streams (and start-of-stage fallback)
      playWalkthroughStage(bm.stageIdx, false);
    }
  }

  function interruptAudio(preserveBookmark = false) {
    if (preserveBookmark) {
      saveResumeBookmarkIfWalking();
    } else {
      state.resumeBookmark = null;
    }
    state.demoSeqId += 1;
    if (state.echoActive && window.VoxDemoEcho) {
      window.VoxDemoEcho.interrupt();
    }
    if (!preserveBookmark) state.walkthroughActive = false;
    state.isPaused = false;
    setStopButtonState(false);
    stopAllAudio();
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "interrupt" }));
    }
  }

  function startSpeechPreview() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    state.liveTranscript = "";
    if (!SR) return;
    try {
      const r = new SR();
      r.lang = (LANG_META[state.lang] || LANG_META.en).speech;
      r.interimResults = true;
      r.continuous = true;
      r.onresult = (e) => {
        let s = "";
        for (let i = 0; i < e.results.length; i++) s += e.results[i][0].transcript + " ";
        const nextText = s.trim();
        if (nextText && nextText !== state.liveTranscript) {
          state.hasSpoken = true;
          state.lastSpeechAt = Date.now();
        }
        state.liveTranscript = nextText;
        $("d-caption-text").textContent = state.liveTranscript || I18N[state.lang].listening;
      };
      r.onerror = () => {};
      r.start();
      state.speechRec = r;
    } catch {}
  }

  function cleanupVAD() {
    if (state.vadTimer) { clearInterval(state.vadTimer); state.vadTimer = null; }
    if (state.vadCtx) {
      try { state.vadCtx.close(); } catch {}
      state.vadCtx = null;
    }
    state.vadStream = null;
  }

  function stopMicAndSend() {
    if (!state.isRecording) return;
    state.isRecording = false;
    cleanupVAD();
    $("btn-d-mic").classList.remove("recording");
    if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
      try { state.mediaRecorder.stop(); } catch {}
    }
  }

  function startSilenceWatcher(stream) {
    cleanupVAD();
    state.vadStream = stream;
    state.hasSpoken = false;
    state.lastSpeechAt = Date.now();

    let analyser = null;
    let timeData = null;
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      const ctx = new AC();
      const src = ctx.createMediaStreamSource(stream);
      analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      src.connect(analyser);
      timeData = new Uint8Array(analyser.fftSize);
      state.vadCtx = ctx;
    } catch {}

    const SILENCE_MS = 5000;
    const SPEECH_RMS_THRESHOLD = 0.025;

    state.vadTimer = setInterval(() => {
      if (!state.isRecording) { cleanupVAD(); return; }

      if (analyser && timeData) {
        analyser.getByteTimeDomainData(timeData);
        let sumSq = 0;
        for (let i = 0; i < timeData.length; i++) {
          const v = (timeData[i] - 128) / 128;
          sumSq += v * v;
        }
        const rms = Math.sqrt(sumSq / timeData.length);
        if (rms > SPEECH_RMS_THRESHOLD) {
          state.hasSpoken = true;
          state.lastSpeechAt = Date.now();
        }
      }

      if (state.hasSpoken) {
        const silentFor = Date.now() - state.lastSpeechAt;
        if (silentFor >= SILENCE_MS) {
          stopMicAndSend();
          return;
        }
        const secsLeft = Math.max(1, Math.ceil((SILENCE_MS - silentFor) / 1000));
        if (silentFor >= 1000) {
          setStatus((I18N[state.lang] || I18N.en).autoSend(secsLeft), true);
        } else {
          setStatus(I18N[state.lang].listening, true);
        }
      }
    }, 150);
  }

  async function toggleMic() {
    if (state.isRecording) {
      stopMicAndSend();
      return;
    }
    interruptAudio(true);
    if (!navigator.mediaDevices?.getUserMedia) {
      toast("Mic unavailable — please type your question.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.recordedChunks = [];
      const mr = new MediaRecorder(stream);
      state.mediaRecorder = mr;
      state.isRecording = true;
      $("btn-d-mic").classList.add("recording");
      setStatus(I18N[state.lang].listening, true);
      $("d-caption-text").textContent = I18N[state.lang].listening;
      startSpeechPreview();
      startSilenceWatcher(stream);

      mr.ondataavailable = (ev) => { if (ev.data?.size) state.recordedChunks.push(ev.data); };
      mr.onstop = async () => {
        cleanupVAD();
        stream.getTracks().forEach((t) => t.stop());
        if (state.speechRec) { try { state.speechRec.stop(); } catch {} state.speechRec = null; }
        $("btn-d-mic").classList.remove("recording");
        await sendRecordedAudio();
      };
      mr.start();
    } catch {
      toast("Microphone permission denied.");
    }
  }

  async function sendRecordedAudio() {
    setStatus(I18N[state.lang].thinking, true);
    const blob = new Blob(state.recordedChunks, { type: "audio/webm" });
    try {
      const fd = new FormData();
      fd.append("audio", blob, "voice.webm");
      fd.append("language_hint", state.lang);
      const res = await fetch("/api/stt", { method: "POST", body: fd });
      if (res.ok) {
        const d = await res.json();
        if (d.transcript) {
          await askQuestion(d.transcript, d.detected_style);
          return;
        }
      }
    } catch {}
    if (state.liveTranscript.trim()) {
      await askQuestion(state.liveTranscript.trim());
    } else {
      setStatus(I18N[state.lang].tapPrompt, false);
      toast("Could not hear clearly. Try again or type.");
    }
  }

  function submitTyped() {
    const inp = $("d-type-input");
    const q = inp.value.trim();
    if (!q) return;
    inp.value = "";
    askQuestion(q);
  }

  async function askQuestion(question, styleHint = null) {
    if (!state.activeProduct) return;
    // Bookmark exact slide + timestamp before interrupting walkthrough for this question
    saveResumeBookmarkIfWalking();
    state.answeringQuestion = true;
    state.demoSeqId += 1;
    stopAllAudio();
    addChatMsg("user", question);
    setStatus(I18N[state.lang].thinking, true);
    $("d-caption-text").textContent = question;

    const payload = {
      type: "text_turn",
      product_key: state.activeProduct.key,
      question,
      session_id: state.sessionId,
      language_hint: state.lang,
      detected_style_hint: styleHint,
      presenter_gender: state.gender,
      generate_audio: true,
    };

    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
      return;
    }
    try {
      const data = await api("/api/voice/turn", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      handleTurn(data);
    } catch (err) {
      setStatus(I18N[state.lang].tapPrompt, false);
      toast(err.message);
    }
  }

  function playTalkingAvatarVideo(videoUrl, lang, onEndedCb = null, startTime = 0) {
    stopAllAudio();
    state.isPaused = false;
    state.pausedAudio = false;
    setStopButtonState(false);

    const vid = $("d-avatar-video");
    const playBtn = $("avatar-play-btn");
    if (!vid) {
      if (typeof onEndedCb === "function") onEndedCb();
      return;
    }
    const sc = $("showroom-scene");
    if (sc) {
      sc.classList.add("speaking");
      sc.style.setProperty("--lvl", "0.75");
    }
    setStatus(I18N[lang]?.speaking || "Speaking...", true);
    state.activeVideo = vid;
    vid.classList.remove("hidden");
    vid.muted = false;
    vid.preload = "auto";
    vid.src = videoUrl;
    const seekTarget = Math.max(0, Number(startTime) || 0);
    vid.onloadedmetadata = () => {
      if (state.activeVideo !== vid) return;
      if (seekTarget > 0.05 && vid.duration && seekTarget < vid.duration - 0.1) {
        try { vid.currentTime = seekTarget; } catch {}
      }
      vid.classList.add("playing");
    };
    vid.onplaying = () => {
      if (state.activeVideo !== vid) return;
      vid.classList.add("playing");
      playBtn?.classList.add("hidden");
    };
    vid.load();

    vid.onended = () => {
      if (state.activeVideo !== vid) return;
      state.activeVideo = null;
      playBtn?.classList.add("hidden");
      vid.classList.remove("playing");
      vid.classList.add("hidden");
      if (sc) { sc.classList.remove("speaking"); sc.style.setProperty("--lvl", "0"); }
      setStopButtonState(false);
      setStatus(I18N[state.lang].tapPrompt, false);
      if (typeof onEndedCb === "function") onEndedCb();
    };
    vid.onerror = () => {
      console.warn("[Avatar] Video playback error:", vid.error, videoUrl);
      playBtn?.classList.add("hidden");
      vid.classList.remove("playing");
      vid.classList.add("hidden");
      state.activeVideo = null;
      if (typeof onEndedCb === "function") onEndedCb();
    };
    vid.play()
      .then(() => {
        vid.classList.add("playing");
        playBtn?.classList.add("hidden");
      })
      .catch((err) => {
        console.warn("[Avatar] Autoplay blocked — showing Play pill:", err?.name || err);
        state.isPaused = true;
        state.pausedAudio = true;
        setStopButtonState(true);
        playBtn?.classList.remove("hidden");
        setStatus(state.lang === "hi" ? "प्रेज़ेंटर चलाने के लिए ▶ दबाएं" : "Tap ▶ to enable live voice & video", false);
      });
  }

  async function handleTurn(data) {
    addChatMsg("bot", data.answer, data);
    $("d-caption-text").textContent = data.answer;
    applyDemoAction(data.demo_action);

    const afterAnswer = () => {
      if (state.resumeBookmark && !state.isPaused && !state.isRecording) {
        setStatus(
          state.lang === "hi" ? "वापस डेमो जारी कर रहे हैं..." : "Resuming demo...",
          true
        );
        state.demoTimer = setTimeout(() => resumeFromBookmark(), 1400);
      } else {
        state.answeringQuestion = false;
        setStatus(I18N[state.lang].tapPrompt, false);
      }
    };

    // Preferred real-time path: stream Edge TTS MP3 straight into D-ID Echo (works for abstentions too!)
    if (state.echoActive && window.VoxDemoEcho && data.audio_url) {
      const streamed = await window.VoxDemoEcho.streamAudio(data.audio_url, true);
      if (streamed) {
        const estMs = Math.max(2500, Math.min(20000, String(data.answer || "").split(/\s+/).length * 360));
        setStatus(I18N[data.detected_lang]?.speaking || "Speaking...", true);
        state.demoTimer = setTimeout(afterAnswer, estMs);
        return;
      }
    }

    // Always check local cache first even if free credits ran out!
    if (state.useDidAvatar && data.grounded && data.answer) {
      setStatus(data.detected_lang === "hi" ? "लाइव प्रेज़ेंटर बोलने की तैयारी..." : "Activating live presenter...", true);
      try {
        const av = await requestAvatarTalk(data.answer.slice(0, 640), data.detected_lang || state.lang);
        if (av.ok && av.video_url) {
          playTalkingAvatarVideo(av.video_url, data.detected_lang || state.lang, afterAnswer);
          return;
        }
        if (!state.didCreditsExhausted && (av.status_code === 402 || /exhausted/i.test(String(av.error || "")))) {
          state.didCreditsExhausted = true;
          toast("Playing cached presenter clips — uncached slides use fast AI voice.");
        }
      } catch {}
    }

    if (data.audio_url) {
      playReplyAudio(data.audio_url, data.detected_lang, afterAnswer);
    } else if (data.answer && "speechSynthesis" in window) {
      // Clean browser speech synthesis fallback when server TTS is unavailable (never a 220 Hz beep!)
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(data.answer);
      u.lang = (LANG_META[data.detected_lang] || LANG_META.en).speech;
      u.onend = afterAnswer;
      u.onerror = afterAnswer;
      window.speechSynthesis.speak(u);
    } else {
      afterAnswer();
    }
  }

  function applyDemoAction(action) {
    if (!action || !action.type || action.type === "none") return;
    if (action.type === "compare_models") { openCompare(); return; }
    if (action.type === "show_specs") { openSpecs(); return; }
    if (action.type === "pause_demo") { state.isPaused = true; return; }
    if (action.type === "resume_demo") { state.isPaused = false; return; }
    const idx = (state.activeProduct?.scenes || []).findIndex((s) => s.stage_key === action.target);
    if (idx !== -1) {
      state.activeStageIdx = idx;
      renderStagePills();
      renderActiveStage(true);
    }
  }

  function resetSceneEnergy() {
    const pc = $("showroom-scene");
    if (pc) {
      pc.style.setProperty("--lvl", "0");
      pc.classList.remove("speaking");
    }
  }

  function startOrbLoop() {
    if (!state.analyser) return;
    if (state.rafId) cancelAnimationFrame(state.rafId);
    const sc = $("showroom-scene");
    if (sc) sc.classList.add("speaking");
    const arr = new Uint8Array(state.analyser.frequencyBinCount);
    const tick = () => {
      if (!state.activeAudio || state.activeAudio.paused) return;
      state.analyser.getByteFrequencyData(arr);
      const avg = arr.reduce((a, b) => a + b, 0) / (arr.length * 125);
      if (sc) sc.style.setProperty("--lvl", Math.min(1, avg).toFixed(2));
      state.rafId = requestAnimationFrame(tick);
    };
    state.rafId = requestAnimationFrame(tick);
  }

  function playReplyAudio(url, lang, onEndedCb = null, startAtSec = 0) {
    stopAllAudio();
    state.isPaused = false;
    state.pausedAudio = false;
    setStopButtonState(false);

    const audio = new Audio(url);
    audio.crossOrigin = "anonymous";
    state.activeAudio = audio;
    setStatus(lang === "hi" ? "बोल रहे हैं..." : "Speaking...", true);

    if (startAtSec > 0) {
      audio.addEventListener(
        "loadedmetadata",
        () => {
          try {
            if (startAtSec < audio.duration - 0.3) audio.currentTime = startAtSec;
          } catch {}
        },
        { once: true }
      );
    }

    try {
      if (!state.audioCtx) state.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      if (state.audioCtx.state === "suspended") state.audioCtx.resume();
      const src = state.audioCtx.createMediaElementSource(audio);
      const analyser = state.audioCtx.createAnalyser();
      analyser.fftSize = 64;
      src.connect(analyser);
      analyser.connect(state.audioCtx.destination);
      state.analyser = analyser;
      startOrbLoop();
    } catch {}

    audio.onended = () => {
      if (state.activeAudio !== audio) return;
      state.activeAudio = null;
      state.pausedAudio = false;
      if (state.rafId) { cancelAnimationFrame(state.rafId); state.rafId = null; }
      const pc = $("showroom-scene");
      if (pc) {
        pc.style.setProperty("--lvl", "0");
        pc.classList.remove("speaking");
      }
      setStopButtonState(false);
      setStatus(I18N[state.lang].tapPrompt, false);
      if (typeof onEndedCb === "function") onEndedCb();
    };
    audio.onerror = () => {
      if (state.activeAudio !== audio) return;
      stopAllAudio();
      if (typeof onEndedCb === "function") onEndedCb();
    };
    audio.play().catch(() => {
      setStopButtonState(true);
      state.isPaused = true;
      state.pausedAudio = true;
      setStatus(state.lang === "hi" ? "ऑडियो चलाने के लिए Resume दबाएं" : "Tap Resume to play audio", false);
    });
  }

  function toggleChatDrawer(forceState) {
    const drawer = $("d-chat-drawer");
    if (!drawer) return;
    const isHidden = drawer.classList.contains("hidden");
    const shouldOpen = typeof forceState === "boolean" ? forceState : isHidden;
    drawer.classList.toggle("hidden", !shouldOpen);
    if (shouldOpen) {
      $("ask-fab-dot")?.classList.add("hidden");
      setTimeout(() => $("d-type-input")?.focus(), 100);
    }
  }

  function addChatMsg(role, text, data = null) {
    const list = $("d-chat-list");
    const el = document.createElement("div");
    el.className = `c-msg ${role} ${data && !data.grounded ? "abstain" : ""}`;
    if (role === "user") {
      el.textContent = text;
    } else {
      const actionBadge = data?.demo_action?.label && data.demo_action.type !== "none"
        ? `<span class="c-badge">${esc(data.demo_action.label)}</span>`
        : "";
      el.innerHTML = `
        <div>${esc(text)}</div>
        <div class="c-msg-foot">
          ${actionBadge}
          ${data?.audio_url ? `<button type="button" class="c-play-btn" title="Replay">🔊</button>` : ""}
        </div>`;
      if (data?.audio_url) {
        el.querySelector(".c-play-btn").addEventListener("click", () => playReplyAudio(data.audio_url, data.detected_lang));
      }
      if ($("d-chat-drawer")?.classList.contains("hidden")) {
        $("ask-fab-dot")?.classList.remove("hidden");
      }
    }
    list.appendChild(el);
    list.scrollTop = list.scrollHeight;
  }

  async function openCompare() {
    if (!state.activeProduct) return;
    const res = await api(`/api/products/${state.activeProduct.key}/compare`);
    const c = res.comparison;
    if (!c?.rows?.length) {
      $("k-compare-body").innerHTML = `<p style="color:#64748b;">Comparison details not available for this model yet.</p>`;
    } else {
      $("k-compare-title").textContent = `${c.primary_name} vs ${c.compare_name}`;
      $("k-compare-body").innerHTML = `
        <table class="k-table">
          <thead><tr><th>Feature</th><th>${esc(c.primary_name)} (${esc(c.primary_price)})</th><th>${esc(c.compare_name)} (${esc(c.compare_price)})</th></tr></thead>
          <tbody>${c.rows.map((r) => `<tr><td>${esc(r.label)}</td><td><strong>${esc(r.primary)}</strong></td><td>${esc(r.secondary)}</td></tr>`).join("")}</tbody>
        </table>
        <div class="k-verdict">${esc(state.lang === "hi" ? c.verdict_hi || c.verdict_en : c.verdict_en)}</div>`;
    }
    $("k-modal-compare").classList.remove("hidden");
  }

  function openSpecs() {
    if (!state.activeProduct) return;
    const specs = state.activeProduct.specs || [];
    $("k-specs-title").textContent = `${state.activeProduct.name} — Specifications`;
    $("k-specs-body").innerHTML = specs.length
      ? `<table class="k-table"><thead><tr><th>Category</th><th>Specification</th><th>Value</th></tr></thead><tbody>${specs.map((s) => `<tr><td>${esc(s.group_name)}</td><td>${esc(s.spec_label)}</td><td><strong>${esc(s.spec_value)}</strong></td></tr>`).join("")}</tbody></table>`
      : `<p style="color:#64748b;">Ask the AI presenter any question about this product.</p>`;
    $("k-modal-specs").classList.remove("hidden");
  }

  document.addEventListener("DOMContentLoaded", init);
})();

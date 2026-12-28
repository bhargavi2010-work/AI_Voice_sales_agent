/* =====================================================================
   VoxDemo AI — Frontend Controller (Showroom + 4-Tab Admin Studio)
   - WebSocket real-time turn sync & barge-in interrupt
   - Hybrid Speech Recognition (Gemini STT + Web Speech API fallback)
   - Web Audio API (AnalyserNode) audio-reactive presenter orb & waveform
   - Parallel allowlisted demo_action stage switching & highlights
   ===================================================================== */

(() => {
  const state = {
    config: null,
    categories: [],
    products: [],
    activeCategory: "all",
    activeProduct: null,
    activeStageIndex: 0,
    isPaused: false,
    sessionId: null,
    ws: null,
    audioCtx: null,
    analyser: null,
    activeAudio: null,
    rafId: null,
    isRecording: false,
    mediaRecorder: null,
    recordedChunks: [],
    speechRec: null,
    liveSpeechTranscript: "",
    demoTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function toast(msg, isErr = false) {
    const el = $("toast");
    el.textContent = msg;
    el.style.borderColor = isErr ? "var(--rose)" : "var(--cyan)";
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 3400);
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || data.message || `Request failed (${res.status})`);
    return data;
  }

  // -------------------------------------------------------------------
  // Mode & Navigation Switching
  // -------------------------------------------------------------------
  function switchMode(mode) {
    document.querySelectorAll(".mode-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
    $("view-showroom").classList.toggle("active", mode === "showroom");
    $("view-admin").classList.toggle("active", mode === "admin");
    if (mode === "admin") {
      populateAdminSelectors();
      renderAdminProducts();
      loadInsights();
    }
  }

  function switchShowroomView(sub) {
    $("showroom-catalog").classList.toggle("active", sub === "catalog");
    $("showroom-stage").classList.toggle("active", sub === "stage");
    if (sub === "catalog") stopAllPlayback();
  }

  function switchAdminTab(tab) {
    document.querySelectorAll(".admin-tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === tab));
    document.querySelectorAll(".admin-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
    if (tab === "kb") loadKBDocs();
    if (tab === "demos") { loadDemoStagesEditor(); loadVideoLibrary(); }
    if (tab === "insights") loadInsights();
  }

  // -------------------------------------------------------------------
  // Initialization
  // -------------------------------------------------------------------
  function initWaveformBars() {
    const wrap = $("waveform-bars");
    wrap.innerHTML = Array.from({ length: 16 }, () => `<span class="waveform-bar"></span>`).join("");
  }

  async function init() {
    initWaveformBars();
    bindEvents();

    try {
      const [cfg, prods] = await Promise.all([api("/api/config"), api("/api/products")]);
      state.config = cfg;
      state.categories = cfg.categories || [];
      state.products = prods.products || [];

      const dot = $("header-status-dot");
      const txt = $("header-status-text");
      if (cfg.gemini_configured) {
        dot.classList.add("online");
        txt.textContent = "Gemini AI Ready";
      } else {
        dot.classList.remove("online");
        txt.textContent = "Offline RAG Mode";
      }

      renderCategoryPills();
      renderCatalogGrid();
    } catch (err) {
      $("header-status-text").textContent = "Server Error";
      toast(err.message, true);
    }
  }

  function bindEvents() {
    $("btn-home-brand").addEventListener("click", () => { switchMode("showroom"); switchShowroomView("catalog"); });
    document.querySelectorAll(".mode-btn").forEach((btn) => btn.addEventListener("click", () => switchMode(btn.dataset.mode)));
    document.querySelectorAll(".admin-tab").forEach((btn) => btn.addEventListener("click", () => switchAdminTab(btn.dataset.tab)));

    $("btn-back-catalog").addEventListener("click", () => switchShowroomView("catalog"));
    $("btn-catalog-new-product").addEventListener("click", () => $("modal-new-product").classList.remove("hidden"));
    $("btn-admin-new-product").addEventListener("click", () => $("modal-new-product").classList.remove("hidden"));

    document.querySelectorAll("[data-close]").forEach((el) =>
      el.addEventListener("click", () => $(el.dataset.close).classList.add("hidden"))
    );

    // Stage Controls
    $("btn-start-walkthrough").addEventListener("click", startDemoWalkthrough);
    $("btn-pause-resume").addEventListener("click", togglePauseDemo);
    $("btn-next-stage").addEventListener("click", () => advanceStage(1));
    $("btn-open-specs").addEventListener("click", openSpecsModal);
    $("btn-open-compare").addEventListener("click", openCompareModal);
    $("btn-open-mp4-shortcut").addEventListener("click", () => {
      switchMode("admin");
      switchAdminTab("demos");
      if (state.activeProduct) $("demo-product-select").value = state.activeProduct.key;
      loadDemoStagesEditor();
    });

    // Presenter & Dock Controls
    $("dock-gender").addEventListener("change", updatePresenterPortrait);
    $("dock-lang").addEventListener("change", (e) => {
      const map = { auto: "Auto • EN / HI", hi: "हिन्दी (Hindi)", en: "English" };
      $("header-lang-pill").textContent = map[e.target.value] || "Auto • EN / HI";
    });
    $("btn-mic").addEventListener("click", toggleMicRecording);
    $("btn-interrupt").addEventListener("click", triggerBargeIn);
    $("btn-send-text").addEventListener("click", () => submitTypedQuestion());
    $("dock-text-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); submitTypedQuestion(); }
    });

    // Admin Forms
    $("form-new-product").addEventListener("submit", handleCreateProduct);
    $("kb-product-select").addEventListener("change", loadKBDocs);
    $("btn-kb-upload").addEventListener("click", handleKBUpload);
    $("btn-kb-save-text").addEventListener("click", handleKBSaveText);
    $("btn-rag-test").addEventListener("click", handleRAGTest);
    $("demo-product-select").addEventListener("change", () => { loadDemoStagesEditor(); loadVideoLibrary(); });
    $("btn-save-stages").addEventListener("click", handleSaveStages);
    $("btn-render-mp4").addEventListener("click", handleRenderMP4);
    $("btn-refresh-insights").addEventListener("click", loadInsights);
  }

  // -------------------------------------------------------------------
  // Catalog View
  // -------------------------------------------------------------------
  function renderCategoryPills() {
    const activeCats = state.categories.filter((c) => c.is_active);
    const wrap = $("catalog-category-pills");
    const pills = [{ key: "all", name: "All Products" }, ...activeCats];
    wrap.innerHTML = pills
      .map((c) => `<button type="button" class="cat-pill ${c.key === state.activeCategory ? "active" : ""}" data-cat="${escapeHtml(c.key)}">${escapeHtml(c.name)}</button>`)
      .join("");
    wrap.querySelectorAll(".cat-pill").forEach((b) =>
      b.addEventListener("click", () => {
        state.activeCategory = b.dataset.cat;
        renderCategoryPills();
        renderCatalogGrid();
      })
    );
  }

  function renderCatalogGrid() {
    const grid = $("catalog-grid");
    const list =
      state.activeCategory === "all"
        ? state.products
        : state.products.filter((p) => p.category_key === state.activeCategory);
    if (!list.length) {
      grid.innerHTML = `<div class="glass-card pad"><p class="muted">No products in this category yet. Click <strong>+ Add Product</strong> to create one.</p></div>`;
      return;
    }
    grid.innerHTML = list
      .map(
        (p) => `
      <article class="glass-card product-card">
        <div class="product-art">
          <span class="product-art-tag">${escapeHtml(p.category_name || p.category_key)}</span>
          ${window.VoxDemoStage.renderCatalogPreview(p)}
        </div>
        <h3>${escapeHtml(p.name)}</h3>
        <p class="product-tagline">${escapeHtml(p.tagline || "Interactive bilingual product demonstration.")}</p>
        <div class="product-price-row">
          <span class="price-lg">${escapeHtml(p.price_display || "Live Demo")}</span>
          <span class="avail-tag">${escapeHtml(p.availability || "Ready")}</span>
        </div>
        <div class="card-actions">
          <button type="button" class="btn btn-violet btn-sm" data-launch="${escapeHtml(p.key)}">Start Live Demo →</button>
          <button type="button" class="btn btn-glass btn-sm" data-compare="${escapeHtml(p.key)}">Compare</button>
        </div>
      </article>`
      )
      .join("");

    grid.querySelectorAll("[data-launch]").forEach((b) =>
      b.addEventListener("click", () => launchProductStage(b.dataset.launch))
    );
    grid.querySelectorAll("[data-compare]").forEach((b) =>
      b.addEventListener("click", async () => {
        const res = await api(`/api/products/${b.dataset.compare}`);
        state.activeProduct = res.product;
        openCompareModal();
      })
    );
  }

  // -------------------------------------------------------------------
  // Live 3-Zone Demo Stage
  // -------------------------------------------------------------------
  async function launchProductStage(productKey) {
    try {
      stopAllPlayback();
      const prodRes = await api(`/api/products/${productKey}`);
      state.activeProduct = prodRes.product;
      state.activeStageIndex = 0;
      state.isPaused = false;

      const sessRes = await api("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          product_key: productKey,
          preferred_lang: $("dock-lang").value,
          presenter_gender: $("dock-gender").value,
        }),
      });
      state.sessionId = sessRes.session.session_id;
      connectWebSocket(state.sessionId);

      $("stage-cat-badge").textContent = (state.activeProduct.category_name || "PRODUCT").toUpperCase();
      $("stage-product-name").textContent = state.activeProduct.name;
      $("stage-product-price").textContent = state.activeProduct.price_display || "";

      // Populate suggested HI/EN chips
      const chips = state.activeProduct.suggested_questions || [];
      $("stage-suggested-chips").innerHTML = chips
        .map((c) => `<button type="button" class="q-chip ${c.lang === "hi" ? "hi" : ""}" data-q="${escapeHtml(c.text)}">${c.lang === "hi" ? "HI • " : "EN • "}${escapeHtml(c.text)}</button>`)
        .join("");
      $("stage-suggested-chips").querySelectorAll(".q-chip").forEach((ch) =>
        ch.addEventListener("click", () => sendQuestion(ch.dataset.q))
      );

      // Reset chat welcome
      $("chat-messages").innerHTML = `
        <div class="msg-bubble bot">
          <div class="msg-body">Namaste! Welcome to the live demo of <strong>${escapeHtml(state.activeProduct.name)}</strong>. Press the Mic or type a question in <strong>Hindi, English, or Hinglish</strong> — I will answer and highlight that exact feature live!</div>
        </div>`;

      updatePresenterPortrait();
      renderStageStepper();
      renderActiveStage(false);
      setPresenterState("Ready to Present", "");
      switchMode("showroom");
      switchShowroomView("stage");
    } catch (err) {
      toast(err.message, true);
    }
  }

  function updatePresenterPortrait() {
    const gender = $("dock-gender").value;
    $("presenter-portrait").src =
      gender === "male" ? "/static/assets/presenter_male.jpg" : "/static/assets/presenter_female.jpg";
    $("presenter-name").textContent = gender === "male" ? "Madhur / Prabhat AI" : "Swara / Neerja AI";
  }

  function renderStageStepper() {
    const scenes = state.activeProduct?.scenes || [];
    const isHi = $("dock-lang").value === "hi";
    $("stage-stepper").innerHTML = scenes
      .map(
        (s, idx) => `
      <button type="button" class="step-pill ${idx === state.activeStageIndex ? "active" : ""}" data-idx="${idx}">
        <span class="step-num">${idx + 1}</span>
        <span>${escapeHtml(isHi ? s.title_hi || s.title_en : s.title_en)}</span>
      </button>`
      )
      .join("");
    $("stage-stepper").querySelectorAll(".step-pill").forEach((p) =>
      p.addEventListener("click", () => {
        state.activeStageIndex = Number(p.dataset.idx);
        renderStageStepper();
        renderActiveStage(true);
        sendWs({ type: "set_stage", stage_key: state.activeProduct.scenes[state.activeStageIndex].stage_key });
      })
    );
  }

  function renderActiveStage(pulse = false, actionLabel = "") {
    const scenes = state.activeProduct?.scenes || [];
    const stage = scenes[state.activeStageIndex];
    if (!stage) return;
    const isHi = $("dock-lang").value === "hi";

    $("visual-stage-badge").textContent = (stage.badge || `STAGE ${state.activeStageIndex + 1}`).toUpperCase();
    $("visual-stage-title").textContent = isHi ? stage.title_hi || stage.title_en : stage.title_en;
    $("visual-stage-metric").textContent = stage.metric || "Live";

    const bullets = (isHi ? stage.highlights_hi : stage.highlights_en) || stage.highlights_en || [];
    $("visual-highlights").innerHTML = bullets.map((b) => `<li>${escapeHtml(b)}</li>`).join("");

    const canvas = $("device-canvas");
    window.VoxDemoStage.renderInteractiveStage(canvas, state.activeProduct, stage);
    if (pulse) {
      canvas.classList.remove("highlight-pulse");
      void canvas.offsetWidth;
      canvas.classList.add("highlight-pulse");
    }

    const hud = $("hud-action-pill");
    if (actionLabel) {
      $("hud-action-text").textContent = actionLabel;
      hud.classList.remove("hidden");
    } else {
      hud.classList.add("hidden");
    }

    $("caption-label").textContent = `STAGE ${state.activeStageIndex + 1} • ${isHi ? "हिन्दी" : "ENGLISH"}`;
    $("caption-text").textContent = (isHi ? stage.narration_hi : stage.narration_en) || stage.narration_en;
  }

  function startDemoWalkthrough() {
    if (!state.activeProduct?.scenes?.length) return;
    stopAllPlayback();
    state.isPaused = false;
    $("btn-pause-resume").textContent = "⏸ Pause";
    const stage = state.activeProduct.scenes[state.activeStageIndex];
    renderActiveStage(true);
    setPresenterState(`Presenting Stage ${state.activeStageIndex + 1}`, "speaking");
    speakBrowserQuick(
      $("dock-lang").value === "hi" ? stage.narration_hi || stage.narration_en : stage.narration_en,
      $("dock-lang").value === "hi" ? "hi-IN" : "en-IN",
      () => {
        if (!state.isPaused && state.activeStageIndex < state.activeProduct.scenes.length - 1) {
          state.demoTimer = setTimeout(() => advanceStage(1, true), 1200);
        } else {
          setPresenterState("Ready for Questions", "");
        }
      }
    );
  }

  function advanceStage(delta, autoSpeak = false) {
    const scenes = state.activeProduct?.scenes || [];
    if (!scenes.length) return;
    state.activeStageIndex = (state.activeStageIndex + delta + scenes.length) % scenes.length;
    renderStageStepper();
    renderActiveStage(true);
    if (autoSpeak) startDemoWalkthrough();
  }

  function togglePauseDemo() {
    state.isPaused = !state.isPaused;
    clearTimeout(state.demoTimer);
    if (state.isPaused) {
      stopAllPlayback();
      $("btn-pause-resume").textContent = "▶ Resume";
      setPresenterState("Demo Paused", "paused");
      sendWs({ type: "set_paused", paused: true });
    } else {
      $("btn-pause-resume").textContent = "⏸ Pause";
      sendWs({ type: "set_paused", paused: false });
      startDemoWalkthrough();
    }
  }

  function speakBrowserQuick(text, langCode, onDone) {
    if (!("speechSynthesis" in window) || !$("dock-autospeak").checked) {
      if (onDone) setTimeout(onDone, 900);
      return;
    }
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = langCode;
    utter.rate = 1.02;
    utter.onstart = () => $("btn-interrupt").classList.remove("hidden");
    utter.onend = () => { $("btn-interrupt").classList.add("hidden"); if (onDone) onDone(); };
    utter.onerror = () => { $("btn-interrupt").classList.add("hidden"); if (onDone) onDone(); };
    window.speechSynthesis.speak(utter);
  }

  // -------------------------------------------------------------------
  // WebSocket Real-Time Channel & Barge-In Interrupt
  // -------------------------------------------------------------------
  function connectWebSocket(sessionId) {
    if (state.ws) { try { state.ws.close(); } catch {} }
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/voice/${sessionId}`);
    state.ws = ws;
    ws.onopen = () => {
      $("ws-status-pill").textContent = "WS Live";
      $("ws-status-pill").style.color = "#6ee7b7";
    };
    ws.onclose = () => {
      $("ws-status-pill").textContent = "HTTP Fallback";
      $("ws-status-pill").style.color = "#fcd34d";
    };
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.event === "thinking") {
        setPresenterState("Searching KB & Thinking...", "thinking");
      } else if (msg.event === "turn_result") {
        handleTurnResponse(msg.data);
      } else if (msg.event === "interrupted") {
        setPresenterState("Interrupted — Listening", "paused");
      } else if (msg.event === "error") {
        setPresenterState("Ready to Present", "");
        toast(msg.message || "Turn error", true);
      }
    };
  }

  function sendWs(payload) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  function stopAllPlayback() {
    clearTimeout(state.demoTimer);
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    if (state.activeAudio) {
      try { state.activeAudio.pause(); state.activeAudio.src = ""; } catch {}
      state.activeAudio = null;
    }
    if (state.rafId) { cancelAnimationFrame(state.rafId); state.rafId = null; }
    resetOrbEnergy();
    $("btn-interrupt").classList.add("hidden");
  }

  function triggerBargeIn() {
    stopAllPlayback();
    state.isPaused = true;
    $("btn-pause-resume").textContent = "▶ Resume";
    sendWs({ type: "interrupt" });
    setPresenterState("Interrupted — Ready", "paused");
  }

  // -------------------------------------------------------------------
  // Hybrid Speech Recognition (Gemini STT + Web Speech API Live Preview)
  // -------------------------------------------------------------------
  function startLiveSpeechPreview(langHint) {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    state.liveSpeechTranscript = "";
    if (!SR) return;
    try {
      const rec = new SR();
      rec.lang = langHint === "hi" ? "hi-IN" : "en-IN";
      rec.interimResults = true;
      rec.continuous = true;
      rec.onresult = (e) => {
        let finalStr = "";
        let interim = "";
        for (let i = 0; i < e.results.length; i++) {
          if (e.results[i].isFinal) finalStr += e.results[i][0].transcript + " ";
          else interim += e.results[i][0].transcript;
        }
        state.liveSpeechTranscript = (finalStr + interim).trim();
        $("caption-label").textContent = "LISTENING (LIVE TRANSCRIPT)";
        $("caption-text").textContent = state.liveSpeechTranscript || "Speak now in Hindi or English...";
      };
      rec.onerror = () => {};
      rec.start();
      state.speechRec = rec;
    } catch {}
  }

  function stopLiveSpeechPreview() {
    if (state.speechRec) {
      try { state.speechRec.stop(); } catch {}
      state.speechRec = null;
    }
  }

  async function toggleMicRecording() {
    if (state.isRecording) {
      stopMicRecording();
      return;
    }
    // Barge-in immediately if AI is currently talking
    triggerBargeIn();

    if (!navigator.mediaDevices?.getUserMedia) {
      toast("Microphone access not supported here. Please type your question.", true);
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.recordedChunks = [];
      const mr = new MediaRecorder(stream);
      state.mediaRecorder = mr;
      state.isRecording = true;

      $("btn-mic").classList.add("recording");
      $("presenter-orb-wrap").classList.add("listening");
      setPresenterState("Listening (Click Mic to Send)...", "listening");
      $("caption-label").textContent = "LISTENING...";
      $("caption-text").textContent = "Speak naturally in Hindi, English, or Hinglish. Click Mic again when done.";

      startLiveSpeechPreview($("dock-lang").value);

      mr.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) state.recordedChunks.push(ev.data);
      };
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        stopLiveSpeechPreview();
        $("btn-mic").classList.remove("recording");
        $("presenter-orb-wrap").classList.remove("listening");
        await finalizeRecordedSpeech();
      };
      mr.start();
    } catch (err) {
      toast("Microphone permission denied. You can type your question instead.", true);
      setPresenterState("Ready to Present", "");
    }
  }

  function stopMicRecording() {
    state.isRecording = false;
    if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
      state.mediaRecorder.stop();
    }
  }

  async function finalizeRecordedSpeech() {
    const blob = new Blob(state.recordedChunks, { type: "audio/webm" });
    setPresenterState("Transcribing Speech...", "thinking");

    try {
      const fd = new FormData();
      fd.append("audio", blob, "customer.webm");
      fd.append("language_hint", $("dock-lang").value);
      const res = await fetch("/api/stt", { method: "POST", body: fd });
      if (res.ok) {
        const stt = await res.json();
        if (stt.transcript) {
          await sendQuestion(stt.transcript, stt.detected_style);
          return;
        }
      }
    } catch {}

    // Seamless fallback to browser Web Speech transcript when offline / no Gemini key
    const fallback = state.liveSpeechTranscript.trim();
    if (fallback) {
      toast("Used browser Speech Recognition (offline fallback).");
      await sendQuestion(fallback);
    } else {
      setPresenterState("Ready to Present", "");
      toast("Could not catch speech. Try speaking closer or type below.", true);
    }
  }

  // -------------------------------------------------------------------
  // Send Question & Execute Parallel demo_action
  // -------------------------------------------------------------------
  function submitTypedQuestion() {
    const inp = $("dock-text-input");
    const q = inp.value.trim();
    if (!q) return;
    inp.value = "";
    sendQuestion(q);
  }

  async function sendQuestion(question, detectedStyleHint = null) {
    if (!state.activeProduct) return;
    stopAllPlayback();
    appendUserBubble(question);
    setPresenterState("Thinking...", "thinking");
    $("caption-label").textContent = "CUSTOMER ASKED";
    $("caption-text").textContent = question;

    const payload = {
      type: "text_turn",
      product_key: state.activeProduct.key,
      question,
      session_id: state.sessionId,
      language_hint: $("dock-lang").value,
      detected_style_hint: detectedStyleHint,
      presenter_gender: $("dock-gender").value,
      generate_audio: $("dock-autospeak").checked,
    };

    if (sendWs(payload)) return;

    // HTTP fallback if WS disconnected
    try {
      const data = await api("/api/voice/turn", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      handleTurnResponse(data);
    } catch (err) {
      setPresenterState("Ready to Present", "");
      toast(err.message, true);
    }
  }

  function handleTurnResponse(data) {
    appendBotBubble(data);
    applyDemoAction(data.demo_action, data.detected_lang);

    $("caption-label").textContent =
      data.detected_lang === "hi"
        ? `AI PRESENTER • ${data.detected_style === "hinglish" ? "HINGLISH" : "हिन्दी"}`
        : "AI PRESENTER • ENGLISH";
    $("caption-text").textContent = data.answer;

    if (data.audio_url && $("dock-autospeak").checked) {
      playAudioWithOrb(data.audio_url, data.detected_lang);
    } else {
      setPresenterState(data.grounded ? "Ready for Next Question" : "Info Not in KB", data.grounded ? "" : "paused");
    }
  }

  function applyDemoAction(action, lang) {
    if (!action || !action.type || action.type === "none") return;
    const scenes = state.activeProduct?.scenes || [];

    if (action.type === "pause_demo") {
      state.isPaused = true;
      $("btn-pause-resume").textContent = "▶ Resume";
      setPresenterState("Demo Paused", "paused");
      return;
    }
    if (action.type === "resume_demo") {
      state.isPaused = false;
      $("btn-pause-resume").textContent = "⏸ Pause";
      advanceStage(1, false);
      return;
    }
    if (action.type === "compare_models") {
      openCompareModal();
      return;
    }
    if (action.type === "show_specs") {
      openSpecsModal();
      return;
    }
    if (action.type === "go_to_stage" || action.type === "highlight_feature") {
      const idx = scenes.findIndex((s) => s.stage_key === action.target);
      if (idx !== -1) {
        state.activeStageIndex = idx;
        renderStageStepper();
        renderActiveStage(true, action.label || (lang === "hi" ? "फीचर हाइलाइट" : "Feature Active"));
      }
    }
  }

  // -------------------------------------------------------------------
  // Web Audio API Glowing Presenter Orb & Waveform
  // -------------------------------------------------------------------
  function setPresenterState(text, cls) {
    const pill = $("presenter-state-pill");
    pill.className = "presenter-state-pill" + (cls ? ` ${cls}` : "");
    $("presenter-state-text").textContent = text;
  }

  function resetOrbEnergy() {
    $("presenter-orb-wrap").style.setProperty("--audio-lvl", "0");
    document.querySelectorAll(".waveform-bar").forEach((b) => (b.style.height = "6px"));
  }

  function playAudioWithOrb(audioUrl, lang) {
    stopAllPlayback();
    const audio = new Audio(audioUrl);
    audio.crossOrigin = "anonymous";
    state.activeAudio = audio;
    $("btn-interrupt").classList.remove("hidden");
    setPresenterState(lang === "hi" ? "Speaking हिन्दी..." : "Speaking English...", "speaking");

    try {
      if (!state.audioCtx) state.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      if (state.audioCtx.state === "suspended") state.audioCtx.resume();
      const src = state.audioCtx.createMediaElementSource(audio);
      const analyser = state.audioCtx.createAnalyser();
      analyser.fftSize = 64;
      src.connect(analyser);
      analyser.connect(state.audioCtx.destination);
      const freq = new Uint8Array(analyser.frequencyBinCount);
      const bars = document.querySelectorAll(".waveform-bar");

      const tick = () => {
        if (!state.activeAudio) return;
        analyser.getByteFrequencyData(freq);
        let sum = 0;
        for (let i = 0; i < freq.length; i++) sum += freq[i];
        const avg = Math.min(1, sum / (freq.length * 140));
        $("presenter-orb-wrap").style.setProperty("--audio-lvl", avg.toFixed(3));
        bars.forEach((b, i) => {
          const val = freq[i % freq.length] / 255;
          b.style.height = `${Math.max(5, Math.round(6 + val * 30))}px`;
        });
        state.rafId = requestAnimationFrame(tick);
      };
      state.rafId = requestAnimationFrame(tick);
    } catch {}

    audio.onended = () => {
      state.activeAudio = null;
      if (state.rafId) cancelAnimationFrame(state.rafId);
      resetOrbEnergy();
      $("btn-interrupt").classList.add("hidden");
      setPresenterState("Ready — Ask Next Question", "");
    };
    audio.onerror = () => {
      resetOrbEnergy();
      $("btn-interrupt").classList.add("hidden");
      setPresenterState("Audio unavailable", "paused");
    };
    audio.play().catch(() => {
      $("btn-interrupt").classList.add("hidden");
      setPresenterState("Click speaker to play", "");
    });
  }

  function appendUserBubble(text) {
    const thread = $("chat-messages");
    const el = document.createElement("div");
    el.className = "msg-bubble user";
    el.textContent = text;
    thread.appendChild(el);
    thread.scrollTop = thread.scrollHeight;
  }

  function appendBotBubble(data) {
    const thread = $("chat-messages");
    const el = document.createElement("div");
    el.className = `msg-bubble bot ${data.grounded ? "" : "abstained"}`;
    const langLabel = data.detected_style === "hindi" ? "हिन्दी" : data.detected_style === "hinglish" ? "Hinglish" : "English";
    const actionChip =
      data.demo_action && data.demo_action.type && data.demo_action.type !== "none"
        ? `<span class="tag action">⚡ ${escapeHtml(data.demo_action.label || data.demo_action.type)}</span>`
        : "";
    const citesHtml =
      data.sources && data.sources.length
        ? `<details class="msg-cite">
             <summary>Verified Sources (${data.sources.length})</summary>
             ${data.sources
               .map(
                 (s) =>
                   `<div class="cite-item"><strong>${escapeHtml(s.source)}</strong> • ${escapeHtml(s.section)} (score ${Number(s.score || 0).toFixed(2)})</div>`
               )
               .join("")}
           </details>`
        : "";

    el.innerHTML = `
      <div class="msg-body">${escapeHtml(data.answer)}</div>
      <div class="msg-meta">
        <span class="tag ${data.detected_lang === "hi" ? "hi" : "en"}">${langLabel}</span>
        <span class="tag ${data.grounded ? "ok" : "warn"}">${data.grounded ? "Grounded" : "Abstained"}</span>
        ${actionChip}
        <span>${data.response_time_ms}ms</span>
        ${
          data.conversation_id
            ? `<span class="fb-row">
                 <button class="fb-btn" data-cid="${data.conversation_id}" data-fb="1" title="Helpful">👍</button>
                 <button class="fb-btn neg" data-cid="${data.conversation_id}" data-fb="-1" title="Not helpful">👎</button>
               </span>`
            : ""
        }
      </div>
      ${citesHtml}`;

    el.querySelectorAll(".fb-btn").forEach((btn) =>
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/conversations/${btn.dataset.cid}/feedback`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ feedback: Number(btn.dataset.fb) }),
          });
          el.querySelectorAll(".fb-btn").forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          toast("Thanks for your feedback!");
        } catch {}
      })
    );

    thread.appendChild(el);
    thread.scrollTop = thread.scrollHeight;
  }

  // -------------------------------------------------------------------
  // Specs & Comparison Modals
  // -------------------------------------------------------------------
  async function openSpecsModal() {
    if (!state.activeProduct) return;
    $("specs-modal-title").textContent = `${state.activeProduct.name} — Specifications`;
    const specs = state.activeProduct.specs || [];
    $("specs-modal-body").innerHTML = specs.length
      ? `<table class="data-table">
           <thead><tr><th>Group</th><th>Specification</th><th>Value</th></tr></thead>
           <tbody>${specs.map((s) => `<tr><td>${escapeHtml(s.group_name)}</td><td>${escapeHtml(s.spec_label)}</td><td><strong>${escapeHtml(s.spec_value)}</strong></td></tr>`).join("")}</tbody>
         </table>`
      : `<p class="muted">No structured specs added yet. Upload details inside Admin Studio.</p>`;
    $("modal-specs").classList.remove("hidden");
  }

  async function openCompareModal() {
    if (!state.activeProduct) return;
    try {
      const res = await api(`/api/products/${state.activeProduct.key}/compare`);
      const c = res.comparison;
      if (!c || !c.rows || !c.rows.length) {
        $("compare-modal-body").innerHTML = `<p class="muted">No companion comparison variant configured for this product yet.</p>`;
      } else {
        const isHi = $("dock-lang").value === "hi";
        $("compare-modal-title").textContent = `Compare: ${c.primary_name} vs ${c.compare_name}`;
        $("compare-modal-body").innerHTML = `
          <table class="data-table">
            <thead>
              <tr>
                <th>Specification</th>
                <th>${escapeHtml(c.primary_name)} <br/><span style="color:var(--cyan);">${escapeHtml(c.primary_price)}</span></th>
                <th>${escapeHtml(c.compare_name)} <br/><span style="color:var(--text-soft);">${escapeHtml(c.compare_price)}</span></th>
              </tr>
            </thead>
            <tbody>
              ${c.rows.map((r) => `<tr><td>${escapeHtml(r.label)}</td><td><strong>${escapeHtml(r.primary)}</strong></td><td>${escapeHtml(r.secondary)}</td></tr>`).join("")}
            </tbody>
          </table>
          <div class="rag-meta" style="margin-top:14px;">
            <strong>Verdict:</strong> ${escapeHtml(isHi ? c.verdict_hi || c.verdict_en : c.verdict_en)}
          </div>`;
      }
      $("modal-compare").classList.remove("hidden");
    } catch (err) {
      toast(err.message, true);
    }
  }

  // -------------------------------------------------------------------
  // Admin Studio Functions
  // -------------------------------------------------------------------
  function populateAdminSelectors() {
    const opts = state.products.map((p) => `<option value="${escapeHtml(p.key)}">${escapeHtml(p.name)}</option>`).join("");
    $("kb-product-select").innerHTML = opts;
    $("demo-product-select").innerHTML = opts;
    if (state.activeProduct) {
      $("kb-product-select").value = state.activeProduct.key;
      $("demo-product-select").value = state.activeProduct.key;
    }
  }

  function renderAdminProducts() {
    $("admin-product-list").innerHTML = state.products
      .map(
        (p) => `
      <div class="glass-card pad">
        <span class="hud-badge">${escapeHtml(p.category_name || p.category_key)}</span>
        <h3 style="margin:8px 0 4px;">${escapeHtml(p.name)}</h3>
        <p class="muted">${escapeHtml(p.price_display || "")} • ${p.doc_count} docs • ${p.chunk_count} chunks • ${p.scene_count} stages</p>
        <div class="card-actions" style="margin-top:12px;">
          <button type="button" class="btn btn-cyan btn-sm" data-admin-open="${escapeHtml(p.key)}">Open Live Demo</button>
          ${!p.is_starter ? `<button type="button" class="btn btn-danger btn-sm" data-admin-del="${escapeHtml(p.key)}">Delete</button>` : ""}
        </div>
      </div>`
      )
      .join("");

    $("admin-product-list").querySelectorAll("[data-admin-open]").forEach((b) =>
      b.addEventListener("click", () => launchProductStage(b.dataset.adminOpen))
    );
    $("admin-product-list").querySelectorAll("[data-admin-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!confirm("Delete this product and its knowledge base?")) return;
        await api(`/api/products/${b.dataset.adminDel}`, { method: "DELETE" });
        await reloadProducts();
        toast("Product deleted.");
      })
    );
  }

  async function reloadProducts() {
    const prods = await api("/api/products");
    state.products = prods.products || [];
    renderCatalogGrid();
    populateAdminSelectors();
    renderAdminProducts();
  }

  async function handleCreateProduct(e) {
    e.preventDefault();
    try {
      const payload = {
        name: $("np-name").value.trim(),
        category_key: $("np-category").value,
        price_display: $("np-price").value.trim(),
        brand: $("np-brand").value.trim(),
        tagline: $("np-tagline").value.trim(),
        initial_text: $("np-notes").value.trim(),
      };
      const res = await api("/api/products", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      $("modal-new-product").classList.add("hidden");
      $("form-new-product").reset();
      await reloadProducts();
      toast(`Created "${res.product.name}"!`);
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function loadKBDocs() {
    const key = $("kb-product-select").value;
    if (!key) return;
    const res = await api(`/api/knowledge/${key}/documents`);
    const docs = res.documents || [];
    $("kb-doc-list").innerHTML = docs.length
      ? docs
          .map(
            (d) => `
          <div class="doc-item">
            <div>
              <strong>${escapeHtml(d.filename)}</strong>
              <small>v${d.version} • ${d.chunk_count} chunks • ${(d.size_bytes / 1024).toFixed(1)} KB</small>
            </div>
            <button type="button" class="btn btn-danger btn-sm" data-del-doc="${d.id}">Delete</button>
          </div>`
          )
          .join("")
      : `<p class="muted">No documents indexed yet.</p>`;

    $("kb-doc-list").querySelectorAll("[data-del-doc]").forEach((b) =>
      b.addEventListener("click", async () => {
        await api(`/api/knowledge/${key}/documents/${b.dataset.delDoc}`, { method: "DELETE" });
        loadKBDocs();
        reloadProducts();
        toast("Document removed.");
      })
    );
  }

  async function handleKBUpload() {
    const key = $("kb-product-select").value;
    const file = $("kb-file-input").files[0];
    if (!key || !file) { toast("Choose a PDF, TXT, or MD file first.", true); return; }
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api(`/api/knowledge/${key}/upload`, { method: "POST", body: fd });
      toast(res.status === "duplicate" ? "Duplicate document skipped." : `Indexed ${res.chunk_count} chunks!`);
      $("kb-file-input").value = "";
      loadKBDocs();
      reloadProducts();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function handleKBSaveText() {
    const key = $("kb-product-select").value;
    const title = $("kb-text-title").value.trim() || "product_notes";
    const content = $("kb-text-content").value.trim();
    if (content.length < 10) { toast("Enter at least 10 characters of product info.", true); return; }
    try {
      const res = await api(`/api/knowledge/${key}/text`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, content }),
      });
      toast(res.status === "duplicate" ? "Duplicate text already indexed." : `Indexed ${res.chunk_count} chunks!`);
      $("kb-text-title").value = "";
      $("kb-text-content").value = "";
      loadKBDocs();
      reloadProducts();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function handleRAGTest() {
    const key = $("kb-product-select").value;
    const query = $("rag-query-input").value.trim();
    if (!key || !query) return;
    try {
      const res = await api(`/api/knowledge/${key}/search`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, top_k: 4 }),
      });
      $("rag-meta").classList.remove("hidden");
      $("rag-meta").innerHTML = `
        <span class="tag ${res.has_evidence ? "ok" : "warn"}">${res.has_evidence ? "Evidence Verified" : "Below Threshold (Will Abstain)"}</span>
        <span class="tag en">${escapeHtml(res.mode)}</span>
        <span class="muted">Top score: <strong>${Number(res.top_score).toFixed(3)}</strong></span>
        ${res.expanded_query !== query ? `<div style="width:100%;" class="muted">Cross-lingual expanded: <em>${escapeHtml(res.expanded_query)}</em></div>` : ""}`;
      $("rag-results").innerHTML = (res.chunks || [])
        .map(
          (c) => `
        <div class="rag-chunk">
          <strong>${escapeHtml(c.source)}</strong> • ${escapeHtml(c.section)}
          <span class="tag" style="margin-left:6px;">score ${Number(c.score).toFixed(2)} | bm25 ${Number(c.bm25_score).toFixed(2)} | dense ${Number(c.dense_score).toFixed(2)}</span>
          <pre>${escapeHtml(c.text.slice(0, 320))}</pre>
        </div>`
        )
        .join("");
    } catch (err) {
      toast(err.message, true);
    }
  }

  // Demo Studio & MP4
  async function loadDemoStagesEditor() {
    const key = $("demo-product-select").value;
    if (!key) return;
    const res = await api(`/api/demos/${key}/scenes`);
    const scenes = res.scenes || [];
    $("demo-stages-list").innerHTML = scenes
      .map(
        (s, idx) => `
      <div class="stage-edit-card" data-idx="${idx}" data-stage-key="${escapeHtml(s.stage_key)}" data-visual-mode="${escapeHtml(s.visual_mode)}" data-badge="${escapeHtml(s.badge)}" data-metric="${escapeHtml(s.metric)}" data-hotspot="${escapeHtml(s.hotspot_target)}">
        <div class="muted" style="margin-bottom:4px;"><strong>#${idx + 1} ${escapeHtml(s.stage_key)}</strong></div>
        <input class="form-input st-title-en" value="${escapeHtml(s.title_en)}" placeholder="Title (EN)" />
        <input class="form-input st-title-hi" value="${escapeHtml(s.title_hi)}" placeholder="Title (HI)" />
        <textarea class="form-textarea st-nar-en" rows="2" placeholder="Narration (EN)">${escapeHtml(s.narration_en)}</textarea>
        <textarea class="form-textarea st-nar-hi" rows="2" placeholder="Narration (HI)">${escapeHtml(s.narration_hi)}</textarea>
        <input type="hidden" class="st-hl-en" value="${escapeHtml(JSON.stringify(s.highlights_en || []))}" />
        <input type="hidden" class="st-hl-hi" value="${escapeHtml(JSON.stringify(s.highlights_hi || []))}" />
      </div>`
      )
      .join("");
  }

  async function handleSaveStages() {
    const key = $("demo-product-select").value;
    const cards = Array.from(document.querySelectorAll(".stage-edit-card"));
    const scenes = cards.map((c) => ({
      stage_key: c.dataset.stageKey,
      visual_mode: c.dataset.visualMode,
      badge: c.dataset.badge,
      metric: c.dataset.metric,
      hotspot_target: c.dataset.hotspot,
      title_en: c.querySelector(".st-title-en").value,
      title_hi: c.querySelector(".st-title-hi").value,
      narration_en: c.querySelector(".st-nar-en").value,
      narration_hi: c.querySelector(".st-nar-hi").value,
      highlights_en: JSON.parse(c.querySelector(".st-hl-en").value || "[]"),
      highlights_hi: JSON.parse(c.querySelector(".st-hl-hi").value || "[]"),
    }));
    await api(`/api/demos/${key}/scenes`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenes }),
    });
    toast("Demo stages saved!");
  }

  async function handleRenderMP4() {
    const key = $("demo-product-select").value;
    if (!key) return;
    $("mp4-progress-box").classList.remove("hidden");
    $("mp4-player-box").classList.add("hidden");
    $("mp4-progress-fill").style.width = "8%";
    try {
      const start = await api(`/api/demos/${key}/render-video`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language: $("mp4-lang").value, presenter_gender: $("mp4-gender").value }),
      });
      pollJob(start.job_id);
    } catch (err) {
      toast(err.message, true);
    }
  }

  function pollJob(jobId) {
    const timer = setInterval(async () => {
      try {
        const job = await api(`/api/jobs/${jobId}`);
        $("mp4-progress-msg").textContent = job.stage_message || job.status;
        $("mp4-progress-pct").textContent = `${job.progress || 0}%`;
        $("mp4-progress-fill").style.width = `${job.progress || 0}%`;
        if (job.status === "completed") {
          clearInterval(timer);
          $("mp4-player-box").classList.remove("hidden");
          $("mp4-video-el").src = job.video_url;
          $("mp4-download-link").href = job.video_url;
          loadVideoLibrary();
          toast("MP4 video export complete!");
        } else if (job.status === "failed") {
          clearInterval(timer);
          toast(`Render failed: ${job.error_message || "unknown"}`, true);
        }
      } catch {
        clearInterval(timer);
      }
    }, 1500);
  }

  async function loadVideoLibrary() {
    const res = await api("/api/videos");
    const list = res.videos || [];
    $("mp4-library").innerHTML = list.length
      ? list
          .map(
            (v) => `
          <div class="doc-item">
            <div>
              <strong>${escapeHtml(v.title)}</strong>
              <small>${v.language.toUpperCase()} • ${v.status}</small>
            </div>
            ${v.video_url && v.status === "completed" ? `<a href="${escapeHtml(v.video_url)}" target="_blank" class="btn btn-glass btn-sm">Play / DL</a>` : ""}
          </div>`
          )
          .join("")
      : `<p class="muted">No exported MP4 videos yet.</p>`;
  }

  // Insights
  async function loadInsights() {
    try {
      const [ov, convs, st] = await Promise.all([
        api("/api/analytics/overview"),
        api("/api/conversations?limit=40"),
        api("/api/settings/status"),
      ]);
      $("insights-kpis").innerHTML = [
        ["Products", ov.total_products],
        ["Live Sessions", ov.total_sessions],
        ["Total Questions", ov.total_questions],
        ["Grounded Rate", ov.total_questions ? `${Math.round((ov.grounded_questions / ov.total_questions) * 100)}%` : "—"],
        ["Unanswered", ov.unanswered_questions],
        ["Avg Latency", `${ov.avg_latency_ms} ms`],
      ]
        .map(([lbl, val]) => `<div class="kpi-card"><small>${lbl}</small><strong>${val}</strong></div>`)
        .join("");

      const lb = ov.language_breakdown || {};
      const lbTotal = Math.max(1, Object.values(lb).reduce((a, b) => a + b, 0));
      $("insights-lang-bars").innerHTML = Object.keys(lb).length
        ? Object.entries(lb)
            .map(([k, v]) => `<div class="bar-row"><div class="bar-row-top"><span>${escapeHtml(k)}</span><strong>${v} (${Math.round((v / lbTotal) * 100)}%)</strong></div><div class="bar-track"><div class="bar-fill" style="width:${(v / lbTotal) * 100}%"></div></div></div>`)
            .join("")
        : `<p class="muted">Ask questions in Showroom to populate language metrics.</p>`;

      $("insights-system-status").innerHTML = Object.entries({
        LLM: st.llm_provider,
        STT: st.stt_provider,
        TTS: st.tts_provider,
        "Vector Store": st.vector_store,
      })
        .map(([k, v]) => `<div class="status-kv"><small>${k}</small><strong>${escapeHtml(v)}</strong></div>`)
        .join("");

      $("insights-unanswered").innerHTML = (ov.recent_unanswered || []).length
        ? ov.recent_unanswered.map((u) => `<div class="doc-item"><div><strong>${escapeHtml(u.question)}</strong><small>${escapeHtml(u.product_name)} • ${escapeHtml(u.detected_lang)}</small></div></div>`).join("")
        : `<p class="muted">Zero unanswered questions — great KB coverage!</p>`;

      const ti = ov.top_intents || [];
      const tiMax = Math.max(1, ...ti.map((x) => x.count));
      $("insights-intents").innerHTML = ti.length
        ? ti.map((x) => `<div class="bar-row"><div class="bar-row-top"><span>${escapeHtml(x.intent)}</span><strong>${x.count}</strong></div><div class="bar-track"><div class="bar-fill" style="width:${(x.count / tiMax) * 100}%"></div></div></div>`).join("")
        : `<p class="muted">No intent data yet.</p>`;

      $("insights-conv-tbody").innerHTML = (convs.conversations || [])
        .map(
          (c) => `
        <tr>
          <td>${escapeHtml(c.product_name || c.product_key)}</td>
          <td>${escapeHtml(c.question)}</td>
          <td><span class="tag ${c.detected_lang === "hi" ? "hi" : "en"}">${escapeHtml(c.detected_style)}</span></td>
          <td>${c.demo_action?.type && c.demo_action.type !== "none" ? `<span class="tag action">${escapeHtml(c.demo_action.target || c.demo_action.type)}</span>` : "—"}</td>
          <td><span class="tag ${c.grounded ? "ok" : "warn"}">${c.grounded ? "Grounded" : "Abstained"}</span></td>
          <td>${c.response_time_ms} ms</td>
        </tr>`
        )
        .join("") || `<tr><td colspan="6" class="muted">No conversations recorded yet.</td></tr>`;
    } catch {}
  }

  document.addEventListener("DOMContentLoaded", init);
})();

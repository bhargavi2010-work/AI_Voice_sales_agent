/* =====================================================================
   AI Product Studio — Admin Panel Controller (/admin)
   Auth, Daily/Monthly/Yearly Trends, Photo Upload, KB/RAG, Demo Studio,
   History & CSV Export, Analytics, Settings
   ===================================================================== */

(() => {
  const state = {
    products: [],
    categories: [],
    scenePresets: [],
    dashPeriod: "daily",
    demoLang: "en",
    demoScenes: [],
    histKind: "conv",
  };

  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  function toast(msg, isErr = false) {
    const t = $("a-toast");
    t.textContent = msg;
    t.style.background = isErr ? "#991b1b" : "#0f172a";
    t.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => t.classList.add("hidden"), 3200);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, { credentials: "same-origin", ...opts });
    if (res.status === 401 && !url.includes("/login")) {
      showLogin();
      throw new Error("Please sign in again.");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
    return data;
  }

  function showLogin() {
    $("admin-login-screen").classList.remove("hidden");
    $("admin-app").classList.add("hidden");
  }

  function showApp() {
    $("admin-login-screen").classList.add("hidden");
    $("admin-app").classList.remove("hidden");
    bootstrap();
  }

  async function init() {
    bindEvents();
    const me = await api("/api/admin/me").catch(() => ({ authenticated: false }));
    if (me.authenticated) showApp();
    else showLogin();
  }

  async function bootstrap() {
    try {
      const [cfg, prods] = await Promise.all([api("/api/config"), api("/api/products")]);
      state.categories = cfg.categories || [];
      state.scenePresets = cfg.scene_presets || [];
      state.products = prods.products || [];
      populateProductDropdowns();
      populateScenePresets();
      loadDashboard();
    } catch (err) {
      toast(err.message, true);
    }
  }

  function bindEvents() {
    $("form-login").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("login-error").classList.add("hidden");
      try {
        await api("/api/admin/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password: $("login-password").value }),
        });
        $("login-password").value = "";
        showApp();
      } catch (err) {
        $("login-error").textContent = err.message;
        $("login-error").classList.remove("hidden");
      }
    });

    $("btn-logout").addEventListener("click", async () => {
      await api("/api/admin/logout", { method: "POST" }).catch(() => {});
      showLogin();
    });

    document.querySelectorAll(".sb-item[data-page]").forEach((b) =>
      b.addEventListener("click", () => switchPage(b.dataset.page))
    );

    // Dashboard period pills
    document.querySelectorAll("#dash-period-pills .p-pill").forEach((b) =>
      b.addEventListener("click", () => {
        document.querySelectorAll("#dash-period-pills .p-pill").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        state.dashPeriod = b.dataset.period;
        loadDashboard();
      })
    );

    // Catalogue
    $("btn-add-product").addEventListener("click", () => openProductModal(null));
    $("cat-search").addEventListener("input", renderCatalogueManager);
    $("cat-filter").addEventListener("change", renderCatalogueManager);
    $("cat-sort").addEventListener("change", renderCatalogueManager);
    $("form-product").addEventListener("submit", saveProduct);

    // KB
    $("kb-prod-select").addEventListener("change", loadKB);
    $("btn-kb-upload").addEventListener("click", uploadKBDoc);
    $("btn-kb-save-text").addEventListener("click", saveKBText);
    $("btn-rag-run").addEventListener("click", runRAGTest);

    // Demo Studio
    $("demo-prod-select").addEventListener("change", loadDemoStudio);
    $("demo-lang-en").addEventListener("click", () => {
      state.demoLang = "en";
      $("demo-lang-en").classList.add("active");
      $("demo-lang-hi").classList.remove("active");
      renderDemoStagesEditor();
    });
    $("demo-lang-hi").addEventListener("click", () => {
      state.demoLang = "hi";
      $("demo-lang-hi").classList.add("active");
      $("demo-lang-en").classList.remove("active");
      renderDemoStagesEditor();
    });
    $("btn-save-demo-scenes").addEventListener("click", saveDemoStages);
    $("btn-generate-mp4").addEventListener("click", startMP4);
    $("demo-bg-preset").addEventListener("change", async (e) => {
      const key = $("demo-prod-select").value;
      const url = e.target.value;
      if (!key || !url) return;
      await api(`/api/products/${key}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ showroom_bg_url: url }),
      });
      $("demo-bg-preview").src = url;
      await refreshProducts();
      toast("Showroom background updated for this product!");
    });
    $("demo-bg-upload").addEventListener("change", async (e) => {
      const file = e.target.files[0];
      const key = $("demo-prod-select").value;
      if (!file || !key) return;
      const fd = new FormData();
      fd.append("file", file);
      try {
        const res = await api(`/api/products/${key}/background`, { method: "POST", body: fd });
        $("demo-bg-preview").src = res.showroom_bg_url;
        await refreshProducts();
        toast("Custom room background uploaded!");
      } catch (err) { toast(err.message, true); }
    });

    // History
    $("hist-period").addEventListener("change", loadHistory);
    $("hist-product").addEventListener("change", loadHistory);
    $("hist-tab-conv").addEventListener("click", () => toggleHistTab("conv"));
    $("hist-tab-views").addEventListener("click", () => toggleHistTab("views"));
    $("btn-export-csv").addEventListener("click", () => {
      const p = $("hist-period").value;
      const pk = $("hist-product").value || "all";
      const k = state.histKind === "views" ? "views" : "conversations";
      window.location.href = `/api/admin/export-csv?period=${p}&product_key=${pk}&kind=${k}`;
    });

    // Analytics
    $("an-period").addEventListener("change", loadAnalytics);

    // Settings
    document.querySelectorAll(".sm-item").forEach((b) =>
      b.addEventListener("click", () => {
        document.querySelectorAll(".sm-item").forEach((x) => x.classList.remove("active"));
        document.querySelectorAll(".stab-panel").forEach((p) => p.classList.remove("active"));
        b.classList.add("active");
        $(`stab-${b.dataset.stab}`).classList.add("active");
      })
    );
    $("btn-save-settings").addEventListener("click", saveSettings);

    document.querySelectorAll("[data-close]").forEach((b) =>
      b.addEventListener("click", () => $(b.dataset.close).classList.add("hidden"))
    );
  }

  function switchPage(page) {
    const titles = {
      dashboard: "Dashboard Overview",
      catalogue: "Product Catalogue Manager",
      knowledge: "Knowledge Base & RAG Lab",
      demos: "Demo Studio & MP4 Export",
      history: "History & View Logs",
      analytics: "Detailed Analytics",
      settings: "Settings & System Health",
    };
    $("ws-page-title").textContent = titles[page] || "Admin Studio";
    document.querySelectorAll(".sb-item[data-page]").forEach((b) => b.classList.toggle("active", b.dataset.page === page));
    document.querySelectorAll(".a-page").forEach((p) => p.classList.toggle("active", p.id === `page-${page}`));

    if (page === "dashboard") loadDashboard();
    if (page === "catalogue") renderCatalogueManager();
    if (page === "knowledge") loadKB();
    if (page === "demos") loadDemoStudio();
    if (page === "history") loadHistory();
    if (page === "analytics") loadAnalytics();
    if (page === "settings") loadSettings();
  }

  function populateProductDropdowns() {
    const prodOpts = state.products.map((p) => `<option value="${esc(p.key)}">${esc(p.name)}</option>`).join("");
    $("kb-prod-select").innerHTML = prodOpts;
    $("demo-prod-select").innerHTML = prodOpts;
    $("hist-product").innerHTML = `<option value="all">All Products</option>${prodOpts}`;

    const catOpts = state.categories.filter((c) => c.is_active).map((c) => `<option value="${esc(c.key)}">${esc(c.name)}</option>`).join("");
    $("cat-filter").innerHTML = `<option value="all">All Categories</option>${catOpts}`;
    $("mp-cat").innerHTML = catOpts;
  }

  async function refreshProducts() {
    const res = await api("/api/products");
    state.products = res.products || [];
    populateProductDropdowns();
  }

  // -------------------------------------------------------------------
  // Dashboard & Trend Line Chart
  // -------------------------------------------------------------------
  async function loadDashboard() {
    try {
      const d = await api(`/api/admin/analytics?period=${state.dashPeriod}`);
      $("kpi-views").textContent = d.total_views.toLocaleString();
      $("kpi-sessions").textContent = d.total_sessions.toLocaleString();
      $("kpi-questions").textContent = d.total_questions.toLocaleString();
      $("kpi-rating").textContent = `${d.rating}/5`;

      renderTrendChart(d.trend);

      const tps = d.top_products || [];
      const sumScore = Math.max(1, tps.reduce((s, p) => s + p.views + p.questions, 0));
      $("dash-top-products").innerHTML = tps.length
        ? tps
            .map((p, i) => {
              const score = p.views + p.questions;
              const pct = Math.round((score / sumScore) * 100);
              return `
                <div class="tp-row">
                  <img src="${esc(p.image_url || "/static/assets/prod_smart_tv.jpg")}" class="tp-thumb" alt="" />
                  <div class="tp-info">
                    <div class="tp-top"><span>${i + 1}. ${esc(p.name)}</span><span>${pct}%</span></div>
                    <div class="tp-bar"><div class="tp-fill" style="width:${pct}%"></div></div>
                  </div>
                </div>`;
            })
            .join("")
        : `<p class="sub">No customer activity recorded for this period yet.</p>`;
    } catch (err) {
      toast(err.message, true);
    }
  }

  function renderTrendChart(trend) {
    const wrap = $("trend-chart-wrap");
    const labels = trend?.labels || [];
    const views = trend?.views || [];
    const sess = trend?.sessions || [];
    if (!labels.length) { wrap.innerHTML = `<p class="sub">No trend data yet.</p>`; return; }

    const W = 620, H = 220, padL = 36, padR = 16, padT = 16, padB = 30;
    const maxVal = Math.max(4, ...views, ...sess);
    const xStep = (W - padL - padR) / Math.max(1, labels.length - 1);
    const yPos = (v) => padT + (H - padT - padB) * (1 - v / maxVal);
    const pts = (arr) => arr.map((v, i) => `${(padL + i * xStep).toFixed(1)},${yPos(v).toFixed(1)}`).join(" ");

    const gridLines = [0, 0.5, 1]
      .map((f) => {
        const y = padT + (H - padT - padB) * (1 - f);
        return `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="4 4"/>
                <text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="#64748b">${Math.round(f * maxVal)}</text>`;
      })
      .join("");
    const xLabels = labels
      .map((l, i) => `<text x="${(padL + i * xStep).toFixed(1)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#64748b">${esc(l)}</text>`)
      .join("");
    const dots = (arr, color) =>
      arr.map((v, i) => `<circle cx="${(padL + i * xStep).toFixed(1)}" cy="${yPos(v).toFixed(1)}" r="4" fill="${color}" stroke="#fff" stroke-width="1.5"/>`).join("");

    wrap.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" width="100%" height="220">
        ${gridLines}
        <polyline fill="none" stroke="#2563eb" stroke-width="2.8" points="${pts(views)}"/>
        <polyline fill="none" stroke="#7c3aed" stroke-width="2.8" points="${pts(sess)}"/>
        ${dots(views, "#2563eb")}
        ${dots(sess, "#7c3aed")}
        ${xLabels}
      </svg>`;
  }

  // -------------------------------------------------------------------
  // Product Catalogue Manager
  // -------------------------------------------------------------------
  function renderCatalogueManager() {
    const q = ($("cat-search").value || "").toLowerCase().trim();
    const cat = $("cat-filter").value || "all";
    const sort = $("cat-sort").value || "default";
    let list = state.products.filter((p) => {
      const okC = cat === "all" || p.category_key === cat;
      const okQ = !q || p.name.toLowerCase().includes(q) || (p.brand || "").toLowerCase().includes(q);
      return okC && okQ;
    });
    if (sort === "name") list = [...list].sort((a, b) => a.name.localeCompare(b.name));
    if (sort === "newest") list = [...list].sort((a, b) => (b.created_at || 0) - (a.created_at || 0));

    $("admin-prod-grid").innerHTML = list
      .map(
        (p) => `
      <div class="prod-card">
        <img src="${esc(p.image_url || "/static/assets/prod_smart_tv.jpg")}" alt="${esc(p.name)}" />
        <h4>${esc(p.name)}</h4>
        <div class="prod-meta">${esc(p.category_name || p.category_key)} • ${p.doc_count} ${p.doc_count === 1 ? "doc" : "docs"} • ${p.scene_count} stages</div>
        <div class="prod-price">${esc(p.price_display || "—")}</div>
        <div class="prod-btns">
          <button type="button" class="btn-soft sm" data-edit="${esc(p.key)}">Edit</button>
          <button type="button" class="btn-danger-soft" data-del="${esc(p.key)}">Delete</button>
        </div>
      </div>`
      )
      .join("");

    $("admin-prod-grid").querySelectorAll("[data-edit]").forEach((b) =>
      b.addEventListener("click", () => {
        const prod = state.products.find((x) => x.key === b.dataset.edit);
        openProductModal(prod);
      })
    );
    $("admin-prod-grid").querySelectorAll("[data-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!confirm("Delete this product permanently?")) return;
        await api(`/api/products/${b.dataset.del}`, { method: "DELETE" });
        await refreshProducts();
        renderCatalogueManager();
        toast("Product deleted.");
      })
    );
  }

  function openProductModal(prod) {
    $("mp-title").textContent = prod ? `Edit ${prod.name}` : "Add New Product";
    $("mp-key").value = prod ? prod.key : "";
    $("mp-name").value = prod ? prod.name : "";
    $("mp-cat").value = prod ? prod.category_key : "custom";
    $("mp-brand").value = prod ? prod.brand || "" : "";
    $("mp-price").value = prod ? prod.price_display || "" : "";
    $("mp-tagline").value = prod ? prod.tagline || "" : "";
    $("mp-image").value = "";
    $("mp-notes").value = "";
    $("mp-notes-wrap").classList.toggle("hidden", Boolean(prod));
    $("modal-product").classList.remove("hidden");
  }

  async function saveProduct(e) {
    e.preventDefault();
    const key = $("mp-key").value.trim();
    const payload = {
      name: $("mp-name").value.trim(),
      category_key: $("mp-cat").value,
      brand: $("mp-brand").value.trim(),
      price_display: $("mp-price").value.trim(),
      tagline: $("mp-tagline").value.trim(),
    };
    try {
      let savedKey = key;
      if (key) {
        await api(`/api/products/${key}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      } else {
        payload.initial_text = $("mp-notes").value.trim();
        const res = await api("/api/products", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
        savedKey = res.product.key;
      }

      const photo = $("mp-image").files[0];
      if (photo && savedKey) {
        const fd = new FormData();
        fd.append("file", photo);
        await api(`/api/products/${savedKey}/image`, { method: "POST", body: fd });
      }
      $("modal-product").classList.add("hidden");
      await refreshProducts();
      renderCatalogueManager();
      toast(key ? "Product updated!" : "Product added to Showroom!");
    } catch (err) {
      toast(err.message, true);
    }
  }

  // -------------------------------------------------------------------
  // Knowledge Base & RAG Lab
  // -------------------------------------------------------------------
  async function loadKB() {
    const key = $("kb-prod-select").value;
    if (!key) return;
    const prod = state.products.find((p) => p.key === key);
    const docsRes = await api(`/api/knowledge/${key}/documents`);
    const docs = docsRes.documents || [];
    $("kb-stat-docs").textContent = docs.length;
    $("kb-stat-chunks").textContent = docs.reduce((s, d) => s + (d.chunk_count || 0), 0);
    $("kb-stat-updated").textContent = docs[0] ? new Date(docs[0].uploaded_at * 1000).toLocaleDateString() : "—";
    $("kb-doc-list").innerHTML = docs.length
      ? docs
          .map(
            (d) => `<div class="list-row">
              <div><strong>${esc(d.filename)}</strong><small>v${d.version} • ${d.chunk_count} chunks • ${(d.size_bytes / 1024).toFixed(1)} KB</small></div>
              <button type="button" class="btn-danger-soft" data-dd="${d.id}">Delete</button>
            </div>`
          )
          .join("")
      : `<p class="sub">No documents yet for ${esc(prod?.name || key)}.</p>`;
    $("kb-doc-list").querySelectorAll("[data-dd]").forEach((b) =>
      b.addEventListener("click", async () => {
        await api(`/api/knowledge/${key}/documents/${b.dataset.dd}`, { method: "DELETE" });
        await refreshProducts();
        loadKB();
        toast("Document removed.");
      })
    );
  }

  async function uploadKBDoc() {
    const key = $("kb-prod-select").value;
    const file = $("kb-file-input").files[0];
    if (!file) { toast("Select a PDF, TXT, or MD file first.", true); return; }
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api(`/api/knowledge/${key}/upload`, { method: "POST", body: fd });
      toast(res.status === "duplicate" ? "Duplicate skipped." : `Indexed ${res.chunk_count} chunks!`);
      $("kb-file-input").value = "";
      await refreshProducts();
      loadKB();
    } catch (err) { toast(err.message, true); }
  }

  async function saveKBText() {
    const key = $("kb-prod-select").value;
    const content = $("kb-text-body").value.trim();
    if (content.length < 10) { toast("Enter at least 10 characters.", true); return; }
    const title = $("kb-text-title").value.trim() || "manual_notes";
    try {
      const res = await api(`/api/knowledge/${key}/text`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, content }),
      });
      toast(res.status === "duplicate" ? "Duplicate skipped." : `Indexed ${res.chunk_count} chunks!`);
      $("kb-text-title").value = "";
      $("kb-text-body").value = "";
      await refreshProducts();
      loadKB();
    } catch (err) { toast(err.message, true); }
  }

  async function runRAGTest() {
    const key = $("kb-prod-select").value;
    const query = $("rag-query").value.trim();
    if (!key || !query) return;
    try {
      const r = await api(`/api/knowledge/${key}/search`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, top_k: 4 }),
      });
      const box = $("rag-result-box");
      box.className = `rag-result-box ${r.has_evidence ? "ok" : "warn"}`;
      box.innerHTML = r.has_evidence
        ? `<strong>✓ Relevant information found</strong> (Top score: ${Number(r.top_score).toFixed(2)} • ${esc(r.mode)})`
        : `<strong>⚠ Below relevance threshold — AI will abstain</strong> (Top score: ${Number(r.top_score).toFixed(2)})`;
      $("rag-sources-list").innerHTML = (r.chunks || [])
        .map(
          (c) => `<div class="list-row" style="flex-direction:column;align-items:flex-start;">
            <strong>${esc(c.source)} • ${esc(c.section)} (score ${Number(c.score).toFixed(2)})</strong>
            <small style="white-space:pre-wrap;">${esc(c.text.slice(0, 220))}</small>
          </div>`
        )
        .join("");
    } catch (err) { toast(err.message, true); }
  }

  // -------------------------------------------------------------------
  // Demo Studio & MP4
  // -------------------------------------------------------------------
  function populateScenePresets() {
    const sel = $("demo-bg-preset");
    if (!sel) return;
    sel.innerHTML =
      `<option value="">— Choose Preset Scene —</option>` +
      state.scenePresets.map((p) => `<option value="${esc(p.url)}">${esc(p.label)}</option>`).join("");
  }

  async function loadDemoStudio() {
    const key = $("demo-prod-select").value;
    if (!key) return;
    const prod = state.products.find((p) => p.key === key);
    $("demo-prod-preview").src = prod?.image_url || "/static/assets/prod_smart_tv.jpg";
    const bgUrl = prod?.showroom_bg_url || "/static/assets/showroom_living_room.jpg";
    if ($("demo-bg-preview")) $("demo-bg-preview").src = bgUrl;
    if ($("demo-bg-preset")) $("demo-bg-preset").value = bgUrl;
    const res = await api(`/api/demos/${key}/scenes`);
    state.demoScenes = res.scenes || [];
    renderDemoStagesEditor();
  }

  function renderDemoStagesEditor() {
    const isHi = state.demoLang === "hi";
    $("demo-stages-editor").innerHTML = state.demoScenes
      .map(
        (s, i) => `
      <div class="stage-card" data-idx="${i}">
        <div class="stage-card-head">
          <span class="stage-num-badge">${i + 1}. ${esc(s.stage_key)}</span>
          <label class="btn-soft sm" style="cursor:pointer;">
            Stage Photo
            <input type="file" accept=".jpg,.jpeg,.png,.webp" class="stage-img-inp hidden" data-stage="${esc(s.stage_key)}" />
          </label>
        </div>
        <input class="f-input full sc-title" value="${esc(isHi ? s.title_hi : s.title_en)}" placeholder="Stage title" />
        <textarea class="f-textarea sc-nar" rows="2" placeholder="Spoken narration">${esc(isHi ? s.narration_hi : s.narration_en)}</textarea>
      </div>`
      )
      .join("");

    $("demo-stages-editor").querySelectorAll(".sc-title").forEach((inp) =>
      inp.addEventListener("input", (e) => {
        const idx = Number(e.target.closest(".stage-card").dataset.idx);
        if (isHi) state.demoScenes[idx].title_hi = e.target.value;
        else state.demoScenes[idx].title_en = e.target.value;
      })
    );
    $("demo-stages-editor").querySelectorAll(".sc-nar").forEach((inp) =>
      inp.addEventListener("input", (e) => {
        const idx = Number(e.target.closest(".stage-card").dataset.idx);
        if (isHi) state.demoScenes[idx].narration_hi = e.target.value;
        else state.demoScenes[idx].narration_en = e.target.value;
      })
    );
    $("demo-stages-editor").querySelectorAll(".stage-img-inp").forEach((inp) =>
      inp.addEventListener("change", async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const fd = new FormData();
        fd.append("file", file);
        const key = $("demo-prod-select").value;
        const res = await api(`/api/demos/${key}/scenes/${e.target.dataset.stage}/image`, { method: "POST", body: fd });
        toast("Stage photo updated!");
        $("demo-prod-preview").src = res.image_url;
      })
    );
  }

  async function saveDemoStages() {
    const key = $("demo-prod-select").value;
    await api(`/api/demos/${key}/scenes`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenes: state.demoScenes }),
    });
    toast("Bilingual demo stages saved!");
  }

  async function startMP4() {
    const key = $("demo-prod-select").value;
    $("mp4-status-wrap").classList.remove("hidden");
    $("mp4-player-wrap").classList.add("hidden");
    try {
      const s = await api(`/api/demos/${key}/render-video`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language: $("mp4-lang").value, presenter_gender: $("mp4-gender").value }),
      });
      const timer = setInterval(async () => {
        const j = await api(`/api/jobs/${s.job_id}`);
        $("mp4-msg").textContent = j.stage_message || j.status;
        $("mp4-pct").textContent = `${j.progress || 0}%`;
        $("mp4-fill").style.width = `${j.progress || 0}%`;
        if (j.status === "completed") {
          clearInterval(timer);
          $("mp4-player-wrap").classList.remove("hidden");
          $("mp4-video").src = j.video_url;
          $("mp4-dl").href = j.video_url;
          toast("MP4 Demo Ready!");
        } else if (j.status === "failed") {
          clearInterval(timer);
          toast(j.error_message || "Render failed", true);
        }
      }, 1500);
    } catch (err) { toast(err.message, true); }
  }

  // -------------------------------------------------------------------
  // History & View Logs
  // -------------------------------------------------------------------
  function toggleHistTab(kind) {
    state.histKind = kind;
    $("hist-tab-conv").classList.toggle("active", kind === "conv");
    $("hist-tab-views").classList.toggle("active", kind === "views");
    $("hist-table-conv").classList.toggle("hidden", kind !== "conv");
    $("hist-table-views").classList.toggle("hidden", kind !== "views");
  }

  async function loadHistory() {
    const p = $("hist-period").value;
    const pk = $("hist-product").value || "all";
    const d = await api(`/api/admin/history?period=${p}&product_key=${pk}&limit=120`);
    const fmtTime = (ts) => new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

    $("hist-conv-tbody").innerHTML = (d.conversations || []).length
      ? d.conversations
          .map(
            (c) => `<tr>
              <td>${fmtTime(c.created_at)}</td>
              <td><strong>${esc(c.product_name || c.product_key)}</strong></td>
              <td><span class="badge-lang">${esc(c.detected_style)}</span></td>
              <td>${esc(c.question)}</td>
              <td>${esc(c.demo_action?.target || "—")}</td>
              <td><span class="${c.grounded ? "badge-ok" : "badge-warn"}">${c.grounded ? "Grounded" : "Abstained"}</span></td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="6" class="sub">No conversations in this period.</td></tr>`;

    $("hist-views-tbody").innerHTML = (d.views || []).length
      ? d.views
          .map(
            (v) => `<tr>
              <td>${fmtTime(v.created_at)}</td>
              <td><strong>${esc(v.product_name || v.product_key)}</strong></td>
              <td>${esc(v.category_key || "—")}</td>
              <td><span class="badge-lang">${esc(v.language || "auto")}</span></td>
              <td>${esc(v.source || "kiosk")}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="5" class="sub">No product views logged in this period.</td></tr>`;
  }

  // -------------------------------------------------------------------
  // Detailed Analytics
  // -------------------------------------------------------------------
  async function loadAnalytics() {
    const d = await api(`/api/admin/analytics?period=${$("an-period").value}`);
    const lb = d.language_breakdown || {};
    const lbTotal = Math.max(1, Object.values(lb).reduce((a, b) => a + b, 0));
    $("an-lang-bars").innerHTML = Object.keys(lb).length
      ? Object.entries(lb)
          .map(([k, v]) => `<div class="b-row"><div class="b-row-top"><span>${esc(k)}</span><span>${v} (${Math.round((v / lbTotal) * 100)}%)</span></div><div class="b-track"><div class="b-fill" style="width:${(v / lbTotal) * 100}%"></div></div></div>`)
          .join("")
      : `<p class="sub">No language data yet.</p>`;

    $("an-perf-grid").innerHTML = [
      ["Avg Response Time", `${d.avg_latency_ms} ms`],
      ["Grounded Rate", d.total_questions ? `${Math.round((d.grounded_questions / d.total_questions) * 100)}%` : "—"],
      ["Positive Ratings", d.feedback?.positive || 0],
      ["Negative Ratings", d.feedback?.negative || 0],
    ]
      .map(([l, v]) => `<div class="perf-box"><small>${l}</small><strong>${v}</strong></div>`)
      .join("");

    const ti = d.top_intents || [];
    const tiMax = Math.max(1, ...ti.map((x) => x.count));
    $("an-intent-bars").innerHTML = ti.length
      ? ti.map((x) => `<div class="b-row"><div class="b-row-top"><span>${esc(x.intent)}</span><span>${x.count}</span></div><div class="b-track"><div class="b-fill" style="width:${(x.count / tiMax) * 100}%"></div></div></div>`).join("")
      : `<p class="sub">No intent data yet.</p>`;

    $("an-unanswered").innerHTML = (d.recent_unanswered || []).length
      ? d.recent_unanswered.map((u) => `<div class="list-row"><div><strong>${esc(u.question)}</strong><small>${esc(u.product_name)} • ${esc(u.detected_lang)}</small></div></div>`).join("")
      : `<p class="sub">Zero unanswered questions!</p>`;
  }

  // -------------------------------------------------------------------
  // Settings
  // -------------------------------------------------------------------
  async function loadSettings() {
    const res = await api("/api/admin/settings");
    const s = res.settings || {};
    $("set-voice").innerHTML = Object.entries(res.voices || {})
      .map(([k, v]) => `<option value="${esc(k)}">${esc(v.label)}</option>`)
      .join("");
    $("set-lang").value = s.default_language || "auto";
    $("set-voice").value = s.default_tts_voice || "hi-IN-SwaraNeural";
    $("set-gender").value = s.default_presenter_gender || "female";
    $("set-idle").value = s.idle_reset_seconds ?? 120;
    $("set-enable-demo").checked = Boolean(s.enable_live_demo);
    $("set-allow-interrupt").checked = Boolean(s.allow_interrupt);
    $("set-save-conv").checked = Boolean(s.save_conversation);
    if ($("set-did-avatar")) $("set-did-avatar").checked = Boolean(s.use_did_avatar);

    const sys = res.system || {};
    $("set-health-grid").innerHTML = [
      ["LLM Provider", `${sys.llm_provider} (${sys.llm_model})`],
      ["Speech Recognition", sys.stt_provider],
      ["Voice Synthesis", sys.tts_provider],
      ["Talking Avatar", sys.avatar_provider || "Fast Static Presenter"],
      ["Vector Store", sys.vector_store],
      ["Database", sys.database],
      ["Admin Password", sys.admin_password_is_default ? "Default (set ADMIN_PASSWORD in .env)" : "Custom Configured"],
    ]
      .map(([l, v]) => `<div class="perf-box"><small>${l}</small><strong style="font-size:0.86rem;">${esc(v)}</strong></div>`)
      .join("");
  }

  async function saveSettings() {
    await api("/api/admin/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        default_language: $("set-lang").value,
        default_tts_voice: $("set-voice").value,
        default_presenter_gender: $("set-gender").value,
        idle_reset_seconds: Number($("set-idle").value || 0),
        enable_live_demo: $("set-enable-demo").checked,
        allow_interrupt: $("set-allow-interrupt").checked,
        save_conversation: $("set-save-conv").checked,
        use_did_avatar: $("set-did-avatar") ? $("set-did-avatar").checked : true,
      }),
    });
    toast("Settings saved!");
  }

  document.addEventListener("DOMContentLoaded", init);
})();

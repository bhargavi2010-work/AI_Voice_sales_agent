/* =====================================================================
   Interactive Product Visualizers (Engine 3 Frontend Stage Renderer)
   Supports Smart TV, Smart AC, Wireless Earbuds + Generic custom products
   ===================================================================== */

window.VoxDemoStage = (() => {
  function renderCatalogPreview(product) {
    const type = product.visualizer_type || "generic";
    const accent = product.accent_color || "#22D3EE";

    if (type === "smart_tv") {
      return `
        <svg viewBox="0 0 320 175" width="270" height="148" aria-label="Smart TV preview">
          <defs>
            <linearGradient id="tvBg" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#0ea5e9" stop-opacity="0.55"/>
              <stop offset="50%" stop-color="#8b5cf6" stop-opacity="0.5"/>
              <stop offset="100%" stop-color="#0f172a"/>
            </linearGradient>
          </defs>
          <rect x="28" y="18" width="264" height="128" rx="10" fill="#0b1220" stroke="${accent}" stroke-width="2.5"/>
          <rect x="36" y="26" width="248" height="112" rx="6" fill="url(#tvBg)"/>
          <circle cx="160" cy="82" r="28" fill="none" stroke="#fff" stroke-opacity="0.35" stroke-width="2"/>
          <text x="160" y="79" text-anchor="middle" fill="#fff" font-size="14" font-weight="800">4K OLED</text>
          <text x="160" y="96" text-anchor="middle" fill="#67e8f9" font-size="10" font-weight="700">144Hz • DOLBY</text>
          <rect x="122" y="149" width="76" height="6" rx="3" fill="#475569"/>
        </svg>`;
    }

    if (type === "smart_ac") {
      return `
        <svg viewBox="0 0 320 175" width="270" height="148" aria-label="Smart AC preview">
          <rect x="30" y="28" width="260" height="72" rx="14" fill="#1e293b" stroke="${accent}" stroke-width="2.2"/>
          <line x1="48" y1="84" x2="272" y2="84" stroke="#38bdf8" stroke-width="3" stroke-linecap="round"/>
          <rect x="218" y="42" width="54" height="24" rx="6" fill="#070b14" stroke="#38bdf8" stroke-opacity="0.5"/>
          <text x="245" y="58" text-anchor="middle" fill="#67e8f9" font-size="12" font-weight="800">22°C</text>
          <path d="M80 108 C80 132, 65 142, 65 156" fill="none" stroke="#38bdf8" stroke-width="2.2" stroke-dasharray="6 6" class="flow-dash"/>
          <path d="M140 108 C140 132, 130 144, 130 158" fill="none" stroke="#22d3ee" stroke-width="2.2" stroke-dasharray="6 6" class="flow-dash"/>
          <path d="M200 108 C200 132, 206 144, 206 158" fill="none" stroke="#8b5cf6" stroke-width="2.2" stroke-dasharray="6 6" class="flow-dash"/>
          <path d="M250 108 C250 132, 262 142, 262 156" fill="none" stroke="#38bdf8" stroke-width="2.2" stroke-dasharray="6 6" class="flow-dash"/>
        </svg>`;
    }

    if (type === "earbuds") {
      return `
        <svg viewBox="0 0 320 175" width="270" height="148" aria-label="Wireless earbuds preview">
          <rect x="106" y="74" width="108" height="74" rx="28" fill="#1e293b" stroke="${accent}" stroke-width="2.2"/>
          <line x1="106" y1="100" x2="214" y2="100" stroke="#475569" stroke-width="2"/>
          <circle cx="160" cy="118" r="4" fill="#10b981"/>
          <g transform="translate(88, 28)">
            <ellipse cx="0" cy="18" rx="18" ry="20" fill="#0f172a" stroke="#a78bfa" stroke-width="2.5"/>
            <rect x="-5" y="32" width="10" height="32" rx="5" fill="#1e293b" stroke="#a78bfa" stroke-width="2"/>
          </g>
          <g transform="translate(232, 28)">
            <ellipse cx="0" cy="18" rx="18" ry="20" fill="#0f172a" stroke="#22d3ee" stroke-width="2.5"/>
            <rect x="-5" y="32" width="10" height="32" rx="5" fill="#1e293b" stroke="#22d3ee" stroke-width="2"/>
          </g>
          <text x="160" y="138" text-anchor="middle" fill="#cbd5e1" font-size="9" font-weight="700">48 dB ANC • 42H</text>
        </svg>`;
    }

    return `
      <svg viewBox="0 0 320 175" width="270" height="148" aria-label="Product preview">
        <rect x="65" y="24" width="190" height="126" rx="20" fill="#0f172a" stroke="${accent}" stroke-width="2.2"/>
        <circle cx="160" cy="78" r="28" fill="${accent}" fill-opacity="0.18" stroke="${accent}" stroke-width="2"/>
        <text x="160" y="83" text-anchor="middle" fill="#fff" font-size="13" font-weight="800">AI DEMO</text>
        <text x="160" y="128" text-anchor="middle" fill="#94a3b8" font-size="10">${(product.brand || "VoxDemo").slice(0, 18)}</text>
      </svg>`;
  }

  function renderInteractiveStage(container, product, stage) {
    const mode = (stage?.visual_mode || stage?.stage_key || "overview").toLowerCase();
    const type = product?.visualizer_type || "generic";
    const accent = product?.accent_color || "#22D3EE";

    if (type === "smart_tv") {
      const screenConfigs = {
        overview: { grad: "#1d4ed8,#7c3aed", label: "LUMINA X9 OLED", sub: "65\" Self-Lit 4K • AI Demo Ready", chip: "LIVE STAGE" },
        display: { grad: "#ec4899,#f59e0b,#06b6d4", label: "1,800 nits HDR", sub: "Dolby Vision IQ • Infinite Black Contrast", chip: "VIVID OLED" },
        sound: { grad: "#0f766e,#0284c7", label: "60W DOLBY ATMOS", sub: "4.2.2 Spatial Speakers • Clear Voice Pro", chip: "ATMOS ON" },
        gaming_mode: { grad: "#10b981,#06b6d4", label: "144Hz GAME HUD", sub: "VRR • ALLM • 0.1ms • ~5.2ms Input Lag", chip: "FPS: 144" },
        connectivity: { grad: "#6366f1,#22d3ee", label: "4× HDMI 2.1", sub: "eARC • USB 3.0 • Wi-Fi 6E • AirPlay 2", chip: "CONNECTED" },
        summary: { grad: "#7c3aed,#0891b2", label: "₹1,29,990", sub: "2 Yr Full + 3 Yr Panel Warranty", chip: "IN STOCK" },
      };
      const cfg = screenConfigs[mode] || screenConfigs.overview;
      const [c1, c2] = cfg.grad.split(",");
      const extraSvg =
        mode === "gaming_mode"
          ? `<g>
               <circle cx="260" cy="128" r="24" fill="none" stroke="#10b981" stroke-width="2" class="hotspot-pulse"/>
               <line x1="238" y1="128" x2="282" y2="128" stroke="#6ee7b7" stroke-width="1.5"/>
               <line x1="260" y1="106" x2="260" y2="150" stroke="#6ee7b7" stroke-width="1.5"/>
               <rect x="74" y="54" width="84" height="24" rx="6" fill="rgba(7,11,20,0.8)" stroke="#10b981"/>
               <text x="116" y="70" text-anchor="middle" fill="#6ee7b7" font-size="10" font-weight="800">VRR: ACTIVE</text>
             </g>`
          : mode === "sound"
          ? `<g>
               <circle cx="260" cy="128" r="56" fill="none" stroke="#22d3ee" stroke-width="2" class="wave-expand"/>
               <circle cx="260" cy="128" r="82" fill="none" stroke="#8b5cf6" stroke-width="1.5" class="wave-expand"/>
             </g>`
          : mode === "connectivity"
          ? `<g>
               <rect x="110" y="216" width="60" height="16" rx="3" fill="#070b14" stroke="#22d3ee"/>
               <text x="140" y="227" text-anchor="middle" fill="#67e8f9" font-size="8" font-weight="700">HDMI 2.1</text>
               <rect x="180" y="216" width="60" height="16" rx="3" fill="#070b14" stroke="#22d3ee"/>
               <text x="210" y="227" text-anchor="middle" fill="#67e8f9" font-size="8" font-weight="700">HDMI 2.1</text>
               <rect x="250" y="216" width="60" height="16" rx="3" fill="#070b14" stroke="#a78bfa"/>
               <text x="280" y="227" text-anchor="middle" fill="#ddd6fe" font-size="8" font-weight="700">eARC</text>
               <rect x="320" y="216" width="60" height="16" rx="3" fill="#070b14" stroke="#10b981"/>
               <text x="350" y="227" text-anchor="middle" fill="#6ee7b7" font-size="8" font-weight="700">USB 3.0</text>
             </g>`
          : "";

      container.innerHTML = `
        <svg viewBox="0 0 520 278" width="100%" style="max-height:286px;">
          <defs>
            <linearGradient id="liveTvGrad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="${c1}" stop-opacity="0.72"/>
              <stop offset="100%" stop-color="${c2}" stop-opacity="0.65"/>
            </linearGradient>
          </defs>
          <rect x="46" y="24" width="428" height="222" rx="14" fill="#0b1220" stroke="${accent}" stroke-width="3"/>
          <rect x="58" y="36" width="404" height="198" rx="9" fill="url(#liveTvGrad)"/>
          <rect x="364" y="50" width="84" height="24" rx="12" fill="rgba(7,11,20,0.75)" stroke="#fff" stroke-opacity="0.3"/>
          <text x="406" y="66" text-anchor="middle" fill="#67e8f9" font-size="10" font-weight="800">${cfg.chip}</text>
          <text x="260" y="132" text-anchor="middle" fill="#ffffff" font-size="27" font-weight="800">${cfg.label}</text>
          <text x="260" y="162" text-anchor="middle" fill="#e2e8f0" font-size="13" font-weight="600">${cfg.sub}</text>
          ${extraSvg}
          <rect x="195" y="252" width="130" height="8" rx="4" fill="#475569"/>
        </svg>`;
      return;
    }

    if (type === "smart_ac") {
      const acCfg = {
        overview: { temp: "22°C", badge: "INVERTER PRO", color: "#38bdf8", desc: "Twin-Rotary Dual Inverter • 1.5T 5-Star" },
        cooling: { temp: "16°C", badge: "TURBO 115%", color: "#22d3ee", desc: "54°C Ambient Rated • 18m Air Throw" },
        eco_mode: { temp: "26°C", badge: "AI ECO -42%", color: "#10b981", desc: "7-in-1 Convertible • ISEER 5.20" },
        filtration: { temp: "PM2.5", badge: "99.2% PURE", color: "#a78bfa", desc: "6-Stage Filter • Auto Self-Clean • 22 dB" },
        smart_control: { temp: "Wi-Fi", badge: "ALEXA / HI", color: "#8b5cf6", desc: "Voice Control • 110V–290V Stabilizer-Free" },
        summary: { temp: "10 Yr", badge: "WARRANTY", color: "#10b981", desc: "₹42,990 • Free 3m Copper Kit & Install" },
      };
      const c = acCfg[mode] || acCfg.overview;
      container.innerHTML = `
        <svg viewBox="0 0 520 278" width="100%" style="max-height:286px;">
          <rect x="46" y="42" width="428" height="106" rx="20" fill="#1e293b" stroke="${c.color}" stroke-width="3"/>
          <rect x="74" y="64" width="110" height="24" rx="12" fill="rgba(7,11,20,0.8)" stroke="${c.color}"/>
          <text x="129" y="80" text-anchor="middle" fill="${c.color}" font-size="10" font-weight="800">${c.badge}</text>
          <rect x="356" y="58" width="90" height="44" rx="10" fill="#070b14" stroke="${c.color}"/>
          <text x="401" y="87" text-anchor="middle" fill="#fff" font-size="22" font-weight="800">${c.temp}</text>
          <line x1="72" y1="126" x2="448" y2="126" stroke="${c.color}" stroke-width="4" stroke-linecap="round"/>
          <path d="M110 154 C110 190, 82 210, 82 246" fill="none" stroke="${c.color}" stroke-width="3" stroke-dasharray="8 8" class="flow-dash"/>
          <path d="M195 154 C195 190, 178 212, 178 248" fill="none" stroke="${c.color}" stroke-width="3" stroke-dasharray="8 8" class="flow-dash"/>
          <path d="M280 154 C280 190, 286 212, 286 248" fill="none" stroke="#8b5cf6" stroke-width="3" stroke-dasharray="8 8" class="flow-dash"/>
          <path d="M365 154 C365 190, 388 210, 388 246" fill="none" stroke="${c.color}" stroke-width="3" stroke-dasharray="8 8" class="flow-dash"/>
          <rect x="92" y="218" width="336" height="36" rx="12" fill="rgba(7,11,20,0.85)" stroke="rgba(148,163,184,0.3)"/>
          <text x="260" y="241" text-anchor="middle" fill="#e2e8f0" font-size="13" font-weight="600">${c.desc}</text>
        </svg>`;
      return;
    }

    if (type === "earbuds") {
      const bCfg = {
        overview: { title: "NovaBeat Pro ANC", sub: "Dual Drivers • 48 dB ANC • 42H Battery", color: "#a78bfa" },
        anc_mode: { title: "-48 dB HYBRID ANC", sub: "Traffic & Flight Noise Silenced • 6 AI Mics", color: "#22d3ee" },
        spatial_audio: { title: "360° SPATIAL LDAC", sub: "11mm + 6mm Dual Drivers • 45ms Game Mode", color: "#8b5cf6" },
        battery: { title: "42 HRS BATTERY", sub: "10 Min Fast Charge = 3.5 Hrs • Qi Wireless", color: "#10b981" },
        fit_ipx: { title: "IP55 • 4.6g FIT", sub: "Sweat & Rain Safe • 4 Ear-Tip Sizes (XS–L)", color: "#38bdf8" },
        summary: { title: "₹8,999 • 1 YR", sub: "Official Replacement Warranty • Multipoint", color: "#10b981" },
      };
      const b = bCfg[mode] || bCfg.overview;
      container.innerHTML = `
        <svg viewBox="0 0 520 278" width="100%" style="max-height:286px;">
          <circle cx="145" cy="108" r="64" fill="none" stroke="${b.color}" stroke-width="2" class="wave-expand"/>
          <circle cx="375" cy="108" r="64" fill="none" stroke="${b.color}" stroke-width="2" class="wave-expand"/>
          <g transform="translate(145, 76)">
            <ellipse cx="0" cy="12" rx="28" ry="30" fill="#0f172a" stroke="${b.color}" stroke-width="3.2"/>
            <rect x="-8" y="34" width="16" height="52" rx="8" fill="#1e293b" stroke="${b.color}" stroke-width="2.5"/>
          </g>
          <g transform="translate(375, 76)">
            <ellipse cx="0" cy="12" rx="28" ry="30" fill="#0f172a" stroke="#22d3ee" stroke-width="3.2"/>
            <rect x="-8" y="34" width="16" height="52" rx="8" fill="#1e293b" stroke="#22d3ee" stroke-width="2.5"/>
          </g>
          <rect x="190" y="102" width="140" height="94" rx="34" fill="#1e293b" stroke="${b.color}" stroke-width="2.6"/>
          <line x1="190" y1="136" x2="330" y2="136" stroke="#475569" stroke-width="2.5"/>
          <circle cx="260" cy="158" r="6" fill="#10b981"/>
          <rect x="76" y="216" width="368" height="44" rx="14" fill="rgba(7,11,20,0.86)" stroke="${b.color}"/>
          <text x="260" y="235" text-anchor="middle" fill="#fff" font-size="14" font-weight="800">${b.title}</text>
          <text x="260" y="252" text-anchor="middle" fill="#cbd5e1" font-size="11">${b.sub}</text>
        </svg>`;
      return;
    }

    // Generic custom product visualizer
    container.innerHTML = `
      <svg viewBox="0 0 520 278" width="100%" style="max-height:286px;">
        <rect x="92" y="38" width="336" height="202" rx="24" fill="#0f172a" stroke="${accent}" stroke-width="2.6"/>
        <circle cx="260" cy="116" r="44" fill="${accent}" fill-opacity="0.16" stroke="${accent}" stroke-width="2.4" class="hotspot-pulse"/>
        <text x="260" y="122" text-anchor="middle" fill="#fff" font-size="18" font-weight="800">${(stage?.badge || "DEMO").slice(0, 16)}</text>
        <text x="260" y="184" text-anchor="middle" fill="#e2e8f0" font-size="16" font-weight="700">${(product?.name || "").slice(0, 32)}</text>
        <text x="260" y="210" text-anchor="middle" fill="#67e8f9" font-size="12">${product?.price_display || "Live Interactive Stage"}</text>
      </svg>`;
  }

  return { renderCatalogPreview, renderInteractiveStage };
})();

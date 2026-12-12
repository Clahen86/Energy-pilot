// Painted energy flow shared by the app and the Home Assistant card.
(() => {
  if (window.EPScenes) return;

  const DESIGNS = ["standard", "future", "realistic", "nature"];
  // Scene routes are authored in the artwork’s 941 × 1672 coordinate space.
  const DZ = {
    "future": {
      "panels": [
        [73, 563],
        [200, 443],
        [486, 390],
        [343, 541]
      ],
      "windows": [
        [
          [177, 586],
          [335, 578],
          [336, 813],
          [177, 791]
        ],
        [
          [423, 503],
          [503, 419],
          [555, 478],
          [557, 620],
          [412, 613],
          [412, 536]
        ],
        [
          [487, 638],
          [635, 630],
          [636, 784],
          [487, 805]
        ]
      ]
    },
    "realistic": {
      "panels": [
        [0, 342],
        [339, 434],
        [474, 560],
        [142, 495],
        [0, 354]
      ],
      "windows": [
        [
          [149, 609],
          [280, 628],
          [280, 786],
          [149, 779]
        ],
        [
          [150, 800],
          [280, 807],
          [280, 995],
          [150, 1000]
        ],
        [
          [292, 807],
          [359, 811],
          [359, 990],
          [292, 994]
        ]
      ]
    },
    "nature": {
      "panels": [
        [78, 488],
        [356, 506],
        [456, 610],
        [180, 600]
      ],
      "windows": [
        [
          [56, 661],
          [87, 659],
          [87, 808],
          [56, 809]
        ],
        [
          [94, 658],
          [123, 657],
          [123, 809],
          [94, 808]
        ],
        [
          [219, 662],
          [377, 668],
          [377, 798],
          [219, 801]
        ]
      ]
    }
  };

  const DZ_LBL = {
    da: ["Sol", "Hjem", "Batteri", "Bil", "Net"], en: ["Solar", "Home", "Battery", "EV", "Grid"], de: ["Solar", "Haus", "Batterie", "Auto", "Netz"],
    fr: ["Solaire", "Maison", "Batterie", "Voiture", "Réseau"], nl: ["Zon", "Huis", "Batterij", "Auto", "Net"], sv: ["Sol", "Hem", "Batteri", "Bil", "Nät"],
    nb: ["Sol", "Hjem", "Batteri", "Bil", "Nett"], it: ["Solare", "Casa", "Batteria", "Auto", "Rete"],
  };

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const css = `
    /* Designs (Future / Realistic / Nature): a painted scene with the live numbers and flows on top */
    .flow.design { padding:0; }
    .dz { position:relative; width:100%; max-width:520px; margin:0 auto; aspect-ratio:941/1672; overflow:hidden; border-radius:22px; container-type:inline-size; background:#0b0f18; }
    .dz > img { position:absolute; inset:0; width:100%; height:100%; object-fit:cover; display:block; }
    .dz > svg { position:absolute; inset:0; width:100%; height:100%; display:block; overflow:visible; pointer-events:none; }
    @media (prefers-reduced-motion:reduce) {
      .dz .wired-moving { display:none; }
    }
    .dz .dz-sun { animation:dzsun 6s ease-in-out infinite; transform-box:fill-box; transform-origin:center; }
    @keyframes dzsun { 50% { transform:scale(1.08); opacity:.85; } }
    .dz .dz-tag { position:absolute; box-sizing:border-box; padding:1.35cqw 1.8cqw; border-radius:1.7cqw; background:rgba(13,22,32,.88); border:1px solid rgba(255,255,255,.19);
      color:#f4f7fa; box-shadow:0 1.4cqw 3.5cqw #0003; line-height:1.13; width:max-content; max-width:min(32cqw, var(--room, 32cqw)); }
    .dz .dz-tag b { display:block; font-size:clamp(10px,2.7cqw,16px); font-weight:650; overflow-wrap:anywhere; }
    .dz .dz-tag .n-val { font-size:clamp(14px,4.3cqw,25px); font-weight:670; letter-spacing:-.035em; color:var(--tc, #fff); white-space:nowrap; font-variant-numeric:tabular-nums; }
    .dz .dz-tag .n-unit { font-size:clamp(9px,2.5cqw,14px); font-weight:600; letter-spacing:0; margin-left:.22em; }
    .dz .dz-tag .n-cap { display:block; font-size:clamp(9px,2.35cqw,13px); color:#e0e8ed; overflow-wrap:anywhere; }
    .dz .dz-tag.sm .n-val { font-size:clamp(13px,3.8cqw,20px); }
    .dz .dz-tag.r { transform:translateX(-100%); }
    .dz .dz-shade { position:absolute; inset:0; pointer-events:none; }
    .dz .dz-pulse { animation:dzpulse 2.2s ease-in-out infinite; } @keyframes dzpulse { 50% { opacity:.45; } }
    .dz .dz-chips { position:absolute; display:flex; flex-direction:column; gap:1.4cqw; align-items:flex-start; } .dz .dz-chips.r { align-items:flex-end; } .dz .dz-tag.r { text-align:right; }
    .dz .dz-chip { display:inline-flex; align-items:center; gap:1.6cqw; padding:1.2cqw 2.6cqw; border-radius:99px; background:rgba(10,14,24,.55); border:1px solid rgba(255,255,255,.16);
      -webkit-backdrop-filter:blur(8px); backdrop-filter:blur(8px); color:#fff; font-size:3.2cqw; font-weight:600; white-space:nowrap; }
    .dz .dz-chip i { width:2cqw; height:2cqw; border-radius:50%; background:#ffcf7a; box-shadow:0 0 2.4cqw #ffcf7a; animation:dzpulse 1.6s ease-in-out infinite; }
    .dz .wx-rain { animation:dzrain var(--t) linear infinite; } @keyframes dzrain { from { transform:translate(0,-160px); } to { transform:translate(-90px,1800px); } }
    .dz .wx-snow { animation:dzsnow var(--t) linear infinite; } @keyframes dzsnow { from { transform:translate(0,-60px); } 50% { transform:translate(30px,830px); } to { transform:translate(-10px,1740px); } }
    .dz .wx-cloud { animation:dzcloud var(--t) linear infinite; } @keyframes dzcloud { from { transform:translateX(-700px); } to { transform:translateX(1100px); } }
    .dz .wx-fog { animation:dzfog var(--t) ease-in-out infinite alternate; } @keyframes dzfog { to { transform:translateX(160px); } }
    .dz .wx-flash { animation:dzflash 7s linear infinite; opacity:0; } @keyframes dzflash { 0%, 91%, 94%, 100% { opacity:0; } 92%, 95% { opacity:.55; } }
    @media (prefers-reduced-motion:reduce) {
      .dz .wx-flash { display:none; }
      .dz .dz-sun, .dz .dz-pulse, .dz .dz-chip i,
      .dz .wx-rain, .dz .wx-snow, .dz .wx-cloud, .dz .wx-fog { animation:none; }
      .dz .wx-rain, .dz .wx-snow { transform:translateY(var(--still-y)); }
      .dz .wx-cloud { transform:translateX(var(--still-x)); }
    }
  `;
  function dzTime(sc) {
    if (["day", "dusk", "night"].includes(sc?.time)) return sc.time;
    const h = new Date().getHours();
    return h >= 7 && h < 17 ? "day" : h >= 17 && h < 19 || h >= 6 && h < 7 ? "dusk" : "night";
  }
  // The real weather over a painted scene: rain, snow, drifting clouds, fog and lightning, in the picture's own scale
  function designWeather(sc, W, H, night) {
    if (!sc) return "";
    const c = sc.condition || "", cloud = Math.max(0, Math.min(100, Number(sc.cloud) || 0)), rnd = (k) => { const h = Math.sin(k * 127.1 + 311.7) * 43758.5453; return h - Math.floor(h); };
    let out = "";
    const clouds = /rain|pouring|lightning|snow|fog|cloudy/.test(c) ? Math.max(cloud, c === "partlycloudy" ? 45 : 85) : cloud;
    if (clouds > 25) {
      const n = clouds > 70 ? 6 : clouds > 45 ? 4 : 2, col = night ? "#55607a" : /rain|pouring|lightning/.test(c) ? "#b9c0cc" : "#ffffff";
      out += Array.from({ length: n }, (_, k) => { const y = 40 + rnd(k + 3) * 330, sc2 = .8 + rnd(k + 5) * .9;
        return `<g class="wx-cloud" style="--t:${(70 + rnd(k) * 60).toFixed(0)}s;animation-delay:-${(rnd(k + 9) * 120).toFixed(0)}s;--still-x:${Math.round(rnd(k + 19) * 1250 - 340)}px" opacity="${(.22 + clouds / 300).toFixed(2)}" filter="url(#dzcloud)">
          <g transform="translate(0 ${y.toFixed(0)}) scale(${sc2.toFixed(2)})"><ellipse cx="120" cy="40" rx="150" ry="46" fill="${col}"/><ellipse cx="60" cy="20" rx="80" ry="46" fill="${col}"/><ellipse cx="190" cy="10" rx="95" ry="60" fill="${col}"/></g></g>`; }).join("");
    }
    if (/rain|pouring|lightning-rainy|hail/.test(c)) {
      const n = c === "pouring" ? 140 : 80;
      out += Array.from({ length: n }, (_, k) => { const x = rnd(k) * (W + 200), l = 40 + rnd(k + 2) * 50;
        return `<line class="wx-rain" x1="${x.toFixed(0)}" y1="0" x2="${(x - 6).toFixed(0)}" y2="${l.toFixed(0)}" stroke="${night ? "#9fb6dd" : "#e8f0ff"}" stroke-width="${(1.6 + rnd(k + 4) * 1.4).toFixed(1)}" stroke-linecap="round" opacity="${(.35 + rnd(k + 6) * .35).toFixed(2)}" style="--t:${(.55 + rnd(k + 8) * .35).toFixed(2)}s;animation-delay:-${(rnd(k + 1) * 1).toFixed(2)}s;--still-y:${Math.round(rnd(k + 17) * H)}px"/>`; }).join("");
    }
    if (/snow/.test(c)) {
      out += Array.from({ length: 90 }, (_, k) => `<circle class="wx-snow" cx="${(rnd(k) * W).toFixed(0)}" cy="0" r="${(2.5 + rnd(k + 3) * 5).toFixed(1)}" fill="#fff" opacity="${(.55 + rnd(k + 5) * .4).toFixed(2)}" style="--t:${(7 + rnd(k + 7) * 7).toFixed(1)}s;animation-delay:-${(rnd(k + 2) * 14).toFixed(1)}s;--still-y:${Math.round(rnd(k + 17) * H)}px"/>`).join("");
    }
    if (c === "fog") {
      out += [0, 1, 2, 3].map((k) => `<ellipse class="wx-fog" cx="${300 + k * 150}" cy="${520 + k * 230}" rx="700" ry="90" fill="${night ? "#8a94aa" : "#f2f4f8"}" opacity="${night ? .25 : .5}" filter="url(#dzblur)" style="--t:${14 + k * 4}s"/>`).join("");
    }
    if (/lightning/.test(c)) out += `<rect class="wx-flash" width="${W}" height="${H}" fill="#fff"/>`;
    return out;
  }
  // How the picture itself looks in that weather: greyer and darker in rain, paler in fog, brighter in snow
  function designFilter(sc) {
    const c = sc?.condition || "", cloud = Number(sc?.cloud) || 0;
    if (/pouring|lightning/.test(c)) return "brightness(.72) saturate(.65) contrast(.95)";
    if (/rain|hail/.test(c)) return "brightness(.82) saturate(.72)";
    if (c === "fog") return "brightness(.95) saturate(.7) contrast(.82)";
    if (/snow/.test(c)) return "brightness(1.03) saturate(.78)";
    if (c === "cloudy" || cloud > 70) return "brightness(.9) saturate(.82)";
    return "";
  }
  const WIRED = {
    "future": {
      "crop": [
        0,
        130,
        941,
        1315
      ],
      "tags": {
        "pv": [
          103,
          205
        ],
        "grid": [
          758,
          275,
          "r"
        ],
        "batt": [
          85,
          1290
        ],
        "ev": [
          897,
          850,
          "r"
        ],
        "home": [
          687,
          601
        ]
      },
      "guides": {
        "pv": "M361 566 L361 833",
        "grid": "M839 484 L839 724 Q839 732 830 735 L666 800 L468 847 L390 839",
        "batt": "M360 844 L278 1027",
        "ev": "M373 845 L425 887 L426 1027 L484 1091 L527.4 1128 C527.6 1144 526.7 1161 530 1176 C533.1 1192 541.3 1200.4 552.8 1200.5 C568.5 1201.5 576.9 1183.1 576.8 1164 C576 1147 581 1134 593 1126 C600 1122 606 1121 611 1114",
        "home": "M374 821 L505 791"
      },
      "bounds": {
        "pv": [
          354,
          563,
          16,
          272
        ],
        "grid": [
          392,
          481,
          456,
          372
        ],
        "batt": [
          270,
          844,
          99,
          187
        ],
        "ev": [
          368,
          840,
          245,
          363
        ],
        "home": [
          374,
          787,
          133,
          40
        ]
      }
    },
    "realistic": {
      "crop": [
        0,
        223,
        941,
        1230
      ],
      "tags": {
        "pv": [
          505,
          405
        ],
        "grid": [
          791,
          600,
          "r"
        ],
        "batt": [
          40,
          1215
        ],
        "ev": [
          918,
          890,
          "r"
        ],
        "home": [
          550,
          835
        ]
      },
      "guides": {
        "pv": "M417 610 L418 1047",
        "grid": "M421 1267 L422 1140",
        "batt": "M401 1126 L395 1126 Q386 1126 386 1116 V1110 Q386 1104 380 1104 H369",
        "ev": "M458 1118 L553 1119 L572 1136 C575.5 1140 577.3 1147 578.2 1157 C578.7 1171 577.7 1193 578.3 1215 C579.2 1230 584.7 1245 596.7 1250.8 C607.9 1257.7 621 1253.6 634.5 1252.7 L749.5 1286.2 C763.5 1274.3 767.4 1237.8 770.5 1222 C772.6 1205 778.2 1200.1 787.8 1194.4 C793 1192 798 1190 803 1190",
        "home": "M379 1077 L378 1053 Q378 1035 361 1035 L244 1038 Q235 1038 235 1026 L235 1017"
      },
      "bounds": {
        "pv": [
          407,
          596,
          18,
          455
        ],
        "grid": [
          414,
          1137,
          15,
          134
        ],
        "batt": [
          364,
          1096,
          42,
          35
        ],
        "ev": [
          457,
          1113,
          349,
          175
        ],
        "home": [
          227,
          1016,
          159,
          63
        ]
      }
    },
    "nature": {
      "crop": [
        0,
        45,
        941,
        1470
      ],
      "tags": {
        "pv": [
          140,
          295
        ],
        "grid": [
          800,
          340,
          "r"
        ],
        "home": [
          560,
          674
        ],
        "batt": [
          120,
          1260
        ],
        "ev": [
          917,
          1260,
          "r"
        ]
      },
      "guides": {
        "pv": "M452 609 L470 628 L462 767 M137 1030 L137 1107",
        "grid": "M866 558 L898 579 L905 590 L906 608 M106 1052 L106 1207 L119 1221 L146 1221 L146 1200",
        "home": "M159 1108 L159 1034 M155 805 L155 755",
        "batt": "M179 1171 L187 1171 L192 1175 L192 1190 L198 1196 L207 1196",
        "ev": "M164 1201 L164 1224 L175 1234 L489 1234 L504 1219 L504 1105 L532 1105 L551.6 1135 C550.7 1147 549.8 1159 549.3 1173 C548.9 1189 554 1200.5 566.4 1202.7 C578.3 1205.3 587.8 1196.6 591.3 1184 C595.1 1171.3 595.4 1159.5 598.5 1147 C601.6 1133.9 606.3 1127.3 615.9 1126"
      },
      "bounds": {
        "pv": [
          132,
          605,
          343,
          507
        ],
        "grid": [
          101,
          554,
          810,
          672
        ],
        "home": [
          150,
          751,
          14,
          362
        ],
        "batt": [
          174,
          1166,
          38,
          36
        ],
        "ev": [
          159,
          1101,
          459,
          138
        ]
      }
    }
  };
  // Source colours keep their hue against both the cyan and photographic art.
  const wiredColors = { pv: "#ffc46e", grid: "#8daaff", batt: "#dfa6f5", ev: "#b4ecf5", home: "#fff0d6" };
  function wiredMix(shares, fallback) {
    let color = wiredColors[fallback], total = 0;
    let sourceCount = 0;
    for (const [source, watts] of shares) {
      if (watts <= 0) continue;
      const sourceColor = wiredColors[source];
      total += watts;
      color = sourceCount ? `color-mix(in oklab, ${sourceColor} ${100 * watts / total}%, ${color})` : sourceColor;
      sourceCount++;
    }
    // Keep single-source routes the same colour on both sides of the hub.
    return sourceCount > 1 ? `oklch(from ${color} calc(l + .012) max(c, .035) h)` : color;
  }
  const wiredPhase = { pv: .23, grid: .52, batt: .33, ev: .73, home: .47 };
  const wiredMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const wiredCache = new WeakMap();
  const animated = new Set();
  const animationRefs = new WeakMap();
  let wiredFrame, wiredLast = 0;

  function scenePower(f, {gridW, quiet, BATT_NOISE_W, NOISE_W}) {
    return {
      pv: f.has.pv && f.pv > 30 ? f.pv : 0,
      grid: f.has.grid ? gridW(f) : 0,
      batt: f.has.battery ? quiet(f.battery ?? f.batt, BATT_NOISE_W) : 0,
      ev: f.has.ev && Math.abs(f.ev) > NOISE_W ? f.ev : 0,
      home: f.house > 30 ? f.house : 0,
    };
  }
  const sceneStrength = (w) => Math.min(1, Math.log1p(Math.abs(w) / 140) / Math.log1p(9000 / 140));

  function sceneValues(f, power, {num, verbs, watchedOne, T, sunCap}) {
    const kwPair = (w) => w == null ? ["–", ""] : [num(Math.abs(w) / 1000, Math.abs(w) >= 1000 || w === 0 ? 1 : 2), "kW"];
    const { uses, produces } = verbs;
    const wt = watchedOne(f), batt = f.battery ?? f.batt;
    return {
      sun: [...kwPair(f.pv), [power.pv ? produces : T.idle, f.other != null ? sunCap(f) : ""].filter(Boolean).join(" · ")],
      grid: [...kwPair(f.grid), power.grid < 0 ? T.sell : power.grid > 0 ? T.buy : T.idle],
      house: [...kwPair(f.house), power.home ? uses : T.idle],
      battery: [...kwPair(batt == null ? null : power.batt), [power.batt > 0 ? T.charging : power.batt < 0 ? T.discharging : T.idle, f.soc == null ? "" : `${num(f.soc, 0)} %`].filter(Boolean).join(" · ")],
      car: [...kwPair(f.ev == null ? null : power.ev), power.ev > 0 ? T.charging : power.ev < 0 ? T.discharging : f.plug ? T.plugged : T.notPlugged],
      watched: [...kwPair(wt?.power), wt?.soc == null ? T.idle : `${num(wt.soc, 0)} %`],
    };
  }

  // Nested bands taper from the head back along the conduit, including around bends.
  const wiredBands = [[1, .14], [.83, .20], [.65, .29], [.48, .42], [.31, .62], [.16, .95]];
  function wiredBranch(d, key, sceneArt) {
    const { guides, bounds } = WIRED[d];
    const [x,y,w,h] = bounds[key];
    const area = `x="${x}" y="${y}" width="${w}" height="${h}"`;
    const mask = `mask="url(#wired-mask-${key})"`;
    const segments = guides[key].match(/M[^M]+/g);
    return `<g data-wired="${key}" display="none">
      <defs>
        <mask id="wired-mask-${key}" maskUnits="userSpaceOnUse" ${area} style="mask-type:alpha">
          <image href="${sceneArt}/${d}-mask-${key}.webp?v=8" ${area}/>
        </mask>
        <filter id="wired-halo-${key}" filterUnits="userSpaceOnUse" x="${x-14}" y="${y-14}" width="${w+28}" height="${h+28}">
          <feGaussianBlur stdDeviation="3.1"/>
        </filter>
        ${segments.map((segment, i) => `<path id="wired-guide-${key}-${i}" d="${segment}"/>`).join("")}
      </defs>
      <g filter="url(#wired-halo-${key})">
        <rect ${mask} ${area} fill="currentColor" opacity=".85"/>
      </g>
      <rect ${mask} ${area} data-wired-glow/>
      <g class="wired-moving" ${mask} fill="none" stroke-width="36" opacity="0">
        ${segments.map((_, i) => `<g data-wired-segment>${wiredBands.map(([, opacity], band) =>
          `<use href="#wired-guide-${key}-${i}" stroke="${band < 3 ? "currentColor" : "var(--wired-highlight)"}" opacity="${opacity}"/>`).join("")}</g>`).join("")}
      </g>
    </g>`;
  }

  function wiredState(el) {
    let state = wiredCache.get(el);
    if (!state) {
      const key = el.dataset.wired;
      let length = 0;
      const paths = el.querySelectorAll("defs path");
      const segments = Array.from(el.querySelectorAll("[data-wired-segment]"), (segment, i) => {
        const start = length;
        length += paths[i].getTotalLength();
        return {start, bands: segment.querySelectorAll("use")};
      });
      const count = length >= 540 ? 3 : length >= 250 ? 2 : 1;
      const spacing = length / count;
      const tail = Math.min(115, spacing * .72);
      for (const {bands} of segments) bands.forEach((band, i) => {
        const span = tail * wiredBands[i][0];
        band.setAttribute("stroke-dasharray", `${span} ${spacing - span}`);
      });
      state = { key, segments, spacing, tail, phase: wiredPhase[key],
        pulse: el.querySelector(".wired-moving"), watts: 0 };
      wiredCache.set(el, state);
    }
    return state;
  }

  function updateWired(svg, f, ctx) {
    const power = scenePower(f, ctx), paths = ctx.flowPaths(f);
    for (const el of svg.querySelectorAll("[data-wired]")) {
      const state = wiredState(el), {key} = state, watts = power[key];
      const isSource = key === "pv" || key === "grid" && watts > 0 || key === "batt" && watts < 0;
      const sink = key === "home" ? "house" : key;
      const color = isSource ? wiredColors[key]
        : wiredMix(["pv", "grid", "batt"].filter((c) => c !== key).map((c) => [c, Math.max(0, paths[c + ">" + sink] || 0)]), key);
      const strength = sceneStrength(watts);
      state.watts = watts;
      state.reverse = ["batt", "grid", "ev"].includes(key) && watts < 0;
      state.strength = strength;
      el.style.color = color;
      el.style.setProperty("--wired-highlight", `color-mix(in oklab, ${color} 53%, white)`);
      const glow = el.querySelector("[data-wired-glow]");
      glow.setAttribute("fill", color);
      glow.setAttribute("opacity", .76 + .14 * strength);
      el.setAttribute("display", watts ? "inline" : "none");
    }
    if (!animationRefs.has(svg)) animationRefs.set(svg, new WeakRef(svg));
    animated.add(animationRefs.get(svg));
    startWired();
  }

  function drawWired(svg, elapsed) {
    for (const el of svg.querySelectorAll('[data-wired][display="inline"]')) {
      const state = wiredState(el);
      const {segments, spacing, tail, pulse, strength, reverse} = state;
      if (!spacing) continue;
      state.phase = (state.phase + elapsed / 3) % 1;
      const head = state.phase * spacing * (reverse ? -1 : 1);
      // Carry phase over hidden gaps while leaving the painted mask in control of visibility.
      for (const {start, bands} of segments) bands.forEach((band, i) => {
        const span = reverse ? 0 : tail * wiredBands[i][0];
        band.setAttribute("stroke-dashoffset", start - head + span);
      });
      pulse.setAttribute("opacity", .88 + .12 * strength);
    }
  }
  function startWired() {
    if (!wiredFrame && !wiredMotion.matches && animated.size) wiredFrame = requestAnimationFrame(tickWired);
  }

  function tickWired(now) {
    wiredFrame = null;
    if (wiredMotion.matches) { wiredLast = 0; return; }
    const elapsed = wiredLast ? Math.min(.05, (now - wiredLast) / 1000) : 0;
    for (const ref of animated) {
      const svg = ref.deref();
      if (svg?.isConnected && svg.querySelector('[data-wired][display="inline"]')) drawWired(svg, elapsed);
      else animated.delete(ref);
    }
    wiredLast = animated.size ? now : 0;
    startWired();
  }
  wiredMotion.addEventListener("change", startWired);

  // What is running in the house right now (a washing machine, a heater …): shown as small chips by the home
  const dzThings = (ctx) => (ctx.things || []).filter((t) => ["running", "charging", "sun_boost", "pre_heat"].includes(t.status)).slice(0, 3);
  // ctx supplies locale, captions and number formatting, scene/weather, active things,
  // the asset base URL, and the host's flow helpers and noise thresholds.
  function render(f, d, ctx) {
    if (!Object.hasOwn(DZ, d)) return "";
    const {scene: sc, lang, watchedOne, sceneArt} = ctx;
    const z = DZ[d], h = f.has, W = 941, H = 1672;
    const { crop, tags: positions } = WIRED[d];
    const [left, top, width, height] = crop;
    const time = dzTime(sc), night = time === "night";
    const power = scenePower(f, ctx), values = sceneValues(f, power, ctx);
    const hasCar = !!h.ev, hasBatt = !!h.battery;
    const variant = hasCar && hasBatt ? "" : hasCar ? "-nobatt" : hasBatt ? "-nocar" : "-none";
    const branches = { pv:h.pv, grid:h.grid, batt:hasBatt, ev:hasCar, home:true };
    const flows = Object.keys(branches).filter((key) => branches[key]).map((key) => wiredBranch(d, key, sceneArt)).join("");
    const points = (polygon) => polygon.map(([x, y]) => `${x},${y}`).join(" ");
    const windowGlow = sceneStrength(power.home) * (night ? .18 : time === "dusk" ? .13 : .055);
    const lit = (power.pv ? `<polygon points="${points(z.panels)}" fill="url(#dz-panel-glint)"/>` : "") +
      (power.home ? z.windows.map((w) => `<polygon points="${points(w)}" fill="${d === "future" ? "#7cecff" : "#ffd49a"}" opacity="${windowGlow.toFixed(3)}"/>`).join("") : "");
    // the real sun (by its direction and height) or the moon
    let sky = "";
    const el = Number(sc?.elevation), az = Number(sc?.azimuth), cloud = Math.max(0, Math.min(100, Number(sc?.cloud) || 0)), hz = {future:346, realistic:548, nature:305}[d];
    if (!isNaN(el) && el > -4) {
      const x = (isNaN(az) ? .7 : Math.max(.08, Math.min(.92, .5 + (az - 180) / 200))) * W, y = Math.max(top + 61, hz - Math.max(0, el) / 55 * (hz - top - 61));
      const o = (1 - cloud / 130).toFixed(2), r = time === "dusk" ? 31 : 25, warm = time === "dusk" ? "#ff9a4a" : "#fff1b8";
      sky = `<radialGradient id="dzsun"><stop offset="0" stop-color="${warm}" stop-opacity=".9"/><stop offset=".35" stop-color="${warm}" stop-opacity=".35"/><stop offset="1" stop-color="${warm}" stop-opacity="0"/></radialGradient>
        <g opacity="${o}"><circle cx="${x.toFixed(0)}" cy="${y.toFixed(0)}" r="${r * 5}" fill="url(#dzsun)" class="dz-sun"/><circle cx="${x.toFixed(0)}" cy="${y.toFixed(0)}" r="${r}" fill="${time === "dusk" ? "#ffc27a" : "#fffbe8"}"/></g>`;
    } else if (night) {
      const x = .72 * W, y = top + 90;
      sky = `<radialGradient id="dzmoon"><stop offset="0" stop-color="#dfe8ff" stop-opacity=".45"/><stop offset="1" stop-color="#dfe8ff" stop-opacity="0"/></radialGradient>
        <g opacity="${(1 - cloud / 140).toFixed(2)}"><circle cx="${x}" cy="${y}" r="120" fill="url(#dzmoon)"/><path d="M${x + 6} ${y - 30}a30 30 0 1 0 22 50a24 24 0 1 1 -22 -50z" fill="#f2f5ff"/></g>`;
    }
    const veil = cloud > 40 || /rain|pouring|snow|fog|lightning/.test(sc?.condition || "") ? `<div class="dz-shade" style="background:linear-gradient(180deg,rgba(120,130,150,${(cloud / 100 * .38).toFixed(2)}),rgba(60,70,90,${(cloud / 100 * .18).toFixed(2)}) 55%,transparent)"></div>` : "";
    const tag = (id, key, label, small = false) => {
      const [x, y, side] = positions[key] || [63, top + height - 122];
      const [val, unit, cap] = values[id];
      return `<div class="dz-tag${small ? " sm" : ""}${side === "r" ? " r" : ""}" style="left:${(x-left)/width*100}%;top:${(y-top)/height*100}%;--room:${Math.max(18, (side === "r" ? x - left : left + width - x) / width * 100 - 2.5).toFixed(1)}cqw;--tc:${wiredColors[key] || "#d7dbe3"}"><b>${esc(label)}</b><span class="n-val" id="v-${id}">${val}<span class="n-unit" id="u-${id}">${unit ? " " + unit : ""}</span></span><span class="n-cap" id="c-${id}">${esc(cap)}</span></div>`;
    };
    const Lb = DZ_LBL[lang] || DZ_LBL.en, wt = watchedOne(f);
    const things = dzThings(ctx), [hx, hy] = positions.home;
    const chips = things.length ? `<div class="dz-chips" style="left:${(hx-left)/width*100}%;top:calc(${(hy-top)/height*100}% + 14cqw)">${things.map((t) => `<span class="dz-chip"><i></i>${esc(t.name)}</span>`).join("")}</div>` : "";
    const tags = [
      h.pv ? tag("sun", "pv", Lb[0]) : "",
      h.grid ? tag("grid", "grid", Lb[4]) : "",
      tag("house", "home", Lb[1]),
      hasBatt ? tag("battery", "batt", Lb[2]) : "",
      hasCar ? tag("car", "ev", Lb[3]) : "",
      wt ? tag("watched", "watched", wt.name, true) : "",
    ].join("");
    return `<div class="dz dz-${d}" style="aspect-ratio:${width}/${height}"><img src="${sceneArt}/${d}-${time}${variant}.webp?v=8" alt="" decoding="sync" fetchpriority="high" style="object-fit:fill;width:${W/width*100}%;height:${H/height*100}%;left:${-left/width*100}%;top:${-top/height*100}%;filter:${designFilter(sc)}">${veil}
      <svg viewBox="${crop.join(" ")}" aria-hidden="true"><defs><filter id="dzblur" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="4"/></filter><filter id="dzcloud" x="-50%" y="-80%" width="200%" height="260%"><feGaussianBlur stdDeviation="22"/></filter>
        <linearGradient id="dz-panel-glint" x1="0%" y1="0%" x2="95%" y2="100%"><stop stop-color="#fff2d6" stop-opacity=".16"/><stop offset=".7" stop-color="#fff2d6" stop-opacity="0"/></linearGradient>
      </defs>
        ${sky}<g>${lit}</g>${flows}${designWeather(sc, W, H, night)}</svg>${tags}${chips}</div>`;
  }


  function sig(f, design, ctx) {
    const sc = ctx.scene, p = scenePower(f, ctx);
    return JSON.stringify([design, ctx.lang, dzTime(sc), f.has, sc?.condition,
      Math.round((sc?.azimuth || 0) / 4), Math.round((sc?.elevation || 0) / 2),
      Math.round((sc?.cloud || 0) / 20), ctx.watchedOne(f)?.name,
      dzThings(ctx).map(({id, name}) => [id, name]), !!p.pv, Math.round(sceneStrength(p.home) * 8)]);
  }

  function update(root, f, ctx) {
    const svg = root?.querySelector(".dz > svg");
    if (!svg) return;
    for (const [id, [value, unit, caption]] of Object.entries(sceneValues(f, scenePower(f, ctx), ctx))) {
      const v = root.querySelector(".dz #v-" + id);
      if (!v?.firstChild) continue;
      v.firstChild.nodeValue = value;
      root.querySelector(".dz #u-" + id).textContent = unit ? " " + unit : "";
      root.querySelector(".dz #c-" + id).textContent = caption;
    }
    updateWired(svg, f, ctx);
  }

  window.EPScenes = Object.freeze({ render, update, sig, css, designs: Object.freeze(DESIGNS) });
})();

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
    .dz { position:relative; width:100%; max-width:520px; margin:0 auto; aspect-ratio:941/1672; overflow:hidden; border-radius:22px; container-type:inline-size; background:#0b0f18; contain:layout paint; }
    .dz.dz-wide { max-width:1000px; }
    .dz.dz-wide .dz-tag { padding:clamp(5px,1cqw,9px) clamp(7px,1.35cqw,13px); border-radius:10px; }
    .dz.dz-wide .dz-tag b { font-size:clamp(10px,1.7cqw,15px); }
    .dz.dz-wide .dz-tag .n-val { font-size:clamp(14px,2.7cqw,25px); }
    .dz.dz-wide .dz-tag .n-unit { font-size:clamp(9px,1.5cqw,14px); }
    .dz.dz-wide .dz-tag .n-cap { font-size:clamp(9px,1.5cqw,13px); }
    .dz.dz-wide .dz-chip { font-size:clamp(10px,1.6cqw,14px); padding:4px 8px; gap:5px; }
    .dz.dz-wide .dz-chip i { width:5px; height:5px; }
    .dz [data-level-bar] { opacity:.78; }
    .dz [data-battery-state="charging"] [data-level-bar] {
      animation:dz-charge 2s var(--charge-delay) ease-in-out infinite;
    }
    .dz [data-battery-state="discharging"] [data-level-bar] {
      animation:dz-discharge 2s var(--discharge-delay) ease-in-out infinite;
    }
    @keyframes dz-charge { 0%, 38%, 100% { opacity:.58; } 18% { opacity:1; } }
    @keyframes dz-discharge { 0%, 38%, 100% { opacity:.58; } 18% { opacity:1; } }
    @media (prefers-reduced-motion:reduce) {
      .dz [data-battery-state] [data-level-bar] { animation:none; }
    }
    .dz > img { position:absolute; inset:0; width:100%; height:100%; object-fit:cover; display:block; }
    .dz > svg { position:absolute; inset:0; width:100%; height:100%; display:block; overflow:visible; pointer-events:none; }
    @media (prefers-reduced-motion:reduce) {
      .dz .wired-moving { display:none; }
      .dz .wired-static { display:inline; }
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
    /* the price box is narrow: "kr/kWh" on its own line under the number, not out over the box's edge */
    .dz .dz-tag.pr .n-unit { display:block; margin-left:0; margin-top:.1em; }
    .dz .dz-tag.r { transform:translateX(-100%); }
    .dz .dz-shade { position:absolute; inset:0; pointer-events:none; }
    .dz .dz-pulse { animation:dzpulse 2.2s ease-in-out infinite; } @keyframes dzpulse { 50% { opacity:.45; } }
    .dz .dz-chips { position:absolute; display:flex; flex-direction:column; gap:1.4cqw; align-items:flex-start; } .dz .dz-chips.r { align-items:flex-end; } .dz .dz-tag.r { text-align:right; }
    .dz-realistic:not(.dz-wide) .dz-chips { transform:translateX(-100%); align-items:flex-end; }
    .dz .dz-chip { display:inline-flex; align-items:center; gap:1.6cqw; padding:1.2cqw 2.6cqw; border-radius:99px; background:rgba(10,14,24,.55); border:1px solid rgba(255,255,255,.16);
      -webkit-backdrop-filter:blur(8px); backdrop-filter:blur(8px); color:#fff; font-size:3.2cqw; font-weight:600; white-space:nowrap; }
    .dz .dz-chip i { width:2cqw; height:2cqw; border-radius:50%; background:#ffcf7a; box-shadow:0 0 2.4cqw #ffcf7a; animation:dzpulse 1.6s ease-in-out infinite; }
    .dz .wx-rain { animation:dzrain var(--t) linear infinite; } @keyframes dzrain { from { transform:translate(0,-160px); } to { transform:translate(-90px,1800px); } }
    .dz .wx-snow { animation:dzsnow var(--t) linear infinite; } @keyframes dzsnow { from { transform:translate(0,-60px); } 50% { transform:translate(30px,830px); } to { transform:translate(-10px,1740px); } }
    /* clouds and fog: painted once (art/scenes/wx-*.webp), only slid sideways - a transform the GPU does alone (#341) */
    .dz .wx-air { position:absolute; left:0; width:200%; pointer-events:none; background-repeat:repeat-x; background-size:50% 100%;
      will-change:transform; animation:dzair var(--t) linear infinite; } @keyframes dzair { from { transform:translateX(0); } to { transform:translateX(-50%); } }
    .dz .wx-air.back { animation-direction:reverse; }
    .dz .wx-flash { animation:dzflash 7s linear infinite; opacity:0; } @keyframes dzflash { 0%, 91%, 94%, 100% { opacity:0; } 92%, 95% { opacity:.55; } }
    @media (prefers-reduced-motion:reduce) {
      .dz .wx-flash { display:none; }
      .dz .dz-sun, .dz .dz-pulse, .dz .dz-chip i,
      .dz .wx-rain, .dz .wx-snow, .dz .wx-air { animation:none; }
      .dz .wx-rain, .dz .wx-snow { transform:translateY(var(--still-y)); }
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
    if (/rain|pouring|lightning-rainy|hail/.test(c)) {
      const n = c === "pouring" ? 140 : 80;
      out += Array.from({ length: n }, (_, k) => { const x = rnd(k) * (W + 200), l = 40 + rnd(k + 2) * 50;
        return `<line class="wx-rain" x1="${x.toFixed(0)}" y1="0" x2="${(x - 6).toFixed(0)}" y2="${l.toFixed(0)}" stroke="${night ? "#9fb6dd" : "#e8f0ff"}" stroke-width="${(1.6 + rnd(k + 4) * 1.4).toFixed(1)}" stroke-linecap="round" opacity="${(.35 + rnd(k + 6) * .35).toFixed(2)}" style="--t:${(.55 + rnd(k + 8) * .35).toFixed(2)}s;animation-delay:-${(rnd(k + 1) * 1).toFixed(2)}s;--still-y:${Math.round(rnd(k + 17) * H)}px"/>`; }).join("");
    }
    if (/snow/.test(c)) {
      out += Array.from({ length: 90 }, (_, k) => `<circle class="wx-snow" cx="${(rnd(k) * W).toFixed(0)}" cy="0" r="${(2.5 + rnd(k + 3) * 5).toFixed(1)}" fill="#fff" opacity="${(.55 + rnd(k + 5) * .4).toFixed(2)}" style="--t:${(7 + rnd(k + 7) * 7).toFixed(1)}s;animation-delay:-${(rnd(k + 2) * 14).toFixed(1)}s;--still-y:${Math.round(rnd(k + 17) * H)}px"/>`).join("");
    }
    if (/lightning/.test(c)) out += `<rect class="wx-flash" width="${W}" height="${H}" fill="#fff"/>`;
    return out;
  }
  // Clouds and fog over a painted scene: soft painted layers drifting slowly - thicker the cloudier it is, darker at
  // night and in rain; fog low and thickest near the ground (the future design's glows with faint lines)
  function designAir(sc, night, d, art) {
    if (!sc) return "";
    const c = sc.condition || "", cloud = Math.max(0, Math.min(100, Number(sc.cloud) || 0));
    const clouds = /rain|pouring|lightning|snow|fog|cloudy/.test(c) ? Math.max(cloud, c === "partlycloudy" ? 45 : 85) : cloud;
    const layer = (img, css, t, back = false) => `<div class="wx-air${back ? " back" : ""}" style="background-image:url(${art}/${img}.webp?v=1);${css};--t:${t}s"></div>`;
    let out = "";
    if (clouds > 25) {
      const img = night || /rain|pouring|lightning|hail/.test(c) ? "wx-clouds-dark" : "wx-clouds-light";
      out += layer(img, `top:-3%;height:30%;opacity:${(.3 + clouds / 220).toFixed(2)}`, 260);
      if (clouds > 60) out += layer(img, `top:5%;height:22%;opacity:${(clouds / 200).toFixed(2)};background-position:37% 0`, 170, true);
    }
    if (c === "fog") {
      const img = d === "future" ? "wx-fog-holo" : night ? "wx-fog-night" : "wx-fog-light";
      const o = d === "future" ? .6 : 1;  // (the glowing fog lighter: the lines show through)
      out += layer(img, `bottom:0;height:58%;opacity:${(.6 * o).toFixed(2)}`, 150);
      out += layer(img, `bottom:-6%;height:34%;opacity:${(.42 * o).toFixed(2)};background-position:61% 0`, 95, true);
    }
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
          1248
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
      "style": "sheen",
      "crop": [
        0,
        223,
        941,
        1230
      ],
      "tags": {
        "pv": [
          487,
          395
        ],
        "grid": [
          830,
          609,
          "r"
        ],
        "batt": [
          45,
          1188
        ],
        "ev": [
          914,
          912,
          "r"
        ],
        "home": [
          550,
          835
        ]
      },
      "guides": {
        "pv": "M415 606 L416 680 L417 849 L417 999 L419 1046",
        "grid": "M501 1259 L502 1171 L502 1120 L502 1106 M480 1089 L468 1089 L457 1090",
        "home": "M383 1070 L377 1070 L377 1050 L375 1041 L370 1036 L361 1034 L243 1039 L237 1036 L234 1030 L233 1019",
        "batt": "M398 1127 L391 1126 L385 1120 L383 1109 L379 1105 L367 1104",
        "ev": "M457 1122 L501 1121 L539 1120 L554 1120 M577 1149 L578 1171 L579 1195 L582 1219 L586 1242 L591 1263 L599 1284 L611 1303 L625 1317 L642 1326 L661 1332 L682 1334 L702 1330 L720 1321 L736 1307 L748 1292 L759 1274 L768 1252 L775 1230 L782 1211 L792 1198 L801 1193"
      },
      "bounds": {
        "pv": [
          402,
          593,
          30,
          466
        ],
        "grid": [
          444,
          1076,
          71,
          196
        ],
        "home": [
          220,
          1006,
          176,
          77
        ],
        "batt": [
          354,
          1091,
          57,
          49
        ],
        "ev": [
          444,
          1107,
          370,
          240
        ]
      }
    },
    "nature": {
      "style": "sheen",
      // The grid comes in high on the house; its cable down to the inverter only carries what the grid sends to the
      // battery or the car (or what goes out to it). The house cable comes up from the inverter: only sun and battery.
      "route": { "grid": { "3": "grid>batt grid>ev" } },
      "homeFrom": "pv batt",
      // As tall as the other two (941 x 1300): the sky above the hills is trimmed, so the price and the day's use
      // below the picture fit on a phone too (#202)
      "crop": [
        0,
        215,
        941,
        1300
      ],
      "tags": {
        "pv": [
          72,
          343
        ],
        "grid": [
          906,
          469,
          "r"
        ],
        "home": [
          666,
          690
        ],
        "batt": [
          82,
          1290
        ],
        "ev": [
          914,
          1275,
          "r"
        ]
      },
      "guides": {
        "pv": "M251 609 L307 613 L365 615 L418 617 L438 620 L450 625 L458 632 L462 641 L461 650 L455 655 M161 629 L161 709 L162 793 L162 829 L160 844 L155 850 L146 857 L142 863 L142 878 L144 886 L151 895 L168 915 L191 940 L219 969 L248 998 L275 1024 L284 1035 L286 1045 L287 1061 L285 1066 L264 1068 L222 1068 L187 1072 L156 1077 L143 1082 L136 1089 L132 1098 L132 1110",
        "grid": "M636 535 L628 541 L620 554 L610 572 L597 591 L581 608 L563 624 L543 637 L523 646 L504 651 L492 652 M490 655 L487 664 L480 669 L469 672 L455 672 L449 676 L444 683 L444 709 M438 752 L438 788 L437 828 M174 795 L174 824 L172 842 L167 851 L154 862 L149 870 L149 881 L152 890 L162 903 L182 925 L206 950 L233 976 L259 1002 L284 1025 L292 1037 L294 1047 L294 1063 L290 1069 L268 1071 L225 1072 L193 1076 L169 1081 L158 1087 L152 1097 L151 1110",
        "home": "M169 1110 L170 1097 L176 1089 L190 1083 L214 1078 L250 1076 L286 1076 L299 1072 L301 1065 L300 1043 L298 1036 L289 1025 L262 998 L234 971 L207 943 L184 918 L164 895 L157 886 L156 876 L157 868 L160 860 L173 853 L186 847 L191 840 L193 829 L194 795 L195 744 L195 690 L195 658",
        "batt": "M190 1168 L197 1170 L201 1176 L202 1188 L207 1193 L213 1194 L223 1194",
        "ev": "M161 1211 L161 1232 L165 1242 L174 1246 L208 1246 L259 1245 L330 1244 L364 1242 L422 1241 L473 1239 L506 1237 M510 1228 L510 1194 L510 1151 L510 1108 L534 1108 M551 1137 L550 1154 L549 1174 L551 1189 L557 1200 L567 1204 L577 1201 L585 1193 L591 1178 L595 1160 L600 1140 L605 1130 L613 1127"
      },
      "bounds": {
        "pv": [
          119,
          596,
          356,
          527
        ],
        "grid": [
          136,
          522,
          513,
          601
        ],
        "home": [
          143,
          645,
          171,
          478
        ],
        "batt": [
          177,
          1155,
          59,
          52
        ],
        "ev": [
          148,
          1095,
          478,
          164
        ]
      }
    }
  };
  // Source colours keep their hue against both the cyan and photographic art.
  // The wide plates extend the same coordinate space beyond the portrait edges.
  // Routing guides, equipment polygons and alpha masks therefore align in both crops.
  // The power price as a box of its own (the dashboard card): where none of the others sits - between the sun and the
  // grid at the top in "future" and "nature", top left in "realistic" (its sun is in the middle). Share of the picture.
  const PRICE_AT = { future: { p: [.43, .015], w: [.46, .02] }, realistic: { p: [.03, .02], w: [.03, .03] }, nature: { p: [.44, .015], w: [.47, .02] } };
  const portraitWatched = { future: [380, 1250], realistic: [375, 1275], nature: [398, 1275] };
  const WIDE = {
    future: { crop: [-473, 140, 1887, 1175], tags: {
      pv: [25, 235], grid: [920, 288], home: [705, 575],
      batt: [64, 1052, "r"], ev: [935, 1095], watched: [-400, 885],
    }},
    realistic: { crop: [-464, 270, 1870, 1100], tags: {
      pv: [560, 325], grid: [916, 590], home: [-60, 685, "r"],
      batt: [45, 1060], ev: [1060, 1000], watched: [-390, 1180],
    }},
    nature: { crop: [-511, 205, 1964, 1155], tags: {
      pv: [65, 305], grid: [960, 400], home: [535, 700],
      batt: [95, 1130, "r"], ev: [955, 1100], watched: [-440, 1170],
    }},
  };
  const isWide = ({ sceneWidth }) => sceneWidth >= 600;
  let sceneId = 0;

  // Bottom to top. Coordinates match the five painted, unlit bars.
  const levelBars = Array.from({ length: 5 }, (_, i) => [195, 1159 - i * 22, 62, 49]);

  function batteryLevel(sceneArt) {
    return `<g data-battery-state="idle" color="#24f2ff">
      <defs><filter id="dz-level-glow" x="-35%" y="-50%" width="170%" height="200%">
        <feGaussianBlur stdDeviation="3"/><feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge>
      </filter></defs>
      ${levelBars.map(([x, y, w, h], i) => {
        const area = `x="${x}" y="${y}" width="${w}" height="${h}"`;
        return `<g data-level-bar style="--charge-delay:${i * .17}s;--discharge-delay:${(4 - i) * .17}s">
          <mask id="dz-level-${i}" maskUnits="userSpaceOnUse" style="mask-type:alpha" ${area}>
            <image href="${sceneArt}/future-mask-level-${i + 1}.webp?v=10" ${area}/>
          </mask>
          <g filter="url(#dz-level-glow)"><g mask="url(#dz-level-${i})">
            <rect data-level-fill x="${x + 2}" y="${y}" height="${h}" width="0" fill="currentColor"/>
          </g></g>
        </g>`;
      }).join("")}
    </g>`;
  }

  function updateBattery(svg, soc, watts) {
    const level = svg.querySelector("[data-battery-state]");
    if (!level) return;
    const percent = Math.max(0, Math.min(100, Number(soc) || 0));
    level.setAttribute("color", percent < 20 ? "#ffb53d" : "#24f2ff");
    level.dataset.batteryState = watts > 0 ? "charging" : watts < 0 ? "discharging" : "idle";
    level.querySelectorAll("[data-level-fill]").forEach((bar, i) => {
      const fraction = Math.max(0, Math.min(1, percent / 20 - i));
      bar.setAttribute("width", (levelBars[i][2] - 4) * fraction);
    });
  }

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
  // The lines that show now, kept when they change (updateWired) - not looked up again in the SVG every frame
  const activeOf = new WeakMap();
  // Only the scenes on the screen move: one scrolled out of sight (or in a hidden tab) rests until it is seen again
  const seen = new WeakSet();
  const watcher = typeof IntersectionObserver === "function" ? new IntersectionObserver((list) => {
    for (const e of list) { if (e.isIntersecting) seen.add(e.target); else seen.delete(e.target); }
    startWired();
  }) : null;
  const onScreen = (svg) => !watcher || seen.has(svg);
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

  function sceneValues(f, power, ctx) {
    const {num, verbs, watchedOne, T, sunCap} = ctx;
    const kwPair = (w) => w == null ? ["–", ""] : [num(Math.abs(w) / 1000, Math.abs(w) >= 1000 || w === 0 ? 1 : 2), "kW"];
    const { uses, produces } = verbs;
    const wt = watchedOne(f), batt = f.battery ?? f.batt;
    return {
      sun: [...kwPair(f.pv), [power.pv ? produces : T.idle, f.other != null ? sunCap(f) : ""].filter(Boolean).join(" · ")],
      grid: [...kwPair(f.grid), power.grid < 0 ? T.sell : power.grid > 0 ? T.buy : T.idle],
      house: [...kwPair(f.house), power.home ? uses : T.idle],
      battery: [...kwPair(batt == null ? null : power.batt), [power.batt > 0 ? T.charging : power.batt < 0 ? T.discharging : T.idle, f.soc == null ? "" : `${num(f.soc, 0)} %`].filter(Boolean).join(" · ")],
      // not charging: the plugged-in car's level, when the host gives it (#427, like the card's circle #402)
      car: (() => { const id = !power.ev && ctx.carIdle?.(f);
        return id ? [id.v, "%", T.plugged] : [...kwPair(f.ev == null ? null : power.ev), power.ev > 0 ? T.charging : power.ev < 0 ? T.discharging : f.plug ? T.plugged : T.notPlugged]; })(),
      watched: [...kwPair(wt?.power), wt?.soc == null ? T.idle : `${num(wt.soc, 0)} %`],
      ...(ctx.price?.() ? { price: [num(ctx.price().v, 2), ctx.price().unit || "", [ctx.price().cap, ctx.peak?.()].filter(Boolean).join(" · ")] } : {}),
    };
  }

  // Nested bands taper from the head back along the conduit, including around bends.
  const wiredBands = [[1, .14], [.83, .20], [.65, .29], [.48, .42], [.31, .62], [.16, .95]];
  const sceneArtVersion = (design) => design === "future" ? 11 : 9;
  const sheenBands = [[1, .34, 7], [.74, .20, 4], [.5, .28, 3.2], [.27, .46, 2.8], [.11, .56, 2.4]];
  function wiredBranch(d, key, sceneArt) {
    const { guides, bounds, style, route = {}, homeFrom } = WIRED[d];
    const sheen = style === "sheen";
    const [x,y,w,h] = bounds[key];
    const area = `x="${x}" y="${y}" width="${w}" height="${h}"`;
    const mask = `mask="url(#wired-mask-${key})"`;
    const segments = guides[key].match(/M[^M]+/g);
    const from = key === "home" && homeFrom ? ` data-from="${homeFrom}"` : "";
    return `<g data-wired="${key}"${sheen ? ' data-wired-sheen' : ""}${from} display="none">
      <defs>
        <mask id="wired-mask-${key}" maskUnits="userSpaceOnUse" ${area} style="mask-type:alpha">
          <image href="${sceneArt}/${d}-mask-${key}.webp?v=${sceneArtVersion(d)}" ${area}/>
        </mask>
        <filter id="wired-halo-${key}" filterUnits="userSpaceOnUse" x="${x-14}" y="${y-14}" width="${w+28}" height="${h+28}">
          <feGaussianBlur stdDeviation="${sheen ? 2.2 : 3.1}"/>
        </filter>
        ${segments.map((segment, i) => `<path id="wired-guide-${key}-${i}" d="${segment}"/>`).join("")}
      </defs>
      <rect ${mask} ${area} class="wired-static" fill="currentColor" display="none"/>
      <g class="wired-moving" fill="none" stroke-width="36" opacity="0">
        ${!sheen ? `<g filter="url(#wired-halo-${key})"><use href="#wired-pulses-${key}"/></g>` : ""}
        <g id="wired-pulses-${key}" ${mask}>
        ${segments.map((_, i) => `<g data-wired-segment${route[key]?.[i] ? ` data-need="${route[key][i]}"` : ""}>${(sheen ? sheenBands : wiredBands).map(([, opacity, width], band) =>
          `<use href="#wired-guide-${key}-${i}" stroke="${band < (sheen ? 1 : 3) ? "currentColor" : "var(--wired-highlight)"}" opacity="${opacity}"${sheen ? ` stroke-width="${width}" stroke-linecap="round"${band === 0 ? ` filter="url(#wired-halo-${key})"` : ""}` : ""}/>`).join("")}</g>`).join("")}
        </g>
      </g>
    </g>`;
  }

  function wiredState(el) {
    let state = wiredCache.get(el);
    if (!state) {
      const key = el.dataset.wired;
      const sheen = el.hasAttribute("data-wired-sheen");
      const profile = sheen ? sheenBands : wiredBands;
      let length = 0;
      const paths = el.querySelectorAll("defs path");
      const segments = Array.from(el.querySelectorAll("[data-wired-segment]"), (segment, i) => {
        const start = length;
        length += paths[i].getTotalLength();
        return {start, el: segment, bands: segment.querySelectorAll("use")};
      });
      const count = length >= 540 ? 3 : length >= 250 ? 2 : 1;
      const spacing = length / count;
      const tail = sheen ? Math.min(82, spacing * .46) : Math.min(115, spacing * .72);
      state = { key, segments, length, spacing, tail, sheen, profile, phase: wiredPhase[key],
        pulse: el.querySelector(".wired-moving") };
      wiredCache.set(el, state);
    }
    return state;
  }

  function updateWired(svg, f, ctx, power) {
    const paths = ctx.flowPaths(f);
    for (const el of svg.querySelectorAll("[data-wired]")) {
      const state = wiredState(el), {key} = state;
      const from = el.dataset.from?.split(" ");
      const watts = from ? from.reduce((w, c) => w + Math.max(0, paths[c + ">house"] || 0), 0) : power[key];
      const isSource = key === "pv" || key === "grid" && watts > 0 || key === "batt" && watts < 0;
      const sink = key === "home" ? "house" : key;
      const color = isSource ? wiredColors[key]
        : wiredMix((from || ["pv", "grid", "batt"]).filter((c) => c !== key).map((c) => [c, Math.max(0, paths[c + ">" + sink] || 0)]), key);
      for (const {el: seg} of state.segments) if (seg.dataset.need)
        seg.setAttribute("display", watts < 0 || seg.dataset.need.split(" ").some((p) => paths[p] > 0) ? "inline" : "none");
      const strength = sceneStrength(watts);
      state.reverse = ["batt", "grid", "ev"].includes(key) && watts < 0;
      state.strength = strength;
      el.style.color = color;
      el.style.setProperty("--wired-highlight", `color-mix(in oklab, ${color} ${state.sheen ? 27 : 53}%, white)`);
      const still = el.querySelector(".wired-static");
      still.setAttribute("opacity", state.sheen ? .23 : .12 + .56 * strength);
      if (!state.sheen) {
        const count = 1 + Math.round(strength * Math.min(4, Math.floor(state.length / 57)));
        state.spacing = state.length / count;
        state.tail = Math.min(112, state.spacing * .65) * (.58 + .42 * strength);
      }
      for (const {bands} of state.segments) bands.forEach((band, i) => {
        const span = state.tail * state.profile[i][0];
        band.setAttribute("stroke-dasharray", `${span} ${state.spacing - span}`);
      });
      el.setAttribute("display", watts ? "inline" : "none");
      // its glow depends on the power only: set here, once, not in every frame
      state.pulse.setAttribute("opacity", state.sheen ? .74 + .26 * strength : .18 + .82 * strength ** .75);
    }
    activeOf.set(svg, Array.from(svg.querySelectorAll('[data-wired][display="inline"]'), (el) => wiredState(el)));
    drawWired(svg, 0);
    if (watcher && !animationRefs.has(svg)) watcher.observe(svg);
    if (!animationRefs.has(svg)) animationRefs.set(svg, new WeakRef(svg));
    animated.add(animationRefs.get(svg));
    startWired();
  }

  function drawWired(svg, elapsed) {
    for (const state of activeOf.get(svg) || []) {
      const {segments, spacing, tail, strength, reverse, sheen, profile} = state;
      if (!spacing) continue;
      // calm: about half the speed it had - a glide, not a rush (owner: "it ran very fast")
      const speed = sheen ? spacing * (.29 + .34 * strength) / 3 : 18 + 140 * strength ** 1.65;
      const advance = elapsed * speed / spacing * (reverse ? -1 : 1);
      state.phase = (state.phase + advance) % 1;
      const head = state.phase * spacing;
      // Carry phase over hidden gaps while leaving the painted mask in control of visibility.
      for (const {start, bands} of segments) bands.forEach((band, i) => {
        const span = tail * profile[i][0] * (sheen ? .5 : reverse ? 0 : 1);
        band.setAttribute("stroke-dashoffset", start - head + span);
      });
    }
  }
  // Something being typed (the question to the assistant): the lines rest meanwhile, so the typing stays quick on a
  // slow phone - they go on from where they were
  const typing = () => !!document.activeElement?.matches?.("input,textarea,select");
  function startWired() {
    if (!wiredFrame && !wiredMotion.matches && animated.size) wiredFrame = requestAnimationFrame(tickWired);
  }

  function tickWired(now) {
    wiredFrame = null;
    if (wiredMotion.matches) { wiredLast = 0; return; }
    const elapsed = wiredLast ? Math.min(.05, (now - wiredLast) / 1000) : 0;
    let moving = 0;
    for (const ref of animated) {
      const svg = ref.deref();
      if (!svg?.isConnected || !(activeOf.get(svg) || []).length) { animated.delete(ref); continue; }
      if (!onScreen(svg) || typing()) continue;
      drawWired(svg, elapsed);
      moving++;
    }
    wiredLast = moving ? now : 0;
    if (moving || [...animated].some((r) => typing() && r.deref()?.isConnected)) startWired();
    else if (animated.size && !watcher) startWired();
  }
  document.addEventListener("focusout", () => setTimeout(startWired, 0));
  wiredMotion.addEventListener("change", startWired);

  // What is running in the house right now (a washing machine, a heater …): shown as small chips by the home
  const dzThings = (ctx) => (ctx.things || []).filter((t) => ["running", "charging", "sun_boost", "pre_heat"].includes(t.status)).slice(0, 3);
  // ctx supplies locale, captions and number formatting, scene/weather, active things,
  // the asset base URL, and the host's flow helpers and noise thresholds.
  function render(f, d, ctx) {
    if (!Object.hasOwn(DZ, d)) return "";
    const {scene: sc, lang, watchedOne, sceneArt} = ctx;
    const z = DZ[d], h = f.has, W = 941, H = 1672;
    const wide = isWide(ctx);
    const { crop, tags: positions } = wide ? WIDE[d] : WIRED[d];
    const [left, top, width, height] = crop;
    const time = dzTime(sc), night = time === "night";
    const artVersion = wide ? (d === "future" ? 11 : 10) : sceneArtVersion(d);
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
      const x = (isNaN(az) ? .7 : Math.max(.08, Math.min(.92, .5 + (az - 180) / 200))) * width + left, y = Math.max(top + 61, hz - Math.max(0, el) / 55 * (hz - top - 61));
      const o = (1 - cloud / 130).toFixed(2), r = time === "dusk" ? 31 : 25, warm = time === "dusk" ? "#ff9a4a" : "#fff1b8";
      sky = `<radialGradient id="dzsun"><stop offset="0" stop-color="${warm}" stop-opacity=".9"/><stop offset=".35" stop-color="${warm}" stop-opacity=".35"/><stop offset="1" stop-color="${warm}" stop-opacity="0"/></radialGradient>
        <g opacity="${o}"><circle cx="${x.toFixed(0)}" cy="${y.toFixed(0)}" r="${r * 5}" fill="url(#dzsun)" class="dz-sun"/><circle cx="${x.toFixed(0)}" cy="${y.toFixed(0)}" r="${r}" fill="${time === "dusk" ? "#ffc27a" : "#fffbe8"}"/></g>`;
    } else if (night) {
      const x = left + .72 * width, y = top + 90;
      sky = `<radialGradient id="dzmoon"><stop offset="0" stop-color="#dfe8ff" stop-opacity=".45"/><stop offset="1" stop-color="#dfe8ff" stop-opacity="0"/></radialGradient>
        <g opacity="${(1 - cloud / 140).toFixed(2)}"><circle cx="${x}" cy="${y}" r="120" fill="url(#dzmoon)"/><path d="M${x + 6} ${y - 30}a30 30 0 1 0 22 50a24 24 0 1 1 -22 -50z" fill="#f2f5ff"/></g>`;
    }
    const veil = cloud > 40 || /rain|pouring|snow|fog|lightning/.test(sc?.condition || "") ? `<div class="dz-shade" style="background:linear-gradient(180deg,rgba(120,130,150,${(cloud / 100 * .38).toFixed(2)}),rgba(60,70,90,${(cloud / 100 * .18).toFixed(2)}) 55%,transparent)"></div>` : "";
    // (the price box narrow in a portrait: a peak line under it wraps instead of reaching the grid's box, #350)
    const tag = (id, key, label, small = false) => {
      const at = key === "price" ? PRICE_AT[d]?.[wide ? "w" : "p"] : null;
      const [x, y, side] = at ? [left + at[0] * width, top + at[1] * height] : positions[key] || portraitWatched[d];
      const [val, unit, cap] = values[id];
      return `<div class="dz-tag${small ? " sm" : ""}${side === "r" ? " r" : ""}${key === "price" ? " pr" : ""}" style="left:${(x-left)/width*100}%;top:${(y-top)/height*100}%;--room:${(key === "price" && !wide ? 19.5 : Math.max(18, (side === "r" ? x - left : left + width - x) / width * 100 - 2.5)).toFixed(1)}cqw;--tc:${key === "price" ? (ctx.price?.()?.col || "#f5b544") : key === "ev" && !power.ev && ctx.carIdle?.(f)?.col || wiredColors[key] || "#d7dbe3"}"><b>${esc(label)}</b><span class="n-val" id="v-${id}">${val}<span class="n-unit" id="u-${id}">${unit ? " " + unit : ""}</span></span><span class="n-cap" id="c-${id}">${esc(cap)}</span></div>`;
    };
    const Lb = DZ_LBL[lang] || DZ_LBL.en, wt = watchedOne(f);
    const things = dzThings(ctx), [hx, hy] = positions.home;
    // far right in a portrait (future, nature): from the right edge in, not off it (#341: "Wärmepumpe" cut off)
    const hxp = (hx - left) / width * 100, edge = !wide && d !== "realistic" && hxp > 55;
    const chips = things.length ? `<div class="dz-chips${edge ? " r" : ""}" style="${edge ? "right:2%" : `left:${hxp}%`};top:calc(${(hy-top)/height*100}% + ${wide ? 9 : 14}cqw)">${things.map((t) => `<span class="dz-chip"><i></i>${esc(t.name)}</span>`).join("")}</div>` : "";
    const tags = [
      h.pv ? tag("sun", "pv", Lb[0]) : "",
      h.grid ? tag("grid", "grid", Lb[4]) : "",
      tag("house", "home", Lb[1]),
      hasBatt ? tag("battery", "batt", Lb[2]) : "",
      hasCar ? tag("car", "ev", Lb[3]) : "",
      wt ? tag("watched", "watched", wt.name, true) : "",
      values.price ? tag("price", "price", ctx.price().lbl || "") : "",
    ].join("");
    const id = `ep-scene-${++sceneId}-`;
    const plate = `${d}${wide ? "-wide" : ""}-${time}${variant}`;
    const fit = wide ? "" : `width:${W/width*100}%;height:${H/height*100}%;left:${-left/width*100}%;top:${-top/height*100}%;`;
    const skyWeather = wide ? `<g transform="translate(${left} ${top})">${designWeather(sc, width, height, night)}</g>`
      : designWeather(sc, W, H, night);
    return `<div class="dz dz-${d}${wide ? " dz-wide" : ""}" style="aspect-ratio:${width}/${height}"><img src="${sceneArt}/${plate}.webp?v=${artVersion}" alt="" decoding="sync" fetchpriority="high" style="${fit}filter:${designFilter(sc)}">${veil}
      <svg viewBox="${crop.join(" ")}" aria-hidden="true"><defs>
        <linearGradient id="dz-panel-glint" x1="0%" y1="0%" x2="95%" y2="100%"><stop stop-color="#fff2d6" stop-opacity=".16"/><stop offset=".7" stop-color="#fff2d6" stop-opacity="0"/></linearGradient>
      </defs>
        ${sky}<g>${lit}</g>${flows}${d === "future" && hasBatt ? batteryLevel(sceneArt) : ""}${skyWeather}</svg>${designAir(sc, night, d, sceneArt)}${tags}${chips}</div>`.replace(
      /(?:id="|href="#|url\(#)((?:wired-|dz)[\w-]+)/g, (match, name) => match.replace(name, id + name));
  }


  function sig(f, design, ctx) {
    const sc = ctx.scene, p = scenePower(f, ctx);
    return JSON.stringify([design, isWide(ctx), ctx.lang, dzTime(sc), f.has, sc?.condition,
      Math.round((sc?.azimuth || 0) / 4), Math.round((sc?.elevation || 0) / 2),
      Math.round((sc?.cloud || 0) / 20), ctx.watchedOne(f)?.name,
      dzThings(ctx).map(({id, name}) => [id, name]), !!p.pv, Math.round(sceneStrength(p.home) * 8), !!ctx.price?.()]);
  }

  function update(root, f, ctx) {
    const svg = root?.querySelector(".dz > svg");
    if (!svg) return;
    const power = scenePower(f, ctx);
    for (const [id, [value, unit, caption]] of Object.entries(sceneValues(f, power, ctx))) {
      const v = root.querySelector(".dz #v-" + id);
      if (!v?.firstChild) continue;
      v.firstChild.nodeValue = value;
      root.querySelector(".dz #u-" + id).textContent = unit ? " " + unit : "";
      root.querySelector(".dz #c-" + id).textContent = caption;
    }
    const pt = ctx.price?.(), pb = pt && root.querySelector(".dz #v-price")?.closest(".dz-tag");
    if (pb) pb.style.setProperty("--tc", pt.col);
    const cb = ctx.carIdle && root.querySelector(".dz #v-car")?.closest(".dz-tag");
    if (cb) cb.style.setProperty("--tc", (!power.ev && ctx.carIdle(f)?.col) || wiredColors.ev || "#d7dbe3");
    updateBattery(svg, f.soc, power.batt);
    updateWired(svg, f, ctx, power);
  }

  window.EPScenes = Object.freeze({ render, update, sig, css, isWide, designs: Object.freeze(DESIGNS) });
})();

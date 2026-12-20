/* 그림: 온실 단면, 계기, 기록 그래프, 화방 일정. 값과 범위는 모두 서버(온톨로지)에서 받은 것을 쓴다. */
const STAGE = { Flowering: "#cf9a1c", Enlargement: "#3f7a45", Coloring: "#e0883a", Harvestable: "#a8321f", Harvested: "#b9bdb4" };
const n1 = (v) => (Math.round(v * 10) / 10).toLocaleString("ko-KR");

/* ── 온실 단면 ── */
function drawHouse(z, part, zoneName) {
  const on = (kind) => { const d = z.devices.find((x) => x.kind === kind); return d && (d.auto ? d.commands.some((c) => c.when === part) : d.on); };
  const vent = on("RoofVent"), screen = on("ShadeScreen"), heat = on("Heater"), co2 = on("CO2Supplier");
  const night = part === "밤", live = z.inputs.online, i = z.inputs;
  const active = z.trusses.filter((t) => t.stage !== "Harvested").sort((a, b) => a.number - b.number);
  const bays = [0, 1, 2], W = 220, X0 = 50, EAVE = 150, RIDGE = 78, FLOOR = 372;
  const roof = bays.map((b) => {
    const x = X0 + b * W, mid = x + W / 2;
    const flap = vent ? `M${mid} ${RIDGE} l66 8` : `M${mid} ${RIDGE} l62 41`;
    return `<path class="glass" d="M${x} ${EAVE} L${mid} ${RIDGE} L${x + W} ${EAVE}"/><path class="flap ${vent ? "moving" : ""}" d="${flap}"/>
      ${vent ? `<path class="air" d="M${mid + 22} ${RIDGE + 22} q10 -22 2 -40 M${mid + 42} ${RIDGE + 34} q12 -26 4 -46"/>` : ""}`;
  }).join("");
  const screens = bays.map((b) => {
    const x = X0 + b * W + 8;
    return screen ? `<rect x="${x}" y="${EAVE + 8}" width="${W - 16}" height="7" class="screen on"/>` : `<rect x="${x}" y="${EAVE + 8}" width="20" height="7" class="screen"/><path class="wire" d="M${x} ${EAVE + 11} h${W - 16}"/>`;
  }).join("");
  const plant = (x, clickable) => {
    const top = EAVE + 34, bottom = FLOOR - 34, step = Math.min(34, (bottom - top - 14) / Math.max(active.length, 1));
    let s = `<path class="stem" d="M${x} ${FLOOR - 22} V${top - 6}"/>`;
    for (let y = top; y < bottom; y += 24) s += `<path class="leaf" d="M${x} ${y} q-18 -10 -27 5 q15 6 27 -5 M${x} ${y + 11} q18 -10 27 5 q-15 6 -27 -5"/>`;
    active.forEach((t, k) => {
      const y = bottom - 10 - k * step, side = k % 2 ? 1 : -1, cx = x + side * 13, c = STAGE[t.stage];
      const balls = t.stage === "Flowering" ? `<circle cx="${cx}" cy="${y}" r="4"/><circle cx="${cx + side * 7}" cy="${y + 4}" r="3.4"/>`
        : [[0, 0], [8, 3], [1, 9], [9, 12]].slice(0, Math.min(t.fruit ?? 3, 4)).map(([a, b]) => `<circle cx="${cx + side * a}" cy="${y + b}" r="${t.stage === "Enlargement" ? 4.4 : 5.4}"/>`).join("");
      s += `<g fill="${c}" ${clickable ? `data-truss="${t.number}" class="fruit" data-tip="${t.number}화방 · ${t.stageLabel}"` : ""}>${clickable ? `<rect x="${cx - 15}" y="${y - 8}" width="30" height="28" fill="transparent"/>` : ""}${balls}</g>`;
    });
    return s;
  };
  const xs = bays.flatMap((b) => [X0 + b * W + 58, X0 + b * W + 162]);
  const tag = (x, y, name, value, cls = "") => `<g class="tag ${cls}"><rect x="${x}" y="${y}" width="112" height="40" rx="5"/><text x="${x + 9}" y="${y + 15}" class="k">${name}</text><text x="${x + 9}" y="${y + 33}" class="v">${value}</text></g>`;
  const off = "값 없음", out = (key) => z.findings.some((f) => f.group !== "work" && key.includes(f.type)) ? "bad" : "";
  const temp = night ? tag(730, 92, "밤 기온", live ? `${n1(i.nightTemp)} ℃` : off, out(["NightTemperatureHigh", "NightTemperatureLow", "ColdStress"])) : tag(730, 92, "낮 기온", live ? `${n1(i.dayTemp)} ℃` : off, out(["HeatStress", "TemperatureHigh", "TemperatureLow"]));
  return `<svg viewBox="0 0 860 420" class="${night ? "night" : ""}" role="img" aria-label="${zoneName} 온실 단면">
    <rect class="sky" width="860" height="420"/>
    ${night ? `<path class="moon" d="M792 26 a15 15 0 1 0 14 22 a13 13 0 0 1 -14 -22z"/>` : `<circle class="sun" cx="796" cy="40" r="14"/>`}
    <rect class="inside" x="${X0}" y="${EAVE}" width="${W * 3}" height="${FLOOR - EAVE}"/>
    ${bays.map((b) => `<path class="inside" d="M${X0 + b * W} ${EAVE} L${X0 + b * W + W / 2} ${RIDGE} L${X0 + (b + 1) * W} ${EAVE}z"/>`).join("")}
    ${roof}${screens}
    ${[0, 1, 2, 3].map((b) => `<path class="post" d="M${X0 + b * W} ${EAVE} V${FLOOR}"/>`).join("")}
    ${xs.map((x, k) => `<rect class="slab" x="${x - 34}" y="${FLOOR - 22}" width="68" height="9"/>${plant(x, k === 2)}`).join("")}
    <path class="pipe ${heat ? "hot" : ""}" d="M${X0 + 8} ${FLOOR - 5} H${X0 + W * 3 - 8}"/>
    ${heat ? xs.map((x) => `<path class="warm" d="M${x - 46} ${FLOOR - 10} q5 -8 0 -15 M${x + 46} ${FLOOR - 10} q5 -8 0 -15"/>`).join("") : ""}
    <path class="tube ${co2 ? "on" : ""}" d="M${X0 + 8} ${FLOOR - 28} H${X0 + W * 3 - 8}"/>
    ${co2 ? xs.map((x) => `<circle class="gas" cx="${x - 42}" cy="${FLOOR - 37}" r="2.6"/><circle class="gas" cx="${x + 42}" cy="${FLOOR - 43}" r="2"/>`).join("") : ""}
    <path class="ground" d="M0 ${FLOOR} H860"/>
    ${temp}
    ${tag(730, 140, night ? "밤 습도" : "낮 습도", live ? `${n1(night ? i.nightRH : i.dayRH)} %` : off, night ? out(["GrayMoldRisk", "LeafMoldRisk", "LateBlightRisk"]) : "")}
    ${night ? tag(730, 188, "습한 시간", live ? `${n1(i.humidHours)} 시간` : off) : tag(730, 188, "CO₂", live ? `${n1(i.co2)} ppm` : off, out(["CO2Low"]))}
    ${tag(730, 236, "배액 EC", live ? n1(i.drainEC) : off, out(["DrainECOut"]))}
    ${tag(730, 284, "배액률", live ? `${n1(i.drainRate)} %` : off, out(["DrainRateOut"]))}
    <g class="under">${[["환기창", vent, "열림", "닫힘"], ["차광막", screen, "펼침", "접힘"], ["난방기", heat, "가동", "정지"], ["CO₂ 공급기", co2, "공급", "정지"]].map(([name, v, a, b], k) =>
      `<circle cx="${62 + k * 165}" cy="397" r="5" class="${v ? "lamp on" : "lamp"}"/><text x="${74 + k * 165}" y="402">${name} <tspan class="${v ? "strong" : ""}">${v ? a : b}</tspan></text>`).join("")}</g>
  </svg>`;
}

/* ── 계기 ── */
const GAUGES = [["dayTemp", "낮 기온", "℃", 5, 40], ["nightTemp", "밤 기온", "℃", 5, 30], ["dayRH", "낮 습도", "%", 30, 100], ["nightRH", "밤 습도", "%", 30, 100], ["co2", "CO₂", "ppm", 0, 2000],
  ["radiation", "최고 일사", "W/m²", 0, 1000], ["feedEC", "급액 EC", "dS/m", 0, 5], ["drainEC", "배액 EC", "dS/m", 0, 5], ["drainPH", "배액 pH", "", 4, 8], ["drainRate", "배액률", "%", 0, 50]];

function drawGauge([key, name, unit, low, high], value, band, online) {
  const lo = band?.min ?? low, hi = band?.max ?? band?.below ?? high;
  const at = (v) => Math.PI * (1 - Math.min(1, Math.max(0, (v - low) / (high - low))));
  const arc = (a, b) => `M${60 + 46 * Math.cos(at(a))} ${58 - 46 * Math.sin(at(a))} A46 46 0 0 1 ${60 + 46 * Math.cos(at(b))} ${58 - 46 * Math.sin(at(b))}`;
  const over = band && (band.below !== undefined ? value >= band.below : value > hi), under = band && value < lo;
  const state = !online ? "값 없음" : !band ? "기준 없음" : over ? "높음" : under ? "낮음" : "알맞음";
  const range = !band ? "&nbsp;" : band.below !== undefined ? `${n1(hi)}${unit} 미만` : `${n1(lo)}~${n1(hi)}${unit}`;
  return `<div class="gauge ${online && (over || under) ? "bad" : ""}"><b>${name}</b><svg viewBox="0 0 120 64" aria-hidden="true"><path class="track" d="${arc(low, high)}"/>
    ${band ? `<path class="band" d="${arc(lo, hi)}"/>` : ""}${online ? `<path class="needle" d="M${60 + 30 * Math.cos(at(value))} ${58 - 30 * Math.sin(at(value))} L${60 + 53 * Math.cos(at(value))} ${58 - 53 * Math.sin(at(value))}"/>` : ""}
    <text x="60" y="57">${online ? n1(value) : "–"}</text></svg><span class="${band && online ? "" : "dim"}">${state}</span><small>${range}</small></div>`;
}

/* ── 기록 그래프 ── */
const TRENDS = [["기온", "℃", [["dayTemp", "낮", "#c2402e"], ["nightTemp", "밤", "#2c6da4"]]], ["습도", "%", [["dayRH", "낮", "#c2402e"], ["nightRH", "밤", "#2c6da4"]]],
  ["일사량", "W/m²", [["radiation", "일사량", "#8a6a12"]]], ["배액 EC", "dS/m", [["drainEC", "배액 EC", "#8a6a12"]]], ["배액률", "%", [["drainRate", "배액률", "#8a6a12"]]]];

function drawTrend(rows, [title, unit, series], bands, today, W = 640, H = 210) {
  if (!rows.length) return `<p class="sub">기록이 없습니다.</p>`;
  const L = 40, R = 34, T = 12, B = 24, first = today - 30;
  const values = rows.flatMap((r) => series.map(([k]) => r[k])).concat(series.flatMap(([k]) => [bands[k]?.min, bands[k]?.max, bands[k]?.below].filter((v) => v !== undefined)));
  const min = Math.min(...values), max = Math.max(...values), pad = (max - min || 1) * 0.12, lo = min - pad, hi = max + pad;
  const x = (d) => L + ((d - first) / 29) * (W - L - R), y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const rough = (hi - lo) / 4, unitStep = 10 ** Math.floor(Math.log10(rough)), step = [1, 2, 5, 10].map((m) => m * unitStep).find((s) => s >= rough);
  const ticks = []; for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(+v.toFixed(4));
  const line = (k) => rows.map((r, i) => `${i && rows[i - 1].day === r.day - 1 ? "L" : "M"}${x(r.day).toFixed(1)} ${y(r[k]).toFixed(1)}`).join("");
  const last = rows[rows.length - 1];
  return `<div class="trend" data-first="${first}"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${title} 최근 30일">
    ${series.map(([k, , c]) => bands[k]?.max !== undefined ? `<rect x="${L}" y="${y(bands[k].max)}" width="${W - L - R}" height="${y(bands[k].min) - y(bands[k].max)}" fill="${c}" opacity=".09"/>`
      : bands[k]?.below !== undefined ? `<path d="M${L} ${y(bands[k].below)} H${W - R}" stroke="${c}" stroke-dasharray="4 4" opacity=".6"/>` : "").join("")}
    ${ticks.map((v) => `<path class="grid" d="M${L} ${y(v)} H${W - R}"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v.toLocaleString("ko-KR")}</text>`).join("")}
    ${rows.filter((r) => (r.day - first) % 5 === 0).map((r) => `<text x="${x(r.day)}" y="${H - 6}" text-anchor="middle">${r.date}</text>`).join("")}
    ${series.map(([k, name, c]) => `<path class="line" d="${line(k)}" stroke="${c}"/>${series.length > 1 ? `<text class="end" x="${W - R + 5}" y="${y(last[k]) + 4}">${name}</text>` : ""}`).join("")}
    <path class="cross" d="" /><rect class="hit" x="${L}" y="0" width="${W - L - R}" height="${H}" data-title="${title}"/></svg>
    ${series.length > 1 ? `<div class="legend">${series.map(([, name, c]) => `<span><i style="background:${c}"></i>${name}</span>`).join("")}<span class="sub">옅은 띠·점선은 지금 기준</span></div>` : `<div class="legend"><span class="sub">${bands[series[0][0]] ? "옅은 띠는 지금 기준 · " : ""}단위 ${unit}</span></div>`}</div>`;
}

/* ── 화방 일정 ── */
function drawGantt(trusses, today, dateOf) {
  const list = trusses.filter((t) => t.stage !== "Harvested").sort((a, b) => a.number - b.number);
  if (!list.length) return `<p class="sub">달려 있는 화방이 없습니다.</p>`;
  const W = 640, row = 24, L = 52, R = 14, T = 20, H = T + list.length * row + 8;
  const first = Math.min(...list.map((t) => t.days.flowered)), last = Math.max(today + 5, ...list.map((t) => t.days.to ?? today)) + 2;
  const x = (d) => L + ((d - first) / (last - first)) * (W - L - R);
  return `<svg viewBox="0 0 ${W} ${H}" class="gantt" role="img" aria-label="화방별 개화와 수확 예상">
    ${[0, 1, 2, 3, 4].map((k) => Math.round(first + (k * (last - first)) / 4)).filter((d) => Math.abs(x(d) - x(today)) > 34).map((d) => `<path class="grid" d="M${x(d)} ${T - 4} V${H - 6}"/><text x="${x(d)}" y="11" text-anchor="${x(d) > W - 30 ? "end" : "middle"}">${dateOf(d)}</text>`).join("")}
    ${list.map((t, i) => {
      const y = T + i * row + 5, a = x(t.days.flowered), now = x(today);
      const tip = `${t.number}화방 · ${t.stageLabel}<br>개화 ${t.flowered} (${t.daysAfter}일 전)<br>${t.expect ? `수확 예상 ${t.expect}` : "지금 수확할 때"}`;
      return `<g data-truss="${t.number}" class="bar" data-tip="${tip}"><rect x="0" y="${y - 5}" width="${W}" height="${row}" fill="transparent"/><text x="${L - 8}" y="${y + 11}" text-anchor="end" class="name">${t.number}화방</text>
        <rect x="${a}" y="${y}" width="${Math.max(now - a, 3)}" height="13" rx="3" fill="${STAGE[t.stage]}"/>
        ${t.days.to ? `<path d="M${now} ${y + 6.5} H${x(t.days.from)}" class="wait"/><rect x="${x(t.days.from)}" y="${y}" width="${Math.max(x(t.days.to) - x(t.days.from), 5)}" height="13" rx="3" class="due"/>` : ""}</g>`;
    }).join("")}
    <path class="today" d="M${x(today)} ${T - 4} V${H - 6}"/><text x="${x(today)}" y="11" text-anchor="middle" class="strong">오늘</text></svg>
    <div class="legend">${[["Flowering", "개화·착과"], ["Enlargement", "과실비대"], ["Coloring", "착색"], ["Harvestable", "수확기"]].map(([k, v]) => `<span><i style="background:${STAGE[k]}"></i>${v}</span>`).join("")}<span><i class="dueKey"></i>수확 예상</span></div>`;
}

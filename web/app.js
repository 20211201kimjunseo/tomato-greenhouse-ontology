const $ = (s) => document.querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const get = (url) => fetch(url).then((r) => r.json());
const post = (url, body = {}) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => r.json());

const SENSORS = [["dayTemp", "낮 기온 ℃"], ["nightTemp", "밤 기온 ℃"], ["dayRH", "낮 습도 %"], ["nightRH", "밤 습도 %"],
  ["humidHours", "습한 시간 h"], ["co2", "CO₂ ppm"], ["feedEC", "급액 EC"], ["drainEC", "배액 EC"], ["drainPH", "배액 pH"], ["drainRate", "배액률 %"]];

let state, history30 = {}, zone = "A", picked = null, showDone = false, part = "낮", tab = "home";

// 출처 이름만 보여 준다. 문헌 적용·설계가정은 맨 뒤에 (엔진이 이미 그 순서로 준다)
const sourceRows = (list) => list.map((b) =>
  !b.url ? `<div class="assumed">${esc(b.level)}</div>` : `<div><a href="${esc(b.url)}" target="_blank" rel="noopener">${esc(b.label)}</a></div>`).join("");

function basis(list) {
  if (!list?.length) return "";
  return `<details><summary>근거</summary>${sourceRows(list)}</details>`;
}

async function apply(body) {
  const r = await post("/api/apply", body);
  if (r.error) return alert(r.error);
  if (!r.ok) alert("지금은 할 수 없습니다 (이미 기록했거나 단계가 맞지 않습니다).");
  state = r.state;
  $("#banner").hidden = true;
  if (body.do === "next") history30 = await get("/api/history");
  render();
}

const dateOf = (day) => { const d = new Date(state.date); d.setDate(d.getDate() + day - state.today); return `${d.getMonth() + 1}/${d.getDate()}`; };
const span = (t) => (t.min === t.max ? t.min : `${t.min}~${t.max}`);

function render() {
  const z = state.zones[zone], name = z.label;
  $("#zones").innerHTML = Object.entries(state.zones).map(([id, d]) =>
    `<button class="zone ${id === zone ? "on" : ""}" data-zone="${id}">${esc(d.label)}<span class="pill ${d.state}">${esc(d.stateLabel)}</span></button>`).join("");
  const auto = z.devices.filter((d) => d.auto).length, moving = z.devices.filter((d) => d.on).length;
  $("#status").innerHTML = `<span>센서 <b class="${z.inputs.online ? "" : "red"}">${z.inputs.online ? "연결됨" : "끊김"}</b></span><span>장치 <b>${moving}대 작동</b> · 자동 ${auto} / 수동 ${z.devices.length - auto}</span><span><b>${state.date}</b> 예시 데이터</span>`;

  $("#house").innerHTML = `<h2>${esc(name)} 온실 <span class="seg"><button data-part="낮" class="${part === "낮" ? "on" : ""}">낮</button><button data-part="밤" class="${part === "밤" ? "on" : ""}">밤</button></span></h2>${drawHouse(z, part, name)}`;
  $("#gauges").innerHTML = GAUGES.map((g) => drawGauge(g, g[0] === "radiation" ? state.radiation : z.inputs[g[0]], z.bands[g[0]], z.inputs.online)).join("");
  const rows = history30[zone] || [];
  $("#miniTrend").innerHTML = drawTrend(rows, TRENDS[0], z.bands, state.today);
  $("#trends").innerHTML = TRENDS.map((x) => `<section class="card"><h2>${x[0]} <small>${x[1]}</small></h2>${drawTrend(rows, x, z.bands, state.today)}</section>`).join("")
    + (rows.length ? `<section class="card"><details><summary>표로 보기</summary><table><tr><th>날짜</th><th>낮 기온</th><th>밤 기온</th><th>낮 습도</th><th>밤 습도</th><th>일사량</th><th>배액 EC</th><th>배액률</th></tr>${[...rows].reverse().map((r) =>
      `<tr><td>${r.date}</td>${["dayTemp", "nightTemp", "dayRH", "nightRH", "radiation", "drainEC", "drainRate"].map((k) => `<td>${n1(r[k])}</td>`).join("")}</tr>`).join("")}</table></details></section>` : "");
  $("#gantt").innerHTML = drawGantt(z.trusses, state.today, dateOf);

  const alerts = z.findings.filter((f) => f.group !== "work");
  $("#alarmCount").textContent = alerts.length || "";
  $("#findings").innerHTML = alerts.map((f) => `<div class="item ${f.group}"><b>${esc(f.label)}${f.truss ? ` · ${f.truss}화방` : ""}</b>
      <div class="sub">${esc(f.reason.replaceAll("(℃)", "").replace(/(\d)\.0(?!\d)/g, "$1"))}</div>${f.later ? `<div class="sub">증상이 보이는 때: ${esc(f.later)}</div>` : ""}${basis(f.basis)}</div>`).join("")
    || `<div class="none">알릴 것이 없습니다.</div>`;
  $("#actions").innerHTML = z.actions.map((a) => {
    const when = a.when.length ? ` (${a.when.join("·")})` : "";
    const who = a.held ? `<span class="chip held">보류</span>` : a.device && a.auto ? `<span class="chip auto">자동</span>` : `<span class="chip man">사람</span>`;
    return `<div class="item work">${who}<b>${esc(a.label)}${when}</b>
      <div class="sub">${esc(a.because.join(", "))}${a.trusses.length ? ` · ${a.trusses.join(", ")}화방` : ""}</div>
      ${a.held ? `<div class="sub">${esc(a.why)}</div>` : a.device ? `<div class="sub">${esc(a.device)} ${a.auto ? "자동 작동 중" : "수동 상태 · 직접 켜 주세요"}</div>` : ""}
      ${a.action === "Top" ? `<button class="plain" data-done="Top">적심 마침</button>` : ""}</div>`;
  }).join("") || `<div class="none">지금 할 일이 없습니다.</div>`;

  $("#devices").innerHTML = `<table class="dev"><tr><th>장치</th><th>운전</th><th>지금</th><th>움직이는 기준</th><th>이유</th></tr>${z.devices.map((d) => {
    const word = { RoofVent: ["열림", "닫힘"], ShadeScreen: ["펼침", "접힘"], Heater: ["가동", "정지"], CO2Supplier: ["공급", "정지"] }[d.kind] || ["켜짐", "꺼짐"];
    const less = d.kind === "Heater" || d.kind === "CO2Supplier";
    return `<tr><td><b>${esc(d.label)}</b></td>
      <td><span class="seg"><button data-mode="AutoMode" data-device="${d.id}" class="${d.auto ? "on" : ""}">자동</button><button data-mode="ManualMode" data-device="${d.id}" class="${d.auto ? "" : "on"}">수동</button></span></td>
      <td>${d.auto ? `<span class="lampdot ${d.on ? "on" : ""}"></span>${d.on ? `${d.commands.map((c) => c.when).join("·")}에 ${word[0]}` : word[1]}`
        : `<span class="seg"><button data-switch="1" data-device="${d.id}" class="${d.on ? "on" : ""}">${word[0]}</button><button data-switch="0" data-device="${d.id}" class="${d.on ? "" : "on"}">${word[1]}</button></span>`}</td>
      <td>${d.settings.map((s) => `<div>${s.when} ${s.value.toLocaleString("ko-KR")}${s.unit} ${d.kind === "ShadeScreen" ? "이상" : less ? "미만" : "초과"}</div>`).join("") || `<span class="sub">${d.kind === "CO2Supplier" ? "빛이 약해 공급하지 않음" : "없음"}</span>`}</td>
      <td>${d.auto ? d.commands.map((c) => `<div>${c.when}: ${esc(c.because.join(", "))}</div>`).join("") || `<span class="sub">${z.inputs.online ? "움직일 이유가 없음" : "센서 값이 없어 자동 제어를 멈춤"}</span>` : `<span class="sub">사람이 직접 움직임</span>`}</td></tr>`;
  }).join("")}</table><p class="sub">기준 값은 사람이 넣지 않습니다. 달린 화방의 단계와 적온 지식에서 계산합니다. 장치의 동작은 시뮬레이션이며 실제 기온을 바꾸지는 않습니다.</p>`;

  const t = z.target;
  $("#target").innerHTML = `<div class="two"><div><span class="sub">낮</span><div class="big">${t ? span(t) + "℃" : "–"}</div><div class="sub">${t ? `±1℃ · ${esc(t.reason)}` : "달린 화방이 없어 목표를 정하지 않음"}</div>${t ? basis(t.basis) : ""}</div>
    <div><span class="sub">밤</span><div class="big">${span(z.night)}℃</div><div class="sub">±1℃ · 완숙토마토 밤 적온</div>${basis(z.night.basis)}</div></div>`;
  $("#sensors").innerHTML = SENSORS.map(([k, label]) => `<label for="s_${k}">${label}</label><input id="s_${k}" name="${k}" type="number" step="0.1" value="${z.inputs[k]}">`).join("")
    + `<label for="s_rad">오늘 최고 일사 W/m² (온실 공통)</label><input id="s_rad" name="radiation" type="number" value="${state.radiation}">
       <label class="wide"><input name="online" type="checkbox" ${z.inputs.online ? "checked" : ""}> 센서 연결됨</label><button class="wide">적용</button>`;

  const active = z.trusses.filter((x) => x.stage !== "Harvested").reverse(), done = z.trusses.filter((x) => x.stage === "Harvested").reverse();
  const row = (x) => `<button class="truss ${picked === x.number ? "on" : ""} ${x.risks.length ? "risk" : ""}" data-truss="${x.number}">
      <b>${x.number}화방</b><span>${esc(x.stageLabel)}</span>
      <span class="meter"><i style="width:${Math.round(x.progress * 100)}%;background:${STAGE[x.stage]}"></i></span>
      <span class="when">${esc(x.harvested ? x.harvested + " 수확" : (x.expect && `${x.expect} 수확 예상`) || (x.stage === "Harvestable" ? "지금 수확" : "예상 불가"))}</span>
      ${x.risks.length || x.work.length ? `<span class="flag"><span class="red">${esc(x.risks.join(" · "))}</span> <span class="amber">${esc(x.work.join(" · "))}</span></span>` : ""}
    </button>`;
  const gone = done.map((x) => x.number);
  $("#trussNote").textContent = "꽃이 핀 순서대로 1번부터 번호를 붙입니다. " + (gone.length ? `1~${Math.max(...gone)}화방은 이미 따서 아래에 접어 두었습니다.` : "아직 다 딴 화방이 없습니다.");
  $("#trusses").innerHTML = active.map(row).join("") + (done.length
    ? `<button class="plain" id="toggleDone">${showDone ? "수확 끝난 화방 접기" : `수확 끝난 화방 ${done.length}개 보기`}</button>` + (showDone ? done.map(row).join("") : "")
    : "");
  renderDetail();
}

async function renderDetail() {
  const z = state.zones[zone];
  const t = z.trusses.find((x) => x.number === picked);
  if (!t) return ($("#detail").innerHTML = `<p class="none">왼쪽에서 화방을 누르면 자세한 내용과 원인 찾기가 나옵니다.</p>`);
  const diagnoses = state.diagnoses.filter((d) => d.zone === zone && d.truss === t.number);
  const harvestable = t.stage === "Coloring" || t.stage === "Harvestable";
  const risks = z.findings.filter((f) => f.truss === t.number);
  const lot = state.lots.find((l) => l.zone.startsWith(zone) && l.truss === t.number);
  $("#detail").innerHTML = `<h2>${zone}구역 ${t.number}화방 — ${esc(t.stageLabel)}</h2>
    <div>개화 ${t.flowered} (${t.daysAfter}일 전) · 익음 ${Math.round(t.progress * 100)}%${t.expect ? ` · 예상 수확 ${t.expect}` : ""}</div>
    ${t.gapDays ? `<div class="amber">기록 없는 날 ${t.gapDays}일 (익음은 기준 속도로 채운 추정)</div>` : ""}
    ${risks.map((f) => `<div class="red">${esc(f.label)} — ${esc(f.reason)}</div>`).join("")}
    <div class="row">열매 수 <input id="fruit" type="number" min="0" style="width:70px" value="${t.fruit ?? ""}"><button class="plain" id="saveFruit">저장</button>
      ${risks.some((f) => f.type === "ThinningDue") ? `<button class="plain" data-done="Thin">적과 마침</button>` : ""}
      ${risks.some((f) => f.type === "LeafRemovalDue") ? `<button class="plain" data-done="RemoveLeaves">아래잎 제거 마침</button>` : ""}</div>
    ${harvestable ? `<div class="row">수확 <select id="grade">${state.grades.map((g) => `<option value="${g.id}" ${g.id === "G_light_red" ? "selected" : ""}>${esc(g.label)}</option>`).join("")}</select><button id="pick">이 색으로 땄다</button></div>` : ""}
    ${lot ? `<div class="box">출하처 <b>${esc(lot.market)}</b> (${esc(lot.ripeness)})<div class="sub">자라는 동안: 고온 ${lot.hotDays}일 · 밤 저온 ${lot.coldNights}일 · 배액 EC 높음 ${lot.highECDays}일</div></div>` : ""}
    <div class="row">증상 발견: ${state.symptoms.map((s) => `<button class="plain" data-symptom="${s.id}">${esc(s.label.split("(")[0])}</button>`).join("")}</div>
    ${diagnoses.map((d) => `<div class="box"><b>${esc(d.symptom)}</b><div class="sub">${esc(d.later)}</div>
      ${d.checks.map((c) => `<div class="item ${c.status === "기록에서 확인" ? "risk" : ""}"><b>${esc(c.cause)}</b><span class="${c.status === "기록에서 확인" ? "red" : "sub"}">${esc(c.status)}</span>
        <div class="sub">${esc(c.period)} (${esc(c.dates)}) — ${esc(c.detail)}</div>${basis(c.basis)}</div>`).join("")}</div>`).join("")}
    <details id="triples"><summary>이 화방의 트리플 (온톨로지에 저장된 모양)</summary><pre></pre></details>`;
  $("#triples").addEventListener("toggle", async (e) => {
    if (e.target.open) e.target.querySelector("pre").textContent = (await get(`/api/explain?zone=${zone}&truss=${t.number}`)).triples.join("\n");
  });
}

/* ── 시나리오 ── */
let scenarios = [];
async function loadScenarios() {
  scenarios = await get("/api/scenarios");
  const groups = [...new Set(scenarios.map((s) => s.group))];
  $("#scenList").innerHTML = groups.map((g) => `<h2>${esc(g)}</h2><div class="cards">${scenarios.filter((s) => s.group === g).map((s) =>
    `<button class="card" data-scen="${s.id}"><b>${s.id} ${esc(s.title)}</b><span class="sub">${esc(s.story)}</span></button>`).join("")}</div>`).join("");
}

async function runScenario(id) {
  const s = scenarios.find((x) => x.id === id);
  const r = await post("/api/scenario", { id });
  if (r.error) return alert(r.error);
  state = r.state;
  history30 = await get("/api/history");
  const set = s.steps.find((x) => x.do === "set" || x.do === "report" || x.do === "harvest");
  zone = set?.zone || Object.keys(s.steps.find((x) => x.zones)?.zones || {})[0] || s.expect.find((c) => c.zone)?.zone || "A";
  picked = s.steps.find((x) => x.truss)?.truss ?? s.expect.find((c) => c.truss)?.truss ?? null;
  showDone = state.zones[zone].trusses.some((t) => t.number === picked && t.stage === "Harvested");
  render();
  const all = r.results.every((x) => x.ok);
  $("#scenResult").innerHTML = `<div class="card"><h2>${s.id} ${esc(s.title)} — <span class="${all ? "ok" : "ng"}">${all ? "기대대로" : "기대와 다름"}</span></h2>
    <div>${esc(s.story)}</div>
    <ul>${r.results.map((x) => `<li class="${x.ok ? "ok" : "ng"}">${x.ok ? "✓" : "✗"} ${esc(x.text)}</li>`).join("")}</ul>
    <div><b>왜</b> ${esc(s.why)}</div><div class="sub">관련 개념: ${esc(s.concept)}</div>
    <div class="row"><button data-tab="home">종합 화면</button><button data-tab="control" class="plain">장치</button><button data-tab="crop" class="plain">화방</button></div></div>`;
  $("#banner").hidden = false;
  $("#banner").innerHTML = `<b>${s.id} ${esc(s.title)}</b> 상태를 보고 있습니다. <span class="sub">${esc(s.why)}</span>`;
  window.scrollTo(0, 0);
}

/* ── 근거·검증 ── */
async function loadEvidence() {
  const rows = await get("/api/evidence");
  const groups = [...new Set(rows.map((r) => r.group))];
  $("#evidence").innerHTML = groups.map((g) => `<h2>${esc(g)}</h2><table><tr><th style="width:36%">항목</th><th style="width:20%">값</th><th>근거</th></tr>${rows.filter((r) => r.group === g).map((r) =>
    `<tr><td>${esc(r.item)}</td><td>${esc(r.value)}</td><td>${sourceRows(r.basis)}${r.why ? `<div class="sub">정한 이유: ${esc(r.why)}</div>` : ""}</td></tr>`).join("")}</table>`).join("");
}

function markdown(text) {   // 결과 파일에 쓰는 제목·표·문단만 처리
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>");
  return text.split(/\n{2,}/).map((block) => {
    if (block.startsWith("# ")) return `<h2>${inline(block.slice(2))}</h2>`;
    if (block.startsWith("|")) {
      const rows = block.trim().split("\n").filter((l) => !/^\|[-|]+\|$/.test(l)).map((l) => l.slice(1, -1).split("|"));
      return `<table>${rows.map((r, i) => `<tr>${r.map((c) => (i ? `<td>${inline(c.trim())}</td>` : `<th>${inline(c.trim())}</th>`)).join("")}</tr>`).join("")}</table>`;
    }
    return `<p style="margin:6px 0">${inline(block).replace(/\n/g, "<br>")}</p>`;
  }).join("");
}

async function loadProof() {
  const report = await get("/api/report");
  $("#compare").innerHTML = markdown(report.compare || "아직 없습니다. python 검사/evaluate.py");
  $("#verify").innerHTML = markdown(report.verify || "아직 없습니다. python 검사/validate.py");
  const queries = await get("/api/queries");
  $("#cq").innerHTML = queries.map((q) => `<div class="box"><b>${esc(q.title)}</b>
    <details><summary>결과 ${q.rows.length}줄</summary><table><tr>${q.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>${q.rows.slice(0, 30).map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("")}</table></details>
    <details><summary>SPARQL</summary><pre>${esc(q.sparql)}</pre></details></div>`).join("");
}

/* ── 이벤트 ── */
function showTab(name) {
  tab = name;
  document.querySelectorAll("main").forEach((m) => (m.hidden = m.id !== name));
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  $("#zones").style.visibility = ["chat", "scen", "basis", "proof"].includes(name) ? "hidden" : "";   // 구역과 상관없는 화면
  history.replaceState(null, "", name === "home" ? "/" : "#" + name);
  if (name === "basis") loadEvidence();
  if (name === "proof") loadProof();
  if (name === "chat") $("#q").focus();
  if (name === "crop" && picked === null) { picked = state.zones[zone].trusses.find((x) => x.stage !== "Harvested")?.number ?? null; render(); }
  window.scrollTo(0, 0);
}

/* 그림 위에 마우스를 올리면 값 보기 */
const tip = $("#tip");
document.addEventListener("mousemove", (e) => {
  const hit = e.target.closest?.(".hit"), named = e.target.closest?.("[data-tip]");
  document.querySelectorAll(".cross").forEach((c) => c.setAttribute("d", ""));
  if (!hit && !named) return (tip.hidden = true);
  if (named) tip.innerHTML = named.dataset.tip;
  else {
    const svg = hit.ownerSVGElement, box = hit.getBoundingClientRect(), first = +hit.closest(".trend").dataset.first;
    const day = first + Math.round(((e.clientX - box.left) / box.width) * 29), r = (history30[zone] || []).find((x) => x.day === day);
    const [, unit, series] = TRENDS.find((x) => x[0] === hit.dataset.title);
    const at = +hit.getAttribute("x") + ((day - first) / 29) * +hit.getAttribute("width");
    svg.querySelector(".cross").setAttribute("d", `M${at} 12 V${+hit.getAttribute("height") - 24}`);
    tip.innerHTML = r ? `<b>${r.date}</b><br>` + series.map(([k, name, c]) => `<i style="background:${c}"></i>${name} ${n1(r[k])}${unit}`).join("<br>") : `<b>${dateOf(day)}</b><br>기록 없음`;
  }
  tip.hidden = false;
  tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
  tip.style.top = Math.min(e.clientY + 14, innerHeight - tip.offsetHeight - 8) + "px";
});

document.addEventListener("click", async (e) => {
  const el = e.target.closest("button, svg [data-truss]");
  if (!el) return;
  const d = el.dataset;
  if (d.part) { part = d.part; return render(); }
  if (d.mode) return apply({ do: "mode", device: d.device, mode: d.mode });
  if (d.switch) return apply({ do: "switch", device: d.device, on: d.switch === "1" });
  if (d.tab) return showTab(d.tab);
  if (d.zone) { zone = d.zone; picked = null; return render(); }
  if (d.truss) { picked = tab === "crop" && picked === +d.truss ? null : +d.truss; if (tab !== "crop") showTab("crop"); return render(); }
  if (d.days) return apply({ do: "next", days: +d.days });
  if (d.symptom) return apply({ do: "report", zone, truss: picked, symptom: d.symptom });
  if (d.done) return apply({ do: "done", action: d.done, zone, truss: d.done === "Top" ? null : picked });
  if (d.scen) return runScenario(d.scen);
  if (el.id === "toggleDone") { showDone = !showDone; return render(); }
  if (el.id === "flower") return apply({ do: "flower", zone });
  if (el.id === "saveFruit" && $("#fruit").value !== "") return apply({ do: "fruit", zone, truss: picked, count: +$("#fruit").value });
  if (el.id === "pick") return apply({ do: "harvest", zone, truss: picked, grade: $("#grade").value });
  if (el.id === "reset") {
    state = await post("/api/reset");
    picked = null; $("#banner").hidden = true; $("#answer").innerHTML = ""; turns.length = 0; history30 = await get("/api/history"); $("#scenResult").innerHTML = "";
    return render();
  }
  if (el.id === "reason") {
    $("#reasonOut").textContent = "추론 중…";
    const r = await get("/api/reason");
    $("#reasonOut").innerHTML = `<p style="margin:8px 0">적은 트리플 ${r.asserted}개 → 추론 후 ${r.total}개 · 모순 <b class="${r.errors.length ? "ng" : "ok"}">${r.errors.length}건</b></p>
      <table><tr><th>대상</th><th>관계</th><th>값</th></tr>${r.facts.map((f) => `<tr>${f.map((v) => `<td>${esc(v === "a" ? "분류됨" : v)}</td>`).join("")}</tr>`).join("")}</table>
      ${r.errors.map((x) => `<div class="ng">${esc(x)}</div>`).join("")}`;
  }
});

$("#sensors").addEventListener("submit", (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  if ([...SENSORS.map(([k]) => k), "radiation"].some((k) => f.get(k).trim() === "")) return alert("빈 칸이 있습니다. 값을 모르면 '센서 연결됨'을 끄세요.");
  const values = Object.fromEntries(SENSORS.map(([k]) => [k, +f.get(k)]));
  values.online = f.get("online") === "on";
  apply({ do: "set", zones: { [zone]: values }, radiation: +f.get("radiation") });
});

const wordAnswer = (r) => `${esc(r.title)}${r.lines.map((l) => `<div>${esc(l)}</div>`).join("")}
  <div class="sub">언어 모델이 꺼져 있어 낱말 규칙으로 답했습니다.</div>`;

function modelAnswer(r) {
  const added = new Set(r.added?.length ? r.sentences.slice(0, r.added.length).map((s) => s.text) : []);
  const sources = [...new Set(r.sentences.flatMap((s) => s.basis))].filter((s) => s !== "설계가정");
  const list = (title, rows) => (rows.length ? `<div class="say">${title}${rows.map((x) => `<div class="sub">${x}</div>`).join("")}</div>` : "");
  const of = (status) => r.sentences.filter((s) => s.status === status && !added.has(s.text)).map((s) => esc(s.text));
  return `${esc(r.talk).replace(/\n+/g, "<br>")}<details><summary>근거 보기</summary>
    ${list("온톨로지와 맞는 말", of("맞음"))}
    ${list("온톨로지와 달라서 고친 말", r.fixes.map((f) => `<s>${esc(f.said)}</s><br>→ ${esc(f.truth.join(" "))}`))}
    ${list("온톨로지에서 보탠 말", [...added].map(esc))}
    ${list("온톨로지에 없는 말 (LLM의 일반 지식)", of("없음"))}
    ${list("출처", sources.map(esc))}</details>`;
}

const turns = [];
$("#askForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("#q").value.trim(), chat = $("#answer"), button = $("#askForm button");
  if (!q || button.disabled) return;
  $("#q").value = "";
  chat.insertAdjacentHTML("beforeend", `<div class="me">${esc(q)}</div><div class="bot sub">잠시만요…</div>`);
  const box = chat.lastElementChild;
  chat.scrollTop = chat.scrollHeight;
  button.disabled = true;
  const r = await post("/api/ask", { q, history: turns.slice(-3) }).catch(() => ({ error: "서버에 연결하지 못했습니다." }));
  button.disabled = false;
  box.classList.remove("sub");
  if (r.error) box.textContent = r.error;
  else box.innerHTML = r.off ? wordAnswer(r) : modelAnswer(r);
  if (r.talk) turns.push({ q, a: r.talk });
  chat.scrollTop = box.offsetTop - chat.offsetTop - 50;
  $("#q").focus();
});

(async () => {
  [state, history30] = await Promise.all([get("/api/state"), get("/api/history")]);
  render();
  if (location.hash && document.querySelector(`nav [data-tab="${CSS.escape(location.hash.slice(1))}"]`)) showTab(location.hash.slice(1));
  loadScenarios();
})();

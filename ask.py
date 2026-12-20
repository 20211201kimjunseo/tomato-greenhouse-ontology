"""질문 → 정해진 유형 → 그래프 조회. 언어 모델이 아니라 낱말 규칙이다.
모르는 질문에는 답을 지어내지 않고 물을 수 있는 예를 보여 준다."""
import re

from engine import TOM, date_text

EXAMPLES = ["A구역 뭐가 위험해?", "오늘 뭐 해야 해?", "A구역 10화방 왜 그래?", "B구역 언제 수확해?",
            "지금 몇 도로 해야 해?", "역병 기준이 뭐야?", "문헌 없이 정한 게 뭐야?"]


def parse(q):
    zone = re.search(r"([ABab])\s*(?:구역|동|\d)", q) or re.search(r"\b([ABab])\b", q)
    truss = re.search(r"(\d+)\s*화방", q) or re.search(r"\b[ABab]\s*(\d+)", q)
    return (zone.group(1).upper() if zone else None), (int(truss.group(1)) if truss else None)


def has(q, *words):
    return any(w in q for w in words)


def answer(engine, question):
    q = question.strip()
    zone, truss = parse(q)
    s = engine.snapshot()
    zones = [zone] if zone in s["zones"] else list(s["zones"])
    lines = []

    if has(q, "가정", "문헌 없", "확인 필요"):
        _, rows = engine.select((engine_dir() / "queries" / "cq10_assumptions.rq").read_text(encoding="utf-8"))
        lines = [f"{item}{' = ' + value if value else ''}" for item, value in rows]
        return out("문헌에서 확인하지 못해 설계에서 정한 것", lines, "CQ10")

    if has(q, "근거", "기준", "출처"):
        stop = {"기준", "근거", "출처", "뭐야", "알려", "알려줘", "어디", "어떻게", "뭐", "값"}
        words = [w.rstrip("은는이가의을를") for w in re.findall(r"[가-힣A-Za-z₂]{2,}", q)]
        words = [w for w in words if len(w) >= 2 and w not in stop]
        rows = [r for r in engine.evidence() if any(w in r["item"] for w in words)]
        lines = [f"{r['item']}: {r['value']}  — " + ", ".join(f"{b['label']} [{b['level']}]" for b in r["basis"]) for r in rows[:8]]
        return out("기준과 근거", lines or ["그 낱말이 들어간 기준이 없습니다. 근거 탭에서 전체를 볼 수 있습니다."], "근거표")

    if zone is None and truss is None and re.search(r"뭐야|뭔데|뭐예요|뭐지|무엇|뜻", q):
        _, rows = engine.select('SELECT ?l ?c WHERE { ?x rdfs:label ?l ; rdfs:comment ?c . FILTER(lang(?l) = "ko") }')
        hits = sorted((r for r in rows if r[0] in q), key=lambda r: -len(r[0]))
        if hits:
            return out(hits[0][0], [hits[0][1]], "온톨로지 설명")

    if truss is not None:
        zone = zone or "A"
        t = next((t for t in s["zones"][zone]["trusses"] if t["number"] == truss), None)
        if t is None:
            return out(f"{zone}구역 {truss}화방", ["기록에 없는 화방입니다."], "CQ03")
        if has(q, "왜", "원인", "때문"):
            found = [d for d in s["diagnoses"] if d["zone"] == zone and d["truss"] == truss]
            if not found:
                return out(f"{zone}구역 {truss}화방", ["어떤 증상인지 먼저 기록해 주세요 (화방을 눌러 증상 선택)."], "CQ06")
            for d in found:
                lines.append(f"{d['symptom']} — {d['later']}")
                lines += [f"· [{c['status']}] {c['cause']}: {c['detail']} ({c['dates']})" for c in d["checks"]]
            return out(f"{zone}구역 {truss}화방 원인 후보", lines, "CQ06")
        lines = [f"{t['stageLabel']}, 개화 {t['flowered']} ({t['daysAfter']}일 전)",
                 f"열매 {t['fruit']}개" if t["fruit"] is not None else "열매 수 미입력"]
        if t["expect"]:
            lines.append(f"예상 수확 {t['expect']}")
        if t["harvested"]:
            lines.append(f"{t['harvested']} 수확함")
        lines += [f"주의: {x}" for x in t["risks"] + t["work"]]
        return out(f"{zone}구역 {truss}화방", lines, "CQ03")

    if has(q, "수확", "언제", "딸"):
        for z in zones:
            for t in s["zones"][z]["trusses"]:
                if t["stage"] == "Harvestable":
                    lines.append(f"{z}구역 {t['number']}화방: 지금 수확할 때 (색 확인)")
                elif t["expect"]:
                    lines.append(f"{z}구역 {t['number']}화방: {t['expect']}")
        return out("예상 수확일", lines, "CQ04")

    if has(q, "몇 도", "온도", "기온", "목표"):
        for z in zones:
            t = s["zones"][z]["target"]
            if t is None:
                lines.append(f"{z}구역: 달린 화방이 없어 목표를 정하지 않았습니다.")
                continue
            span = f"{t['min']:g}℃" if t["min"] == t["max"] else f"{t['min']:g}~{t['max']:g}℃"
            lines.append(f"{z}구역 낮 목표 {span} (±1) — {t['reason']}. 지금 {s['zones'][z]['inputs']['dayTemp']:g}℃")
        return out("낮 목표 기온", lines, "CQ02")

    if has(q, "할 일", "해야", "작업", "뭐 하", "뭐해"):
        for z in zones:
            for a in s["zones"][z]["actions"]:
                held = " (보류: " + a["why"] + ")" if a["held"] else ""
                lines.append(f"{z}구역 {a['label']}: {', '.join(a['because'])}{held}")
        return out("지금 할 일 (급한 순)", lines or ["지금 할 일이 없습니다."], "CQ05")

    if has(q, "위험", "문제", "괜찮", "상태", "어때", "이상"):
        for z in zones:
            d = s["zones"][z]
            lines.append(f"{z}구역: {d['stateLabel']}")
            lines += [f"· {f['label']}{' (' + str(f['truss']) + '화방)' if f['truss'] else ''} — {f['reason']}"
                      for f in d["findings"] if f["group"] != "work"]
            if not [f for f in d["findings"] if f["group"] != "work"]:
                lines.append("· 위험하거나 벗어난 것은 없습니다.")
        return out("지금 상태", lines, "CQ01")

    if has(q, "로트", "출하", "어디로", "판매"):
        lines = [f"{l['zone']} {l['truss']}화방 {l['date']} {l['ripeness']} → {l['market']}" for l in s["lots"][:8]]
        return out("수확 로트", lines, "CQ07")

    return out("이해하지 못한 질문입니다", ["이렇게 물어볼 수 있습니다:"] + EXAMPLES, "")


def engine_dir():
    from engine import BASE
    return BASE


def out(title, lines, source):
    return {"title": title, "lines": lines or ["해당하는 것이 없습니다."], "source": source}

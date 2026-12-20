"""LLM이 답을 쓰고, 온톨로지가 그 답을 검사한다.

 1 쓰기    LLM이 아는 대로 답한다. 우리 온실의 기록과 판단은 온톨로지(추론 결과)에서 읽어 준다.
           일반 기준(적온, 병이 생기는 습도 등)은 알려 주지 않는다
 2 옮기기  답에서 온톨로지로 확인할 수 있는 말을 (무엇, 값)으로 뽑는다
 3 검사    코드가 온톨로지와 비교한다: 맞음 / 틀림 / 온톨로지에 없음
           물어본 것인데 답에 빠졌고 온톨로지에는 있는 사실도 함께 찾는다
 4 고치기  틀린 문장 하나만 올바른 사실을 주고 다시 쓰게 한 뒤 또 검사한다. 맞는 문장은 건드리지 않는다.
           그래도 틀리면 그 문장을 온톨로지의 문장으로 바꾼다
온톨로지에 없는 내용은 막지 않는다. 없다는 것이 틀렸다는 뜻은 아니기 때문이다(열린 세계 가정).

모델은 내 컴퓨터의 Ollama(127.0.0.1)에서만 돈다. 인터넷으로 보내는 것은 없다.
"""
import contextlib
import json
import re
import urllib.error
import urllib.request

from ask import parse
from engine import TOM, date_text

# 원본 정밀도(16비트) 그대로 쓴다. 4비트·8비트로 줄인 판은 쓰지 않는다
MODEL = "gemma4:26b-a4b-it-bf16"
URL = "http://127.0.0.1:11434"
CONTEXT = 16384     # 한 번에 읽는 글의 길이. 가장 긴 입력이 이 안에 들어간다
ROUNDS = 2          # 고치고 다시 검사하는 횟수


# ── 모델 호출 ───────────────────────────────────────
def call(path, body=None, timeout=300):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(URL + path, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as r:
        return json.loads(r.read())


def ready():
    try:
        return any(m["name"] == MODEL for m in call("/api/tags", timeout=1.5)["models"])
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        return False


def chat(system, user, schema=None, history=()):
    """temperature 0: 같은 질문에 같은 답이 나오게 한다. think False: 속으로 길게 생각하는 단계를 끈다(기다리는 시간 때문)."""
    messages = [{"role": "system", "content": system}]
    for h in history:
        messages += [{"role": "user", "content": h["q"]}, {"role": "assistant", "content": h["a"]}]
    body = {"model": MODEL, "stream": False, "keep_alive": "60m", "think": False,
            "messages": messages + [{"role": "user", "content": user}],
            "options": {"temperature": 0, "seed": 1, "num_ctx": CONTEXT, "num_predict": 900}}
    if schema:
        body["format"] = schema
    text = call("/api/chat", body)["message"]["content"].strip()
    if not schema:
        return text
    try:
        return json.loads(text)
    except ValueError:      # 길이 제한에서 잘린 경우
        return {}


# ── 온톨로지 → 사실 목록 ────────────────────────────
def clean(label):
    return label.split("(")[0].strip()


def tidy(text):
    """31.0 → 31, 기온(℃) 31 → 기온 31"""
    return re.sub(r"(\d)\.0(?!\d)", r"\1", text).replace("(℃) ", " ")


def josa(word, closed, open_):
    """받침이 있으면 앞의 조사, 없으면 뒤의 조사를 붙인다"""
    c = word[-1]
    return word + (closed if ((ord(c) - 0xAC00) % 28 > 0 if "가" <= c <= "힣" else c in "013678LMNlmn") else open_)


def fact(subject, relation, obj, say, basis=(), topic=""):
    return {"s": subject, "r": relation, "o": str(obj), "say": tidy(say), "topic": topic,
            "basis": sorted({"설계가정" if b["level"] == "설계가정" else b["label"] for b in basis if b["level"] != "문헌 적용"})}     # 문헌 적용은 함께 붙은 문헌을 보인다


SENSOR_NAMES = {"dayTemp": ("낮 기온", "℃"), "nightTemp": ("밤 기온", "℃"), "dayRH": ("낮 습도", "%"), "nightRH": ("밤 습도", "%"),
                "humidHours": ("습한 시간", "시간"), "co2": ("CO₂", "ppm"), "feedEC": ("급액 EC", ""), "drainEC": ("배액 EC", ""),
                "drainPH": ("배액 pH", ""), "drainRate": ("배액률", "%")}


RECORD_NAMES = {"dayTemp": ("낮 기온", "℃"), "nightTemp": ("밤 기온", "℃"), "dayRH": ("낮 습도", "%"), "nightRH": ("밤 습도", "%"),
                "radiation": ("최고 일사", "W/m²"), "drainEC": ("배액 EC", ""), "drainRate": ("배액률", "%")}


def unit_of(name):
    for words, u in (("일사", "W/m²"), ("일수|시점", "일"), ("시간", "시간"), ("열매 수", "개"), ("CO₂", "ppm"), ("습도|배액률", "%"), ("pH|EC", ""), ("기온|온도|적온|고온|저온", "℃")):     # 일사는 이름에 CO₂가 들어가도 W/m²
        if re.search(words, name):
            return u
    return ""


def diagnosis_facts(d):
    subject = f"{d['zone']}구역 {d['truss']}화방 {clean(d['symptom'])}"
    out, confirmed = [], False
    for c in d["checks"]:
        relation = {"기록에서 확인": "원인", "기록에 없음": "원인 아님", "확인 불가": "원인 확인 불가"}[c["status"]]
        confirmed |= relation == "원인"
        say = {"원인": f"{subject}의 원인 후보로 '{c['cause']}'이 기록에서 확인됩니다: {c['detail']}.",
               "원인 아님": f"'{c['cause']}'은 기록에 없어 원인으로 보지 않습니다 ({c['dates']}).",
               "원인 확인 불가": f"'{c['cause']}'은 확인할 기록이 없어 알 수 없습니다."}[relation]
        out.append(fact(subject, relation, c["cause"], say, c["basis"], "장해 원인"))
    if not confirmed:
        out.insert(0, fact(subject, "원인", "없음", f"{subject}: 그 시기의 기록에서 원인을 찾지 못했습니다.", (), "장해 원인"))
    return out


def all_facts(engine):
    """지금 그래프에서 읽은 사실 전부. 검사할 때 정답지로 쓴다."""
    s = engine.snapshot()
    out = []
    names = {c: [r[0] for r in engine.select(f"SELECT ?l WHERE {{ ?x a tom:{c} ; rdfs:label ?l }}")[1]] for c in ("ZoneState", "TrussStage")}
    for z, d in s["zones"].items():
        zone = f"{z}구역"
        risks = [f for f in d["findings"] if f["group"] in ("risk", "deviation", "fault")]
        out.append(fact(zone, "판정", d["stateLabel"], f"{zone}의 지금 판정은 '{d['stateLabel']}'입니다.", (), "상태와 위험") | {"names": names["ZoneState"]})
        for f in risks:
            subject = f"{zone} {f['truss']}화방" if f["truss"] else zone
            later = f" 증상은 {f['later']}에 보입니다." if f["later"] and "없음" not in f["later"] and "에서" not in f["later"] else \
                    f" ({f['later']})" if f["later"] else ""
            out.append(fact(subject, "위험", f["label"], f"{subject}: {f['label']} ({f['reason']}).{later}", f["basis"], "상태와 위험") | {"why": tidy(f["reason"])})
        if not [f for f in risks if not f["truss"]] and not risks:
            out.append(fact(zone, "위험", "없음", f"{zone}에 위험하거나 벗어난 것은 없습니다.", (), "상태와 위험"))
        for a in d["actions"]:
            held = f" 다만 지금은 보류합니다({a['why']})." if a["held"] else ""
            where = f" ({', '.join(map(str, a['trusses']))}화방)" if a["trusses"] else ""
            out.append(fact(zone, "할 일", a["label"], f"{zone} 할 일: {a['label']} — {', '.join(a['because'])}{where}.{held}", (), "할 일") | {"why": ", ".join(a["because"]), "held": a["why"] if a["held"] else ""})
        if not d["actions"]:
            out.append(fact(zone, "할 일", "없음", f"{zone}은 지금 할 일이 없습니다.", (), "할 일"))
        if d["target"]:
            t = d["target"]
            span = f"{t['min']:g}" if t["min"] == t["max"] else f"{t['min']:g}~{t['max']:g}"
            out.append(fact(zone, "낮 목표 기온", span, f"{zone}의 낮 목표 기온은 {span}℃(±1)입니다. 이유: {t['reason']}.", t["basis"], "목표 기온"))
            n = d["night"]
            out.append(fact(zone, "밤 목표 기온", f"{n['min']:g}~{n['max']:g}", f"{zone}의 밤 목표 기온은 {n['min']:g}~{n['max']:g}℃(±1)입니다.", n["basis"], "목표 기온"))
        for v in d["devices"]:
            subject = f"{zone} {v['label']}"
            if v["commands"]:
                now = "작동: " + ", ".join(c["when"] for c in v["commands"])
                say = josa(subject, "은", "는") + " " + ", ".join(f"{c['when']}에 자동으로 움직입니다(이유: {', '.join(c['because'])})" for c in v["commands"]) + "."
            elif v["auto"]:
                now, say = "멈춤", josa(subject, "은", "는") + " 자동 운전 중이고 지금은 움직일 이유가 없어 멈춰 있습니다."
            else:
                now, say = "켜짐" if v["on"] else "꺼짐", josa(subject, "은", "는") + f" 수동이고 사람이 {'켜' if v['on'] else '꺼'} 두었습니다."
            out.append(fact(subject, "작동", now, say, (), "장치"))
            for x in v["settings"]:
                side = "밑돌면" if v["kind"] in ("Heater", "CO2Supplier") else "넘으면"
                out.append(fact(subject, f"{x['when']} 설정값", f"{x['value']:g}", f"{josa(subject, '은', '는')} {x['when']}에 {x['value']:g}{x['unit']}를 {side} 움직이도록 설정되어 있습니다.", (), "장치"))
        for key, (name, unit) in SENSOR_NAMES.items():
            if d["inputs"]["online"]:
                v = f"{d['inputs'][key]:g}"
                out.append(fact(f"{zone} {name}", "지금 값", v, f"{zone}의 지금 {name}: {v}{unit}.", (), "센서"))
        for t in d["trusses"]:
            subject = f"{zone} {t['number']}화방"
            out.append(fact(subject, "단계", t["stageLabel"], f"{subject}은 '{t['stageLabel']}' 단계입니다 (개화 {t['flowered']}, {t['daysAfter']}일 전).", (), "화방 단계") | {"names": names["TrussStage"]})
            out.append(fact(subject, "개화일", t["flowered"], f"{subject}은 {t['flowered']}에 피었습니다.", (), "화방 정보"))
            if t["fruit"] is not None:
                out.append(fact(subject, "열매 수", t["fruit"], f"{subject}의 열매는 {t['fruit']}개입니다.", (), "화방 정보"))
            if t["expect"]:
                out.append(fact(subject, "예상 수확일", t["expect"], f"{subject}은 {t['expect']}에 수확할 것으로 예상합니다.", (), "수확 시기"))
            if t["stage"] == "Harvestable":
                out.append(fact(subject, "예상 수확일", "지금", f"{subject}은 지금 수확할 때입니다(색을 보고 확정).", (), "수확 시기"))
            if t["harvested"]:
                out.append(fact(subject, "수확일", t["harvested"], f"{subject}은 {t['harvested']}에 수확했습니다.", (), "수확 시기"))
            if not t["risks"]:
                out.append(fact(subject, "위험", "없음", f"{subject}에 걸린 위험은 없습니다.", (), "화방 위험"))
    for d in s["diagnoses"]:
        out += diagnosis_facts(d)
    for e in engine.evidence():
        if e["group"] == "원인 규칙":
            symptom, cause = e["item"].split(" ← ")
            say = f"{symptom.strip()}의 원인 후보로 '{cause}'{josa(cause, '이', '가')[-1]} 있습니다."
            if e["value"]:
                number, side = e["value"].split()
                say = f"{clean(e['period'])}에 {josa(clean(e['prop']), '이', '가')} {number}{unit_of(e['prop'])} {josa(side, '이면', '면')} {symptom.strip()}의 원인이 될 수 있습니다({cause.split('(')[0]})."
            out.append(fact(symptom.strip(), "원인 후보", cause, say, e["basis"], "원인 지식") | {"limit": e["value"], "unit": unit_of(e["prop"]) if e["value"] else ""})
        elif e["group"] == "장해":
            out.append(fact(clean(e["item"]), "나타나는 때", e["value"], f"{clean(e['item'])} 증상이 보이는 때: {e['value']}.", e["basis"], "원인 지식"))
        elif e["item"].startswith("완숙 일수 공식"):      # 계수는 말로 쓸 일이 없다. 아래에서 기온별 일수로 풀어 준다
            continue
        elif e["value"]:
            out.append(fact(e["item"], "기준", e["value"], f"{e['item']} 기준은 {e['value']}{unit_of(e['item'])}입니다.", e["basis"], "기준값") | {"alt": e["alt"]})
    sq, li, co = (float(engine.g.value(TOM[n], TOM.hasLimitValue)) for n in ("RipenSquare", "RipenLinear", "RipenConstant"))
    for m, season in ((16, "추운 철"), (18, "서늘한 철"), (20, "따뜻한 철"), (23, "더운 철")):
        days = round(sq * m * m + li * m + co)
        out.append(fact(f"평균 {m}℃일 때 완숙까지 일수", "기준", days, f"하루 평균 기온이 {m}℃면 꽃이 피고 완숙까지 약 {days}일 걸립니다.", engine.sources([TOM.RipenConstant]), "기준값")
                   | {"alt": f"{season}(평균 {m}℃)에 꽃 피고 익기까지 걸리는 날"})
    kinds = {}
    alt = engine.select("SELECT ?c ?a WHERE { ?c <http://www.w3.org/2004/02/skos/core#altLabel> ?a }")[1]
    for c, l in engine.select("SELECT ?c ?l WHERE { ?c a <http://www.w3.org/2002/07/owl#Class> ; rdfs:label ?l . FILTER(lang(?l) = 'ko') }")[1]:
        kinds[str(c)] = [str(l)] + [str(x) for y, x in alt if str(y) == str(c)]
    names = ["·".join(kinds[k]) for k in ("RipenessGrade", "TrussStage", "Symptom", "Action", "Device", "DiseaseRisk", "Market", "Period")]     # 종류를 가리키는 이름들
    for kind in ("RipenessGrade", "TrussStage", "Symptom", "Action"):        # 무엇인지, 다음은 무엇인지
        rows = engine.select(f"SELECT ?l ?o ?d WHERE {{ ?x a tom:{kind} ; rdfs:label ?l . OPTIONAL {{ ?x tom:hasOrder ?o }} OPTIONAL {{ ?x tom:hasColorDescription ?d }} }} ORDER BY ?o")[1]
        label = kinds[kind][0]
        for i, (l, order, color) in enumerate(rows):
            say = f"{josa(clean(l), '은', '는')} {label}의 하나" + (f"로, 착색 {color}일 때입니다." if color and color[0].isdigit() else f"로, {color}일 때입니다." if color else "입니다.")
            out.append(fact(clean(l), "종류", label, say, (), "뜻") | {"names": names})
            if order and i + 1 < len(rows):
                after = clean(rows[i + 1][0])
                out.append(fact(clean(l), "다음 단계", after, f"{clean(l)} 다음 {label}는 {after}입니다.", (), "뜻")
                           | {"names": [clean(r[0]) for k in ("RipenessGrade", "TrussStage") for r in engine.select(f"SELECT ?l WHERE {{ ?x a tom:{k} ; rdfs:label ?l }}")[1] if clean(r[0]) != clean(l)]})
    full = {clean(l): l for (l,) in engine.select("SELECT ?l WHERE { ?x a tom:Symptom ; rdfs:label ?l }")[1]}      # 공동과 → 공동과(속 빈 열매)
    for f in out:
        if f["s"] in full:
            f["full"] = full[f["s"]]
    for grade, market in engine.select("SELECT ?g ?m WHERE { ?x a tom:RipenessGrade ; rdfs:label ?g ; tom:isShippedTo ?y . ?y rdfs:label ?m }")[1]:
        out.append(fact(grade, "출하처", market, f"{grade}에 딴 토마토는 {market}에 알맞습니다.", (), "출하처"))
    for lot in s["lots"]:
        zone = lot["zone"] if lot["zone"].endswith("구역") else lot["zone"] + "구역"
        out.append(fact(f"{zone} {lot['truss']}화방", "출하처", lot["market"], f"{zone} {lot['truss']}화방 로트({lot['ripeness']})는 {lot['market']}에 알맞습니다.", (), "출하처"))
    return out


# ── 1 쓰기 ──────────────────────────────────────────
def asked_days(question, today):
    """질문의 날짜: 11월 23일, 11/23, 어제, 그저께"""
    out = days(question)
    for word, back in (("그저께|그제", 2), ("어제", 1)):
        if re.search(word, question):
            out.add(date_text(today - back))
            break
    return out


def farm(facts, found, question="", engine=None):
    """우리 온실의 기록과 온톨로지가 내린 판단. 일반 기준은 넣지 않는다.
    질문에 날짜가 있으면 온톨로지에서 그날의 기록을 먼저 찾아 맨 위에 둔다. 긴 기록에서 날짜로 거꾸로 찾는 일은 모델이 자주 놓친다"""
    lines, trusses = ["오늘은 12월 17일."], {}
    asked = asked_days(question, engine.today) if engine else days(question)
    if asked:
        hit = [f["say"] for f in facts if f["r"] in ("개화일", "수확일", "예상 수확일") and asked & set(re.findall(r"\d+/\d+", f["o"]))]
        lines.append("질문한 날짜의 기록: " + (" ".join(hit) if hit else "그날 꽃이 피거나 수확한 화방은 없다."))
        for z in ("A", "B") if engine else ():       # 그날의 일별 측정 기록
            for r in engine.history(z, engine.today):
                if r["date"] in asked:
                    lines.append(f"{r['date']} {z}구역 일별 기록: " + ", ".join(f"{RECORD_NAMES[k][0]} {r[k]:g}{RECORD_NAMES[k][1]}" for k in RECORD_NAMES if k in r) + ".")
    for f in facts:
        if re.match(r"[AB]구역 \d+화방$", f["s"]) and f["r"] in ("단계", "개화일", "열매 수", "예상 수확일", "수확일", "출하처"):
            trusses.setdefault(f["s"], []).append(f"{f['r']} {f['o']}")
        elif re.match(r"[AB]구역", f["s"]) and f["o"] != "없음" and f["r"] not in ("원인", "원인 아님", "원인 확인 불가"):
            lines.append(f["say"])
    lines += [f"{s}: " + ", ".join(v) for s, v in trusses.items()]
    if found:
        lines.append("아래는 만약 그런 이상이 보인다면 무엇 때문인지 기록을 찾아본 것이다. 실제로 생겼다는 뜻이 아니다.")
    for d in found:
        lines.append(f"{d['zone']}구역 {d['truss']}화방에 '{d['symptom']}'이 생겼다면: " + " / ".join(
            f"{c['cause']} → {c['status']}" + (f" ({tidy(c['detail'])})" if c["status"] == "기록에서 확인" else "") for c in d["checks"]))
    return spoken("\n".join(lines))


def spoken(text):
    """11/18 → 11월 18일. 질문은 "11월 18일"로 오는데 기록이 "11/18"이면 모델이 같은 날인 줄 모른다"""
    return re.sub(r"(?<![\d.])(\d{1,2})/(\d{1,2})(?![\d.])", r"\1월 \2일", text)


def names_truss(f, sentence, asked_days):
    """문장이 그 화방을 말했고 다른 날짜를 대지 않았는가"""
    return bool(re.search(r"(?<!\d)" + re.escape(f["s"].split()[-1]), sentence)) and f["s"][0] in sentence and not days(sentence) - asked_days


def days(text):
    """글에 나온 날짜들 → {"11/18", ...}"""
    return {f"{int(m)}/{int(d)}" for m, d in re.findall(r"(\d{1,2})\s*(?:월\s*|/)(\d{1,2})\s*일?", text)}


WRITER = ("너는 토마토 온실 상담원이다. 처음 듣는 사람에게 말하듯 쉬운 해요체로 답한다. 묻는 것에 대한 결론을 먼저 말하고, 2~5문장으로 끝낸다. 목록, 표, 굵은 글씨는 쓰지 않는다.\n"
          "- 농사와 작물에 대한 일반 지식은 네가 아는 대로, 온도나 습도 같은 숫자까지 구체적으로 설명한다. 일반 지식을 두고 기록에 없다고 말하지 않는다.\n"
          "- 일반적인 것을 물으면 일반적인 답을 하고, 우리 온실 이야기는 관계있을 때 한 문장만 덧붙인다.\n"
          "- 우리 온실(A구역, B구역)에 대한 것은 [우리 온실]에 있는 것만 말한다. 거기 없는 구역, 화방, 사건은 기록에 없다고 말한다.\n"
          "- '기록에서 확인'된 원인은 날짜와 온도를 함께 말하고, '기록에 없음'인 것은 원인으로 말하지 않는다.\n"
          "- 오늘 시세, 날씨, 연락처처럼 네가 알 수 없는 것은 모른다고 말한다.\n"
          "- [우리 온실]이라는 말이나 자료를 받았다는 말은 하지 않는다.")


# ── 2 옮기기 ────────────────────────────────────────
OURS = re.compile(r"지금|현재|오늘|우리|구역|화방|온실|목표|설정|할 일|환기창|차광막|난방기|공급기|[AB]동")     # 우리 온실 이야기인지 알아보는 말
CAUSES = ("원인", "원인 아님", "원인 확인 불가")


def checkable(facts, text):
    """온톨로지로 확인할 수 있는 것: {이름: 사실들}. 우리 온실 이야기는 답에 나온 구역·화방만."""
    out = {}
    zones = set(re.findall(r"([AB])\s*(?:구역|동)", text)) or ({"A", "B"} if OURS.search(text) else set())
    numbers_said = set(re.findall(r"(\d+)\s*화방", text))
    for f in facts:
        s, r = f["s"], f["r"]
        if r in ("종류", "다음 단계") and (s not in text or not re.search("뜻|뭐야|뭔|무엇|무슨 말|다음|뒤|이후" if r == "종류" else "다음|뒤|이후", text)):
            continue        # 뜻이나 순서를 물었을 때만
        if r == "기준" and f["basis"] == ["설계가정"]:      # 근거 문헌이 없는 값으로 틀렸다고 하지 않는다
            continue
        here = re.match(r"([AB])구역(?: (\d+)화방)?", s)
        if here:
            if here[1] not in zones or (here[2] and here[2] not in numbers_said):
                continue
            name = f"{s}의 원인: {f['o']}" if r in CAUSES else f"{s} | 지금 센서 값" if r == "지금 값" else f"{s} | {r}"     # 지금 값과 목표가 헷갈리지 않게
        elif r == "기준":
            name = re.sub(r" 최[저고] 기온$", " 생기는 기온", s) + (f" ({f['alt']})" if f.get("alt") else "")
        elif r == "원인 후보":
            name = f"{f.get('full', s)}의 일반적인 원인: {f['o']}"
        elif r == "종류":
            name = f"{f.get('full', s)}의 뜻(무엇인가)"
        elif r == "다음 단계":
            name = f"{s} 다음 단계"
        else:
            name = f"{f.get('full', s)} | {r}"
        if r != "개화일" and not (r == "원인" and f["o"] == "없음"):
            out.setdefault(name, []).append(f)
    return out


def split(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def claims(question, text, keys):
    sentences = split(text)
    r = chat("답변의 문장에서, 목록에 있는 것에 대해 말한 부분을 모두 뽑아 claims에 적는다. 맞는지 틀리는지는 판단하지 않는다.\n"
             "- n: 문장 번호\n- about: 목록의 이름. 표현이 달라도 가리키는 것이 같으면 고른다. 시기(꽃 필 때/열매 클 때/색 들 때), 낮과 밤, 병 이름, 급액과 배액이 다르면 다른 것이다\n"
             "- value: 그 문장이 말한 값이나 이름을 그대로 옮긴다. 숫자는 단위까지. 원인은 하나씩 따로 뽑는다\n"
             "- denied: 그 문장이 '아니다', '없다'라고 말했으면 true\n"
             "- when: 그 말이 어느 때의 무엇에 대한 것인가. 문장이나 질문이 특정 구역·화방을 가리키면 일반이 아니다\n"
             "  지금 = 우리 온실의 지금 값·상태·목표·설정·판단과 앞으로의 예정 / 지난 일 = 우리 온실에서 이미 있었던 일(지난 날짜의 값, 이미 생긴 증상의 원인) / 일반 = 특정 구역·화방과 상관없는 일반 지식\n"
             "문장에 주어가 없으면 질문과 앞 문장에서 찾는다. 예) 역병을 묻는 질문에 '습도 80% 이상에서 잘 생겨요'라고 했으면 역병 습도를 말한 것이다.\n"
             "목록에 없는 것을 말한 문장은 뽑지 않는다. 뽑을 것이 없으면 빈 목록.\n"
             "asked에는 질문이 직접 물은 것을 목록에서 최대 3개 고른다. 목록에 없으면 빈 목록.",
             "[목록]\n" + "\n".join(keys) + f"\n\n[질문] {question}\n\n[답변]\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(sentences, 1)),
             {"type": "object", "required": ["claims", "asked"], "properties": {"asked": {"type": "array", "maxItems": 3, "items": {"enum": list(keys)}}, "claims": {"type": "array", "maxItems": 14, "items": {
                 "type": "object", "required": ["n", "about", "value", "denied", "when"], "properties": {     # 문장 → 항목 → 값을 먼저 정하고 범위를 고른다
                     "n": {"type": "integer", "minimum": 1, "maximum": len(sentences)}, "about": {"enum": list(keys)}, "value": {"type": "string", "maxLength": 40},
                     "denied": {"type": "boolean"}, "when": {"enum": ["지금", "지난 일", "일반"]}}}}}})
    return sentences, r.get("claims", []), r.get("asked", [])


def pick(question, sentence, candidates):
    """후보를 좁혀 한 번 더 고르게 한다. 처음 고를 때는 목록이 길어서, 이름이 비슷한 다른 항목을 고르는 일이 있다"""
    task = f"[문장] {sentence}\n이 문장이 말한 값은 어느 항목의 값인가?" if sentence else "이 질문이 값을 묻는 항목은 어느 것인가?"
    r = chat("질문과 문장에 나온 조건(시기, 계절, 날씨, 낮과 밤, 병이나 증상 이름, 높은 쪽인지 낮은 쪽인지)을 보고 목록에서 하나를 고른다. 맞는 것이 없으면 없음.",
             "[목록]\n" + "\n".join(candidates) + f"\n\n[질문] {question}\n{task}",
             {"type": "object", "required": ["about"], "properties": {"about": {"enum": sorted(candidates) + ["없음"]}}})
    return r.get("about", "없음")


OURS_VALUES = ("지금 값", "낮 목표 기온", "밤 목표 기온")


def same_unit(keys, u, ours=True):
    """같은 단위로 말하는 항목의 이름들: 일반 기준, 원인 지식, (ours이면) 우리 온실의 지금 값과 목표"""
    return sorted(k for k, v in keys.items() if (v[0]["r"] == "기준" and unit_of(v[0]["s"]) == u) or (v[0]["r"] == "원인 후보" and v[0].get("unit") == u)
                  or (ours and v[0]["r"] in OURS_VALUES and unit_of(k) == u))


def in_scope(relation, when):
    """뽑을 때 적은 범위(지금 / 지난 일 / 일반)가 그 사실과 맞는가. 범위가 다른 사실과는 비교하지 않는다"""
    if relation in ("지금 값", "작동"):
        return when == "지금"           # 일반 설명이나 지난 일을 지금 상태와 비교하지 않는다
    if relation.endswith("목표 기온"):
        return when != "지난 일"
    if relation in CAUSES:
        return when != "일반"           # 일반 설명을 그 화방의 지난 기록과 비교하지 않는다
    if relation == "원인 후보":
        return when == "일반"           # 우리 온실 이야기는 위험 판정과 비교하고, 일반 원인 지식과는 비교하지 않는다
    return True


ASKED_UNIT = (("퍼센트|%|프로", "%"), ("몇 도(?!색)|기온|온도", "℃"), ("며칠|몇 일", "일"), ("몇 시간", "시간"), ("ppm|탄산가스|CO₂|CO2", "ppm"), ("일사|빛|햇빛|W/", "W/m²"))


# ── 3 검사 (모델을 쓰지 않는다) ─────────────────────
def norm(text):
    return re.sub(r"[\s'\"·,()℃%]|ppm", "", str(text)).replace("CO2", "CO₂").lower()


def numbers(text):
    text = re.sub(r"CO2|(?<=\d),(?=\d{3})", "", str(text))
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}


FINE = re.compile(r"적합|양호|정상|괜찮|안정|문제\s*없|이상\s*없|안전|없")
MARKETS = ("도매시장", "대형마트", "직거래")


def compare(value, known, denied=False):
    """주장한 값 하나를 온톨로지의 사실들과 비교한다 → 맞음 / 틀림 / 없음(온톨로지로는 알 수 없음)"""
    relation, said = known[0]["r"], numbers(value)
    true = set().union(*(numbers(f["o"]) for f in known))
    if relation in CAUSES:          # 그 화방의 기록을 찾아본 결과
        return "없음" if relation == "원인 확인 불가" else "맞음" if denied == (relation == "원인 아님") else "틀림"
    if relation == "원인 후보":
        limit = numbers(known[0]["limit"])
        told = {float(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s*(?:℃|도|%|퍼센트)", value)}
        if denied:
            return "없음"
        if limit and told:
            return "맞음" if told & limit else "틀림"
        cause = norm(known[0]["o"].split("(")[0])      # 숫자 없이 원인 이름만 말했으면 이름이 같을 때만 확인됨. 다른 원인은 틀렸다고 하지 않는다(열린 세계)
        return "맞음" if cause and (cause in norm(value) or norm(value) in cause) else "없음"
    if denied and relation not in ("위험", "판정", "할 일", "기준", "작동"):
        return "없음"
    if relation == "기준":
        if not said and re.search("정해|모르|모릅|알 수 없|알려지지|기준.{0,8}없|따로 없", value):      # 기준이 있는데 없다고 말함
            return "틀림"
        if not said or not true or denied:
            return "없음"
        if len(true) == 2 and len(said) == 1:           # 범위인데 한 값만 말했으면 그 안에 있는지 본다
            return "맞음" if min(true) <= min(said) <= max(true) else "틀림"
        return "맞음" if said == true or (len(true) == 1 and true <= said) else "틀림"
    if relation == "출하처":
        named = {m for m in MARKETS if m in value.replace(" ", "")}
        return "없음" if not named else "맞음" if named <= {f["o"] for f in known} else "틀림"
    if relation == "작동":
        moving = not denied and not re.search(r"멈|꺼|닫|안\s|않", value)
        return "맞음" if moving == known[0]["o"].startswith(("작동", "켜짐")) else "틀림"
    if relation in ("지금 값", "열매 수", "예상 수확일", "수확일", "낮 목표 기온", "밤 목표 기온") or relation.endswith("설정값"):
        if any(f["o"] == "지금" for f in known):
            return "맞음" if not said or re.search("지금|오늘", value) else "틀림"
        return "없음" if not said else "맞음" if said <= true or (len(true) == 2 and len(said) == 1 and relation.endswith("목표 기온") and min(true) <= min(said) <= max(true)) else "틀림"
    if relation in ("판정", "위험") and (denied or FINE.search(value)):
        return "맞음" if any(f["o"] in ("적정", "없음") for f in known) else "틀림"
    v = norm(value)
    if relation in ("종류", "다음 단계"):       # 다른 종류·단계의 이름을 댔을 때만 틀림
        named = [n.split("·")[0] for n in known[0]["names"] if any(len(norm(p)) >= 1 and norm(p) in v for p in n.split("·"))]
        return "없음" if not named else "맞음" if known[0]["o"] in named else "틀림"
    if relation in ("판정", "단계"):        # 온톨로지에 있는 다른 이름을 말했을 때만 틀림. 풀어서 말한 것은 틀렸다고 하지 않는다
        named = [n for n in known[0]["names"] if any(norm(part) in v for part in n.split("·"))]
        return "없음" if not named else "맞음" if known[0]["o"] in named else "틀림"
    if relation == "위험" and all(f["o"] == "없음" for f in known):      # 위험이 없다고 판정했는데 있다고 말함
        return "틀림" if re.search("위험|주의|나쁘|나쁜", value) else "없음"
    same = any(len(v) >= 2 and (v in norm(f["o"]) or norm(f["o"].split("(")[0]) in v) for f in known)
    return "맞음" if same else "없음"       # 온톨로지에 적힌 것이 전부라고 볼 수 없다


SPOKEN = {"기온": "목표|맞추|맞춰|맞출|유지|설정|관리", "수확일": "수확|따|딸|땄|딴|익", "수": "열매|개", "개화일": "피|꽃|개화"}     # 이 말이 있어야 그 항목을 말한 것으로 본다


def fits(question, item):
    """물은 단위와 맞는 기준인가. 퍼센트를 물었는데 온도를 보태지 않는다"""
    if re.search("왜|이유|원인", question):
        return False
    if re.search("pH|산도", question):
        return "pH" in item
    if unit_of(item) == "℃" and not re.search("온도|기온|적온|몇 도|추[위우운워]|더[위우운워]|뜨거|차가", question):      # 온도를 묻지 않았다
        return False
    want = {u for words, u in (("퍼센트|%|프로", "%"), ("몇 도(?!색)|기온|온도", "℃"), ("며칠", "일"), ("몇 시간", "시간")) if re.search(words, question)}
    return not want or unit_of(item) in want | {""}


def unknown_target(sentence, facts):
    """문장이 온톨로지에 없는 구역이나 화방을 가리키는가"""
    zones = {f["s"][0] for f in facts if re.match(r"[A-Z]구역", f["s"])}
    trusses = {(m[1], m[2]) for f in facts for m in [re.match(r"([A-Z])구역 (\d+)화방", f["s"])] if m}
    named = re.findall(r"([A-Z])\s*구역(?:\s*(\d+)\s*화방)?", sentence)
    return any(z not in zones or (n and (z, n) not in trusses) for z, n in named)


def check(question, text, facts, found, record):
    """답 전체를 검사한다 → 문장마다 {text, status, truth, basis}, 물었는데 답에 빠진 사실들"""
    facts = facts + [f for d in found for f in diagnosis_facts(d)]
    keys = checkable(facts, text + " " + question)
    sentences, said, asked = claims(question, text, list(keys))
    out = [{"text": s, "status": "없음", "truth": [], "basis": []} for s in sentences]
    told = set()        # 답이 실제로 말했고 온톨로지로 확인된 것
    measured = set().union(*(numbers(f["o"]) for f in facts if f["r"] in ("지금 값", "열매 수")))
    for c in said:
        if not 1 <= c.get("n", 0) <= len(out) or c.get("about") not in keys:
            continue
        row, known = out[c["n"] - 1], keys[c["about"]]
        if unknown_target(row["text"], facts):         # 온톨로지에 없는 구역·화방에 대한 문장 (열린 세계: 알 수 없음)
            continue
        if numbers(c["value"]) - numbers(row["text"]):      # 문장에 없는 숫자를 지어낸 것은 버린다
            continue
        relation, true, here = known[0]["r"], set().union(*(numbers(f["o"]) for f in known)), numbers(row["text"])
        when = c.get("when", "일반")     # 뽑을 때 함께 적은 범위: 지금 / 지난 일 / 일반
        if not in_scope(relation, when):
            continue
        if not re.search(SPOKEN.get(relation.split()[-1], ""), row["text"]):       # 그 항목을 말한 문장이 아니다
            continue
        if relation in ("기준", "원인 후보") and when != "일반" and numbers(c["value"]) and numbers(c["value"]) <= measured - true:
            continue                                                                        # 우리 온실의 측정값은 기준을 말한 것이 아니다
        value = c["value"]
        if relation == "지금 값" and numbers(value) and all(re.search(r"(목표|기준|적정|적온|범위)[^.,]{0,15}?(?<![\d.])" + re.escape(f"{n:g}"), row["text"]) for n in numbers(value)):
            continue        # 그 숫자는 목표나 기준을 말한 것이지 지금 값이 아니다
        if relation == "작동" and not re.search(r"멈|꺼|닫|안\s|않|움직|작동|켜|돌|열", value):     # "자동 운전 중"처럼 움직임을 뺀 조각이면 문장 전체로 본다
            value = row["text"]
        verdict = compare(value, known, c.get("denied", False))
        if relation == "지금 값" and true and true <= here:
            verdict = "맞음"
        if verdict == "틀림" and relation in ("기준",) + OURS_VALUES:     # 틀렸다고 하기 전에, 같은 단위의 비슷한 항목 가운데서 다시 고르게 한다
            others = same_unit(keys, unit_of(known[0]["s"] if relation == "기준" else c["about"]))
            again = pick(question, row["text"], others) if len(others) > 1 else c["about"]
            if again == "없음" or again not in keys or not in_scope(keys[again][0]["r"], when):
                continue
            if again != c["about"]:
                c, known = c | {"about": again}, keys[again]
                relation, true = known[0]["r"], set().union(*(numbers(f["o"]) for f in known))
                verdict = compare(value, known, c.get("denied", False))
                if relation == "지금 값" and true and true <= here:
                    verdict = "맞음"
                said_numbers = numbers(value)
                if verdict == "틀림" and said_numbers and any(said_numbers == set().union(*(numbers(f["o"]) for f in keys[k])) for k in others):
                    continue        # 두 번 고른 항목이 서로 다르고, 말한 값은 같은 단위의 다른 항목과 똑같다 → 어느 항목인지 확실하지 않다
        if verdict == "틀림":
            row["status"] = "틀림"
            row["truth"] += [f["say"] for f in known if f["say"] not in row["truth"]]
        elif verdict == "맞음" and row["status"] != "틀림":
            row["status"] = "맞음"
        if verdict != "없음":
            if relation != "기준" or len(true) < 2 or true <= here or verdict == "틀림":      # 범위의 한쪽만 말한 것은 다 말한 것이 아니다
                told.add(c["about"])
            row["basis"] = sorted({*row["basis"], *(b for f in known for b in f["basis"])})
    allowed = numbers(record) | numbers(question) | {n for f in facts for n in numbers(f["say"])}
    looked = {n for d in found for c in d["checks"] if c["status"] == "기록에서 확인" for n in numbers(c["detail"])}
    for row in out:
        if re.search(r"[AB]\s*구역|\d\s*화방", row["text"]):     # 우리 온실 이야기에 기록에 없는 숫자가 있으면 지어낸 것이다
            strange = numbers(row["text"]) - allowed
            if strange:
                row["status"] = "틀림"
                row["truth"].append("우리 온실 기록에 없는 숫자: " + ", ".join(f"{n:g}" for n in sorted(strange)))
        elif row["status"] == "없음" and len(numbers(row["text"])) >= 2 and numbers(row["text"]) <= looked:     # 찾아본 기록을 날짜·온도까지 그대로 옮긴 문장
            row["status"] = "맞음"
    why = re.search("왜|원인|이유|때문|어떨 때|언제", question)
    meaning = re.search("뜻|뭐야|뭔|무엇|무슨 말", question)
    units = {u for words, u in ASKED_UNIT if re.search(words, question)}
    by_value = False
    if len(units) == 1 and re.search("몇|얼마|기준|범위", question) and not why:     # 값을 물었으면 같은 단위의 항목 가운데서 다시 고른다
        again = pick(question, "", same_unit(keys, units.pop(), ours=False))
        asked = [a for a in asked if a in keys and keys[a][0]["r"] not in ("기준", "원인 후보")] + ([again] if again in keys else [])
        by_value = True      # 원인을 묻지 않았거나 그 증상의 원인을 하나라도 말했으면 원인을 더 붙이지 않는다
    explained = {keys[a][0]["s"] for a in told if keys[a][0]["r"] == "원인 후보"}
    # 보태는 것은 LLM이 모르는 일반 지식뿐이다. 우리 온실의 기록과 판단은 이미 읽고 썼다
    missing = [f for a in dict.fromkeys(asked) if a in keys and a not in told for f in keys[a] if not re.match("[AB]구역", f["s"]) and (
        f["r"] == "출하처" or (f["r"] == "기준" and fits(question, f["s"]) and not (meaning and f"{f['s']}의 뜻(무엇인가)" in keys)) or (f["r"] == "원인 후보" and (why or by_value) and f["s"] not in explained) or (f["r"] == "종류" and meaning and "일 때" in f["say"]) or (f["r"] == "다음 단계" and re.search("다음|뒤|이후", question)) or (f["r"] == "나타나는 때" and re.search("언제|시기", question)))]
    # 날짜를 물었으면 그날의 기록(꽃 핌, 수확)을 빠뜨리지 않는다. 화방 번호와 날짜를 함께 말해야 말한 것으로 본다
    asked_days = days(question)
    kinds = [r for r in ("개화일", "수확일") if re.search(SPOKEN[r], question)] or ["개화일", "수확일", "예상 수확일"]    # "뭐 땄어?"면 수확만
    if "수확일" in kinds:
        kinds.append("예상 수확일")
    # 그 화방을 말했고 다른 날짜를 대지 않았으면 말한 것으로 본다 (날짜는 질문에 있으니 되풀이하지 않아도 된다)
    dated = [f | {"dated": True} for f in facts if f["r"] in kinds and asked_days & set(re.findall(r"\d+/\d+", f["o"]))
             and not any(names_truss(f, s, asked_days) for s in sentences)]
    if unknown_target(question, facts):      # 온톨로지에 없는 구역·화방을 물었으면 아무것도 보태지 않는다
        return out, []
    return out, (dated + missing)[:6]


# ── 4 고치기 ────────────────────────────────────────
def rewrite(question, before, row):
    """틀린 문장 하나만 고친다. 나머지 문장은 건드리지 않는다."""
    text = chat("답변 가운데 틀린 문장 하나를 올바른 사실에 맞게 고쳐 쓴다. 틀린 값만 바꾸고 그 문장의 다른 내용은 그대로 둔다. 올바른 사실에 있는 숫자는 꼭 넣는다.\n"
                "쉬운 해요체로, 고친 문장만 쓴다. 고쳤다는 말이나 설명은 쓰지 않는다.",
                f"[질문] {question}\n[앞 문장] {before or '없음'}\n[틀린 문장] {row['text']}\n[올바른 사실] {' '.join(row['truth'])}")
    return " ".join(split(text)[:2])


def polite(say):
    """온톨로지의 문장(합니다체)을 해요체로"""
    copula = lambda m: m[1] + m[2] + josa(m[1], "이에요", "예요")[1:]
    for a, b in (("보입니다", "보여요"), ("됩니다", "돼요"), ("봅니다", "봐요"), ("합니다", "해요")):
        say = say.replace(a, b)
    say = re.sub(r"([않맞같많])습니다", r"\1아요", say).replace("습니다", "어요")
    return re.sub(r"([^'])('?)입니다", copula, say)


def verify(question, draft, facts, found=(), record=""):
    """초안을 검사하고 틀린 문장만 고친다 → 문장들, 고친 것, 보탠 것"""
    rows, missing = check(question, draft, facts, found, record)
    fixes, out = [], []
    for i, row in enumerate(rows):
        if row["status"] != "틀림":
            out.append(row)
            continue
        before, now = (out[-1]["text"] if out else ""), [row]
        for _ in range(ROUNDS):
            bad = next(r for r in now if r["status"] == "틀림")
            now = check(question, rewrite(question, before, {"text": " ".join(r["text"] for r in now), "truth": bad["truth"]}), facts, found, record)[0]
            if not any(r["status"] == "틀림" for r in now):
                break
        else:           # 두 번 고쳐도 틀리면 온톨로지의 문장을 그대로 쓴다
            says = [polite(x) for x in row["truth"] if not x.startswith("우리 온실 기록에 없는")]
            now = [{"text": " ".join(says), "status": "맞음", "truth": [], "basis": row["basis"]}] if says else []
        fixes.append({"said": row["text"], "truth": row["truth"]})
        out += now
    whole = norm(" ".join(r["text"] for r in out))
    extra = [f for f in missing if not (f["r"] == "출하처" and norm(f["o"]) in whole) and not any(names_truss(f, r["text"], days(question)) if f.get("dated") else numbers(f["o"]) and numbers(f["o"]) <= numbers(r["text"]) for r in out)]
    if extra:       # 답을 보탰으니 "모른다"고 한 문장은 뺀다
        out = [r for r in out if r["status"] != "없음" or not (re.search("모르|모릅|알 수 없|알 수는 없|기록에 없|기록되어 있지|기록이 없|답변해 드리기|도움을 드리지", r["text"])
               or (re.search("관련 내용이 없|내용은 없|나와 있지 않|확인되지 않", r["text"]) and not re.search(r"[AB]\s*구역|\d\s*화방", r["text"])))]
    more = [{"text": spoken(polite(f["say"])), "status": "맞음", "truth": [], "basis": f["basis"]} for f in extra]
    meaning = re.search("뜻|무슨 말|뭐|뭔|무엇", question) and not re.search("기준|조건|범위|온도|기온|습도|몇|얼마|이유|원인|때문", question)
    out = out + more if meaning else more + out       # 물은 값은 맨 앞에, 뜻을 물었으면 설명 뒤에 보탠다
    return out, fixes, [f["say"] for f in extra]


# ── 전체 흐름 ───────────────────────────────────────
def answer(engine, question, lock=None, history=()):
    history = [{"q": str(h.get("q", ""))[:200], "a": str(h.get("a", ""))[:600]} for h in (history or [])[-3:]]
    zone, truss = parse(question)
    if not truss:       # "그럼 언제 따?"처럼 이어서 물으면 방금 말한 화방의 기록도 함께 본다
        for h in reversed(history):
            z, n = parse(h["q"])
            if n:
                zone, truss = zone or z, n
                break
    with lock or contextlib.nullcontext():
        facts = all_facts(engine)
        found = []
        if truss:
            for z in ([zone] if zone else ["A", "B"]):
                if z in ("A", "B"):
                    found += engine.diagnose_if(z, truss)
    record = farm(facts, found, question, engine)
    draft = chat(WRITER, f"[우리 온실]\n{record}\n\n[질문] {question}", history=history)
    rows, fixes, added = verify(question, draft, facts, found, record)
    text = " ".join(r["text"] for r in rows)
    return {"question": question, "talk": text, "draft": draft, "fixes": fixes, "added": added, "sentences": rows}

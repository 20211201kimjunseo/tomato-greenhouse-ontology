"""온톨로지 검증: 근거 누락, 정의 안 된 용어, 추론기 모순 검출, 돌연변이 검사, 역량질문 답.
결과를 검증_결과.md 에 쓴다."""
import json
import re
import sys
from pathlib import Path

from rdflib import RDF, RDFS, OWL, URIRef

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import test_scenarios as ts
from engine import Engine, TOM, short
from reasoning import infer

BASE = Path(__file__).resolve().parent.parent
rows = []   # (항목, 결과, 통과 여부)


def add(name, ok, detail):
    rows.append((name, detail, ok))


def run_scenario(e, s):
    e.reset()
    for step in s["steps"]:
        e.apply(step)
    snapshot = e.snapshot()
    return snapshot, all(ts.check(snapshot, e, c)[0] for c in s["expect"])


def evidence_completeness(e):
    kinds = ["Range", "Limit", "CauseRule", "Period", "Symptom", "RipenessGrade"]
    nodes = [n for k in kinds for n in e.g.subjects(RDF.type, TOM[k])]
    missing = [short(n) for n in nodes if (n, TOM.hasBasis, None) not in e.g]
    add("기준·규칙마다 근거 연결", not missing, f"{len(nodes)}개 중 누락 {len(missing)} {missing[:5]}")
    own = [n for n in nodes if {(n, TOM.hasBasis, TOM.S_applied), (n, TOM.hasBasis, TOM.S_design)} & set(e.g.triples((n, TOM.hasBasis, None)))]
    reasonless = [short(n) for n in own if (n, TOM.hasRationale, None) not in e.g]
    add("문헌 값을 그대로 쓰지 않은 항목마다 정한 이유", not reasonless, f"문헌 적용·설계가정 {len(own)}개 중 이유 없음 {len(reasonless)} {reasonless[:5]}")
    findings, bare = 0, set()
    for s in ts.SCENARIOS:
        snapshot, _ = run_scenario(e, s)
        for z in snapshot["zones"].values():
            for f in z["findings"]:
                findings += 1
                if not f["basis"]:
                    bare.add(f["type"])
    add("화면에 나온 판단마다 근거", not bare, f"판단 {findings}건 중 근거 없는 종류 {sorted(bare) or '없음'}")


def vocabulary(e):
    e.reset()
    declared = set(e.g.subjects(RDF.type, None)) | set(e.g.subjects(RDFS.subClassOf, None))
    text = "".join(p.read_text(encoding="utf-8") for p in [*(BASE / "rules").glob("*.rq"), *(BASE / "queries").glob("*.rq")])
    used = {TOM[m] for m in re.findall(r"tom:([A-Za-z_][A-Za-z0-9_]*)", text)}
    used |= {p for p in e.g.predicates() if str(p).startswith(str(TOM))}
    used -= {URIRef(str(TOM))}
    unknown = sorted(short(u) for u in used if u not in declared)
    add("규칙·질의·데이터의 용어가 온톨로지에 정의됨", not unknown, f"용어 {len(used)}개 중 미정의 {len(unknown)} {unknown[:8]}")
    schema = [s for k in (OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty) for s in e.g.subjects(RDF.type, k)
              if str(s).startswith(str(TOM))]
    unlabeled = sorted({short(s) for s in schema if (s, RDFS.label, None) not in e.g})
    add("클래스·속성에 한글 이름", not unlabeled, f"{len(set(schema))}개 중 누락 {len(unlabeled)} {unlabeled[:8]}")


def consistency(e):
    e.reset()
    r = infer(e.g)
    add("OWL 2 RL 추론: 정상 상태에 모순 없음", not r["errors"],
        f"트리플 {r['asserted']} → {r['total']}, 새로 분류·연결된 사실 {len(r['facts'])}개")
    injections = [
        ("고온 구역에 '적정' 판정을 억지로 넣음", {"zones": {"A": {"dayTemp": 31}}}, (TOM.A, TOM.hasState, TOM.NormalState)),
        ("한 화방에 단계를 두 개 넣음", {}, (TOM.A_10, TOM.isAtStage, TOM.Coloring)),
        ("한 구역에 판정을 두 개 넣음", {}, (TOM.B, TOM.hasState, TOM.CautionState)),
        ("움직이는 환기창을 수동이라고 우김", {"zones": {"A": {"dayTemp": 31}}}, "manual"),
    ]
    for name, change, triple in injections:
        e.reset()
        e.set(change)
        if triple == "manual":      # 자동 명령은 그대로 둔 채 운전 방식만 바꿔 넣는다
            e.g.set((TOM.VentA, TOM.hasMode, TOM.ManualMode))
        else:
            e.g.add(triple)
        errors = infer(e.g)["errors"]
        add(f"모순 검출: {name}", bool(errors), f"추론기 오류 {len(errors)}건")


def mutations(e):
    """지식을 일부러 틀리게 바꾸면 시나리오가 실패해야 한다. 실패하지 않으면 그 지식은 검사되지 않은 것."""
    changes = [
        ("고온 한계 30 → 40", "HeatLimit", "hasLimitValue", 40),
        ("착과 원인 '낮 고온' 기준 30 → 40", "C_set_hot", "hasLowerThreshold", 40),
        ("분화기 시작 -35일 → -10일", "P_differentiation", "hasStartOffset", -10),
        ("비대기 시작 6일 → 20일", "P_enlargement", "hasStartOffset", 20),
        ("역병 지속 시간 10 → 6시간", "BlightHours", "hasLimitValue", 6),
        ("완숙 일수 공식의 상수 272.64 → 295 (22일 길게)", "RipenConstant", "hasLimitValue", 295),
        ("적심 시점 50 → 10일 전", "ToppingBefore", "hasLimitValue", 10),
        ("화방당 열매 상한 5 → 9개", "MaxFruit", "hasLimitValue", 9),
        ("밤 적온 하한 14 → 8℃", "R_night", "hasMinValue", 8),
        ("밤 기온의 시간대 밤 → 낮", "NightTemp", "hasDayPart", TOM.DayTime),
        ("난방기가 하는 일 난방 → 차광", "Heater", "performsAction", TOM.Shade),
        ("추위로 생긴 착과 불량에 난방 → 환기", "C_set_cold", "recommendsAction", TOM.Ventilate),
    ]
    from rdflib import Literal
    for name, subject, predicate, value in changes:
        failed = []
        for s in ts.SCENARIOS:
            e.reset()
            assert (TOM[subject], TOM[predicate], None) in e.g, (subject, predicate)
            e.g.set((TOM[subject], TOM[predicate], value if isinstance(value, URIRef) else Literal(value)))
            e.refresh()
            for step in s["steps"]:
                e.apply(step)
            snapshot = e.snapshot()
            if not all(ts.check(snapshot, e, c)[0] for c in s["expect"]):
                failed.append(s["id"])
        add(f"돌연변이: {name}", bool(failed), f"실패한 시나리오 {', '.join(failed) or '없음'}")


def competency(e):
    e.reset()
    e.set({"zones": {"A": {"dayTemp": 31}}})
    e.report("A", 10, "PoorSet")
    result = e.queries()      # CQ11(장치)은 31℃라서 답이 있어야 한다
    empty = [q["file"] for q in result if not q["rows"]]
    add("역량질문 SPARQL이 답을 냄", not empty, f"{len(result)}개 중 답 없음 {len(empty)} {empty}")


def evidence_table(e):
    e.reset()
    out = ["# 근거표", "", "`python 검사/validate.py` 가 온톨로지에서 뽑아 만든다. 손으로 고치지 않는다.", "",
           "확인 수준: **원문** 자료를 직접 읽음 · **전재본** 옮겨 적은 글 · **검색요약** 원문 미확인 · **문헌 적용** 문헌 값을 옮기거나 이어서 정함(정한 이유 참고) · **설계가정** 문헌 근거 없음(전문가 확인 필요)"]
    group = None
    for r in e.evidence():
        if r["group"] != group:
            group = r["group"]
            out += ["", f"## {group}", "", "| 항목 | 값 | 근거 | 정한 이유 |", "|---|---|---|---|"]
        basis = " / ".join(f"[{b['level']}] " + (f"[{b['label']}]({b['url']})" if b["url"] else b["label"]) for b in r["basis"])
        out.append(f"| {r['item']} | {r['value']} | {basis} | {r['why']} |")
    (BASE / "결과" / "근거표.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def main():
    e = Engine()
    evidence_table(e)
    vocabulary(e)
    evidence_completeness(e)
    consistency(e)
    mutations(e)
    competency(e)
    passed = sum(ok for _, _, ok in rows)
    table = "\n".join(f"| {'통과' if ok else '실패'} | {n} | {d} |" for n, d, ok in rows)
    (BASE / "결과" / "검증_결과.md").write_text(
        f"# 검증 결과\n\n`python 검사/validate.py` 로 다시 만든다. 통과 {passed}/{len(rows)}.\n\n| 결과 | 검사 | 내용 |\n|---|---|---|\n{table}\n",
        encoding="utf-8")
    for n, d, ok in rows:
        print("통과" if ok else "실패", "|", n, "|", d)
    print(f"{passed}/{len(rows)}")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())

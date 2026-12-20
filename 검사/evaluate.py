"""비교 실험: 장해의 원인 후보를 찾는 세 가지 방식.

 ① 지금 값만   : 오늘 센서 값이 한계를 넘으면 원인으로 본다 (임계값 알림 방식)
 ② 전체 기록   : 시기 구분 없이 지난 기록 중 한계를 넘은 적이 있으면 원인으로 본다
 ③ 화방+시간차 : 그 화방의 민감 시기 기록만 본다 (이 온톨로지)

정답은 예시 데이터를 만들며 일부러 넣은 사건으로 정했고, '민감 시기가 옳다'는 전제를 둔 것이다.
따라서 ③의 점수는 정확도가 아니라 구현이 설계대로 동작하는지의 확인이며,
이 실험이 보여 주는 것은 ①②가 구조적으로 무엇을 놓치고 무엇을 잘못 지목하는가이다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import Engine, TOM, short

# (설명, 구역, 화방, 장해, 정답 원인 규칙, 오늘 값 변경)
CASES = [
    ("10화방 착과 불량 (한 달 전 고온)", "A", 10, "PoorSet", {"C_set_hot", "C_set_hotnight"}, {}),
    ("10화방 기형과 (두 달 전 밤 저온)", "A", 10, "Malformed", {"C_mal_cold"}, {}),
    ("11화방 배꼽썩음 (지난주 배액 이상)", "A", 11, "BlossomEndRot", {"C_ber_ec", "C_ber_dry"}, {}),
    ("7화방 착과 불량 (해당 시기 이상 없음)", "A", 7, "PoorSet", set(), {}),
    ("5화방 배꼽썩음 (해당 시기 이상 없음)", "A", 5, "BlossomEndRot", set(), {}),
    ("B3 착과 불량 (이상 없음)", "B", 3, "PoorSet", set(), {}),
    ("B3 착과 불량, 그런데 오늘 31℃", "B", 3, "PoorSet", set(), {"dayTemp": 31}),
    ("B4 기형과, 그런데 오늘 밤 11℃", "B", 4, "Malformed", set(), {"nightTemp": 11}),
]

RULES_OF = """SELECT ?rule ?record ?prop ?ge ?le WHERE {
  ?rule a tom:CauseRule ; tom:isCauseOf tom:%s ; tom:checksProperty ?prop .
  ?record tom:recordsObservable ?prop .
  OPTIONAL { ?rule tom:hasLowerThreshold ?ge } OPTIONAL { ?rule tom:hasUpperThreshold ?le }
}"""


def over(value, ge, le):
    return (ge != "" and value >= float(ge)) or (le != "" and value <= float(le))


def current_only(e, zone, symptom):
    found = set()
    for rule, _, prop, ge, le in e.select(RULES_OF % symptom)[1]:
        _, rows = e.select(f"SELECT ?v WHERE {{ ?o sosa:observedProperty tom:{prop} ; "
                           f"sosa:hasFeatureOfInterest tom:{zone} ; sosa:hasSimpleResult ?v }}")
        if rows and over(float(rows[0][0]), ge, le):
            found.add(rule)
    return found


def whole_history(e, zone, symptom):
    found = set()
    for rule, record, _, ge, le in e.select(RULES_OF % symptom)[1]:
        _, rows = e.select(f"SELECT ?v WHERE {{ ?r a tom:DayRecord ; tom:recordsZone tom:{zone} ; tom:{record} ?v }}")
        if any(over(float(v[0]), ge, le) for v in rows):
            found.add(rule)
    return found


def with_lag(e, zone, truss, symptom):
    _, rows = e.select(f"""SELECT ?rule WHERE {{
        ?k tom:appliesRule ?rule ; tom:hasStatus tom:Confirmed ; tom:answersReport ?rep .
        ?rep tom:reportsSymptom tom:{symptom} ; tom:isReportedOn tom:{zone}_{truss} . }}""")
    return {r[0] for r in rows}


def run():
    e = Engine()
    methods = ["① 지금 값만", "② 전체 기록", "③ 화방+시간차"]
    totals = {m: [0, 0] for m in methods}   # [찾은 정답, 잘못 지목]
    truth_total = 0
    lines = []
    for title, zone, truss, symptom, truth, today in CASES:
        e.reset()
        if today:
            e.set({"zones": {zone: today}})
        e.report(zone, truss, symptom)
        results = [current_only(e, zone, symptom), whole_history(e, zone, symptom), with_lag(e, zone, truss, symptom)]
        truth_total += len(truth)
        cells = []
        for method, found in zip(methods, results):
            hit, wrong = len(found & truth), len(found - truth)
            totals[method][0] += hit
            totals[method][1] += wrong
            cells.append(f"{hit}/{len(truth)}" + (f", 오답 {wrong}" if wrong else ""))
        lines.append(f"| {title} | " + " | ".join(cells) + " |")
    table = ["| 사례 (칸: 찾은 정답/정답 수) | " + " | ".join(methods) + " |", "|---|---|---|---|", *lines,
             "| **합계** | " + " | ".join(f"**{totals[m][0]}/{truth_total}, 오답 {totals[m][1]}**" for m in methods) + " |"]
    return "\n".join(table), totals, truth_total


if __name__ == "__main__":
    table, _, _ = run()
    note = __doc__.strip()
    (Path(__file__).resolve().parent.parent / "결과" / "비교실험_결과.md").write_text(f"# 비교 실험 결과\n\n{note}\n\n{table}\n", encoding="utf-8")
    print(table)

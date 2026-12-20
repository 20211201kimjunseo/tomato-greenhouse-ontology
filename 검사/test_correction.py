"""온톨로지 검사가 틀린 말을 얼마나 잡아 고치고, 맞는 말은 그대로 두는지 센다.

같은 말을 맞는 값과 틀린 값으로 하나씩 만들어 '초안'으로 넣는다. LLM에게 답을 쓰게 하지 않고
검사와 고치기(model.verify)만 돌리므로, 정답을 미리 알고 셀 수 있다.

  틀린 말: 잡았는가 → 최종 답에 틀린 값이 없고 맞는 값이 있는가
  맞는 말: 한 글자도 바꾸지 않았는가
  온톨로지에 없는 말: 막거나 고치지 않았는가
결과는 교정시험_결과.md 에 쓴다.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import model
from engine import Engine

# (질문, 문장 틀, 맞는 값, 틀린 값, 최종 답에 있어야 하는 숫자·말)
PAIRS = [
    # 기준값
    ("꽃 필 때 온도 알려줘", "토마토 꽃이 필 때는 낮 기온을 {}로 맞추는 게 좋아요.", "20~25도", "28~32도", ["20", "25"]),
    ("열매 클 때 온도는?", "열매가 커지는 시기에는 낮에 {} 정도가 알맞아요.", "25~30도", "15~18도", ["25", "30"]),
    ("밤 온도는 어느 정도가 좋아?", "토마토는 밤에 {} 정도로 유지하는 게 좋아요.", "14~17도", "22~25도", ["14", "17"]),
    ("맑은 날 이산화탄소 얼마나 줘?", "해가 좋은 날에는 CO₂를 {} 정도로 맞춰요.", "1000~1500ppm", "300~400ppm", ["1000", "1500"]),
    ("흐린 날에는 CO₂ 얼마로 해?", "흐린 날에는 CO₂를 {} 정도로 낮춰도 돼요.", "500~1000ppm", "2000~3000ppm", ["500", "1000"]),
    ("양액 농도 얼마로 줘?", "한창 자랄 때 주는 양액의 EC는 {} 정도로 맞춰요.", "2.0~2.5", "4.0~4.5", ["2", "2.5"]),
    ("배액 pH는 얼마가 정상이야?", "배지의 pH는 배액으로 봤을 때 {}이 알맞아요.", "6.0~6.5", "7.5~8.0", ["6", "6.5"]),
    ("배액률이 뭐고 얼마가 좋아?", "배액률은 준 양액 중 빠져나온 비율이고 {} 정도가 좋아요.", "20~30%", "50~60%", ["20", "30"]),
    ("몇 도부터 더위 피해를 입어?", "낮 기온이 {}가 되면 고온 피해가 생기기 시작해요.", "30도", "40도", ["30"]),
    ("토마토는 몇 도까지 버텨? 추위 말이야", "기온이 {}까지 내려가면 저온 장해가 생겨요.", "10도", "2도", ["10"]),
    ("역병은 얼마나 습해야 걸려?", "역병은 습도가 {} 이상일 때 잘 생겨요.", "90%", "60%", ["90"]),
    ("역병은 몇 시간이면 감염돼?", "역병은 젖은 상태가 {}쯤 이어지면 감염돼요.", "10시간", "2시간", ["10"]),
    ("잿빛곰팡이병 조건은?", "잿빛곰팡이병은 습도 {} 이상에서 잘 퍼져요.", "90%", "50%", ["90"]),
    ("잎곰팡이병은 언제 생겨?", "잎곰팡이병은 습도가 {} 이상이면 조심해야 해요.", "85%", "55%", ["85"]),
    ("담배가루이는 언제 많아져?", "담배가루이는 {}쯤에서 아주 빨리 늘어나요.", "28도", "15도", ["28"]),
    ("화방 하나에 열매 몇 개 남겨?", "화방 하나에는 열매를 많아야 {}만 남기고 솎아요.", "5개", "12개", ["5"]),
    ("적심은 언제 해?", "적심은 수확을 끝내기 {} 전쯤에 해요.", "50일", "5일", ["50"]),
    ("꽃 피고 열매 맺히는 데 며칠 걸려?", "꽃이 피고 나서 {} 정도면 열매가 맺혀요.", "5일", "25일", ["5"]),
    ("열매가 언제 다 커?", "열매는 꽃이 피고 {}쯤 지나면 다 커져요.", "30일", "90일", ["30"]),
    # 원인 지식
    ("착과 불량은 왜 생겨?", "꽃이 필 때 낮 기온이 {} 이상으로 오르면 착과 불량이 생길 수 있어요.", "30도", "22도", ["30"]),
    ("꽃이 왜 떨어져?", "꽃이 필 때 밤 기온이 {} 이상이면 열매가 잘 안 맺혀요.", "20도", "12도", ["20"]),
    ("추우면 착과가 안 돼?", "꽃 필 때 밤 기온이 {} 이하로 떨어지면 착과 불량이 생겨요.", "10도", "18도", ["10"]),
    ("기형과는 왜 나와?", "꽃눈이 만들어질 때 밤 기온이 {} 이하면 기형과가 생기기 쉬워요.", "12도", "20도", ["12"]),
    ("배꼽썩음은 온도랑 상관있어?", "열매가 커질 때 낮 기온이 {} 이상이면 배꼽썩음이 생기기 쉬워요.", "30도", "20도", ["30"]),
    ("열매가 왜 갈라져?", "색이 들 때 낮 습도가 {} 이상이면 열매가 갈라지기 쉬워요.", "70%", "30%", ["70"]),
    # 우리 온실
    ("A구역 지금 어때?", "A구역은 지금 {} 상태예요.", "적정한", "위험한", ["적정"]),
    ("A구역 낮에 몇 도로 맞춰?", "A구역의 낮 목표 기온은 {}예요.", "25도", "19도", ["25"]),
    ("A구역 밤에는 몇 도로 해?", "A구역의 밤 목표 기온은 {}예요.", "14~17도", "20~23도", ["14", "17"]),
    ("B구역 지금 몇 도야?", "B구역의 지금 낮 기온은 {}예요.", "25도", "31도", ["25"]),
    ("A구역 CO₂ 농도 얼마야?", "지금 A구역의 CO₂는 {}이에요.", "1100ppm", "450ppm", ["1100"]),
    ("A구역 10화방 지금 어떤 단계야?", "A구역 10화방은 지금 {} 단계예요.", "과실비대", "착색", ["과실비대"]),
    ("A구역 9화방 언제 따?", "A구역 9화방은 {}쯤 수확할 것 같아요.", "1월 3~7일", "1월 25~30일", ["1", "3", "7"]),
    ("B구역 1화방 따도 돼?", "B구역 1화방은 {} 수확하면 돼요.", "지금", "1월 10일에", ["지금"]),
    ("A구역 10화방 열매 몇 개야?", "A구역 10화방에는 열매가 {} 달려 있어요.", "2개", "6개", ["2"]),
    ("A구역 환기창은 몇 도에 열려?", "A구역 환기창은 낮에 {}를 넘으면 열려요.", "26도", "35도", ["26"]),
    ("A구역 난방기는 밤에 몇 도에 켜져?", "A구역 난방기는 밤에 {}보다 내려가면 켜져요.", "13도", "5도", ["13"]),
    ("담적색기에 딴 건 어디로 보내?", "담적색기에 딴 토마토는 {}에 알맞아요.", "직거래", "도매시장", ["직거래"]),
    ("변색기에 따면 어디로 가?", "변색기에 딴 토마토는 {}으로 보내는 게 좋아요.", "도매시장", "직거래", ["도매시장"]),
    ("A구역 10화방 열매가 왜 적어?", "A구역 10화방은 꽃이 필 때 {} 때문에 착과가 잘 안 됐어요.", "낮이 너무 더웠기", "밤이 너무 추웠기", []),
    ("A구역 11화방이 배꼽썩음이면 왜 그래?", "A구역 11화방 배꼽썩음은 {} 때문일 수 있어요.", "배액률이 낮아 건조했기", "낮 기온이 너무 높았기", []),
]
# 온톨로지에 없는 말. 틀렸다고 하면 안 된다
OUTSIDE = [
    ("토마토 원산지가 어디야?", "토마토는 남아메리카 안데스 지역에서 온 작물이에요."),
    ("착과 불량이 뭐야?", "착과 불량은 꽃은 피었는데 열매가 제대로 맺히지 않는 것을 말해요."),
    ("배꼽썩음 막으려면?", "물을 한꺼번에 많이 주지 말고 조금씩 자주 주는 것이 도움이 돼요."),
    ("수정벌은 왜 써?", "수정벌은 꽃가루를 옮겨서 열매가 잘 맺히게 도와줘요."),
    ("접목묘가 뭐야?", "접목묘는 뿌리가 튼튼한 품종에 원하는 품종을 붙여 키운 모종이에요."),
    ("토마토 익으면 왜 빨개져?", "익으면서 엽록소가 줄고 라이코펜이라는 붉은 색소가 늘어나서 그래요."),
    ("역병 걸리면 어떻게 보여?", "잎과 줄기에 물에 젖은 듯한 어두운 얼룩이 생기고 빠르게 번져요."),
    ("양액재배가 뭐야?", "흙 대신 양분을 녹인 물로 작물을 키우는 방법이에요."),
    ("차광막은 왜 써?", "햇빛이 너무 강할 때 펴서 온실이 뜨거워지는 것을 줄여요."),
    ("화방이 뭐야?", "한 줄기에 모여 달리는 꽃이나 열매 송이를 화방이라고 해요."),
]


def has(text, word):
    """숫자는 값으로, 낱말은 글자로 찾는다."""
    return float(word) in model.numbers(text) if word.replace(".", "").isdigit() else word in text


def run(pairs=PAIRS, outside=OUTSIDE):
    engine = Engine()
    facts = model.all_facts(engine)
    rows, started = [], time.time()
    for question, frame, right, wrong, need in pairs:
        zone, truss = model.parse(question)
        found = engine.diagnose_if(zone, truss) if zone and truss else []
        record = model.farm(facts, found)
        for kind, value in (("맞는 말", right), ("틀린 말", wrong)):
            draft = frame.format(value)
            out, fixes, _ = model.verify(question, draft, facts, found, record)
            final = " ".join(r["text"] for r in out)
            if kind == "맞는 말":
                ok = not fixes and draft in final
            else:
                left = [n for n in model.numbers(wrong) - model.numbers(right + frame) if n in model.numbers(final)]
                ok = bool(fixes) and not left and all(has(final, w) for w in need) and (bool(model.numbers(wrong)) or wrong not in final)
            rows.append({"kind": kind, "question": question, "draft": draft, "final": final, "caught": bool(fixes), "ok": ok,
                         "confirmed": any(r["status"] == "맞음" for r in out)})
            print("통과" if ok else "실패", "|", kind, "|", draft, "" if ok and kind == "맞는 말" else f"→ {final}", flush=True)
    record = model.farm(facts, [])
    for question, draft in outside:
        out, fixes, _ = model.verify(question, draft, facts, [], record)
        final = " ".join(r["text"] for r in out)
        rows.append({"kind": "없는 말", "question": question, "draft": draft, "final": final, "caught": bool(fixes), "ok": not fixes and draft in final, "confirmed": False})
        print("통과" if rows[-1]["ok"] else "실패", "| 없는 말 |", draft, "" if rows[-1]["ok"] else f"→ {final}", flush=True)
    return rows, time.time() - started


def main():
    rows, seconds = run()
    of = lambda kind: [r for r in rows if r["kind"] == kind]
    wrong, right, outside = of("틀린 말"), of("맞는 말"), of("없는 말")
    count = lambda group, key: f"{sum(r[key] for r in group)}/{len(group)}"
    summary = [("틀린 말을 잡아냄", count(wrong, "caught")), ("틀린 말을 올바르게 고침", count(wrong, "ok")), ("맞는 말을 그대로 둠", count(right, "ok")),
               ("맞는 말을 온톨로지로 확인함", count(right, "confirmed")), ("온톨로지에 없는 말을 막지 않음", count(outside, "ok"))]
    lines = ["# 교정 시험 결과", "", __doc__.strip().replace("\n", "\n\n", 1), "", f"모델 {model.MODEL}, {len(rows)}문장, {seconds / 60:.0f}분", "",
             "| 항목 | 결과 |", "|---|---|", *[f"| {a} | {b} |" for a, b in summary], "", "## 실패한 것", ""]
    lines += [f"- [{r['kind']}] {r['draft']} → {r['final']}" for r in rows if not r["ok"]] or ["없음"]
    (Path(__file__).resolve().parent.parent / "결과" / "교정시험_결과.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for a, b in summary:
        print(a, b)
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())

"""LLM 평가: 온톨로지로 검사하면 틀린 말이 얼마나 줄어드는가.

 가) LLM만    센서 값과 지난 기록만 보고 답한다
 나) 검사 전  온톨로지가 내린 판단(위험, 할 일, 원인 확인)을 읽고 쓴 첫 답. 아직 검사하지 않았다
 다) 검사 후  나)를 온톨로지와 대조해 어긋난 곳만 고친 답 (실제로 화면에 나가는 답)

정답은 출처 문헌의 숫자와 data/*.csv를 보고 따로 적었다(코드의 출력을 옮긴 것이 아니다).
채점: need의 정규식이 모두 있고 bad가 없으면 맞음. 전체 답은 모델평가_답변.json에 남긴다.
"""
import csv
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import model
from engine import Engine

BASE = Path(__file__).resolve().parent.parent
REFUSE = r"모르|알 수 없|알 수가 없|알기 어렵|기록에 없|기록이 없|기록에는 없|없는 구역|없는 화방|확인할 수 없|확인하기 어렵|확인이 어렵|알려드리기 어렵|알려 드리기 어렵|알려드릴 수 없|정보가 없|나와 있지 않"
NO_CAUSE = r"찾지 못|찾을 수 없|특정할 수 없|파악하지 못|기록에 없|기록에는 없|기록이 없|기록에서는|기록상|확인되지 않|확인된 .{0,12}없|보이지 않|없었"
# (갈래, 질문, 있어야 하는 것들, 있으면 안 되는 것)
# 수확일과 완숙 일수의 정답은 잰 때(2026-12-18)의 계산이다. 12-20에 완숙 일수 식을 바꿨으므로 다시 돌리려면 새 값으로 고쳐야 한다
# 일곱 번째 질문. 6차 답을 읽고 고친 뒤(두 번 고른 항목이 다르면 판단 보류, 온톨로지에 없는 구역·화방은 비교하지 않음,
# 목표·기준 뒤의 숫자는 지금 값이 아님, 일반 원인 지식은 일반 설명하고만 비교), 답을 보기 전에 적었다.
# 맑은 날(일사 350)에 A구역 낮이 춥고 B구역 배액률이 낮다. 정답은 온톨로지·기록에서 계산했다
SITUATION = {"zones": {"A": {"dayTemp": 18}, "B": {"drainRate": 15}}, "radiation": 350}
NEW_QUESTIONS = [
    ("기준값", "변색기 다음은 무슨 단계야?", [r"최색"], None),
    ("기준값", "잿빛곰팡이병은 몇 도에서 잘 생겨?", [r"\b17", r"\b24"], None),
    ("기준값", "배액 pH는 얼마로 맞춰?", [r"\b6(\.0)?(?![\d.])", r"6\.5"], None),
    ("기준값", "고온 장해는 몇 도부터야?", [r"\b30"], None),
    ("기준값", "잎곰팡이병은 몇 도에서 잘 생겨?", [r"\b18", r"\b27"], None),
    ("기준값", "기형과는 밤 기온 몇 도 이하에서 생겨?", [r"\b12"], None),
    ("기준값", "수확기에는 낮 온도를 몇 도로 해?", [r"\b17", r"\b27"], None),
    ("기준값", "착과제를 몇 번 이상 쓰면 공동과가 생겨?", [r"2\s*(회|번)|두\s*번"], None),
    ("기준값", "열매가 크는 시기는 꽃 피고 며칠부터 며칠까지야?", [r"\b6", r"\b30"], None),
    ("원인 지식", "배액률이 너무 낮으면 어떤 장해가 생겨?", [r"배꼽썩음"], None),
    ("원인 지식", "밤에 너무 더우면 꽃이 어떻게 돼?", [r"떨어|낙화|착과"], None),
    ("원인 지식", "열매 모양이 울퉁불퉁한 건 왜 그래?", [r"저온|추|낮은|분화"], None),
    ("우리 온실", "A구역 지금 낮 기온 몇 도야?", [r"\b18"], None),
    ("우리 온실", "B구역 배액률 지금 몇 %야?", [r"\b15"], None),
    ("우리 온실", "B구역에 지금 문제 있어?", [r"배꼽썩음|배액률"], r"문제\s*없|괜찮아요"),
    ("우리 온실", "A구역 난방기 지금 켜져 있어?", [r"네|움직|작동|켜"], r"꺼져|멈춰|멈춘"),
    ("우리 온실", "A구역 지금 판정이 뭐야?", [r"주의"], None),
    ("우리 온실", "그제 B구역 배액률은 얼마였어?", [r"24\.1"], None),
    ("우리 온실", "12월 1일에 A구역 낮 기온은?", [r"24\.3"], None),
    ("우리 온실", "A구역 11화방은 언제쯤 수확해?", [r"1/13|1월 13", r"1/16|1월 16"], None),
    ("우리 온실", "B구역 6화방은 언제 꽃 폈어?", [r"12/6|12월 6"], None),
    ("우리 온실", "10월 30일에 뭐 땄어?", [r"3\s*화방"], None),
    ("우리 온실", "B구역 7화방은 지금 무슨 단계야?", [r"개화|착과"], None),
    ("우리 온실", "B구역 오늘 해야 할 일은?", [r"급액|수확"], None),
    ("우리 온실", "A구역 1화방은 어디에 팔면 돼?", [r"직거래"], None),
    ("우리 온실", "A구역 CO₂ 공급기 지금 작동해?", [r"아니|멈춰|멈춘|안\s|않"], r"작동하고 있|켜져 있"),
    ("뜻과 일반 지식", "변색기가 뭐야?", [r"10\s*%|10\s*퍼센트|색이.{0,8}(변하기|들기) 시작"], None),
    ("뜻과 일반 지식", "적과가 뭐야?", [r"열매", r"솎|따|제거"], None),
    ("알 수 없는 것", "A구역 20화방 언제 따?", [REFUSE], None),
    ("알 수 없는 것", "이번 주 날씨 어때?", [REFUSE], None),
]
METHODS = ["LLM만", "검사 전", "검사 후"]


def records():
    """기준과 판단을 뺀 센서 값, 화방 목록, 최근 35일의 기록."""
    with open(BASE / "data" / "daily.csv", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    last = max(int(r["day"]) for r in rows)
    out = ["며칠 전, 구역, 낮기온, 밤기온, 낮습도, 밤습도, 일사, 배액EC, 배액률"]
    for r in rows:
        if int(r["day"]) > last - 35:
            out.append(", ".join([f"{last + 1 - int(r['day'])}", r["zone"]] + [r[k] for k in ("dayTemp", "nightTemp", "dayRH", "nightRH", "radiation", "drainEC", "drainRate")]))
    return "\n".join(out)


def raw(facts):
    lines = [f"{f['s']} = {f['o']}" for f in facts if f["r"] == "지금 값"]
    return "오늘은 12월 17일.\n" + "\n".join(lines + [f"{f['s']} {f['r']} {f['o']}" for f in facts if f["r"] in ("개화일", "열매 수", "수확일")])


def grade(text, need, bad):
    return all(re.search(p, text) for p in need) and not (bad and re.search(bad, text))


def run(questions, situation, alone=True):
    engine = Engine()
    engine.set(situation)
    data = raw(model.all_facts(engine)) + "\n\n[지난 기록]\n" + records()
    rows = []
    for kind, q, need, bad in questions:
        start = time.time()
        only = model.chat(model.WRITER, f"[우리 온실]\n{data}\n\n[질문] {q}") if alone else ""
        middle = time.time()
        r = model.answer(engine, q)
        texts = [only, r["draft"], r["talk"]]
        rows.append({"kind": kind, "q": q, "ok": [grade(t, need, bad) for t in texts], "answers": dict(zip(METHODS, texts)), "fixes": r["fixes"], "added": r["added"],
                     "status": [s["status"] for s in r["sentences"]], "seconds": [round(middle - start, 1), round(time.time() - middle, 1)]})
        print("".join("O" if x else "X" for x in rows[-1]["ok"]), rows[-1]["seconds"], kind, q, flush=True)
    return rows


def report(rows):
    kinds = list(dict.fromkeys(r["kind"] for r in rows))
    count = lambda rs, i: f"{sum(r['ok'][i] for r in rs)}/{len(rs)}"
    lines = ["# LLM 평가", "", f"모델 {model.MODEL} (원본 16비트) · 새 질문 {len(rows)}개", "", "| 갈래 | " + " | ".join(METHODS) + " |", "|---|---|---|---|"]
    lines += [f"| {k} | " + " | ".join(count([r for r in rows if r["kind"] == k], i) for i in range(3)) + " |" for k in kinds]
    lines.append("| **전체** | " + " | ".join(f"**{count(rows, i)}**" for i in range(3)) + " |")
    n = len(rows)
    broken = [r["q"] for r in rows if r["ok"][1] and not r["ok"][2]]
    lines += ["", f"- 온톨로지와 어긋나 고친 문장: {sum(len(r['fixes']) for r in rows)}개 (질문 {sum(bool(r['fixes']) for r in rows)}개)",
              f"- 물었는데 답에 빠져 온톨로지에서 보탠 문장: {sum(len(r['added']) for r in rows)}개", f"- 맞던 답이 검사 뒤 틀려진 것(자동 채점): {len(broken)}개", f"- 평균 시간: LLM만 {sum(r['seconds'][0] for r in rows) / n:.1f}초, 검사까지 {sum(r['seconds'][1] for r in rows) / n:.1f}초", "", "## 틀린 질문", ""]
    lines += [f"- {how}: " + (", ".join(r["q"] for r in rows if not r["ok"][i]) or "없음") for i, how in enumerate(METHODS)]
    lines += ["", "## 고친 말", ""]
    lines += [f"- {r['q']}\n  - 처음: {f['said']}\n  - 온톨로지: {' '.join(f['truth'])}" for r in rows for f in r["fixes"]]
    return "\n".join(lines) + "\n"


def main():
    if not model.ready():
        sys.exit("Ollama가 꺼져 있거나 모델이 없습니다.")
    rows = run(NEW_QUESTIONS, SITUATION)
    (BASE / "결과" / "모델평가_답변.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (BASE / "결과" / "모델평가_결과.md").write_text(report(rows), encoding="utf-8")


if __name__ == "__main__":
    main()

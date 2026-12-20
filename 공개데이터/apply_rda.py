"""국내 완숙토마토 농가(경남 김해, 레드칸) 기록을 우리 엔진에 넣고, 개화 → 수확 일수를 실제와 비교한다.

날마다 그날까지의 기록만 넣고 규칙을 실행한다. 엔진이 '익음 진행률 1'이라고 한 날을 계산한 수확일로 본다.
python 공개데이터/apply_rda.py         →  rda_결과.md, rda_결과.json
python 공개데이터/apply_rda.py report  →  저장된 json으로 보고서만 다시 쓴다
"""
import json
import sys
from pathlib import Path

import pandas as pd

from rdflib import Graph

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import engine                         # noqa: E402
from engine import TOM                # noqa: E402

HERE = Path(__file__).parent
FARM = "2022 경남 김해 1 42"
ENV = ["dayTemp", "nightTemp", "dayRH", "nightRH", "humidHours", "co2"]


class Replay(engine.Engine):
    """온톨로지만 읽고, 기록·화방은 날마다 넣는다."""
    def __init__(self):
        self.g = Graph()
        for name in engine.ONTOLOGY_FILES:
            self.g.parse(engine.BASE / "ontology" / name, format="turtle")
        for t in list(self.g.subjects(engine.RDF.type, TOM.Truss)):        # 예시 농장의 화방·로트·기록은 뺀다
            self.g.remove((t, None, None))
        for kind in (TOM.HarvestLot, TOM.DayRecord):
            for x in list(self.g.subjects(engine.RDF.type, kind)):
                self.g.remove((x, None, None))
        self.today = 0
        self.inputs = {z: {**{k: v[2] for k, v in engine.INPUTS.items()}, "online": True} for z in engine.ZONES}
        self.radiation = 500.0


def run():
    d = pd.read_csv(HERE / "rda_daily.csv", parse_dates=["date"])
    h = pd.read_csv(HERE / "rda_harvest.csv", parse_dates=["flowered"])
    h = h[h.farm == FARM].reset_index(drop=True)
    start, eng, ripe = d.date.min(), Replay(), {}
    h["f"] = (h.flowered - start).dt.days
    for _, r in d.iterrows():
        today = (r.date - start).days
        eng.inputs["A"].update({k: float(r[k]) for k in ENV})
        eng.radiation = float(min(r.radiation, 1500))
        for k in h.index[h.f == today]:
            eng._add_truss(eng.g, "A", 100 + k, today)
        eng.today = today
        eng.refresh()
        for k in h.index[h.f < today]:
            t = TOM[f"A_{100 + k}"]
            if k not in ripe and float(eng.g.value(t, TOM.hasProgress)) >= 1:
                ripe[k] = today - int(h.f[k])
                eng.g.add((t, TOM.hasHarvestDay, engine.Literal(today)))
        rec = {k: float(r[k]) for k in ("dayTemp", "nightTemp", "dayRH", "nightRH")}
        rec.update(radiation=eng.radiation, drainEC=engine.INPUTS["drainEC"][2], drainRate=engine.INPUTS["drainRate"][2])
        eng._add_record(eng.g, "A", today, rec)
        if today % 60 == 0:
            print(today, flush=True)
    return {"days": len(d), "engine": {str(k): v for k, v in ripe.items()}}


def line(name, x):
    e = x["calc"] - x.days
    return f"| {name} | {len(x)} | {x.days.mean():.1f} | {x.calc.mean():.1f} | {e.mean():+.1f} | {e.abs().mean():.1f} | {(e.abs() <= 7).sum()} |"


def report(r):
    h = pd.read_csv(HERE / "rda_harvest.csv", parse_dates=["flowered"])
    one, m = h[h.farm == FARM].reset_index(drop=True), h.groupby("farm")[["days", "calc"]].mean()
    same = sum(abs(v - one.calc[int(k)]) < 0.5 for k, v in r["engine"].items())
    head = ["| | 화방 | 실제 일수 | 계산 일수 | 평균 차이 | 화방마다의 오차 평균 | ±7일 안 |", "|---|---|---|---|---|---|---|"]
    L = ["# 국내 완숙토마토 농가 데이터 적용 결과", "",
         "데이터: 농촌진흥청_스마트팜 현장 농가 데이터 (이용허락범위 제한 없음) https://www.data.go.kr/data/15108734/fileData.do",
         "계산식: 구마모토현 농업연구성과정보 No.1076 (2024). 계수는 문헌 그대로 쓰고 이 데이터에 맞추지 않았다.",
         "개화일과 수확 시작일은 주 1회 화방별 개화수·착과수에서 구했다 (정하는 방법은 prepare_rda.py 첫머리).", "",
         "## 1. 농가 1곳 (경남 김해, 레드칸, 2022.9 ~ 2023.7)", "",
         "기온·습도·CO₂·일사 기록이 모두 100%인 농가 중 조사 횟수가 가장 많은 곳(45회, 포기 4개). 결과를 보기 전에 정한 기준이다.", "", *head, line("김해", one), "",
         f"엔진에 {r['days']}일 기록을 넣어 실행한 값과 위 계산 일수가 같은 화방: {same} / {len(r['engine'])} (기록 기간 안에 익은 화방)", "",
         "| 개화한 달 | 화방 | 평균 기온 | 실제 일수 | 계산 일수 |", "|---|---|---|---|---|"]
    for k, x in one.groupby(one.flowered.dt.to_period("M")):
        L.append(f"| {k} | {len(x)} | {x.meanTemp.mean():.1f}℃ | {x.days.mean():.0f} | {x.calc.mean():.0f} |")
    L += ["", f"## 2. 같은 방법으로 본 전체 ({h.farm.nunique()}개 농가 작기)", "", *head, line("**전체**", h)]
    L += [line(k, x) for k, x in h.groupby("farm")]
    L += ["", f"농가 평균끼리의 상관 {m.days.corr(m.calc):.2f}", "", "## 3. 참고", "",
          f"- 처음 규칙(지침의 저온기 45~50일·고온기 35~40일을 18℃·23℃에 붙인 설계가정)은 같은 화방에서 {h.before.mean():.1f}일로, 실제보다 {h.days.mean() - h.before.mean():.1f}일 짧았다. 그래서 문헌 식으로 바꿨다.",
          "- 화방 하나하나는 평균 9~10일 틀린다. 주 1회 조사, 열매솎기·낙과가 수확으로 잡힌 경우, 일사량 차이가 섞여 있다.",
          "- 장해 이름을 적은 기록은 없어서 원인 추적은 이 데이터로 확인하지 못했다.", ""]
    (HERE / "rda_결과.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    saved = HERE / "rda_결과.json"
    if sys.argv[1:] != ["report"]:
        saved.write_text(json.dumps(run(), ensure_ascii=False), encoding="utf-8")
    report(json.loads(saved.read_text(encoding="utf-8")))

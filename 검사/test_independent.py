"""온톨로지·규칙을 거치지 않은 별도 계산과 대조한다.

기준 숫자를 온톨로지에서 읽지 않고 여기에 다시 적었다(근거표를 보고 옮김).
규칙이 문서와 다르게 동작하면 여기서 어긋난다.
"""
import csv
import random
import sys
from pathlib import Path

from rdflib import RDF

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import Engine, TOM, ZONES

BASE = Path(__file__).resolve().parent.parent
TODAY = 138
daily = {(r["zone"], int(r["day"])): r for r in csv.DictReader(open(BASE / "data" / "daily.csv", encoding="utf-8"))}
trusses = list(csv.DictReader(open(BASE / "data" / "trusses.csv", encoding="utf-8")))
failures = []


def fail(text):
    failures.append(text)


def ripe_days(mean):
    return 0.3292 * mean * mean - 17.376 * mean + 272.64


def progress(e):
    for t in trusses:
        z, n, start = t["zone"], int(t["number"]), int(t["floweredDay"])
        end = int(t["harvestedDay"] or TODAY)
        want = sum(1 / ripe_days((float(daily[z, d]["dayTemp"]) + float(daily[z, d]["nightTemp"])) / 2)
                   if (z, d) in daily else 1 / 57 for d in range(start, end))
        got = float(e.g.value(TOM[f"{z}_{n}"], TOM.hasProgress))
        if abs(got - want) > 1e-3:
            fail(f"익음 진행률 {z}{n}: 규칙 {got:.3f} / 별도 계산 {want:.3f}")
    return len(trusses)


PERIOD = {"분화": (-35, -25), "개화": (-2, 5), "비대": (6, 30), "착색": (31, 90)}
CAUSES = {   # 규칙 이름: (장해, 시기, 기록 항목, 해당 조건)
    "C_set_hot": ("PoorSet", "개화", "dayTemp", lambda v: v >= 30),
    "C_set_hotnight": ("PoorSet", "개화", "nightTemp", lambda v: v >= 20),
    "C_set_cold": ("PoorSet", "개화", "nightTemp", lambda v: v <= 10),
    "C_mal_cold": ("Malformed", "분화", "nightTemp", lambda v: v <= 12),
    "C_hol_night": ("Hollow", "비대", "nightTemp", lambda v: v >= 20),
    "C_hol_light": ("Hollow", "비대", "radiation", lambda v: v < 281),
    "C_ber_hot": ("BlossomEndRot", "비대", "dayTemp", lambda v: v >= 30),
    "C_ber_ec": ("BlossomEndRot", "비대", "drainEC", lambda v: v > 3.0),
    "C_ber_dry": ("BlossomEndRot", "비대", "drainRate", lambda v: v < 20),
    "C_crk_rh": ("Cracking", "착색", "dayRH", lambda v: v >= 70),
    "C_crk_ec": ("Cracking", "착색", "drainEC", lambda v: v > 3.0),
}


def diagnosis(e):
    """모든 화방 × 모든 장해를 발견했다고 가정하고 원인 확인 결과를 대조."""
    e.reset()
    for t in trusses:
        for symptom in ("PoorSet", "Malformed", "Hollow", "BlossomEndRot", "Cracking"):
            rep = TOM[f"rep_{t['zone']}_{t['number']}_{symptom}"]
            e.g.add((rep, RDF.type, TOM.SymptomReport))
            e.g.add((rep, TOM.reportsSymptom, TOM[symptom]))
            e.g.add((rep, TOM.isReportedOn, TOM[f"{t['zone']}_{t['number']}"]))
    e.refresh()
    count = 0
    for t in trusses:
        z, n, start = t["zone"], int(t["number"]), int(t["floweredDay"])
        last = int(t["harvestedDay"]) - 1 if t["harvestedDay"] else TODAY - 1
        for rule, (symptom, period, column, matches) in CAUSES.items():
            a, b = PERIOD[period]
            values = [float(daily[z, d][column]) for d in range(start + a, min(start + b, last) + 1) if (z, d) in daily]
            want = "확인 불가" if not values else "기록에서 확인" if any(map(matches, values)) else "기록에 없음"
            got = e.label(e.g.value(TOM[f"rep_{z}_{n}_{symptom}_{rule}"], TOM.hasStatus))
            count += 1
            if got != want:
                fail(f"원인 {z}{n} {rule}: 규칙 {got} / 별도 계산 {want}")
    return count


def expected_findings(v, radiation, active):
    """지금 값에서 나와야 하는 판단. active = [(화방, 개화 후 일수)] (수확 안 한 것)."""
    out = set()
    day, night, nrh, hours = v["dayTemp"], v["nightTemp"], v["nightRH"], v["humidHours"]
    if day >= 30: out.add(("HeatStress", None))
    if day <= 10 or night <= 10: out.add(("ColdStress", None))
    if day > 26: out.add(("TemperatureHigh", None))
    if day < 24: out.add(("TemperatureLow", None))
    if night > 18: out.add(("NightTemperatureHigh", None))
    if night < 13: out.add(("NightTemperatureLow", None))
    if radiation >= 60 and v["co2"] < (1000 if radiation >= 281 else 500): out.add(("CO2Low", None))
    if not 2.0 <= v["feedEC"] <= 2.5: out.add(("FeedECOut", None))
    if not 2.0 <= v["drainEC"] <= 3.0: out.add(("DrainECOut", None))
    if not 6.0 <= v["drainPH"] <= 6.5: out.add(("DrainPHOut", None))
    if not 20 <= v["drainRate"] <= 30: out.add(("DrainRateOut", None))
    if nrh >= 90 and 17 <= night <= 24 and hours >= 6: out.add(("GrayMoldRisk", None))
    if nrh >= 85 and 18 <= night <= 27 and hours >= 6: out.add(("LeafMoldRisk", None))
    if nrh >= 90 and 15.6 <= night <= 25.6 and hours >= 10: out.add(("LateBlightRisk", None))
    if day >= 28: out.add(("WhiteflyWeather", None))
    for number, after in active:
        if -2 <= after <= 5 and (day >= 30 or night >= 20 or night <= 10): out.add(("PoorFruitSetRisk", number))
        if 6 <= after <= 30 and (night >= 20 or radiation < 281): out.add(("HollowRisk", number))
        if 6 <= after <= 30 and (day >= 30 or v["drainEC"] > 3.0 or v["drainRate"] < 20): out.add(("BlossomEndRotRisk", number))
        if 31 <= after <= 90 and (v["dayRH"] >= 70 or v["drainEC"] > 3.0): out.add(("CrackingRisk", number))
    if night <= 12: out.add(("MalformedFruitRisk", None))
    return out


def expected_devices(v, radiation, active):
    """지금 값에서 나와야 하는 장치 명령 {(장치, 시간대)}. 판단을 거치지 않고 값에서 바로 계산한다."""
    day, night, nrh, hours = v["dayTemp"], v["nightTemp"], v["nightRH"], v["humidHours"]
    coloring = any(31 <= after <= 90 for _, after in active)
    mold = hours >= 6 and (nrh >= 90 and 17 <= night <= 24 or nrh >= 85 and 18 <= night <= 27)
    blight = hours >= 10 and nrh >= 90 and 15.6 <= night <= 25.6
    out = set()
    if day > 26 or coloring and v["dayRH"] >= 70: out.add(("RoofVent", "낮"))
    if night > 18 or mold or blight: out.add(("RoofVent", "밤"))
    if day >= 30: out.add(("ShadeScreen", "낮"))
    if day < 24: out.add(("Heater", "낮"))
    if night < 13 or blight: out.add(("Heater", "밤"))
    if radiation >= 60 and v["co2"] < (1000 if radiation >= 281 else 500) and ("RoofVent", "낮") not in out: out.add(("CO2Supplier", "낮"))
    return out


def environment(e, trials=150, seed=7):
    """경계값 근처를 섞은 무작위 센서 값."""
    rng = random.Random(seed)
    picks = {"dayTemp": [9, 10, 18, 23.9, 24, 26, 26.1, 28, 29.9, 30, 33], "nightTemp": [8, 10, 10.1, 12, 12.1, 16, 17, 18, 20, 24, 25.6, 27, 28],
             "dayRH": [55, 69.9, 70, 85], "nightRH": [70, 84.9, 85, 89.9, 90, 95], "humidHours": [0, 5.9, 6, 9.9, 10, 14],
             "co2": [300, 499, 500, 999, 1000, 1400], "feedEC": [1.9, 2.0, 2.5, 2.6], "drainEC": [1.9, 2.0, 3.0, 3.1, 4.0],
             "drainPH": [5.9, 6.0, 6.5, 6.6], "drainRate": [15, 19.9, 20, 30, 31]}
    e.reset()
    active = {z: [(int(t["number"]), TODAY - int(t["floweredDay"])) for t in trusses if t["zone"] == z and not t["harvestedDay"]] for z in ZONES}
    count = 0
    for trial in range(trials):
        manual = {z: rng.choice([None, None, "Vent", "Heater"]) for z in ZONES}    # 가끔 장치 하나를 수동으로 둔다
        for z in ZONES:
            for name in ("Vent", "Heater"):
                e.g.set((TOM[name + z], TOM.hasMode, TOM.ManualMode if manual[z] == name else TOM.AutoMode))
        values = {z: {k: rng.choice(c) for k, c in picks.items()} for z in ZONES}
        radiation = rng.choice([30, 59, 60, 150, 280, 280.9, 281, 600])
        e.set({"zones": values, "radiation": radiation})
        for z in ZONES:
            got = {(f["type"], f["truss"]) for f in e.findings(z) if f["group"] != "work"}
            want = expected_findings(values[z], radiation, active[z])
            moving = {(d["kind"], c["when"]) for d in e.devices(z) for c in d["commands"]}
            right = {x for x in expected_devices(values[z], radiation, active[z]) if x[0] != {"Vent": "RoofVent", "Heater": "Heater"}.get(manual[z])}
            if moving != right:
                fail(f"장치 {trial}{z}: 더 움직임 {sorted(moving - right)} / 안 움직임 {sorted(right - moving)} {values[z]} 수동 {manual[z]}")
            count += 2
            if got != want:
                fail(f"환경 {trial}{z}: 더 나옴 {sorted(got - want, key=str)} / 빠짐 {sorted(want - got, key=str)} {values[z]} 일사 {radiation}")
    return count


def robustness(e):
    """망가뜨리려는 입력."""
    done = 0

    def expect(ok, text):
        nonlocal done
        done += 1
        if not ok:
            fail("견고성: " + text)

    for bad in ({"zones": {"A": {"nightRH": 500}}}, {"zones": {"A": {"dayTemp": -80}}}, {"radiation": -5},
                {"zones": {"A": {"dayTemp": float("nan")}}}, {"zones": {"A": {"co2": float("inf")}}},
                {"zones": {"A": {"dayTemp": 28, "nightTemp": 999}}}):
        e.reset()
        try:
            e.set(bad)
            expect(False, f"이상한 값을 받음 {bad}")
        except ValueError:
            expect(e.inputs["A"]["dayTemp"] == 25, f"거절하면서 일부를 반영함 {bad}")
    e.reset()
    expect(e.flower("A") and not e.flower("A"), "같은 날 새 화방이 두 개 생김")
    expect(not e.flower("C"), "없는 구역에 화방이 생김")
    expect(not e.report("A", 99, "PoorSet") and not e.report("A", 9, "Nothing"), "없는 화방·증상을 받음")
    expect(not e.harvest("A", 12, "G_red"), "갓 핀 화방을 수확함")
    expect(not e.switch("VentA", True), "자동 장치를 사람이 켬")
    expect(not e.set_mode("Nothing", "ManualMode") and not e.set_mode("VentA", "Broken"), "없는 장치·방식을 받음")
    expect(e.set_mode("VentA", "ManualMode") and e.switch("VentA", True) and e.devices("A")[0]["on"], "수동 장치를 켤 수 없음")
    expect(e.set_mode("VentA", "AutoMode") and not e.devices("A")[0]["on"], "자동으로 되돌려도 켜진 채로 있음")
    expect(e.harvest("B", 1, "G_red") and not e.harvest("B", 1, "G_red"), "같은 화방을 두 번 수확함")
    e.reset()
    e.next_day(30)
    e.next_day(30)
    for z in ZONES:
        for t in e.snapshot()["zones"][z]["trusses"]:
            e.harvest(z, t["number"], "G_red")
    try:
        s = e.snapshot()
        expect(all(d["target"] is None for d in s["zones"].values()), "달린 화방이 없는데 목표 기온이 있음")
    except Exception as error:
        expect(False, f"모두 수확하면 오류: {error}")
    expect(all("-" not in f["reason"].split(":")[0] for d in e.snapshot()["zones"].values() for f in d["findings"] if f["type"] == "ToppingDue"),
           "종료일 뒤에 음수 일수 표시")
    return done


def main():
    e = Engine()
    results = [("익음 진행률", progress(e)), ("원인 추적", diagnosis(e)), ("지금 값 판단과 장치 명령 (무작위)", environment(e)), ("이상 입력", robustness(e))]
    for name, count in results:
        print(f"{name}: {count}건 확인")
    for text in failures[:25]:
        print("  실패", text)
    print(f"총 {sum(c for _, c in results)}건, 불일치 {len(failures)}건")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

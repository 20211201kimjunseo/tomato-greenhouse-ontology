"""예시 데이터 생성.  python data/make_example.py

실제 농장 데이터가 아니다. 평소에는 기준 안의 값이고, 원인 추적을 시험하려고 사건 세 가지를 일부러 넣었다.
날짜 번호 0 = 2026-08-01, 오늘 = 138 (2026-12-17).
"""
import csv
import math
from pathlib import Path

DATA = Path(__file__).parent
TODAY = 138
FLOWERED = {"A": [31, 40, 48, 57, 66, 75, 85, 94, 104, 114, 124, 134], "B": [82, 91, 100, 109, 118, 127, 136]}
TRANSPLANT = {"A": 29, "B": 80}
FIELDS = ["zone", "day", "dayTemp", "nightTemp", "dayRH", "nightRH", "radiation", "drainEC", "drainRate"]


def wave(day, period, size):
    return size * math.sin(day * 2 * math.pi / period)


def record(zone, day):
    warm = 1.5 if day < 60 else 0.0  # 8~9월은 조금 더 따뜻함
    r = {"zone": zone, "day": day,
         "dayTemp": 24.5 + warm + wave(day, 9, 0.7), "nightTemp": 16.8 + warm + wave(day, 7, 0.6),
         "dayRH": 64 + wave(day, 11, 3), "nightRH": 79 + wave(day, 6, 3), "radiation": 430 + wave(day, 13, 60),
         "drainEC": 2.6 + wave(day, 8, 0.15), "drainRate": 25 + wave(day, 10, 1.5)}
    if zone == "A":
        if 83 <= day <= 86:      # 사건 1: 밤 저온 (A 10화방 분화기)
            r["nightTemp"] = 11.0 + 0.2 * (day % 3)
        if 113 <= day <= 117:    # 사건 2: 환기 불량으로 고온 (A 10화방 개화기)
            r["dayTemp"], r["nightTemp"] = 31.0 + 0.3 * (day % 3), 21.0
        if 128 <= day <= 133:    # 사건 3: 급액 문제 (A 10·11화방 비대기)
            r["drainEC"], r["drainRate"] = 3.9 + 0.1 * (day % 3), 15.0
    return {k: round(v, 1) if isinstance(v, float) else v for k, v in r.items()}


def ripe_days(mean):
    return 0.3292 * mean * mean - 17.376 * mean + 272.64


def ripe_day(zone, flowered, days):
    """개화일 이후 진행률이 1이 되는 날."""
    progress = 0.0
    for d in range(flowered, TODAY):
        r = days[(zone, d)]
        progress += 1 / ripe_days((r["dayTemp"] + r["nightTemp"]) / 2)
        if progress >= 1:
            return d + 1
    return None


def main():
    DATA.mkdir(exist_ok=True)
    days = {(z, d): record(z, d) for z in FLOWERED for d in range(TRANSPLANT[z], TODAY)}
    with open(DATA / "daily.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(days.values())

    with open(DATA / "trusses.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["zone", "number", "floweredDay", "fruitCount", "hormoneCount", "harvestedDay", "ripeness", "leavesRemoved"])
        for zone, flowers in FLOWERED.items():
            for n, flowered in enumerate(flowers, 1):
                fruit = 2 if (zone, n) == ("A", 10) else "" if TODAY - flowered < 5 else 4
                ripe = ripe_day(zone, flowered, days)
                # A구역은 익은 화방을 바로 땄다. B구역 1화방은 아직 따지 않아 '수확할 때'가 된다
                harvested = ripe if zone == "A" and ripe and ripe <= TODAY else ""
                grade = "G_light_red" if harvested else ""
                removed = "true" if harvested and n <= 5 else "false"
                w.writerow([zone, n, flowered, fruit, 1, harvested, grade, removed])
    print(f"일별 기록 {len(days)}건, 화방 {sum(map(len, FLOWERED.values()))}개")


if __name__ == "__main__":
    main()

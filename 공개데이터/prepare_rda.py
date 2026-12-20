"""농촌진흥청 완숙토마토 농가 공개 데이터를 우리 기록 형식으로 바꾼다.

데이터: 농촌진흥청_스마트팜 현장 농가 데이터 (무료, 이용허락범위 제한 없음)  https://www.data.go.kr/data/15108734/fileData.do
python 공개데이터/prepare_rda.py <받은 zip>

만드는 파일 (이 폴더)
  rda_harvest.csv  화방별 개화일, 수확 시작일, 걸린 일수, 그동안의 평균 기온, 지금 규칙·처음 규칙의 계산 일수 (농가 작기 전체)
  rda_daily.csv    엔진에 넣을 농가 1곳의 하루 기록

개화일: 개화수가 처음 0보다 커진 조사일.  수확 시작일: 달린 열매 수가 0이 되기 전 4주 안에서 처음 줄어든 조사일.
(그보다 먼저 줄어든 것은 열매솎기로 본다. 조사가 주 1회라 하루 단위로는 정확하지 않다)
빼는 화방: 조사 첫날 이미 개화(개화일 모름), 열매가 끝까지 남음, 마지막 두 번의 조사에서 없어짐(작기 끝에 걷어냄).
쓰는 농가: 조사 20회 이상, 온실 안 기온 기록 95% 이상, 위 조건의 화방 10개 이상.
엔진에 넣는 농가: 기온·습도·CO₂·일사 기록이 모두 100%인 농가 중 조사 횟수가 가장 많은 곳.
"""
import io
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent
FARM = ["year", "도", "시군", "작기", "농가명"]
PICK = (2022, "경남", "김해", 1, "42")
SUN, HUMID = 5, 85


def before(m):       # 처음 규칙(바꾸기 전): 18℃ 이하 47.5일, 23℃ 이상 37.5일, 사이는 직선
    return 47.5 if m <= 18 else 37.5 if m >= 23 else 47.5 - (m - 18) * 2


def calc(m):         # 지금 규칙(rules/01_progress.rq): 구마모토현 농업연구성과정보 No.1076 (2024)의 식
    return 0.3292 * m * m - 17.376 * m + 272.64


def read(z, *words):
    for info in z.infolist():
        name = info.filename
        if not info.flag_bits & 0x800:
            name = name.encode("cp437").decode("cp949", "replace")
        if name.endswith(".csv") and all(w in name for w in words):
            raw = z.read(info)
            try:
                return pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig", low_memory=False)
            except UnicodeDecodeError:
                return pd.read_csv(io.BytesIO(raw), encoding="cp949", low_memory=False)
    raise FileNotFoundError(words)


def load(path):
    z, grow, env = zipfile.ZipFile(path), [], []
    for year in (2022, 2023, 2024):
        g = read(z, f"완숙토마토_{year}")
        e = read(z, f"{year}_환경", "완숙토마토") if year == 2024 else read(z, f"{year}_환경")
        e = e[e["품목"] == "완숙토마토"].rename(columns=lambda c: "co2" if "CO2" in c.replace(" ", "") else c)
        g["year"], e["year"] = year, year
        grow.append(g); env.append(e)
    g, e = pd.concat(grow), pd.concat(env)
    for c in ("화방번호", "화방별개화수", "화방별착과수"):
        g[c] = pd.to_numeric(g[c], errors="coerce")
    for c in ("온도_내부", "상대습도_내부", "co2", "일사량_외부"):
        e[c] = pd.to_numeric(e[c], errors="coerce")          # 글자가 섞인 칸은 비운다
    g["date"], e["t"] = pd.to_datetime(g["조사일자"], errors="coerce"), pd.to_datetime(e["측정시간"], errors="coerce")
    g["농가명"], e["농가명"] = g["농가명"].astype(str), e["농가명"].astype(str)
    return g, e


def harvests(g):
    surveys, rows = sorted(g.date.dropna().unique()), []
    for (plant, _, number), h in g.dropna(subset=["화방번호"]).groupby(["개체번호", "줄기번호", "화방번호"]):
        h = h.sort_values("date").drop_duplicates("date")
        day, flower, fruit = h.date.tolist(), h["화방별개화수"].to_numpy(float), h["화방별착과수"].to_numpy(float)
        opened = np.where(flower > 0)[0]
        if not len(opened) or day[opened[0]] == surveys[0]:
            continue
        i = opened[0]
        empty = [k for k in range(i + 1, len(fruit)) if fruit[k] == 0 and np.nanmax(fruit[i:k]) > 0]
        if not empty or day[empty[0]] >= surveys[-2]:
            continue
        z = empty[0]
        less = [k for k in range(i + 1, z + 1) if (day[z] - day[k]).days <= 28 and fruit[k] < np.nanmax(fruit[max(i, k - 1):k])]
        rows.append({"plant": plant, "truss": int(number), "flowered": day[i], "harvested": day[less[0] if less else z]})
    return pd.DataFrame(rows)


def daily(e):
    e = e.assign(day=e.t.dt.normalize())
    sun = e["일사량_외부"]
    e["light"] = sun > SUN if sun.notna().mean() > 0.5 else e.t.dt.hour.between(7, 18)
    d, n = e[e.light].groupby("day"), e[~e.light].groupby("day")
    out = pd.DataFrame({"dayTemp": d["온도_내부"].mean(), "nightTemp": n["온도_내부"].mean(), "dayRH": d["상대습도_내부"].mean(), "nightRH": n["상대습도_내부"].mean(),
                        "humidHours": n["상대습도_내부"].apply(lambda v: float((v >= HUMID).sum())), "co2": d["co2"].mean(), "radiation": e.groupby("day")["일사량_외부"].max()})
    out["mean"] = out[["dayTemp", "nightTemp"]].mean(axis=1)
    return out


def ripen(mean, start, f):
    total, k = 0.0, 0
    while total < 1 and k < 150:
        m = mean.get(start + pd.Timedelta(days=k), np.nan)
        if np.isnan(m):
            return np.nan
        total += 1 / f(m); k += 1
    return k


def main(path):
    grow, env = load(path)
    climate = dict(list(env.groupby(FARM)))
    out = []
    for farm, g in grow.groupby(FARM):
        if g.date.nunique() < 20 or farm not in climate:
            continue
        e = climate[farm]
        inside = e[(e.t >= g.date.min()) & (e.t <= g.date.max())]
        if not 0.95 <= inside["온도_내부"].notna().sum() / ((g.date.max() - g.date.min()).days * 24) <= 1.05:
            continue
        h, d = harvests(g), daily(e)
        if len(h) < 10:
            continue
        h["days"] = (h.harvested - h.flowered).dt.days
        h["meanTemp"] = [d["mean"][(d.index >= a) & (d.index < b)].mean() for a, b in zip(h.flowered, h.harvested)]
        h["calc"], h["before"] = [ripen(d["mean"], a, calc) for a in h.flowered], [ripen(d["mean"], a, before) for a in h.flowered]
        h = h.dropna()
        if len(h) < 10:
            continue
        h.insert(0, "farm", " ".join(map(str, farm)))
        out.append(h)
        if farm == PICK:
            d.drop(columns="mean").round(2).to_csv(OUT / "rda_daily.csv", index_label="date")
    out = pd.concat(out).round(2)
    out.to_csv(OUT / "rda_harvest.csv", index=False)
    print(out.farm.nunique(), "농가 작기", len(out), "화방"); print(out[["days", "calc", "before"]].mean().round(1).to_string())


if __name__ == "__main__":
    main(sys.argv[1])

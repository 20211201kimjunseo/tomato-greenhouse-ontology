"""화방 중심 토마토 온실 엔진.

판단은 전부 ontology/*.ttl 과 rules/*.rq 에 있다.
이 파일은 (1) CSV 기록과 화면 입력을 트리플로 바꾸고 (2) 규칙을 순서대로 실행하고 (3) 결과를 읽을 뿐이다.
"""
import csv
import datetime
from decimal import Decimal
from pathlib import Path

from rdflib import Graph, Literal, Namespace, RDF, RDFS, SKOS
from rdflib.plugins.sparql.algebra import translateUpdate
from rdflib.plugins.sparql.parser import parseUpdate

BASE = Path(__file__).parent
TOM = Namespace("http://example.org/tomato#")
SOSA = Namespace("http://www.w3.org/ns/sosa/")
PREFIXES = """PREFIX tom: <http://example.org/tomato#>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX sosa: <http://www.w3.org/ns/sosa/>
"""

ZONES = ["A", "B"]
# 일별 기록의 열 이름(CSV·화면) → 온톨로지 속성
RECORD = {"dayTemp": "hasDayTemp", "nightTemp": "hasNightTemp", "dayRH": "hasDayHumidity", "nightRH": "hasNightHumidity",
          "radiation": "hasRadiation", "drainEC": "hasDrainEC", "drainRate": "hasDrainRate"}
START_DATE = datetime.date(2026, 8, 1)   # 날짜 번호 0
TODAY = 138                              # 2026-12-17
ONTOLOGY_FILES = ("core.ttl", "axioms.ttl", "evidence.ttl", "knowledge.ttl", "devices.ttl", "farm.ttl")

# 화면 입력 이름 → (관측 항목, 화면 이름, 기본값)
INPUTS = {
    "dayTemp": ("DayTemp", "낮 기온", 25.0),
    "nightTemp": ("NightTemp", "밤 기온", 17.0),
    "dayRH": ("DayHumidity", "낮 습도", 65.0),
    "nightRH": ("NightHumidity", "밤 습도", 80.0),
    "humidHours": ("HumidHours", "습한 시간", 2.0),
    "co2": ("CO2", "CO₂", 1100.0),
    "feedEC": ("FeedEC", "급액 EC", 2.3),
    "drainEC": ("DrainEC", "배액 EC", 2.7),
    "drainPH": ("DrainPH", "배액 pH", 6.2),
    "drainRate": ("DrainRate", "배액률", 25.0),
}
# 입력으로 받는 범위 (센서 오류·오타 차단용. 농업 기준이 아니다)
LIMITS = {"dayTemp": (-30, 60), "nightTemp": (-30, 60), "dayRH": (0, 100), "nightRH": (0, 100), "humidHours": (0, 24),
          "co2": (0, 5000), "feedEC": (0, 15), "drainEC": (0, 15), "drainPH": (0, 14), "drainRate": (0, 100),
          "radiation": (0, 1500)}
SYMPTOMS = ["PoorSet", "Malformed", "Hollow", "BlossomEndRot", "Cracking"]
GRADES = ["G_green", "G_breaker", "G_turning", "G_pink", "G_light_red", "G_red"]

RULE_FILES = sorted((BASE / "rules").glob("*.rq"))
RULES = [translateUpdate(parseUpdate(PREFIXES + p.read_text(encoding="utf-8"))) for p in RULE_FILES]


def num(value):
    """측정값은 십진수로 저장한다. 부동소수로 두면 25.6 이 기준 25.6 보다 크다고 비교된다."""
    return Literal(Decimal(str(float(value))))


def short(node):
    return str(node).split("#")[-1]


def date_text(day):
    d = START_DATE + datetime.timedelta(days=int(float(day)))
    return f"{d.month}/{d.day}"


def read_csv(name):
    with open(BASE / "data" / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Engine:
    _base = None   # 온톨로지와 CSV를 읽은 결과 (초기화를 빠르게)

    def __init__(self):
        self.reset()

    # ── 불러오기 ───────────────────────────────────
    def _load_base(self):
        g = Graph()
        for name in ONTOLOGY_FILES:
            g.parse(BASE / "ontology" / name, format="turtle")
        for row in read_csv("daily.csv"):
            self._add_record(g, row["zone"], int(row["day"]), row)
        for row in read_csv("trusses.csv"):
            t = self._add_truss(g, row["zone"], int(row["number"]), int(row["floweredDay"]))
            for key, prop in (("fruitCount", TOM.hasFruitCount), ("hormoneCount", TOM.hasHormoneCount)):
                if row[key]:
                    g.add((t, prop, Literal(int(row[key]))))
            if row["harvestedDay"]:
                g.add((t, TOM.hasHarvestDay, Literal(int(row["harvestedDay"]))))
                self._add_lot(g, row["zone"], int(row["number"]), int(row["harvestedDay"]), row["ripeness"])
            g.add((t, TOM.hasLeavesRemoved, Literal(row["leavesRemoved"] == "true")))
        return [triple for triple in g]

    def reset(self):
        if Engine._base is None:
            Engine._base = self._load_base()
        self.g = Graph()
        self.g.bind("tom", TOM)
        self.g.bind("sosa", SOSA)
        for triple in Engine._base:
            self.g.add(triple)
        self.today = TODAY
        self.inputs = {z: {**{k: v[2] for k, v in INPUTS.items()}, "online": True} for z in ZONES}
        self.radiation = 500.0
        self.refresh()

    def _add_record(self, g, zone, day, values):
        r = TOM[f"rec_{zone}_{day}"]
        g.add((r, RDF.type, TOM.DayRecord))
        g.add((r, TOM.recordsZone, TOM[zone]))
        g.add((r, TOM.hasDay, Literal(day)))
        for key in RECORD:
            g.add((r, TOM[RECORD[key]], num(values[key])))
        mean = round((float(values["dayTemp"]) + float(values["nightTemp"])) / 2, 2)
        g.add((r, TOM.hasMeanTemp, num(mean)))

    def _add_truss(self, g, zone, number, flowered):
        t = TOM[f"{zone}_{number}"]
        g.add((t, RDF.type, TOM.Truss))
        g.add((t, RDFS.label, Literal(f"{zone}구역 {number}화방")))
        g.add((t, TOM.isInZone, TOM[zone]))
        g.add((t, TOM.hasNumber, Literal(number)))
        g.add((t, TOM.hasFloweringDay, Literal(flowered)))
        return t

    def _add_lot(self, g, zone, number, day, grade):
        lot = TOM[f"lot_{zone}_{number}"]
        g.add((lot, RDF.type, TOM.HarvestLot))
        g.add((lot, RDFS.label, Literal(f"{zone}{number} 로트")))
        g.add((lot, TOM.isPickedFrom, TOM[f"{zone}_{number}"]))
        g.add((lot, TOM.hasHarvestDay, Literal(day)))
        g.add((lot, TOM.hasRipeness, TOM[grade]))

    # ── 지금 값 → 관측 트리플 ───────────────────────
    def _observe(self, key, sensor, target, prop, value):
        obs = TOM[f"obs_{key}"]
        self.g.add((obs, RDF.type, SOSA.Observation))
        self.g.add((obs, SOSA.madeBySensor, TOM[sensor]))
        self.g.add((obs, SOSA.hasFeatureOfInterest, TOM[target]))
        self.g.add((obs, SOSA.observedProperty, TOM[prop]))
        self.g.add((obs, SOSA.hasSimpleResult, num(value)))

    def refresh(self):
        g = self.g
        for obs in list(g.subjects(RDF.type, SOSA.Observation)):
            g.remove((obs, None, None))
        g.add((TOM.Today, RDF.type, TOM.Clock))
        g.set((TOM.Today, TOM.hasDay, Literal(self.today)))
        for z, data in self.inputs.items():
            g.set((TOM[f"Sensor{z}"], TOM.isOnline, Literal(bool(data["online"]))))
            if data["online"]:   # 꺼진 센서는 관측을 만들지 않는다
                for key, (prop, _, _) in INPUTS.items():
                    self._observe(f"{z}_{key}", f"Sensor{z}", z, prop, data[key])
        for z, data in self.inputs.items():   # 일사 센서는 온실에 하나, 구역마다 같은 값
            if data["online"]:
                self._observe(f"{z}_radiation", "Pyranometer", z, "Radiation", self.radiation)
        for rule in RULES:
            g.update(rule)

    # ── 사람이 하는 입력 ───────────────────────────
    def set(self, changes):
        """전부 확인한 뒤에 반영한다. 하나라도 이상하면 아무것도 바꾸지 않는다."""
        def number(key, value, name):
            low, high = LIMITS[key]
            value = float(value)
            if not low <= value <= high:   # NaN 도 여기서 걸린다
                raise ValueError(f"{name} 값은 {low}~{high} 사이여야 합니다")
            return value

        updates = []
        for z, data in changes.get("zones", {}).items():
            for key, value in data.items():
                if z in self.inputs and key in self.inputs[z]:
                    updates.append((z, key, bool(value) if key == "online" else number(key, value, INPUTS[key][1])))
        radiation = number("radiation", changes["radiation"], "일사량") if "radiation" in changes else self.radiation
        for z, key, value in updates:
            self.inputs[z][key] = value
        self.radiation = radiation
        self.refresh()

    def next_day(self, days=1):
        """지금 값이 하루 동안 이어졌다고 보고 일별 기록을 남긴다. 센서가 꺼진 구역은 기록이 없다."""
        for _ in range(max(0, min(int(days), 30))):
            for z, data in self.inputs.items():
                if data["online"]:
                    self._add_record(self.g, z, self.today, {**data, "radiation": self.radiation})
            self.today += 1
        self.refresh()

    def truss(self, zone, number):
        node = TOM[f"{zone}_{int(number)}"]
        return node if (node, RDF.type, TOM.Truss) in self.g else None

    def stage_of(self, node):
        stage = self.g.value(node, TOM.isAtStage)
        return short(stage) if stage else None

    def flower(self, zone):
        """새 화방이 (절반쯤) 피었다고 기록."""
        if zone not in ZONES:
            return False
        trusses = list(self.g.subjects(TOM.isInZone, TOM[zone]))
        if any(int(self.g.value(t, TOM.hasFloweringDay)) >= self.today for t in trusses):
            return False
        numbers = [int(self.g.value(t, TOM.hasNumber)) for t in trusses]
        node = self._add_truss(self.g, zone, max(numbers, default=0) + 1, self.today)
        self.g.add((node, TOM.hasLeavesRemoved, Literal(False)))
        self.refresh()
        return True

    def set_fruit(self, zone, number, count):
        node = self.truss(zone, number)
        if node is not None:
            self.g.set((node, TOM.hasFruitCount, Literal(max(0, int(count)))))
            self.refresh()

    def report(self, zone, number, symptom):
        node = self.truss(zone, number)
        if node is None or symptom not in SYMPTOMS:
            return False
        self._add_report(TOM[f"rep_{zone}_{int(number)}_{symptom}"], node, symptom)
        self.refresh()
        return True

    def _add_report(self, rep, node, symptom):
        self.g.add((rep, RDF.type, TOM.SymptomReport))
        self.g.add((rep, TOM.reportsSymptom, TOM[symptom]))
        self.g.add((rep, TOM.isReportedOn, node))
        self.g.add((rep, TOM.hasDay, Literal(self.today)))

    def diagnose_if(self, zone, number):
        """그 화방에 장해가 나왔다면 원인이 무엇인지, 장해마다 하나씩. 발견 기록은 남기지 않는다."""
        node = self.truss(zone, number)
        if node is None:
            return []
        reports = {s: TOM[f"rep_{zone}_{int(number)}_{s}"] for s in SYMPTOMS}
        new = [s for s, rep in reports.items() if (rep, RDF.type, TOM.SymptomReport) not in self.g]
        for s in new:
            self._add_report(reports[s], node, s)
        self.refresh()
        found = [d for d in self.diagnoses() if (d["zone"], d["truss"]) == (zone, int(number))]
        for s in new:
            self.g.remove((reports[s], None, None))
        self.refresh()
        return found

    def harvest(self, zone, number, grade):
        node = self.truss(zone, number)
        if node is None or grade not in GRADES or self.stage_of(node) not in ("Coloring", "Harvestable"):
            return False
        self.g.set((node, TOM.hasHarvestDay, Literal(self.today)))
        self._add_lot(self.g, zone, int(number), self.today, grade)
        self.refresh()
        return True

    def done(self, action, zone, number=None):
        """사람이 작업을 마쳤다고 기록."""
        if action == "Top":
            for cycle in self.g.subjects(TOM.isGrownIn, TOM[zone]):
                self.g.set((cycle, TOM.isTopped, Literal(True)))
        node = self.truss(zone, number) if number is not None else None
        if action == "RemoveLeaves" and node is not None:
            self.g.set((node, TOM.hasLeavesRemoved, Literal(True)))
        if action == "Thin" and node is not None:
            self.g.set((node, TOM.hasFruitCount, Literal(int(float(self.g.value(TOM.MaxFruit, TOM.hasLimitValue))))))
        self.refresh()

    def set_mode(self, device, mode):
        """장치를 자동/수동으로 바꾼다. 수동으로 바꾸면 꺼진 상태에서 시작한다."""
        node = TOM[str(device)]
        if (node, TOM.isInstalledIn, None) not in self.g or mode not in ("AutoMode", "ManualMode"):
            return False
        self.g.set((node, TOM.hasMode, TOM[mode]))
        self.g.remove((node, TOM.isSwitchedOn, None))
        if mode == "ManualMode":
            self.g.add((node, TOM.isSwitchedOn, Literal(False)))
        self.refresh()
        return True

    def switch(self, device, on):
        """수동 장치를 사람이 켜고 끈다. 자동 장치는 규칙만 움직인다."""
        node = TOM[str(device)]
        if (node, TOM.hasMode, TOM.ManualMode) not in self.g:
            return False
        self.g.set((node, TOM.isSwitchedOn, Literal(bool(on))))
        return True

    def add_ttl(self, text):
        """지식을 트리플로 덧붙인다 (규칙과 코드는 그대로)."""
        head = "@prefix tom: <http://example.org/tomato#> .\n@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        self.g.parse(data=head + text, format="turtle")
        self.refresh()

    def replace(self, subject, predicate, value):
        """기준값 하나를 바꾼다."""
        self.g.set((TOM[subject], TOM[predicate], Literal(value)))
        self.refresh()

    def apply(self, step):
        """시나리오 한 단계 (화면 입력과 같은 동작)."""
        do = step["do"]
        if do == "set":
            self.set(step)
        elif do == "next":
            self.next_day(step["days"])
        elif do == "report":
            return self.report(step["zone"], step["truss"], step["symptom"])
        elif do == "harvest":
            return self.harvest(step["zone"], step["truss"], step["grade"])
        elif do == "flower":
            return self.flower(step["zone"])
        elif do == "fruit":
            self.set_fruit(step["zone"], step["truss"], step["count"])
        elif do == "done":
            self.done(step["action"], step["zone"], step.get("truss"))
        elif do == "mode":
            return self.set_mode(step["device"], step["mode"])
        elif do == "switch":
            return self.switch(step["device"], step["on"])
        elif do == "ttl":
            self.add_ttl(step["text"])
        elif do == "replace":
            self.replace(step["subject"], step["predicate"], step["value"])
        return True

    # ── 조회 ───────────────────────────────────────
    def label(self, node):
        value = self.g.value(node, RDFS.label)
        return str(value) if value is not None else short(node)

    def select(self, sparql):
        result = self.g.query(PREFIXES + sparql)
        columns = [str(v) for v in result.vars]
        rows = [["" if row[i] is None else short(row[i]) if str(row[i]).startswith(str(TOM)) else str(row[i])
                 for i in range(len(columns))] for row in result]
        return columns, rows

    def sources(self, nodes, relation=TOM.hasBasis):
        out = {}
        for node in nodes:
            for src in self.g.objects(node, relation):
                url = self.g.value(src, TOM.hasUrl)
                out[short(src)] = {"id": short(src), "label": self.label(src), "url": str(url or ""),
                                   "level": self.label(self.g.value(src, TOM.hasCheckLevel))}
        last = {"S_applied": 1, "S_design": 2}     # 문헌을 먼저, 이 프로젝트가 정한 것은 뒤에
        return [out[k] for k in sorted(out, key=lambda k: (last.get(k, 0), k))]

    def state_of(self, z):
        state = self.g.value(TOM[z], TOM.hasState)
        return short(state) if state else None

    def is_a(self, cls, parent):
        """cls 가 parent 의 하위 분류인가 (몇 단계 아래여도)."""
        return parent in self.g.transitive_objects(cls, RDFS.subClassOf)

    def findings(self, z):
        g = self.g
        result = []
        for f in set(g.subjects(TOM.concernsZone, TOM[z])):
            kind = g.value(f, RDF.type)
            if (kind, TOM.hasPriority, None) not in g:
                continue
            truss = g.value(f, TOM.concernsTruss)
            later = g.value(f, TOM.hasOnsetNote)
            result.append({
                "type": short(kind), "label": self.label(kind), "priority": int(g.value(kind, TOM.hasPriority)),
                "group": "work" if self.is_a(kind, TOM.WorkDue) else
                         "risk" if self.is_a(kind, TOM.Risk) else
                         "fault" if kind == TOM.SensorFault else "deviation",
                "truss": int(g.value(truss, TOM.hasNumber)) if truss else None,
                "reason": " · ".join(sorted({str(r) for r in g.objects(f, TOM.hasReason)})),
                "later": str(later) if later else "",
                "basis": self.sources([f]),
            })
        return sorted(result, key=lambda x: (x["priority"], x["truss"] or 0, x["type"]))

    def actions(self, z):
        g = self.g
        out = []
        for r in g.subjects(TOM.isForZone, TOM[z]):
            if (r, RDF.type, TOM.Recommendation) not in g:
                continue
            action = g.value(r, TOM.suggestsAction)
            device = next((d for d in g.subjects(TOM.isInstalledIn, TOM[z])
                           if (g.value(d, RDF.type), TOM.performsAction, action) in g), None)
            causes = list(g.objects(r, TOM.isBasedOn))
            kinds = [g.value(f, RDF.type) for f in causes]
            out.append({
                "action": short(action), "label": self.label(action),
                "priority": min(int(g.value(k, TOM.hasPriority)) for k in kinds),
                "because": sorted({self.label(k) for k in kinds}),
                "trusses": sorted({int(g.value(t, TOM.hasNumber)) for f in causes for t in g.objects(f, TOM.concernsTruss)}),
                "held": (r, TOM.isSuppressed, Literal(True)) in g,
                "why": str(g.value(r, TOM.hasReason) or ""),
                "when": self.parts(r),
                "device": self.label(g.value(device, RDF.type)) if device else "",      # 장치가 하는 일인가, 사람이 하는 일인가
                "auto": device is not None and (device, TOM.hasMode, TOM.AutoMode) in g,
            })
        return sorted(out, key=lambda x: (x["priority"], x["action"]))

    def parts(self, node):
        return [name for part, name in (("DayTime", "낮"), ("NightTime", "밤")) if (node, TOM.hasDayPart, TOM[part]) in self.g]

    def devices(self, z):
        """구역의 장치: 운전 방식, 설정값, 지금 내려간 명령과 그 이유."""
        g = self.g
        out = []
        for d in g.subjects(TOM.isInstalledIn, TOM[z]):
            commands = []
            for act in g.subjects(SOSA.madeByActuator, d):
                part = g.value(act, TOM.hasDayPart)
                causes = [f for r in g.objects(act, TOM.isOrderedBy) for f in g.objects(r, TOM.isBasedOn)
                          if (f, TOM.hasDayPart, part) in g or (f, TOM.hasDayPart, None) not in g]
                commands.append({"when": self.label(part), "because": sorted({self.label(g.value(f, RDF.type)) for f in causes})})
            settings = []
            for s in g.subjects(TOM.isSetpointOf, d):
                prop = g.value(s, TOM.constrainsProperty)
                settings.append({"when": "낮" if (prop, TOM.hasDayPart, TOM.DayTime) in g else "밤", "prop": short(prop),
                                 "value": float(g.value(s, TOM.hasSetValue)), "unit": "ppm" if prop == TOM.CO2 else "℃"})
            kind = g.value(d, RDF.type)
            out.append({"id": short(d), "kind": short(kind), "label": self.label(kind), "auto": (d, TOM.hasMode, TOM.AutoMode) in g,
                        "on": bool(commands) or (d, TOM.isSwitchedOn, Literal(True)) in g,
                        "commands": sorted(commands, key=lambda c: c["when"]), "settings": sorted(settings, key=lambda c: c["when"])})
        order = ["RoofVent", "ShadeScreen", "Heater", "CO2Supplier"]
        return sorted(out, key=lambda x: (order.index(x["kind"]) if x["kind"] in order else 9, x["id"]))

    def bands(self, z):
        """센서 항목마다 지금 알맞은 범위 (계기판의 눈금 띠). 전부 온톨로지에서 읽는다."""
        g = self.g
        number = lambda node, prop: float(g.value(node, prop))
        tol = number(TOM.Tolerance, TOM.hasLimitValue)
        span = lambda node, extra=0: {"min": number(node, TOM.hasMinValue) - extra, "max": number(node, TOM.hasMaxValue) + extra}
        out = {"nightTemp": span(TOM.R_night, tol), "feedEC": span(TOM.R_feedEC), "drainEC": span(TOM.R_drainEC),
               "drainPH": span(TOM.R_drainPH), "drainRate": span(TOM.R_drainRate),
               "dayRH": {"below": number(TOM.CrackRH, TOM.hasLimitValue)}, "nightRH": {"below": number(TOM.LeafMoldRH, TOM.hasLimitValue)}}
        if g.value(TOM[z], TOM.hasTargetMin) is not None:
            out["dayTemp"] = {"min": number(TOM[z], TOM.hasTargetMin) - tol, "max": number(TOM[z], TOM.hasTargetMax) + tol}
        out["radiation"] = {"min": number(TOM.SunnyRadiation, TOM.hasLimitValue), "max": 1500}     # 광포화점 이상이면 빛이 넉넉한 날
        if self.radiation >= number(TOM.CloudyRadiation, TOM.hasLimitValue):
            out["co2"] = span(TOM.R_co2_sunny if self.radiation >= number(TOM.SunnyRadiation, TOM.hasLimitValue) else TOM.R_co2_cloudy)
        return out

    def history(self, z, days=30):
        """최근 일별 기록 (그래프용). 기록 없는 날은 빠진 채로 둔다."""
        g = self.g
        out = []
        for r in g.subjects(TOM.recordsZone, TOM[z]):
            day = int(g.value(r, TOM.hasDay))
            if day >= self.today - days:
                out.append({"day": day, "date": date_text(day), **{k: float(g.value(r, TOM[p])) for k, p in RECORD.items()}})
        return sorted(out, key=lambda x: x["day"])

    def trusses(self, z, findings):
        g = self.g
        out = []
        for t in g.subjects(TOM.isInZone, TOM[z]):
            number = int(g.value(t, TOM.hasNumber))
            stage = g.value(t, TOM.isAtStage)
            value = lambda p: g.value(t, TOM[p])   # p = 속성 이름
            expect = ""
            if value("hasExpectedStartDay") is not None:
                expect = f"{date_text(value('hasExpectedStartDay'))} ~ {date_text(value('hasExpectedEndDay'))}"
            out.append({
                "number": number, "stage": short(stage), "stageLabel": self.label(stage),
                "flowered": date_text(value("hasFloweringDay")), "daysAfter": int(value("hasDaysAfterFlowering")),
                "progress": round(min(float(value("hasProgress")), 1.0), 2),
                "gapDays": int(float(value("hasGapDays"))),
                "fruit": None if value("hasFruitCount") is None else int(value("hasFruitCount")),
                "expect": expect,
                "days": {k: None if value(p) is None else int(float(value(p))) for k, p in
                         (("flowered", "hasFloweringDay"), ("from", "hasExpectedStartDay"), ("to", "hasExpectedEndDay"), ("harvested", "hasHarvestDay"))},
                "harvested": date_text(value("hasHarvestDay")) if value("hasHarvestDay") is not None else "",
                "risks": [f["label"] for f in findings if f["truss"] == number and f["group"] == "risk"],
                "work": [f["label"] for f in findings if f["truss"] == number and f["group"] == "work"],
            })
        return sorted(out, key=lambda x: x["number"])

    def diagnoses(self):
        g = self.g
        out = []
        for rep in sorted(g.subjects(RDF.type, TOM.SymptomReport), key=str):
            truss = g.value(rep, TOM.isReportedOn)
            symptom = g.value(rep, TOM.reportsSymptom)
            zone = g.value(truss, TOM.isInZone)
            flowered = int(g.value(truss, TOM.hasFloweringDay))
            checks = []
            for k in g.subjects(TOM.answersReport, rep):
                rule = g.value(k, TOM.appliesRule)
                period = g.value(rule, TOM.occursDuring)
                start = flowered + int(g.value(period, TOM.hasStartOffset))
                end = min(flowered + int(g.value(period, TOM.hasEndOffset)), self.today - 1)
                if g.value(truss, TOM.hasHarvestDay) is not None:
                    end = min(end, int(g.value(truss, TOM.hasHarvestDay)) - 1)
                status = self.label(g.value(k, TOM.hasStatus))
                detail = str(g.value(k, TOM.hasRecordSummary) or "")
                hit, recorded = g.value(k, TOM.hasMatchedDays), g.value(k, TOM.hasRecordedDays)
                if recorded is not None:
                    hit, recorded = int(float(hit)), int(recorded)
                    prop = g.value(rule, TOM.checksProperty)
                    limit = g.value(rule, TOM.hasLowerThreshold) or g.value(rule, TOM.hasUpperThreshold)
                    side = "이상" if g.value(rule, TOM.hasLowerThreshold) is not None else "이하"
                    name = self.label(prop).split("(")[0]
                    if recorded == 0:
                        detail = "그 기간의 기록이 없음"
                    elif hit:
                        first, last = date_text(g.value(k, TOM.hasFirstMatchDay)), date_text(g.value(k, TOM.hasLastMatchDay))
                        detail = (f"{name} {float(limit):g} {side}인 날 {hit}일 ({first}~{last}), "
                                  f"가장 심한 값 {float(g.value(k, TOM.hasExtremeValue)):g}")
                    else:
                        detail = f"{name} {float(limit):g} {side}인 날 없음 (기록 {recorded}일)"
                    missing = (end - start + 1) - recorded
                    if recorded and missing > 0:
                        detail += f" · 기록 없는 날 {missing}일은 확인 못 함"
                checks.append({
                    "cause": self.label(rule), "status": status, "detail": detail,
                    "period": self.label(period),
                    "dates": f"{date_text(start)}~{date_text(end)}" if end >= start else "아직 오지 않음",
                    "basis": self.sources([rule, period]),
                })
            order = {"기록에서 확인": 0, "확인 불가": 1, "기록에 없음": 2}
            out.append({
                "zone": short(zone), "truss": int(g.value(truss, TOM.hasNumber)),
                "symptom": self.label(symptom), "later": str(g.value(symptom, TOM.hasOnsetNote)),
                "checks": sorted(checks, key=lambda c: (order[c["status"]], c["cause"])),
            })
        return out

    def lots(self):
        columns, rows = self.select((BASE / "queries" / "cq07_lots.rq").read_text(encoding="utf-8"))
        history = {(r[0], r[1]): r for r in
                   self.select((BASE / "queries" / "cq08_lot_history.rq").read_text(encoding="utf-8"))[1]}
        out = []
        for zone, truss, day, ripeness, market in rows:
            h = history.get((zone, truss), [zone, truss, 0, 0, 0, 0])
            out.append({"zone": zone, "truss": int(truss), "date": date_text(day), "ripeness": ripeness,
                        "market": market, "hotDays": int(float(h[2])), "coldNights": int(float(h[3])),
                        "highECDays": int(float(h[4]))})
        return out

    def snapshot(self):
        g = self.g
        zones = {}
        for z in ZONES:
            node = TOM[z]
            state = self.state_of(z)
            findings = self.findings(z)
            zones[z] = {
                "label": self.label(node), "state": state, "stateLabel": self.label(TOM[state]),
                "inputs": self.inputs[z],
                "target": None if g.value(node, TOM.hasTargetMin) is None else {
                    "min": float(g.value(node, TOM.hasTargetMin)), "max": float(g.value(node, TOM.hasTargetMax)),
                    "reason": str(g.value(node, TOM.hasTargetReason)), "basis": self.sources([node], TOM.hasTargetBasis)},
                "night": {"min": float(g.value(TOM.R_night, TOM.hasMinValue)), "max": float(g.value(TOM.R_night, TOM.hasMaxValue)),
                          "basis": self.sources([TOM.R_night])},
                "devices": self.devices(z), "bands": self.bands(z),
                "findings": findings, "actions": self.actions(z), "trusses": self.trusses(z, findings),
            }
        return {"today": self.today, "date": str(START_DATE + datetime.timedelta(days=self.today)), "radiation": self.radiation,
                "zones": zones, "diagnoses": self.diagnoses(), "lots": self.lots(), "triples": len(g),
                "symptoms": [{"id": s, "label": self.label(TOM[s])} for s in SYMPTOMS],
                "grades": [{"id": s, "label": self.label(TOM[s])} for s in GRADES]}

    def evidence(self):
        """모든 기준·원인 규칙과 그 근거."""
        g = self.g
        out = []
        groups = [("Range", "적정 범위"), ("Limit", "한계값"), ("CauseRule", "원인 규칙"), ("Period", "민감 시기"),
                  ("Symptom", "장해"), ("RipenessGrade", "익음 단계")]
        for cls, group in groups:
            for node in g.subjects(RDF.type, TOM[cls]):
                if g.value(node, TOM.hasLimitValue) is not None:
                    value = f"{float(g.value(node, TOM.hasLimitValue)):g}"
                elif g.value(node, TOM.hasMinValue) is not None:
                    value = f"{float(g.value(node, TOM.hasMinValue)):g} ~ {float(g.value(node, TOM.hasMaxValue)):g}"
                elif g.value(node, TOM.hasLowerThreshold) is not None:
                    value = f"{float(g.value(node, TOM.hasLowerThreshold)):g} 이상"
                elif g.value(node, TOM.hasUpperThreshold) is not None:
                    value = f"{float(g.value(node, TOM.hasUpperThreshold)):g} 이하"
                else:
                    value = str(g.value(node, TOM.hasColorDescription) or g.value(node, TOM.hasOnsetNote) or "")
                label = self.label(node)
                if cls == "CauseRule":
                    label = f"{self.label(g.value(node, TOM.isCauseOf)).split('(')[0]} ← {label}"
                prop, period = g.value(node, TOM.checksProperty), g.value(node, TOM.occursDuring)
                out.append({"prop": self.label(prop) if prop else "", "period": self.label(period) if period else "", "group": group, "item": label, "alt": str(g.value(node, SKOS.altLabel) or ""), "value": value, "basis": self.sources([node]), "why": str(g.value(node, TOM.hasRationale) or "")})
        order = [name for _, name in groups]
        return sorted(out, key=lambda x: (order.index(x["group"]), x["item"]))

    def explain(self, z, number):
        """화방 하나에 관한 트리플."""
        node = self.truss(z, number)
        if node is None:
            return {"triples": []}
        nm = self.g.namespace_manager
        subjects = [node] + sorted(self.g.subjects(TOM.concernsTruss, node), key=str) + sorted(self.g.subjects(TOM.isReportedOn, node), key=str) + sorted(self.g.subjects(TOM.isPickedFrom, node), key=str)
        lines = []
        for s in subjects:
            for p, o in sorted(self.g.predicate_objects(s), key=lambda x: str(x)):
                lines.append(f"{s.n3(nm)} {'a' if p == RDF.type else p.n3(nm)} {o.n3(nm)} .")
        return {"triples": lines}

    def queries(self):
        result = []
        for path in sorted((BASE / "queries").glob("*.rq")):
            text = path.read_text(encoding="utf-8")
            columns, rows = self.select(text)
            result.append({"title": text.splitlines()[0].lstrip("# "), "file": path.name,
                           "sparql": text, "columns": columns, "rows": rows})
        return result

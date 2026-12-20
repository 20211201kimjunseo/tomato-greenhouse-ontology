"""시나리오 정의 → scenarios.json. 화면의 시나리오 버튼과 test_scenarios.py가 같은 파일을 읽는다."""
import json
from pathlib import Path


def S(id, group, title, story, steps, expect, why, concept):
    return {"id": id, "group": group, "title": title, "story": story, "steps": steps,
            "expect": expect, "why": why, "concept": concept}


def zone(z, **values):
    return {"do": "set", "zones": {z: values}}


def report(z, n, symptom):
    return {"do": "report", "zone": z, "truss": n, "symptom": symptom}


state = lambda z, v: {"check": "state", "zone": z, "is": v}
target = lambda z, lo, hi: {"check": "target", "zone": z, "min": lo, "max": hi}
has = lambda z, t, n=None: {"check": "finding", "zone": z, "type": t, "truss": n, "present": True}
no = lambda z, t, n=None: {"check": "finding", "zone": z, "type": t, "truss": n, "present": False}
stage = lambda z, n, v: {"check": "stage", "zone": z, "truss": n, "is": v}
action = lambda z, a, held=False: {"check": "action", "zone": z, "action": a, "held": held}
diag = lambda z, n, cause, status: {"check": "diagnosis", "zone": z, "truss": n, "cause": cause, "status": status}
lot = lambda z, n, market: {"check": "lot", "zone": z, "truss": n, "market": market}
later = lambda z, t, text: {"check": "later", "zone": z, "type": t, "contains": text}

runs = lambda z, kind, *when: {"check": "device", "zone": z, "device": kind, "when": list(when)}
setting = lambda z, kind, when, value: {"check": "setting", "zone": z, "device": kind, "when": when, "value": value}

SCENARIOS = [
    # ── 평소 ──
    S("S01", "평소", "평소 아침",
      "12월 17일 아침, 두 구역 모두 센서 값이 평소와 같다. 오늘 무엇을 해야 하는가?",
      [],
      [state("A", "NormalState"), state("B", "NormalState"), target("A", 25, 25),
       has("A", "ToppingDue"), has("A", "LeafRemovalDue", 6), has("B", "HarvestDue", 1), no("B", "HarvestDue", 2),
       stage("A", 9, "Coloring"), stage("A", 10, "Enlargement"), stage("A", 12, "Flowering")],
      "A구역은 수확 종료 50일 전이라 적심, B구역 1화방은 익는 데 필요한 날이 차서 수확. 센서 값에 문제가 없어도 할 일은 화방의 '나이'에서 나온다.",
      "SPARQL 규칙 / 화방 단위 모델"),
    # ── 지금 값 → 위험 ──
    S("S02", "환경", "한낮에 환기가 안 돼 31℃",
      "A구역 낮 기온이 31℃까지 올랐고 CO₂는 600ppm으로 떨어졌다.",
      [zone("A", dayTemp=31, co2=600)],
      [state("A", "RiskState"), state("B", "NormalState"), has("A", "HeatStress"), has("A", "PoorFruitSetRisk", 12),
       has("A", "BlossomEndRotRisk", 10), has("A", "BlossomEndRotRisk", 11), no("A", "BlossomEndRotRisk", 9),
       action("A", "Ventilate"), action("A", "SupplyCO2", held=True), runs("A", "RoofVent", "낮"), runs("A", "ShadeScreen", "낮"), runs("A", "CO2Supplier"), runs("B", "RoofVent")],
      "같은 31℃라도 화방마다 결과가 다르다. 꽃이 핀 12화방은 착과 불량, 커지는 10·11화방은 배꼽썩음. CO₂가 낮아도 환기를 먼저 해야 해서 CO₂ 공급은 보류.",
      "온톨로지의 원인 규칙 + 화방 단계"),
    S("S03", "시간차", "밤 기온 11℃: 지금은 멀쩡해 보인다",
      "난방이 약해 A구역 밤 기온이 11℃였다. 눈에 보이는 이상은 없다.",
      [zone("A", nightTemp=11)],
      [has("A", "MalformedFruitRisk"), has("A", "NightTemperatureLow"), no("A", "ColdStress"), runs("A", "Heater", "밤"), later("A", "MalformedFruitRisk", "일 뒤 피는 화방")],
      "기형과는 꽃이 만들어지는 분화기(개화 35~25일 전)의 저온에서 생긴다. 그래서 '지금'이 아니라 '약 한 달 뒤에 피는 화방'에 대한 경고를 낸다.",
      "시간차(lag): 원인 시기와 증상 시기를 분리"),
    S("S04", "환경", "밤 기온 9℃",
      "A구역 밤 기온이 9℃까지 떨어졌다.",
      [zone("A", nightTemp=9)],
      [state("A", "RiskState"), has("A", "ColdStress"), has("A", "PoorFruitSetRisk", 12), has("A", "MalformedFruitRisk"),
       runs("A", "Heater", "밤"), runs("A", "RoofVent")],
      "10℃ 이하는 저온 장해이고, 지금 꽃이 핀 12화방에는 착과 불량 위험이 겹친다. 같은 착과 불량 위험이라도 원인이 추위라서 환기가 아니라 난방을 한다.",
      "한 관측이 여러 판단으로 이어지는 그래프"),
    S("S05", "병해", "습한 밤 8시간",
      "A구역 밤 습도 92%, 18℃가 8시간 이어졌다.",
      [zone("A", nightRH=92, nightTemp=18, humidHours=8)],
      [has("A", "GrayMoldRisk"), has("A", "LeafMoldRisk"), no("A", "LateBlightRisk"), action("A", "Ventilate")],
      "잿빛·잎곰팡이병 조건은 맞지만 역병은 고습이 10시간 이상이어야 해서 아직 아니다.",
      "조건(습도·온도·시간)을 개체로 표현"),
    S("S06", "병해", "습한 밤 11시간",
      "같은 습도가 11시간 이어졌다.",
      [zone("A", nightRH=92, nightTemp=18, humidHours=11)],
      [has("A", "LateBlightRisk")],
      "지속 시간이 10시간을 넘어 역병 조건이 성립한다. 시간 하나가 판단을 바꾼다.",
      "한계값을 온톨로지에서 읽는 규칙"),
    S("S07", "양액", "배액 EC 3.8, 배액률 15%",
      "A구역 배액을 재 보니 EC가 3.8, 배액률이 15%였다.",
      [zone("A", drainEC=3.8, drainRate=15)],
      [has("A", "DrainECOut"), has("A", "DrainRateOut"), has("A", "BlossomEndRotRisk", 11), action("A", "AdjustIrrigation")],
      "뿌리 쪽에 양분이 쌓이고 물이 부족한 상태라 커지는 열매에 배꼽썩음 위험이 생긴다.",
      "관측값 → 적정 범위 → 위험 → 작업"),
    S("S08", "한계", "센서가 끊겼다",
      "A구역 센서가 응답하지 않는다.",
      [zone("A", online=False)],
      [state("A", "UnknownState"), state("B", "NormalState"), has("A", "SensorFault"), no("A", "HeatStress"),
       action("A", "CheckSensor")],
      "값이 없으면 '정상'이라고 하지 않고 '확인 불가'로 둔다. OWL의 열린 세계 가정(모르는 것은 거짓이 아니다)과 같은 태도다.",
      "열린 세계 가정 / 판정 4종"),
    # ── 증상 → 원인 (시간 거꾸로) ──
    S("S09", "원인 추적", "10화방에 열매가 2개뿐",
      "농가가 10화방에 착과가 잘 안 된 것을 발견했다. 왜 그랬을까?",
      [report("A", 10, "PoorSet")],
      [diag("A", 10, "낮 고온", "기록에서 확인"), diag("A", 10, "밤 고온", "기록에서 확인"),
       diag("A", 10, "밤 저온", "기록에 없음")],
      "오늘 센서가 아니라 10화방이 꽃 피던 11월 21~28일 기록을 본다. 그때 낮 31℃, 밤 21℃인 날이 있었다.",
      "시간차 + SPARQL 집계"),
    S("S10", "원인 추적", "10화방에 기형과",
      "같은 10화방에서 모양이 일그러진 열매가 나왔다.",
      [report("A", 10, "Malformed")],
      [diag("A", 10, "분화기 밤 저온", "기록에서 확인"), diag("A", 10, "과습", "확인 불가")],
      "원인은 두 달 전(10월 19~29일)의 밤 저온이다. 양분 과잉은 잴 값이 없어 '확인 불가'로 남긴다.",
      "긴 시간차 / 모르는 것은 모른다고 표시"),
    S("S11", "원인 추적", "11화방 배꼽썩음",
      "11화방 열매 끝이 검게 썩었다.",
      [report("A", 11, "BlossomEndRot")],
      [diag("A", 11, "배액 EC", "기록에서 확인"), diag("A", 11, "배액률", "기록에서 확인"),
       diag("A", 11, "낮음", "기록에서 확인"), diag("A", 11, "칼슘 부족 자체", "확인 불가"),
       diag("A", 11, "고온", "기록에 없음")],
      "12월 9~12일에 배액 EC 상승과 배액률 저하가 있었다. 고온은 아니었다. 원인을 하나로 단정하지 않는다.",
      "원인 후보를 여러 개 함께 제시"),
    S("S12", "원인 추적", "B구역 3화방 착과 불량: 기록에 원인이 없다",
      "B구역 3화방도 착과가 적다.",
      [report("B", 3, "PoorSet")],
      [diag("B", 3, "낮 고온", "기록에 없음"), diag("B", 3, "밤 고온", "기록에 없음"), diag("B", 3, "밤 저온", "기록에 없음")],
      "해당 시기 기록에 이상이 없다. 억지로 원인을 지어내지 않는다. (수분 불량 등 기록에 없는 원인일 수 있다.)",
      "근거 없는 답을 하지 않음"),
    S("S13", "원인 추적", "오늘이 더워도 지난 일의 원인은 아니다",
      "오늘 B구역이 31℃다. 그런데 3화방은 한 달 반 전에 꽃이 피었다.",
      [zone("B", dayTemp=31), report("B", 3, "PoorSet")],
      [has("B", "HeatStress"), diag("B", 3, "낮 고온", "기록에 없음")],
      "지금 값만 보는 방식이면 '더워서'라고 답한다. 화방의 개화 시기를 알면 오늘 더위는 상관없다는 것을 안다.",
      "비교 실험의 핵심 사례"),
    # ── 시간이 흐른다 ──
    S("S14", "수확·유통", "B구역 1화방 수확",
      "B구역 1화방을 담적색에서 땄다. 어디로 보내고, 어떤 환경에서 자란 열매인가?",
      [{"do": "harvest", "zone": "B", "truss": 1, "grade": "G_light_red"}],
      [stage("B", 1, "Harvested"), lot("B", 1, "직거래"), no("B", "HarvestDue", 1)],
      "로트가 화방에 연결되어 있어 구역·농장까지 거슬러 올라갈 수 있다(속성 연쇄 추론).",
      "OWL 속성 연쇄 / 유통 확장 지점"),
    S("S15", "생육", "열흘이 지났다",
      "지금 값이 그대로 열흘 이어졌다.",
      [{"do": "next", "days": 10}],
      [stage("A", 7, "Harvestable"), has("A", "HarvestDue", 7), stage("A", 9, "Coloring"), stage("A", 12, "Enlargement")],
      "하루마다 기온 기록이 쌓이고 익음 진행률이 올라가서 단계가 저절로 바뀐다.",
      "일별 기록 → 단계 추론"),
    S("S16", "생육", "새 화방이 피었다",
      "A구역 13화방 꽃이 절반쯤 피었다고 입력한다.",
      [{"do": "flower", "zone": "A"}],
      [stage("A", 13, "Flowering"), target("A", 25, 25)],
      "사람이 주 1회 개화만 기록하면 그 뒤 단계·예상 수확일은 규칙이 계산한다.",
      "개체(instance) 추가"),
    S("S17", "작업", "열매가 너무 많이 달렸다",
      "12화방에 7개가 달렸다. 적과하면 경고가 사라진다.",
      [{"do": "fruit", "zone": "A", "truss": 12, "count": 7}],
      [has("A", "ThinningDue", 12), action("A", "Thin")],
      "화방당 열매 수 기준을 넘으면 적과 작업이 생긴다.",
      "한계값 비교 규칙"),
    S("S18", "작업", "적심을 마쳤다",
      "A구역 적심을 끝냈다고 기록한다.",
      [{"do": "done", "action": "Top", "zone": "A"}],
      [no("A", "ToppingDue")],
      "작업 기록이 들어오면 같은 권고를 다시 내지 않는다.",
      "상태 갱신"),
    S("S19", "한계", "센서가 3일 끊긴 채 지났다",
      "A구역 센서가 꺼진 채 3일이 흘렀다.",
      [zone("A", online=False), {"do": "next", "days": 3}],
      [state("A", "UnknownState"), {"check": "gap", "zone": "A", "truss": 10, "days": 3}],
      "기록이 없는 날의 익음은 기준 속도(57일에 완숙)로 채운 추정이며, 며칠을 채웠는지 화면에 표시한다. 센서 값 자체를 지어내 기록하지는 않는다.",
      "결측 처리"),
    # ── 장치 조절 ──
    S("S22", "장치 조절", "낮은 31℃, 밤은 9℃",
      "같은 날 낮에는 너무 덥고 밤에는 너무 추웠다.",
      [zone("A", dayTemp=31, nightTemp=9)],
      [runs("A", "RoofVent", "낮"), runs("A", "ShadeScreen", "낮"), runs("A", "Heater", "밤")],
      "환기창은 낮에만, 난방기는 밤에만 움직인다. 어느 시간대의 명령인지는 '밤 기온은 밤의 값'이라는 지식에서 나온다.",
      "관측 항목 → 시간대 → 장치 명령"),
    S("S23", "장치 조절", "습한 밤인데 낮에는 CO₂가 모자란다",
      "밤 습도 92%가 8시간 이어졌고, 낮 CO₂는 600ppm이다.",
      [zone("A", nightRH=92, nightTemp=18, humidHours=8, co2=600)],
      [runs("A", "RoofVent", "밤"), runs("A", "CO2Supplier", "낮"), action("A", "SupplyCO2")],
      "환기는 밤에 하고 CO₂는 낮에 주므로 서로 방해하지 않는다. 낮에 환기할 때만 CO₂ 공급을 보류한다(2번 시나리오와 비교).",
      "조치끼리의 충돌을 시간대로 구분"),
    S("S24", "장치 조절", "환기창을 수동으로 바꿔 두었다",
      "수리 때문에 A구역 환기창을 수동으로 바꿨는데 31℃가 되었다.",
      [{"do": "mode", "device": "VentA", "mode": "ManualMode"}, zone("A", dayTemp=31)],
      [runs("A", "RoofVent"), runs("A", "ShadeScreen", "낮"), action("A", "Ventilate")],
      "수동 장치에는 자동 명령을 내리지 않는다. 대신 '환기' 권고는 남아서 사람이 할 일로 보인다.",
      "사람의 결정을 우선"),
    S("S25", "장치 조절", "센서가 끊기면 장치도 멈춘다",
      "A구역이 31℃인 상태에서 센서가 끊겼다.",
      [zone("A", dayTemp=31), zone("A", online=False)],
      [state("A", "UnknownState"), runs("A", "RoofVent"), runs("A", "ShadeScreen"), runs("A", "Heater")],
      "값을 모르면서 장치를 움직이지 않는다. 화면에는 센서 점검이 맨 위에 뜬다.",
      "모르는 것을 정상이나 이상으로 단정하지 않음"),
    S("S26", "장치 조절", "기준을 바꾸면 설정값도 바뀐다",
      "비대기 적온 하한을 26℃로 바꿔 본다(가정). 장치 설정은 건드리지 않는다.",
      [{"do": "replace", "subject": "R_enlarge", "predicate": "hasMinValue", "value": 26}, zone("A", dayTemp=25.5)],
      [setting("A", "RoofVent", "낮", 26), setting("A", "Heater", "낮", 19), setting("A", "Heater", "밤", 13), runs("A", "RoofVent")],
      "설정값을 사람이 장치마다 넣지 않는다. 화방 단계와 적온 지식에서 계산하므로 지식 한 줄을 바꾸면 난방 시작 기온이 24℃에서 19℃로 따라 바뀐다.",
      "지식에서 설정값을 계산"),
    # ── 온톨로지의 힘 ──
    S("S20", "확장", "새 병 지식을 트리플로만 추가",
      "코드와 규칙은 그대로 두고, 시험용 가상 병 조건 몇 줄을 지식에 더한다.",
      [{"do": "ttl", "text": "tom:TestMoldRisk a owl:Class ; rdfs:subClassOf tom:Risk ; rdfs:label \"시험용 병(가상) 위험\" ; tom:hasPriority 3 ; tom:recommendsAction tom:Scout .\ntom:TestRH a tom:Limit ; rdfs:label \"시험용 습도\" ; tom:hasLimitValue 75 ; tom:hasBasis tom:S_design .\ntom:D_test a tom:DiseaseCondition ; tom:raisesFinding tom:TestMoldRisk ; tom:usesHumidityLimit tom:TestRH ; tom:usesMinTempLimit tom:GrayMoldTempMin ; tom:usesMaxTempLimit tom:GrayMoldTempMax ; tom:usesDurationLimit tom:MoldHours ."},
       zone("A", nightRH=80, nightTemp=18, humidHours=7)],
      [has("A", "TestMoldRisk"), no("A", "GrayMoldRisk"), action("A", "Scout")],
      "판단 규칙은 '병 조건'이라는 종류를 처리할 뿐이라, 새 병은 데이터(트리플)만 더하면 된다.",
      "지식과 처리의 분리"),
    S("S21", "확장", "적온 기준이 겹치지 않으면",
      "비대기 적온 하한을 26℃로 바꿔 본다(가정). 개화(20~25℃)와 겹치지 않는다.",
      [{"do": "replace", "subject": "R_enlarge", "predicate": "hasMinValue", "value": 26}],
      [target("A", 20, 25)],
      "한 구역에 온도를 화방마다 다르게 줄 수 없다. 겹치지 않으면 되돌릴 수 없는 손실(낙화)이 나는 개화 화방을 먼저 지킨다.",
      "설계 가정 + 지식만 바꿔 결과 변경"),
]

if __name__ == "__main__":
    out = Path(__file__).with_name("scenarios.json")
    out.write_text(json.dumps(SCENARIOS, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(SCENARIOS), "개 저장")

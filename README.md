# 토마토 온실: 화방 중심 온톨로지 서비스

예시 데이터(가상 농장)로 동작한다. 오늘 = 2026-12-17.

## 실행
`run.bat` 더블클릭, 또는

```powershell
python server.py
```
브라우저에서 http://127.0.0.1:8010

필요한 것: Python 3.11, `pip install -r requirements.txt` (rdflib, owlrl). 질문에 LLM이 답하게 하려면 Ollama와 모델 `gemma4:26b-a4b-it-bf16`(약 51GB). 없으면 낱말 규칙으로 답한다.

## 화면
| 메뉴 | 내용 |
|---|---|
| 종합 화면 | 온실 그림(낮/밤), 알림, 할 일, 계기판, 기온 그래프, 화방 일정 |
| 장치 제어 | 환기창·차광막·난방기·CO₂ 공급기의 자동/수동, 움직이는 기준, 이유. 센서 값 넣기 |
| 화방 생육 | 화방 목록, 증상 기록 → 원인 찾기, 수확 |
| 환경 기록 | 최근 30일 그래프와 표 |
| 물어보기 | LLM이 답하고, 온톨로지가 검사해 틀린 문장만 고친다 |
| 시나리오 | 26가지 상황을 눌러서 실행하고 기대 결과 확인 |
| 근거 / 검증 | 모든 기준값과 출처 / 검사 결과, 추론 실행, 역량질문 |

## 처음 볼 시나리오
- **S09** 10화방에 열매가 2개뿐 → 한 달 전 고온을 찾는다
- **S03** 밤 기온 11℃ → 지금이 아니라 한 달 뒤 화방을 경고한다
- **S13** 오늘이 더워도 지난 일의 원인으로 지목하지 않는다
- **S22** 낮 31℃, 밤 9℃ → 환기창은 낮에만, 난방기는 밤에만 움직인다

## 파일
```
run.bat, server.py      실행, 화면 서버
engine.py               기록 → 트리플, 규칙 실행
model.py                LLM 답을 온톨로지로 검사하고 고치기
ask.py                  LLM이 없을 때의 답
reasoning.py            OWL 추론

ontology/    core(용어) axioms(OWL 공리) knowledge(기준·원인) devices(장치) evidence(출처) farm(농장)
rules/       00~11 판단 규칙 (SPARQL), 번호 순서로 실행
queries/     cq01~cq12 역량 질문 (SPARQL)
data/        예시 농장의 하루 기록과 화방
scenarios/   상황 26가지와 기대 결과
web/         화면
공개데이터/   국내 완숙토마토 농가 기록과 비교 → rda_결과.md
검사/        검사 프로그램
결과/        검사가 만든 결과와 근거표
```
처음 볼 파일: `ontology/knowledge.ttl` → `rules/` → `engine.py` → `model.py`

## 흐름
```
센서 값·작업 기록 → 트리플 → 규칙(SPARQL) → 판단 → 권고 → 장치 명령 → 화면
                                  └→ OWL 추론기가 모순 검사
질문 → LLM이 답을 씀 → 답의 내용을 온톨로지와 비교 → 틀린 문장만 고침 → 화면
```

## 다시 검사
```powershell
python 검사/test_scenarios.py
```
```powershell
python 검사/test_independent.py
```
```powershell
python 검사/check_modeling.py
```
```powershell
python 검사/validate.py
```
```powershell
python 검사/evaluate.py
```
LLM이 켜져 있을 때 (오래 걸림)
```powershell
python 검사/test_correction.py
```
```powershell
python 검사/evaluate_model.py
```

## 공개 데이터 적용
농촌진흥청_스마트팜 현장 농가 데이터: https://www.data.go.kr/data/15108734/fileData.do
개화일과 매일의 기온으로 계산한 수확일을 실제 농가 기록과 비교한다. 원본 zip(약 66MB)은 넣지 않았다. 받은 뒤:
```powershell
python 공개데이터/prepare_rda.py <받은 zip>
```
```powershell
python 공개데이터/apply_rda.py
```
변환한 기록(rda_*.csv)은 들어 있으므로 두 번째 명령만 실행해도 된다 (약 15~30분). 저장된 결과로 보고서만 다시 쓰려면:
```powershell
python 공개데이터/apply_rda.py report
```

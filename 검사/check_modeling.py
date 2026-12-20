"""온톨로지를 작성 규칙대로 만들었는지 검사한다. 결과를 작성규칙_점검.md 에 쓴다.

test_* 와 validate.py 는 "답이 맞게 나오는가"를 보고, 이 파일은 "모델링을 올바르게 했는가"를 본다.
검사 항목 출처
  [101]  Noy & McGuinness, Ontology Development 101 (4장 클래스, 5·6장 속성과 이름)
  [OOPS] OOPS! 온톨로지 흔한 실수 목록 (P번호), https://oops.linkeddata.es/catalogue.jsp
  [Gruber] 온톨로지 설계 원칙 (명확성)
"""
import importlib
import re
import sys
from pathlib import Path

from rdflib import BNode, Graph, Literal, RDF, RDFS, OWL, URIRef, XSD
from rdflib.collection import Collection

HERE = Path(__file__).resolve().parent.parent
ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE   # 다른 판(예: 고치기 전)도 검사할 수 있게
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
engine = importlib.import_module("engine")
scenarios = importlib.import_module("test_scenarios")
TOM = engine.TOM

schema = Graph()
for name in engine.ONTOLOGY_FILES:
    schema.parse(ROOT / "ontology" / name, format="turtle")


def own(x):
    return isinstance(x, URIRef) and str(x).startswith(str(TOM))


def short(x):
    return str(x).split("#")[-1]


def of_type(*types):
    return sorted({s for t in types for s in schema.subjects(RDF.type, t) if own(s)})


classes = of_type(OWL.Class)
object_props = of_type(OWL.ObjectProperty)
data_props = of_type(OWL.DatatypeProperty)
properties = sorted(set(object_props) | set(data_props))
individuals = sorted({s for s, o in schema.subject_objects(RDF.type) if own(s) and (own(o) or str(o).startswith("http://www.w3.org/ns/sosa/"))
                      and s not in classes and s not in properties})
results = []   # (출처, 검사, 어긴 것 목록)


def rule(source, title, bad):
    results.append((source, title, sorted(bad)))


# ── 이름과 설명 ─────────────────────────────────
rule("101 6.1 · OOPS P22", "클래스 이름은 대문자로 시작하는 한 가지 꼴",
     [short(c) for c in classes if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", short(c))])
rule("101 6.3 · OOPS P22", "속성 이름은 관계로 읽히는 꼴(has~/is~/동사~)",
     [short(p) for p in properties if not re.match(r"(has|is|uses|checks|raises|applies|answers|concerns|constrains|records|reports|occurs|appears|suggests|monitors|performs)([A-Z]|$)", short(p))])
names = {}
for x in set(classes) | set(properties) | set(individuals):
    names.setdefault(short(x).lower(), []).append(short(x))
rule("101 6장", "대소문자만 다른 이름이 없다", [" / ".join(sorted(v)) for v in names.values() if len(v) > 1])
rule("OOPS P08", "클래스·속성·개체마다 사람이 읽을 이름", [short(x) for x in set(classes) | set(properties) | set(individuals) if (x, RDFS.label, None) not in schema])
rule("Gruber 명확성", "클래스마다 뜻 설명", [short(c) for c in classes if (c, RDFS.comment, None) not in schema])

# ── 관계 정의 ───────────────────────────────────
PUNNED_RANGE = {TOM.raisesFinding}   # 값이 '클래스'인 관계: 치역을 적지 않기로 함
rule("101 5~6단계 · OOPS P11", "속성마다 정의역(주어 종류)", [short(p) for p in properties if (p, RDFS.domain, None) not in schema])
rule("101 5~6단계 · OOPS P11", "속성마다 치역(목적어 종류)", [short(p) for p in properties if (p, RDFS.range, None) not in schema and p not in PUNNED_RANGE])
rule("OOPS P19", "정의역·치역을 두 줄 이상 적지 않는다",
     [short(p) for p in properties for k in (RDFS.domain, RDFS.range) if len(list(schema.objects(p, k))) > 1])
rule("OOPS P35", "쓰는 속성은 모두 속성으로 선언",
     {short(p) for p in schema.predicates() if own(p) and p not in properties and (p, RDF.type, OWL.AnnotationProperty) not in schema})

# ── 클래스 계층 ─────────────────────────────────
used_as_class = {o for o in schema.objects(None, RDF.type) if own(o)} | {o for o in schema.objects(None, RDFS.subClassOf) if own(o)}
rule("OOPS P34", "클래스로 쓰는 것은 모두 클래스로 선언", [short(c) for c in used_as_class if c not in classes])
rule("OOPS P06 · 101 4.1", "계층이 자기 자신으로 돌아오지 않는다",
     [short(c) for c in classes if any(c in schema.transitive_objects(p, RDFS.subClassOf) for p in schema.objects(c, RDFS.subClassOf))])
rule("101 4.2", "하위 클래스가 하나뿐인 클래스가 없다",
     [short(c) for c in classes if len([s for s in schema.subjects(RDFS.subClassOf, c) if own(s)]) == 1])

disjoint = set()
for d in schema.subjects(RDF.type, OWL.AllDisjointClasses):
    disjoint |= set(Collection(schema, schema.value(d, OWL.members)))
disjoint |= {x for s, o in schema.subject_objects(OWL.disjointWith) for x in (s, o)}
DEFINED = {s for s in classes if (s, OWL.equivalentClass, None) in schema}   # 추론으로 분류되는 클래스는 제외
roots = [c for c in classes if not any(own(p) for p in schema.objects(c, RDFS.subClassOf)) and c not in DEFINED]
rule("101 4.8 · OOPS P10", "최상위 클래스에 서로소 선언", [short(c) for c in roots if c not in disjoint and c != TOM.Clock])

# ── 사용 방식 (데이터까지) ─────────────────────
graphs = []
e = engine.Engine()
for s in scenarios.SCENARIOS:
    e.reset()
    for step in s["steps"]:
        e.apply(step)
    graphs.append(e.g)


def types_of(g, node):
    out = set()
    for t in g.objects(node, RDF.type):
        out |= set(g.transitive_objects(t, RDFS.subClassOf)) | set(schema.transitive_objects(t, RDFS.subClassOf))
    return out


def allowed(cls):
    """정의역·치역 표기(클래스 하나 또는 unionOf)를 클래스 집합으로."""
    if isinstance(cls, BNode):
        return set(Collection(schema, schema.value(cls, OWL.unionOf)))
    return {cls}


NUMBERS = {XSD.decimal: {XSD.decimal, XSD.integer}, XSD.integer: {XSD.integer}, XSD.boolean: {XSD.boolean}, XSD.string: {XSD.string, None}}
wrong_domain, wrong_range = set(), set()
for g in graphs:
    for p in properties:
        domain, value_range = schema.value(p, RDFS.domain), schema.value(p, RDFS.range)
        for s, o in g.subject_objects(p):
            if domain is not None and not types_of(g, s) & allowed(domain):
                wrong_domain.add(f"{short(p)}: {short(s)}")
            if value_range is None:
                continue
            if isinstance(o, Literal):
                if o.datatype not in NUMBERS.get(value_range, {value_range}):
                    wrong_range.add(f"{short(p)}: 값 형식 {short(o.datatype or '글자')}")
            elif not types_of(g, o) & allowed(value_range):
                wrong_range.add(f"{short(p)}: {short(o)}")
rule("101 6단계", "실제 데이터의 주어가 정의역에 맞는다", wrong_domain)
rule("101 6단계", "실제 데이터의 목적어가 치역에 맞는다", wrong_range)
rule("101 4.4~4.6", "개체의 분류가 날마다 바뀌지 않는다(상태는 값으로)",
     {f"{short(c)} 를 {short(s)} 에 붙였다 뗌" for c in classes for g in graphs for s in g.subjects(RDF.type, c)
      if c not in DEFINED and (s, RDF.type, TOM.Compartment) in g and c != TOM.Compartment})

# ── 보고 ────────────────────────────────────────
total = sum(len(b) for _, _, b in results)
lines = ["# 작성 규칙 점검", "", "`python 검사/check_modeling.py` 가 만든다. 손으로 고치지 않는다.", "",
         f"클래스 {len(classes)} · 관계 {len(object_props)} · 값 속성 {len(data_props)} · 어긴 곳 **{total}**", "",
         "| 결과 | 검사 | 출처 | 어긴 것 |", "|---|---|---|---|"]
for source, title, bad in results:
    shown = ", ".join(bad[:6]) + (f" 외 {len(bad) - 6}" if len(bad) > 6 else "")
    lines.append(f"| {'통과' if not bad else f'{len(bad)}건'} | {title} | {source} | {shown} |")
lines += ["", "## 하지 않은 것", "",
          "- 온톨로지 주소가 실제 웹 주소가 아니다(`example.org`). (OOPS P37)",
          "- 사용 허가(라이선스)를 적지 않았다. (OOPS P41)",
          "- 분야 전문가 검토를 받지 않았다. (101 3장: 응용에서 써 보고 전문가와 논의해 평가)"]
if ROOT == HERE:
    (HERE / "결과" / "작성규칙_점검.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
for source, title, bad in results:
    print("통과" if not bad else f"{len(bad):>3}건", "|", title, "|", ", ".join(bad[:4]))
print(f"어긴 곳 {total}")
sys.exit(1 if total else 0)

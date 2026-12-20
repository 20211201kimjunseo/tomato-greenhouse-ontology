"""OWL 2 RL 추론. 규칙이 만든 결과까지 포함한 그래프에 추론기를 돌려
(1) 모순이 없는지 보고 (2) 적지 않았는데 추론된 사실을 모은다."""
import owlrl
from rdflib import Graph, RDF

from engine import TOM, SOSA, short

SHOW_CLASSES = ("ZoneWithRisk", "TrussAtRisk", "DeviceUnderCommand", "DirectSaleLot")
SHOW_PROPERTIES = ("isProducedInZone", "isProducedByFarm")


def infer(source):
    """source: rdflib Graph. 일별 기록과 관측값은 분류에 필요 없어 뺀다(속도)."""
    skip = {s for c in (TOM.DayRecord, SOSA.Observation) for s in source.subjects(RDF.type, c)}
    g = Graph()
    for s, p, o in source:
        if s not in skip:
            g.add((s, p, o))
    before = len(g)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    errors = sorted({str(o) for s, p, o in g if str(p).endswith("#error")})
    facts = []
    for name in SHOW_CLASSES:
        facts += [(short(s), "a", name) for s in g.subjects(RDF.type, TOM[name]) if str(s).startswith(str(TOM))]
    for name in SHOW_PROPERTIES:
        facts += [(short(s), name, short(o)) for s, o in g.subject_objects(TOM[name])]
    return {"errors": errors, "facts": sorted(set(facts)), "asserted": before, "total": len(g)}

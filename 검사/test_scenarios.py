"""시나리오를 실제로 실행해 기대 결과와 맞는지 확인하고, 매번 OWL 추론기로 모순을 검사한다."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import Engine, TOM, short
from reasoning import infer

SCENARIOS = json.loads((Path(__file__).resolve().parent.parent / "scenarios" / "scenarios.json").read_text(encoding="utf-8"))


def check(snapshot, e, c):
    z = snapshot["zones"].get(c.get("zone"), {})
    kind = c["check"]
    if kind == "state":
        return z["state"] == c["is"], z["state"]
    if kind == "target":
        got = z["target"] and (z["target"]["min"], z["target"]["max"])
        return got == (c["min"], c["max"]), got
    if kind == "finding":
        found = [f for f in z["findings"] if f["type"] == c["type"] and (c["truss"] is None or f["truss"] == c["truss"])]
        return bool(found) == c["present"], sorted({(f["type"], f["truss"]) for f in z["findings"]}, key=str)
    if kind == "later":
        got = [f["later"] for f in z["findings"] if f["type"] == c["type"]]
        return any(c["contains"] in x for x in got), got
    if kind == "stage":
        got = [t["stage"] for t in z["trusses"] if t["number"] == c["truss"]]
        return got == [c["is"]], got
    if kind == "gap":
        got = [t["gapDays"] for t in z["trusses"] if t["number"] == c["truss"]]
        return got == [c["days"]], got
    if kind == "action":
        got = [(a["action"], a["held"]) for a in z["actions"]]
        return (c["action"], c["held"]) in got, got
    if kind == "diagnosis":
        got = [(x["cause"], x["status"]) for d in snapshot["diagnoses"]
               if d["zone"] == c["zone"] and d["truss"] == c["truss"] for x in d["checks"]]
        return any(c["cause"] in cause and status == c["status"] for cause, status in got), got
    if kind == "device":
        got = next(([x["when"] for x in d["commands"]] for d in z["devices"] if d["kind"] == c["device"]), None)
        return got == c["when"], got
    if kind == "setting":
        got = [x["value"] for d in z["devices"] if d["kind"] == c["device"] for x in d["settings"] if x["when"] == c["when"]]
        return got == [c["value"]], got
    if kind == "lot":
        got = [l["market"] for l in snapshot["lots"] if l["zone"].startswith(c["zone"]) and l["truss"] == c["truss"]]
        return got == [c["market"]], got
    raise ValueError(kind)


def main():
    e = Engine()
    failed = total = 0
    for s in SCENARIOS:
        e.reset()
        for step in s["steps"]:
            e.apply(step)
        snapshot = e.snapshot()
        problems = [(c, got) for c in s["expect"] for ok, got in [check(snapshot, e, c)] if not ok]
        errors = infer(e.g)["errors"]
        total += len(s["expect"])
        ok = not problems and not errors
        failed += not ok
        print(f"{'통과' if ok else '실패'}  {s['id']}  {s['title']}  (확인 {len(s['expect'])}항목)")
        for c, got in problems:
            print("      기대:", c, "\n      실제:", got)
        for message in errors:
            print("      추론 모순:", message)
    print(f"\n시나리오 {len(SCENARIOS) - failed}/{len(SCENARIOS)} 통과, 확인 항목 {total}개")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

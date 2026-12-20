"""화면을 띄우는 작은 서버 (표준 라이브러리). 내 컴퓨터(127.0.0.1)에서만 열린다."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent / "검사"))     # 시나리오와 비교 실험을 화면에서도 쓴다
import ask
import evaluate
import model
from engine import Engine
from reasoning import infer
from test_scenarios import SCENARIOS, check

BASE = Path(__file__).parent
WEB = BASE / "web"
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
engine = Engine()
lock = threading.Lock()


def run_scenario(sid):
    scenario = next(s for s in SCENARIOS if s["id"] == sid)
    engine.reset()
    for step in scenario["steps"]:
        engine.apply(step)
    snapshot = engine.snapshot()
    results = [{"text": describe(c), "ok": bool(check(snapshot, engine, c)[0])} for c in scenario["expect"]]
    return {"state": snapshot, "results": results}


def describe(c):
    z = f"{c['zone']}구역"
    label = lambda name: str(engine.label(engine.g.namespace_manager.expand_curie("tom:" + name)))
    kind = c["check"]
    if kind == "state":
        return f"{z} 판정 = {label(c['is'])}"
    if kind == "target":
        return f"{z} 낮 목표 {c['min']}~{c['max']}℃"
    if kind == "finding":
        where = f" {c['truss']}화방" if c["truss"] else ""
        return f"{z}{where} '{label(c['type'])}' {'있음' if c['present'] else '없음'}"
    if kind == "later":
        return f"'{label(c['type'])}'은 {c['contains']}에서 나타난다고 알림"
    if kind == "stage":
        return f"{z} {c['truss']}화방 = {label(c['is'])}"
    if kind == "gap":
        return f"{z} {c['truss']}화방 기록 없는 날 {c['days']}일"
    if kind == "action":
        return f"{z} 작업 '{label(c['action'])}'{' 보류' if c['held'] else ''}"
    if kind == "diagnosis":
        return f"{z} {c['truss']}화방 원인 '{c['cause']}' → {c['status']}"
    if kind == "device":
        return f"{z} {label(c['device'])}: " + (f"{'·'.join(c['when'])}에 작동" if c["when"] else "움직이지 않음")
    if kind == "setting":
        return f"{z} {label(c['device'])} {c['when']} 설정값 {c['value']}℃"
    return f"{z} {c['truss']}화방 로트 → {c['market']}"


def reply(question, history=None):
    """LLM이 켜져 있으면 LLM이 쓰고 온톨로지가 검사한 답, 꺼져 있으면 낱말 규칙으로 찾은 답."""
    if model.ready():
        try:
            return model.answer(engine, question, lock, [h for h in history if isinstance(h, dict)] if isinstance(history, list) else [])     # 모델이 글을 쓰는 동안에는 잠그지 않는다
        except OSError:
            pass
    with lock:
        return ask.answer(engine, question) | {"off": True}


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        args = {k: v[0] for k, v in parse_qs(url.query).items()}
        with lock:
            if url.path == "/api/state":
                return self.send(200, engine.snapshot())
            if url.path == "/api/history":
                return self.send(200, {z: engine.history(z) for z in engine.inputs})
            if url.path == "/api/scenarios":
                return self.send(200, SCENARIOS)
            if url.path == "/api/evidence":
                return self.send(200, engine.evidence())
            if url.path == "/api/queries":
                return self.send(200, engine.queries())
            if url.path == "/api/reason":
                return self.send(200, infer(engine.g))
            if url.path == "/api/explain":
                return self.send(200, engine.explain(args.get("zone", "A"), args.get("truss", "1")))
            if url.path == "/api/report":
                read = lambda n: (BASE / n).read_text(encoding="utf-8") if (BASE / n).exists() else ""
                return self.send(200, {"verify": read("결과/검증_결과.md"), "compare": read("결과/비교실험_결과.md")})
        name = "index.html" if url.path == "/" else url.path.lstrip("/")
        path = WEB / name
        if path.parent == WEB and path.suffix in TYPES and path.is_file():   # web 폴더 바로 아래 파일만
            return self.send(200, path.read_bytes(), TYPES[path.suffix])
        self.send(404, {"error": "없음"})

    def do_POST(self):
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.send(415, {"error": "JSON만 받습니다"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path == "/api/ask":
                return self.send(200, reply(str(body.get("q", "")).strip()[:200], body.get("history")))
            with lock:
                if self.path == "/api/reset":
                    engine.reset()
                    return self.send(200, engine.snapshot())
                if self.path == "/api/apply":
                    # 화면에서는 입력 동작만 받는다 (트리플 직접 추가는 시나리오에서만)
                    if body.get("do") not in ("set", "next", "report", "harvest", "flower", "fruit", "done", "mode", "switch"):
                        return self.send(400, {"error": "지원하지 않는 동작"})
                    ok = engine.apply(body)
                    return self.send(200, {"ok": bool(ok), "state": engine.snapshot()})
                if self.path == "/api/scenario":
                    return self.send(200, run_scenario(body.get("id")))
            self.send(404, {"error": "없음"})
        except (ValueError, KeyError, TypeError, StopIteration) as error:
            self.send(400, {"error": f"입력을 확인해 주세요: {error}"})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8010
    print(f"http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()

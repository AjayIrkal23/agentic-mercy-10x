"""ui.py: the installer's page. A small web server on 127.0.0.1 shows the running install in the browser; nothing to click.

``GET /`` is ``ui.html``, ``GET /api/progress`` the state of the one run: ``{"done", "success", "steps": [{"kind", "name",
"status", "detail"}], "todo": [...]}``. Every line is also printed, so a closed tab hides nothing. The server ends a few seconds
after the install and ``main`` returns the installer's own result. Pure standard library.
"""
from __future__ import annotations

import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "installer"), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import selfheal  # noqa: E402

PAGE = _ROOT / "installer" / "ui.html"
LINGER_S = 15  # the page still wants to read the result


class Job:
    """The one run, written by its thread and read by the page."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.finished = threading.Event()
        self.state: dict = {"done": False, "success": None, "target": str(plat.claude_dir()), "steps": [], "todo": []}

    def emit(self, kind: str, name: str, status: str) -> None:
        selfheal.console(kind, name, status)
        with self.lock:
            self.state["steps"].append({"kind": kind, "name": name, "status": level(status), "detail": status})

    def json(self) -> bytes:
        with self.lock:
            return json.dumps(self.state).encode("utf-8")

    def run(self, install=selfheal.install) -> None:
        try:
            res = install(plat.claude_dir(), self.emit)
        except Exception as exc:  # noqa: BLE001 - the page must learn about it
            self.emit("install", "stopped", f"FAIL({type(exc).__name__}: {str(exc)[:200]})")
            res = {"success": False, "todo": []}
        with self.lock:
            self.state.update(done=True, success=bool(res["success"]), todo=[ln for ln in res["todo"] if ln.strip()])
        self.finished.set()


def level(status: str) -> str:
    if status.startswith("FAIL"):
        return "fail"
    return "warn" if status.startswith(("WARN", "MISSING", "SKIP", "WAITING", "KEPT")) else "ok"


def handler(job: Job):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a) -> None:
            pass

        def do_GET(self) -> None:  # noqa: N802
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):  # another site's name for this address
                return self.answer(403, b"", "text/plain")
            if self.path == "/":
                return self.answer(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if self.path == "/api/progress":
                return self.answer(200, job.json(), "application/json")
            return self.answer(404, b"", "text/plain")

        def answer(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass
    return Handler


def main(*, linger: float = LINGER_S, open_page=webbrowser.open) -> int:
    job = Job()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler(job))
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"Installing. The page {url} shows the progress; so do the lines below.\n")
    threading.Thread(target=job.run, daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        open_page(url)
    except Exception:  # noqa: BLE001 - no browser: the console has everything
        pass
    try:
        job.finished.wait()
        ok, todo = job.state["success"], job.state["todo"]
        print(f"\ninstall: {'OK' if ok else 'INCOMPLETE'}\n" + "\n".join(todo))
        threading.Event().wait(linger)
    except KeyboardInterrupt:
        print("\nstopped; run it again to finish")
        return 130
    finally:
        srv.shutdown()
        srv.server_close()
    return 0 if ok else 1

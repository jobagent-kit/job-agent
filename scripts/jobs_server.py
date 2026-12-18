import argparse
import json
import mimetypes
import sys
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch_jobs
import jobs_page
import tracker

ROOT = Path(__file__).resolve().parent.parent
PORT = 8765
EDITABLE = {"applied", "response", "notes", "discard", "unremove", "request"}
DISCARD_PREFIX = "Discarded by you"
SERVABLE = {".pdf", ".md", ".tex", ".html", ".txt", ".json", ".yaml"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: dict):
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path in ("/", "/jobs.html"):
            try:
                page = jobs_page.build(served=True)
            except tracker.TrackerLocked as e:
                return self._send(503, f"<p>{e}</p>".encode("utf-8"), "text/html; charset=utf-8")
            jobs_page.OUT.write_text(jobs_page.build(served=False), encoding="utf-8")
            return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
        target = (ROOT / path.lstrip("/")).resolve()
        if not target.is_relative_to(ROOT / "applications") or not target.exists():
            return self._send(404, b"not found", "text/plain")
        if target.is_dir():
            items = "".join(f'<li><a href="{p.name}{"/" if p.is_dir() else ""}">{p.name}</a></li>' for p in sorted(target.iterdir()))
            return self._send(200, f"<h3>{target.name}</h3><ul>{items}</ul>".encode("utf-8"), "text/html; charset=utf-8")
        if target.suffix.lower() not in SERVABLE:
            return self._send(403, b"forbidden", "text/plain")
        ctype = "text/plain; charset=utf-8" if target.suffix.lower() in (".md", ".tex", ".yaml") else (mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        return self._send(200, target.read_bytes(), ctype)

    def do_POST(self):
        if urlparse(self.path).path != "/api/update":
            return self._json(404, {"ok": False, "error": "unknown endpoint"})
        if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"):
            return self._json(403, {"ok": False, "error": "forbidden origin"})
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self._json(400, {"ok": False, "error": "bad JSON"})
        url, field, value = data.get("url"), data.get("field"), data.get("value")
        if field not in EDITABLE:
            return self._json(400, {"ok": False, "error": f"field must be one of {sorted(EDITABLE)}"})
        if field == "applied" and value == "today":
            value = date.today().isoformat()
        if field == "response" and value not in tracker.RESPONSES + [""]:
            return self._json(400, {"ok": False, "error": "unknown response"})
        if field == "request":
            parts = {p.strip() for p in str(value or "").split(",") if p.strip()}
            if parts - set(tracker.REQUESTS):
                return self._json(400, {"ok": False, "error": f"request must be any of {list(tracker.REQUESTS)}"})
            value = ",".join(p for p in tracker.REQUESTS if p in parts)
        known = {tracker.normalize_url(r["job_url"]) for r in tracker.rows() if r.get("job_url")}
        if not url or tracker.normalize_url(url) not in known:
            return self._json(404, {"ok": False, "error": "job not in tracker"})
        try:
            if field == "unremove":
                res = fetch_jobs.restore_one(url)
                if not res.get("ok"):
                    return self._json(400, {"ok": False, "error": res.get("error")})
                return self._json(200, {"ok": True, "field": field, "status": res.get("status"), "how": res.get("how")})
            if field == "discard":
                row = next(r for r in tracker.rows() if r.get("job_url") and tracker.normalize_url(r["job_url"]) == tracker.normalize_url(url))
                if value:
                    tracker.upsert(url, {"status": "skipped", "error": f"{DISCARD_PREFIX} (was {row.get('status') or 'fetched'})"})
                else:
                    err = str(row.get("error") or "")
                    prev = err[err.find("(was ") + 5:-1] if err.startswith(DISCARD_PREFIX) and "(was " in err else ""
                    tracker.upsert(url, {"status": prev if prev in tracker.STATUSES and prev != "skipped" else "fetched", "error": None})
                return self._json(200, {"ok": True, "field": field, "value": value})
            tracker.upsert(url, {field: value or None})
        except tracker.TrackerLocked:
            return self._json(409, {"ok": False, "error": "tracker.xlsx is open in Excel. Close it and try again."})
        return self._json(200, {"ok": True, "field": field, "value": value})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Serve the jobs page on localhost with working Submitted / response buttons.")
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args(argv)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Jobs page: http://127.0.0.1:{args.port}/  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

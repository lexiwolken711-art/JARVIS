"""JARVIS HTTP server. Python standard library only.

Serves the UI (static files from ../ui) and the JSON API it talks to.
Run: python3 main.py [port]
"""
import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import data
import vault

AGENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = AGENT_DIR.parent
UI_DIR = REPO_ROOT / "ui"

_vault_cache = None


def get_vault():
    global _vault_cache
    if _vault_cache is None:
        _vault_cache = vault.build_vault(data.vault_root())
    return _vault_cache


def reload_vault():
    global _vault_cache
    _vault_cache = vault.build_vault(data.vault_root())
    return _vault_cache


def node_to_json(nd: vault.Node) -> dict:
    return {
        "id": nd.id,
        "type": nd.type,
        "title": nd.title,
        "tags": nd.tags,
        "fields": nd.fields,
        "body": nd.body,
        "degree": nd.degree,
    }


def graph_payload() -> dict:
    v = get_vault()
    nodes = [node_to_json(nd) for nd in v.nodes.values()]
    edges = [{"a": a, "b": b} for a, b in v.edges]
    return {
        "demo": data.is_demo(),
        "root": str(v.root),
        "counts": v.counts_by_type(),
        "nodes": nodes,
        "edges": edges,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "JARVIS/0.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send_json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path):
        if not path.exists() or not path.is_file():
            self._send_json({"error": "not found"}, 404)
            return
        ctype, _ = mimetypes.guess_type(str(path))
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        route = parsed.path

        if route == "/api/graph":
            self._send_json(graph_payload())
            return

        if route == "/api/reindex":
            v = reload_vault()
            self._send_json({"ok": True, "nodes": len(v.nodes), "edges": len(v.edges)})
            return

        # static files
        rel = route.lstrip("/") or "index.html"
        # prevent path traversal outside ui/
        candidate = (UI_DIR / rel).resolve()
        if UI_DIR not in candidate.parents and candidate != UI_DIR:
            self._send_json({"error": "forbidden"}, 403)
            return
        self._send_file(candidate)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    v = get_vault()
    mode = "DEMO" if data.is_demo() else "REAL"
    print(f"JARVIS [{mode}] — {len(v.nodes)} notes, {len(v.edges)} links from {v.root}")
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Serving on http://127.0.0.1:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

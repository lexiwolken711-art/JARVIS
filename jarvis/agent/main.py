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
import google_calendar
import tools
import vault
import voice

AGENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = AGENT_DIR.parent
UI_DIR = REPO_ROOT / "ui"
CLAUDE_MD_PATH = REPO_ROOT.parent / "CLAUDE.md"

MODEL_AVAILABLE = False  # no LLM wired up yet — see prompt.md / README

_vault_cache = None
_history = []  # last HISTORY_LIMIT turns: {role, text, tool, spoken, card}


def load_identity() -> dict:
    """CLAUDE.md — who I am, loaded once at startup."""
    if not CLAUDE_MD_PATH.exists():
        return {}
    fields, _ = vault._parse_frontmatter(CLAUDE_MD_PATH.read_text(encoding="utf-8"))
    return fields


IDENTITY = load_identity()


def sync_google_calendar():
    """Best-effort — never blocks startup or a reindex on Google being down."""
    if data.is_demo() or not google_calendar.is_configured() or not google_calendar.is_connected():
        return
    try:
        written = google_calendar.sync_to_vault(data.vault_root())
        print(f"Google Calendar: synced {len(written)} event(s).")
    except google_calendar.CalendarError as e:
        print(f"Google Calendar: {e}")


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
        try:
            self._handle_get()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # client (often a phone switching networks or backgrounding) dropped mid-request
        except Exception as e:
            self._safe_500(e)

    def do_POST(self):
        try:
            self._handle_post()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as e:
            self._safe_500(e)

    def _safe_500(self, exc):
        sys.stderr.write(f"Unhandled error on {self.command} {self.path}: {exc!r}\n")
        try:
            self._send_json({"error": "server error — see the terminal for details"}, 500)
        except Exception:
            pass  # response may already be partially sent; nothing more we can do

    def _handle_get(self):
        parsed = urlparse(self.path)
        route = parsed.path

        if route == "/api/graph":
            self._send_json(graph_payload())
            return

        if route == "/api/reindex":
            sync_google_calendar()
            v = reload_vault()
            self._send_json({"ok": True, "nodes": len(v.nodes), "edges": len(v.edges)})
            return

        if route == "/api/status":
            self._send_json({"model_available": MODEL_AVAILABLE, "demo": data.is_demo(),
                              "voice_available": voice.is_configured()})
            return

        # static files
        rel = route.lstrip("/") or "index.html"
        # prevent path traversal outside ui/
        candidate = (UI_DIR / rel).resolve()
        if UI_DIR not in candidate.parents and candidate != UI_DIR:
            self._send_json({"error": "forbidden"}, 403)
            return
        self._send_file(candidate)

    def _handle_post(self):
        parsed = urlparse(self.path)
        route = parsed.path

        if route == "/api/ask":
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                self._send_json({"error": "bad json"}, 400)
                return
            message = (payload.get("message") or "").strip()
            if not message:
                self._send_json({"error": "empty message"}, 400)
                return

            v = get_vault()
            global _history
            _history.append({"role": "user", "text": message})

            result = tools.handle_message(message, v, _history, data.today(), identity=IDENTITY)

            _history.append({"role": "assistant", "text": result["spoken"],
                              "tool": result["tool"], "spoken": result["spoken"],
                              "card": result["card"]})
            if len(_history) > tools.HISTORY_LIMIT * 2:
                _history = _history[-tools.HISTORY_LIMIT * 2:]

            self._send_json({**result, "model_available": MODEL_AVAILABLE})
            return

        if route == "/api/speak":
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                self._send_json({"error": "bad json"}, 400)
                return
            text = (payload.get("text") or "").strip()
            try:
                mp3 = voice.speak(text)
            except voice.VoiceError as e:
                self._send_json({"error": str(e)}, 503)
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(mp3)))
            self.end_headers()
            self.wfile.write(mp3)
            return

        if route == "/api/listen":
            length = int(self.headers.get("Content-Length", 0))
            audio_bytes = self.rfile.read(length) if length else b""
            content_type = self.headers.get("Content-Type", "audio/webm")
            try:
                text = voice.transcribe(audio_bytes, content_type=content_type)
            except voice.VoiceError as e:
                self._send_json({"error": str(e)}, 503)
                return
            self._send_json({"text": text})
            return

        self._send_json({"error": "not found"}, 404)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    sync_google_calendar()
    v = get_vault()
    mode = "DEMO" if data.is_demo() else "REAL"
    print(f"JARVIS [{mode}] — {len(v.nodes)} notes, {len(v.edges)} links from {v.root}")

    if IDENTITY.get("name"):
        print(f"Loaded identity: {IDENTITY['name']} (CLAUDE.md)")
    else:
        print(f"No CLAUDE.md found at {CLAUDE_MD_PATH} — running without an identity.")

    if not voice.is_configured():
        print("No ELEVENLABS_API_KEY in .env — voice is off, text still works.")
    if not data.is_demo():
        if google_calendar.is_connected():
            pass  # already printed the sync line above
        elif google_calendar.is_configured():
            print("Google Calendar: client set up but not connected — run "
                  "`python connect_google_calendar.py` in jarvis/data.")
        else:
            print("Google Calendar: not set up (optional) — see README.")
    if not MODEL_AVAILABLE:
        print("No LLM wired up — routing and every tool answer work off keyword matching, not a model.")

    host = "0.0.0.0"  # reachable from other devices on the same WiFi (e.g. your phone)
    httpd = ThreadingHTTPServer((host, port), Handler)
    lan_ip = _local_lan_ip()
    print(f"Serving on http://127.0.0.1:{port}  (this computer only)")
    if lan_ip:
        print(f"Also reachable at   http://{lan_ip}:{port}  (other devices on your WiFi, e.g. your phone)")
    print("Anyone on the same WiFi network can reach this while it's running — that's how your phone connects,")
    print("but it also means don't run this on public WiFi (school, coffee shop) without knowing that.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


def _local_lan_ip():
    """Best-effort local network IP, so the LAN URL can be printed without
    the user having to run ipconfig/ifconfig themselves. Doesn't actually
    send anything — just asks the OS which interface would be used."""
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return None


if __name__ == "__main__":
    main()

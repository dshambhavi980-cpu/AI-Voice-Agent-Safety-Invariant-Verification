"""Local demo server with explicit container binding and authority validation."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from urllib.parse import urlsplit

from .ai_review import AISettings, ReviewError, review_call
from .engine import load_policy
from .io import MAX_INPUT_BYTES, decode_json, parse_calls
from .models import ValidationError
from .reporting import build_report
from .samples import demo_calls

ROOT = Path(__file__).resolve().parents[2]
WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
          "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/styles.css": ("styles.css", "text/css; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/analytics.css": ("analytics.css", "text/css; charset=utf-8"),
          "/analytics.js": ("analytics.js", "text/javascript; charset=utf-8"),
          "/review.js": ("review.js", "text/javascript; charset=utf-8")}


class AuditHandler(BaseHTTPRequestHandler):
    server_version = "SignalDesk/0.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(10)
        self._body_consumed = False

    def log_message(self, _format, *args):
        # Never write raw paths, bodies, or user identifiers to server logs.
        pass

    def _send(self, status, data, content_type="application/json; charset=utf-8"):
        # A Windows socket closed with unread request bytes can reset before
        # the client receives our error. Drain only an unambiguous, bounded
        # body; never trust conflicting/oversized lengths or wait indefinitely.
        if status >= 400 and self.command == "POST" and not self._body_consumed:
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) == 1 and lengths[0].isascii() and lengths[0].isdecimal():
                size = int(lengths[0])
                if 0 <= size <= MAX_INPUT_BYTES:
                    try:
                        self.rfile.read(size)
                    except (OSError, TimeoutError):
                        pass
            self._body_consumed = True
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        elif isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _local_request(self):
        allowed = self.server.allowed_authorities
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        if (len(hosts) != 1 or hosts[0] not in allowed or len(origins) > 1 or
                (origins and origins[0] != f"http://{hosts[0]}")):
            self._send(403, {"error": "Only local same-origin requests are allowed"})
            return False
        return True

    def do_GET(self):
        if not self._local_request():
            return
        path = urlsplit(self.path).path
        try:
            if path in ASSETS:
                name, content_type = ASSETS[path]
                self._send(200, (WEB / name).read_bytes(), content_type)
            elif path == "/api/demo":
                self._send(200, build_report(demo_calls(), dataset="Synthetic demo"))
            elif path == "/api/demo/calls":
                self._send(200, {"calls": demo_calls()})
            elif path == "/api/policy":
                self._send(200, load_policy())
            elif path == "/api/settings":
                self._send(200, self.server.ai_settings.public())
            elif path == "/healthz":
                self._send(200, {"status": "ok"})
            elif path == "/api/benchmark":
                saved = ROOT / "benchmarks" / "latest.json"
                self._send(200, decode_json(saved.read_text(encoding="utf-8")) if saved.exists() else {"available": False})
            elif path == "/favicon.ico":
                self._send(204, b"", "image/x-icon")
            else:
                self._send(404, {"error": "Not found"})
        except (OSError, ValueError):
            self._send(500, {"error": "Could not load the local resource"})

    def do_POST(self):
        if not self._local_request():
            return
        path = urlsplit(self.path).path
        if path not in {"/api/audit", "/api/settings", "/api/review"}:
            self._send(404, {"error": "Not found"})
            return
        if self.headers.get("Transfer-Encoding") is not None:
            self._send(400, {"error": "Chunked bodies are not supported"})
            return
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            self._send(415, {"error": "Use Content-Type: application/json"})
            return
        try:
            sizes = self.headers.get_all("Content-Length", [])
            if len(sizes) != 1 or not sizes[0].isascii() or not sizes[0].isdecimal():
                raise ValidationError("A single valid Content-Length header is required")
            size = int(sizes[0])
            if not 0 < size <= MAX_INPUT_BYTES:
                self._send(413, {"error": "Body must be between 1 byte and 2 MiB"})
                return
            raw = self.rfile.read(size)
            self._body_consumed = True
            if len(raw) != size:
                raise ValidationError("Incomplete request body")
            # HTTP has one strict envelope, unlike the flexible file/CLI reader.
            value = decode_json(raw.decode("utf-8-sig"))
            if path == "/api/settings":
                self._send(200, self.server.ai_settings.update(value))
                return
            if not isinstance(value, dict) or set(value) != {"calls"}:
                raise ValidationError("Expected an object containing only calls")
            calls = parse_calls(raw)
            if path == "/api/review":
                if len(calls) != 1:
                    raise ValidationError("AI review accepts one call at a time")
                # Validate before reading credentials or reserving paid work.
                build_report(calls)
                config = self.server.ai_settings.credentials()
                if not self.server.ai_review_slots.acquire(blocking=False):
                    raise ReviewError("An AI review is already running. Try again when it finishes.", 429)
                try:
                    result = review_call(calls[0], config["api_key"], config["model"], provider_config=config)
                finally:
                    self.server.ai_review_slots.release()
                self._send(200, result)
            else:
                self._send(200, build_report(calls))
        except ReviewError as exc:
            self._send(exc.status, {"error": str(exc)})
        except (ValidationError, UnicodeError, RecursionError):
            # Do not reflect raw user values, including secrets, in error responses.
            message = ("Invalid settings. Check the provider, model, API base URL and API key." if path == "/api/settings" else
                       "Invalid call batch. Check required fields, actor/type values, unique IDs, and terminal call_end against docs/INPUT.md.")
            self._send(400, {"error": message})
        except TimeoutError:
            self._send(408, {"error": "Timed out reading the request body"})


def _validate_authority(authority):
    if not isinstance(authority, str) or not authority or any(c.isspace() for c in authority):
        raise ValueError("Allowed authorities must be host:port strings")
    parsed = urlsplit("//" + authority)
    try:
        valid = (parsed.hostname in {"localhost", "127.0.0.1"} and
                 parsed.port is not None and 1 <= parsed.port <= 65535 and
                 not parsed.username and not parsed.password and
                 not parsed.path and not parsed.query and not parsed.fragment and
                 authority == f"{parsed.hostname}:{parsed.port}")
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Allowed authorities must be localhost:port or 127.0.0.1:port")
    return authority


def create_server(port=8765, host="127.0.0.1", allowed_authorities=None):
    if host not in {"127.0.0.1", "0.0.0.0"}:
        raise ValueError("host must be 127.0.0.1 or 0.0.0.0")
    if allowed_authorities is not None:
        if (not isinstance(allowed_authorities, (list, tuple)) or
                not 1 <= len(allowed_authorities) <= 10):
            raise ValueError("Provide 1 to 10 allowed authorities")
        allowed = {_validate_authority(value) for value in allowed_authorities}
    else:
        allowed = None
    server = ThreadingHTTPServer((host, port), AuditHandler)
    server.ai_settings = AISettings()
    server.ai_review_slots = threading.BoundedSemaphore(1)
    server.allowed_authorities = allowed if allowed is not None else {
        f"localhost:{server.server_port}", f"127.0.0.1:{server.server_port}"}
    return server


def serve(port=8765, host="127.0.0.1", allowed_authorities=None):
    with create_server(port, host, allowed_authorities) as server:
        print(f"SignalDesk is listening on {host}:{server.server_port}", flush=True)
        print("Allowed browser addresses: " + ", ".join(f"http://{a}" for a in sorted(server.allowed_authorities)), flush=True)
        print("Local demo only; press Ctrl+C to stop. Uploads are not saved.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nSignalDesk stopped.")

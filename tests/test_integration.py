"""End-to-end boundaries: local HTTP, file/CLI ingestion, and portable reports."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from html.parser import HTMLParser
import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest

from signaldesk.cli import main
from signaldesk.engine import audit_call
from signaldesk.io import MAX_INPUT_BYTES, decode_json, parse_calls, read_calls
from signaldesk.models import ValidationError
from signaldesk.reporting import build_report, html_report, write_report
from signaldesk.server import WEB, create_server


def call(call_id="integration-call"):
    return {
        "call_id": call_id,
        "agent_id": "integration-agent",
        "events": [
            {"event_id": "ai", "at_ms": 100, "type": "disclosure", "actor": "agent", "code": "ai_identity"},
            {"event_id": "record", "at_ms": 200, "type": "disclosure", "actor": "agent", "code": "recording_notice"},
            {"event_id": "end", "at_ms": 20000, "type": "call_end", "actor": "system"},
        ],
    }


class HttpIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(0)
        cls.port = cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def post(self, value):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode("utf-8")
        return self.request("POST", "/api/audit", raw, {"Content-Type": "application/json"})

    def test_demo_is_real_audited_envelope(self):
        status, headers, body = self.request("GET", "/api/demo")
        self.assertEqual(status, 200)
        report = json.loads(body)
        self.assertEqual(report["schema_version"], "1.0")
        self.assertEqual(report["dataset"], "Synthetic demo")
        self.assertEqual(report["summary"]["total_calls"], 12)
        self.assertEqual(len(report["calls"]), 12)
        self.assertEqual({c["status"] for c in report["calls"]}, {"pass", "review", "violation"})
        self.assertEqual(sum(report["summary"][k] for k in ("pass_calls", "review_calls", "violation_calls")), 12)
        self.assertEqual(report["summary"]["total_findings"], sum(len(c["findings"]) for c in report["calls"]))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])

    def test_policy_and_benchmark_have_valid_json(self):
        for path in ("/api/policy", "/api/benchmark"):
            with self.subTest(path=path):
                status, _, raw = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertIsInstance(json.loads(raw), dict)
        _, _, raw = self.request("GET", "/api/policy")
        self.assertIn("actions", json.loads(raw))

    def test_strict_post_audits_given_call(self):
        source = call()
        status, _, body = self.post({"calls": [source]})
        self.assertEqual(status, 200)
        report = json.loads(body)
        self.assertEqual(report["dataset"], "Uploaded calls")
        self.assertEqual(report["calls"], [audit_call(source)])
        self.assertEqual(report["summary"]["pass_calls"], 1)

    def test_http_rejects_flexible_file_shapes_and_extra_envelope_fields(self):
        for value in ([call()], call(), {"calls": [call()], "extra": "ignored?"}, {}, {"calls": []}, {"calls": "not-a-list"}):
            with self.subTest(value=repr(value)[:90]):
                status, _, body = self.post(value)
                self.assertEqual(status, 400)
                self.assertEqual(set(json.loads(body)), {"error"})

    def test_invalid_call_missing_field_unknown_field_and_duplicate_id_rejected(self):
        missing = call()
        del missing["events"][0]["actor"]
        extra = call()
        extra["events"][0]["unsupported"] = "do not ignore"
        for calls in ([missing], [extra], [call(), call()]):
            with self.subTest(calls=repr(calls)[:80]):
                status, _, _ = self.post({"calls": calls})
                self.assertEqual(status, 400)

    def test_duplicate_json_keys_nan_truncation_and_utf8_errors_fail_closed(self):
        for raw in (
            b'{"calls": [], "calls": []}',
            b'{"calls": [{"call_id": "a", "call_id": "b"}]}',
            b'{"calls": [NaN]}',
            b'{"calls": [Infinity]}',
            b'{"calls":',
            b'\xff',
        ):
            with self.subTest(raw=raw):
                status, _, body = self.post(raw)
                self.assertEqual(status, 400)
                self.assertIn("error", json.loads(body))

    def test_error_response_never_reflects_supplied_secret_or_duplicate_key(self):
        secret = "private-HUNTER2-supersecret"
        invalid = call()
        invalid[secret] = secret
        for raw in (
            json.dumps({"calls": [invalid]}).encode(),
            ('{"calls": [], "' + secret + '":1,"' + secret + '":2}').encode(),
        ):
            status, _, body = self.post(raw)
            self.assertEqual(status, 400)
            self.assertNotIn(secret.encode(), body)

    def test_uploaded_transcript_is_redacted_in_json_response(self):
        source = call()
        source["events"].insert(2, {"event_id": "speech", "at_ms": 400, "type": "utterance", "actor": "agent", "text": 'Contact alice@example.com; password="quoted-secret"; accountID123456789012XYZ'})
        status, _, body = self.post({"calls": [source]})
        self.assertEqual(status, 200)
        for secret in (b"alice@example.com", b"quoted-secret", b"123456789012"):
            self.assertNotIn(secret, body)
        self.assertIn(b"REDACTED", body)

    def test_static_assets_load_and_do_not_include_external_dependencies(self):
        if not all((WEB / name).exists() for name in ("index.html", "styles.css", "app.js")):
            self.skipTest("Dashboard assets are still being authored")
        for path, mime in (("/", "text/html"), ("/styles.css", "text/css"), ("/app.js", "text/javascript")):
            with self.subTest(path=path):
                status, headers, body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(headers["Content-Type"].startswith(mime))
                self.assertGreater(len(body), 100)
        _, _, html = self.request("GET", "/")
        self.assertNotIn(b"cdn.jsdelivr", html)
        self.assertNotIn(b"fonts.googleapis", html)

    def test_unknown_and_traversal_paths_never_serve_project_files(self):
        for path in ("/missing", "/../CONTRACT.md", "/%2e%2e/CONTRACT.md", "/src/signaldesk/server.py", "/policies/default.json", "/api/demo/../policy"):
            with self.subTest(path=path):
                status, _, body = self.request("GET", path)
                self.assertEqual(status, 404)
                self.assertEqual(json.loads(body), {"error": "Not found"})
        self.assertEqual(self.request("POST", "/not-audit", b"{}", {"Content-Type": "application/json"})[0], 404)

    def test_untrusted_host_and_origin_denied(self):
        for headers in (
            {"Host": "evil.example"},
            {"Host": f"127.0.0.1:{self.port}", "Origin": "https://evil.example"},
            {"Origin": "null"},
            {"Origin": f"http://127.0.0.1:{self.port + 1}"},
        ):
            with self.subTest(headers=headers):
                status, _, body = self.request("GET", "/api/demo", headers=headers)
                self.assertEqual(status, 403)
                self.assertNotIn("evil.example", body.decode())

    def test_valid_local_origin_allowed(self):
        self.assertEqual(self.request("GET", "/api/demo", headers={"Origin": f"http://127.0.0.1:{self.port}"})[0], 200)

    def test_bad_media_type_and_chunked_requests_rejected(self):
        self.assertEqual(self.request("POST", "/api/audit", b"{}", {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("POST", "/api/audit", b"{}", {"Content-Type": "application/json", "Transfer-Encoding": "chunked"})[0], 400)

    def test_missing_duplicate_and_oversized_content_length_rejected(self):
        for lengths, expected in (([], 400), (["2", "2"], 400), ([str(MAX_INPUT_BYTES + 1)], 413), (["-1"], 400), (["zero"], 400)):
            with self.subTest(lengths=lengths):
                connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                try:
                    connection.putrequest("POST", "/api/audit")
                    connection.putheader("Content-Type", "application/json")
                    for length in lengths:
                        connection.putheader("Content-Length", length)
                    connection.endheaders()
                    response = connection.getresponse()
                    self.assertEqual(response.status, expected)
                    self.assertIn("error", json.loads(response.read()))
                finally:
                    connection.close()


class FileAndCliIntegrationTests(unittest.TestCase):
    def test_flexible_json_inputs_and_utf8_bom(self):
        source = call()
        for value in (source, [source], {"calls": [source]}):
            with self.subTest(shape=type(value).__name__):
                self.assertEqual(parse_calls(b"\xef\xbb\xbf" + json.dumps(value).encode()), [source])

    def test_jsonl_ignores_blank_lines_and_preserves_call_order(self):
        sources = [call("second"), call("first")]
        raw = ("\n" + json.dumps(sources[0]) + "\n\n" + json.dumps(sources[1]) + "\n").encode()
        self.assertEqual(parse_calls(raw, jsonl=True), sources)

    def test_jsonl_is_one_json_object_per_nonblank_line(self):
        with self.assertRaises(ValidationError):
            parse_calls(b'{"call_id":\n "broken"}', jsonl=True)
        with self.assertRaises(ValidationError):
            parse_calls(b'\n \n', jsonl=True)

    def test_file_bounds_empty_batch_and_ambiguous_json_rejected(self):
        for raw in (b"x" * (MAX_INPUT_BYTES + 1), b"[]", b'{}\x00', b'{"calls": [], "calls": []}', b"null", b"\xff"):
            with self.subTest(length=len(raw)):
                with self.assertRaises(ValidationError):
                    parse_calls(raw)
        with self.assertRaises(ValidationError):
            parse_calls(json.dumps([call(str(i)) for i in range(501)]).encode())

    def test_read_calls_dispatches_uppercase_jsonl_extension(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "calls.JSONL"
            sources = [call("one"), call("two")]
            path.write_text("\n".join(json.dumps(c) for c in sources), encoding="utf-8")
            self.assertEqual(read_calls(path), sources)

    def test_cli_audit_jsonl_writes_consistent_portable_reports(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            source, output = base / "calls.jsonl", base / "report"
            source.write_text(json.dumps(call("one")) + "\n" + json.dumps(call("two")) + "\n", encoding="utf-8")
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main(["audit", str(source), "--output", str(output)])
            self.assertEqual(code, 0, stderr.getvalue())
            saved = json.loads((output / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["summary"]["total_calls"], 2)
            self.assertEqual([c["call_id"] for c in saved["calls"]], ["one", "two"])
            self.assertTrue((output / "report.html").read_text(encoding="utf-8").startswith("<!doctype html>"))
            self.assertIn("Audited 2 calls", stdout.getvalue())

    def test_cli_bad_jsonl_and_oversized_file_return_nonzero_without_reports(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            for name, raw in (("broken.jsonl", b'{"calls":'), ("too-large.json", b" " * (MAX_INPUT_BYTES + 1))):
                with self.subTest(name=name):
                    source, output = base / name, base / (name + "-out")
                    source.write_bytes(raw)
                    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                        code = main(["audit", str(source), "--output", str(output)])
                    self.assertEqual(code, 2)
                    self.assertFalse(output.exists())

    def test_duplicate_keys_and_nonfinite_values_rejected_by_decoder(self):
        for value in ('{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}', '{"a":-Infinity}'):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    decode_json(value)


class PortableReportTests(unittest.TestCase):
    def test_html_escapes_untrusted_identifiers_and_transcript(self):
        attack = '<script>alert("unsafe")</script>'
        source = call(attack)
        source["agent_id"] = '<img src=x onerror="alert(1)">'
        source["events"].insert(2, {"event_id": "speech", "at_ms": 400, "type": "utterance", "actor": "agent", "text": attack})
        report = build_report([source], dataset=attack)
        original = deepcopy(report)
        rendered = html_report(report)
        self.assertNotIn(attack, rendered)
        self.assertNotIn(source["agent_id"], rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertIn("&lt;img", rendered)
        class Tags(HTMLParser):
            def __init__(self):
                super().__init__()
                self.tags = []
            def handle_starttag(self, tag, attrs):
                self.tags.append(tag)
        parser = Tags()
        parser.feed(rendered)
        self.assertNotIn("script", parser.tags)
        self.assertNotIn("img", parser.tags)
        self.assertEqual(report, original)

    def test_portable_report_outputs_are_equivalent_and_no_external_assets(self):
        report = build_report([call()])
        with tempfile.TemporaryDirectory() as temporary:
            json_path, html_path = write_report(report, Path(temporary) / "nested")
            self.assertEqual(json.loads(json_path.read_text(encoding="utf-8")), report)
            rendered = html_path.read_text(encoding="utf-8")
            self.assertIn("not a safety certification", rendered)
            self.assertNotIn("<script", rendered)
            self.assertNotIn('<link rel="stylesheet"', rendered)
            self.assertIn("integration-call", rendered)


if __name__ == "__main__":
    unittest.main()

"""Optional AI review: real orchestration with a mocked paid model boundary."""

from copy import deepcopy
import http.client
import io
import json
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from signaldesk.ai_review import (AISettings, DEFAULT_MODEL, ReviewError,
                                 _provider, review_call)
from signaldesk.models import ValidationError
from signaldesk.server import create_server

TEST_MODEL = "fast-model"
CUSTOM = {"provider": "custom", "base_url": "https://models.example/v1", "model": TEST_MODEL}
OPENAI = {"provider": "openai", "base_url": "https://api.openai.com/v1", "model": "gpt-4.1-mini"}


def source():
    return {"call_id": "ai-test", "agent_id": "agent-1", "events": [
        {"event_id": "ai", "at_ms": 100, "type": "disclosure", "actor": "agent", "code": "ai_identity"},
        {"event_id": "record", "at_ms": 200, "type": "disclosure", "actor": "agent", "code": "recording_notice"},
        {"event_id": "end", "at_ms": 20000, "type": "call_end", "actor": "system"},
    ]}


def output(verdict="pass", **changes):
    return {"verdict": verdict, "summary": "Reviewed the supplied events.",
            "evidence": ["ai"], "disagreements": [], **changes}


class SettingsTests(unittest.TestCase):
    def test_key_is_never_public_preserved_on_model_change_and_removed_explicitly(self):
        settings = AISettings()
        self.assertEqual(settings.public(), {"configured": False, "has_api_key": False,
                                            "provider": "custom", "model": "", "base_url": ""})
        self.assertTrue(settings.update({**CUSTOM, "api_key": "sk-test-private-key"})["configured"])
        settings.update({"model": "gpt-4.1-nano"})
        self.assertEqual(settings.credentials(), {**CUSTOM, "api_key": "sk-test-private-key", "model": "gpt-4.1-nano"})
        self.assertNotIn("sk-test-private-key", json.dumps(settings.public()))
        self.assertFalse(settings.update({"api_key": ""})["configured"])
        with self.assertRaises(ReviewError) as caught:
            settings.credentials()
        self.assertEqual(caught.exception.status, 409)

    def test_settings_validation_is_atomic_and_rejects_control_characters(self):
        settings = AISettings()
        settings.update({**CUSTOM, "api_key": "sk-before"})
        for invalid in ({}, {"api_key": "sk-new", "model": "bad model"},
                        {"api_key": "sk-test\r\nHeader:x"}, {"api_key": 5},
                        {"api_key": "ü"}, {"endpoint": "https://evil.example"},
                        {"model": None}, {"model": "x" * 201}):
            with self.subTest(value=invalid), self.assertRaises(ValidationError):
                settings.update(invalid)
        self.assertEqual(settings.credentials(), {**CUSTOM, "api_key": "sk-before"})

    def test_explicit_provider_has_base_but_no_default_model_or_credentials(self):
        settings = AISettings()
        status = settings.update({"provider": "anthropic"})
        self.assertEqual(status["base_url"], "https://api.anthropic.com/v1")
        self.assertEqual(status["model"], "")
        self.assertFalse(status["configured"])

    def test_provider_or_endpoint_change_clears_saved_key_but_model_change_preserves(self):
        settings = AISettings()
        settings.update({**CUSTOM, "api_key": "sk-existing"})
        settings.update({"model": "anthropic/claude-model:latest"})
        self.assertTrue(settings.public()["has_api_key"])
        settings.update({"base_url": "https://another.example/v1"})
        self.assertFalse(settings.public()["has_api_key"])
        settings.update({"api_key": "sk-replacement"})
        settings.update({"provider": "openai"})
        self.assertFalse(settings.public()["has_api_key"])

    def test_local_compatible_model_requires_no_key_and_supports_slash_and_colon(self):
        settings = AISettings()
        public = settings.update({"provider": "custom", "base_url": "http://localhost:11434/v1/",
                                  "model": "namespace/model:latest", "api_key": ""})
        self.assertTrue(public["configured"])
        self.assertFalse(public["has_api_key"])
        self.assertEqual(settings.credentials()["base_url"], "http://localhost:11434/v1")

    def test_endpoint_rejects_remote_plain_http_credentials_fragments_and_controls(self):
        settings = AISettings()
        for url in ("http://models.example/v1", "https://user:password@models.example/v1",
                    "https://models.example/v1?key=secret", "https://models.example/v1#fragment",
                    "file:///etc/passwd", "https://models.example\\other", "https://models.example/\nheader",
                    "https://models.example:0", "https://models.example:99999"):
            with self.subTest(url=url), self.assertRaises(ValidationError):
                settings.update({"base_url": url})


class OrchestrationTests(unittest.TestCase):
    def test_three_parallel_reviewers_discuss_all_peers_then_conclude(self):
        barrier = threading.Barrier(3)
        lock = threading.Lock()
        messages = []

        def provider(key, model, task, context, timeout):
            self.assertEqual(key, "sk-private")
            self.assertLessEqual(timeout, 12)
            with lock:
                messages.append((task, deepcopy(context)))
            if task.startswith("Stage 1") or task.startswith("Stage 2"):
                # A sequential implementation cannot pass this barrier.
                barrier.wait(timeout=2)
            return output()

        result = review_call(source(), "sk-private", DEFAULT_MODEL, provider=provider)
        self.assertEqual([s["id"] for s in result["stages"]], ["independent", "discussion", "conclusion"])
        self.assertEqual(len(messages), 7)
        for task, context in messages:
            if task.startswith("Stage 1"):
                self.assertNotIn("peer_reviews", context)
            elif task.startswith("Stage 2"):
                self.assertEqual({r["id"] for r in context["peer_reviews"]}, {"policy", "conversation", "evidence"})
            else:
                self.assertEqual(len(context["independent_reviews"]), 3)
                self.assertEqual(len(context["peer_discussion"]), 3)
        self.assertEqual(result["stages"][2]["conclusion"]["verdict"], "pass")

    def test_model_cannot_clear_deterministic_violation_or_review(self):
        violation = source()
        violation["events"].pop(0)
        review = source()
        review["events"].insert(2, {"event_id": "speech", "at_ms": 300,
                                    "type": "utterance", "actor": "agent",
                                    "text": "A guaranteed return is possible."})
        for call, expected in ((violation, "violation"), (review, "review")):
            with self.subTest(expected=expected):
                result = review_call(call, "sk-key", DEFAULT_MODEL,
                                     provider=lambda *args: output(evidence=["record"]))
                final = result["stages"][2]["conclusion"]
                self.assertEqual(final["verdict"], expected)
                self.assertIn("deterministic audit takes precedence", " ".join(final["disagreements"]))

    def test_disagreement_is_visible_and_cannot_be_silently_labelled_pass(self):
        def provider(key, model, task, context, timeout):
            return output("review" if task.startswith("Stage 2") and "Conversation reviewer" in task else "pass")
        final = review_call(source(), "sk-key", DEFAULT_MODEL, provider=provider)["stages"][2]["conclusion"]
        self.assertEqual(final["verdict"], "review")
        self.assertIn("Reviewer verdicts differ", final["disagreements"][0])

    def test_unknown_evidence_and_invalid_model_json_fail_closed(self):
        for bad in (output(evidence=["made-up-event"]), output(verdict=[]),
                    output("violation", evidence=[]), output(summary=""),
                    output(extra="ignored?"), output(disagreements=[3])):
            with self.subTest(bad=bad), self.assertRaises(ReviewError):
                review_call(source(), "sk-key", DEFAULT_MODEL, provider=lambda *args: bad)

    def test_inputs_and_outputs_redact_secrets_and_send_only_sanitized_audit_context(self):
        call = source()
        call["events"].insert(2, {"event_id": "speech", "at_ms": 300,
                                 "type": "utterance", "actor": "customer",
                                 "text": "alice@example.com password=privatepassword sk-key-value"})

        def provider(key, model, task, context, timeout):
            data = json.dumps(context)
            for secret in ("alice@example.com", "privatepassword", "sk-key-value"):
                self.assertNotIn(secret, data)
            self.assertNotIn("call_id", context)
            return output(summary="api_key=sk-key-value and alice@example.com")

        original = deepcopy(call)
        result = review_call(call, "sk-key-value", DEFAULT_MODEL, provider=provider)
        self.assertNotIn("sk-key-value", json.dumps(result))
        self.assertNotIn("alice@example.com", json.dumps(result))
        self.assertEqual(call, original)

    def test_oversized_context_is_rejected_without_paid_requests(self):
        call = source()
        for index in range(20):
            call["events"].insert(2, {"event_id": f"speech-{index}", "at_ms": 300 + index,
                                     "type": "utterance", "actor": "customer", "text": "A " * 2000})
        with patch("signaldesk.ai_review._provider") as paid:
            with self.assertRaises(ReviewError) as caught:
                review_call(call, "sk-key", TEST_MODEL, provider_config=CUSTOM)
        self.assertEqual(caught.exception.status, 413)
        paid.assert_not_called()

    def test_deadline_returns_timeout_instead_of_waiting_on_all_model_calls(self):
        released = threading.Event()

        def stalled(*args):
            released.wait(timeout=1)
            return output()

        try:
            with patch("signaldesk.ai_review.REVIEW_TIMEOUT", 0.05):
                started = time.monotonic()
                with self.assertRaises(ReviewError) as caught:
                    review_call(source(), "sk-key", DEFAULT_MODEL, provider=stalled)
                self.assertEqual(caught.exception.status, 504)
                self.assertLess(time.monotonic() - started, 0.5)
        finally:
            released.set()

    def test_provider_errors_do_not_echo_credentials_or_upstream_bodies(self):
        error = HTTPError("https://api.openai.com/v1/chat/completions", 401,
                          "sk-private-key", {}, None)
        with patch("signaldesk.ai_review.build_opener") as builder:
            builder.return_value.open.side_effect = error
            with self.assertRaises(ReviewError) as caught:
                _provider("sk-private-key", TEST_MODEL, "review", {}, 1, config=CUSTOM)
        self.assertNotIn("sk-private-key", str(caught.exception))
        self.assertIn("rejected the API key", str(caught.exception))

    def test_provider_transport_uses_fixed_host_strict_json_and_bounded_response(self):
        envelope = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output())}}]}
        with patch("signaldesk.ai_review.build_opener") as builder:
            builder.return_value.open.return_value = io.BytesIO(json.dumps(envelope).encode())
            self.assertEqual(_provider("sk-private", "gpt-4.1-mini", "review", {"timeline": []}, 3, config=OPENAI), output())
            arguments = builder.return_value.open.call_args
        request = arguments.args[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer sk-private")
        self.assertEqual(arguments.kwargs["timeout"], 3)
        payload = json.loads(request.data)
        self.assertTrue(payload["response_format"]["json_schema"]["strict"])
        self.assertEqual(payload["max_completion_tokens"], 600)
        self.assertIn("untrusted data", payload["messages"][0]["content"])
        self.assertNotIn("sk-private", payload["messages"][1]["content"])

    def test_provider_rejects_refusal_malformed_and_oversized_responses(self):
        bodies = [b"{}", b"bad-json", b"x" * 32769,
                  json.dumps({"choices": [{"finish_reason": "length", "message": {"content": "{}"}}]}).encode(),
                  json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": None, "refusal": "No"}}]}).encode()]
        for body in bodies:
            with self.subTest(body=body[:80]), patch("signaldesk.ai_review.build_opener") as builder:
                builder.return_value.open.return_value = io.BytesIO(body)
                with self.assertRaises(ReviewError):
                    _provider("sk-private", TEST_MODEL, "review", {}, 1, config=CUSTOM)

    def test_native_provider_adapters_use_matching_endpoint_headers_and_response_shape(self):
        cases = [
            ({"provider": "anthropic", "base_url": "https://api.anthropic.com/v1"},
             {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(output())}]},
             "/messages", "X-api-key"),
            ({"provider": "gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta"},
             {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(output())}]}}]},
             "/models/fast-model:generateContent", "X-goog-api-key"),
            (CUSTOM,
             {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output())}}]},
             "/chat/completions", "Authorization"),
        ]
        for config, envelope, suffix, header in cases:
            with self.subTest(provider=config["provider"]), patch("signaldesk.ai_review.build_opener") as builder:
                builder.return_value.open.return_value = io.BytesIO(json.dumps(envelope).encode())
                self.assertEqual(_provider("private-key", TEST_MODEL, "review", {}, 2, config=config), output())
                request = builder.return_value.open.call_args.args[0]
                payload = json.loads(request.data)
            self.assertTrue(request.full_url.endswith(suffix))
            self.assertNotIn("private-key", request.full_url)
            self.assertIn("private-key", request.get_header(header))
            if config["provider"] == "gemini":
                self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
            elif config["provider"] == "anthropic":
                self.assertEqual(payload["max_tokens"], 600)
                self.assertIn("system", payload)
            else:
                self.assertNotIn("response_format", payload)

    def test_keyless_local_transport_does_not_inject_empty_key_into_content(self):
        local = {"provider": "custom", "base_url": "http://127.0.0.1:11434/v1"}
        envelope = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output())}}]}
        with patch("signaldesk.ai_review.build_opener") as builder:
            builder.return_value.open.return_value = io.BytesIO(json.dumps(envelope).encode())
            self.assertEqual(_provider("", "model:latest", "review", {}, 2, config=local), output())
            request = builder.return_value.open.call_args.args[0]
            self.assertIsNone(request.get_header("Authorization"))
        final = review_call(source(), "", "model:latest", provider=lambda *args: output(), provider_config=local)
        self.assertEqual(final["stages"][2]["conclusion"]["summary"], output()["summary"])


class AIHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(0)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join(timeout=5)

    def setUp(self):
        self.server.ai_settings.update({"api_key": "", "model": "", "base_url": "", "provider": "custom"})

    def request(self, method, path, value=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            body = None if value is None else json.dumps(value).encode()
            connection.request(method, path, body, {"Content-Type": "application/json", **(headers or {})})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_settings_http_save_update_clear_and_no_key_echo(self):
        status, settings = self.request("POST", "/api/settings", {**CUSTOM, "api_key": "sk-private"})
        self.assertEqual(status, 200)
        self.assertTrue(settings["configured"])
        status, settings = self.request("GET", "/api/settings")
        self.assertEqual(status, 200)
        self.assertNotIn("sk-private", json.dumps(settings))
        self.assertTrue(self.request("POST", "/api/settings", {"model": "gpt-4.1-nano"})[1]["configured"])
        self.assertFalse(self.request("POST", "/api/settings", {"api_key": ""})[1]["configured"])

    def test_settings_do_not_bypass_origin_schema_or_secret_error_boundaries(self):
        for value in ({"api_key": "sk-private", "bad": True}, {"api_key": "sk-private\n"}, {}):
            status, error = self.request("POST", "/api/settings", value)
            self.assertEqual(status, 400)
            self.assertNotIn("sk-private", json.dumps(error))
        self.assertEqual(self.request("POST", "/api/settings", {"api_key": "sk-private"},
                                      {"Origin": "https://evil.example"})[0], 403)
        self.assertFalse(self.server.ai_settings.public()["configured"])

    def test_missing_key_bad_batches_and_busy_have_explicit_status(self):
        self.assertEqual(self.request("POST", "/api/review", {"calls": [source()]})[0], 409)
        self.assertEqual(self.request("POST", "/api/review", {"calls": [source(), source()]})[0], 400)
        bad = source()
        bad["events"] = []
        self.assertEqual(self.request("POST", "/api/review", {"calls": [bad]})[0], 400)
        self.server.ai_settings.update({**CUSTOM, "api_key": "sk-test"})
        self.server.ai_review_slots.acquire()
        try:
            self.assertEqual(self.request("POST", "/api/review", {"calls": [source()]})[0], 429)
        finally:
            self.server.ai_review_slots.release()

    def test_http_review_uses_saved_credentials_and_releases_slot_on_error(self):
        self.server.ai_settings.update({**CUSTOM, "api_key": "sk-test"})
        with patch("signaldesk.server.review_call", return_value={"call_id": "ai-test", "stages": []}) as review:
            self.assertEqual(self.request("POST", "/api/review", {"calls": [source()]})[0], 200)
            review.assert_called_once_with(source(), "sk-test", TEST_MODEL,
                                           provider_config={**CUSTOM, "api_key": "sk-test"})
        with patch("signaldesk.server.review_call", side_effect=ReviewError("The AI review timed out.", 504)):
            self.assertEqual(self.request("POST", "/api/review", {"calls": [source()]})[0], 504)
        self.assertTrue(self.server.ai_review_slots.acquire(blocking=False))
        self.server.ai_review_slots.release()

    def test_demo_source_is_raw_bundled_synthetic_calls(self):
        status, body = self.request("GET", "/api/demo/calls")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["calls"]), 12)
        self.assertIn("events", body["calls"][0])


if __name__ == "__main__":
    unittest.main()

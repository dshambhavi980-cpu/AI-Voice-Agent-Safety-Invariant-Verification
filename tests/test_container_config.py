"""Container binding must not weaken default Host and Origin boundaries."""

from contextlib import contextmanager
import http.client
import json
import threading
import unittest

from signaldesk.models import ValidationError
from signaldesk.server import create_server


@contextmanager
def running_server(**kwargs):
    server = create_server(0, **kwargs)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)


def get(server, path="/healthz", *, host=None, origin=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    headers = {}
    if host is not None:
        headers["Host"] = host
    if origin is not None:
        headers["Origin"] = origin
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


class ContainerConfigurationTests(unittest.TestCase):
    def test_default_listener_is_loopback_and_health_is_small(self):
        with running_server() as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            self.assertEqual(get(server), (200, {"status": "ok"}))

    def test_explicit_container_binding_accepts_loopback_health_probe(self):
        with running_server(host="0.0.0.0") as server:
            self.assertEqual(server.server_address[0], "0.0.0.0")
            self.assertEqual(get(server), (200, {"status": "ok"}))

    def test_invalid_bind_hosts_fail_before_a_listener_is_created(self):
        for host in ("", "localhost", "::", "192.0.2.1", "example.com", None):
            with self.subTest(host=host):
                with self.assertRaises((ValidationError, ValueError)):
                    create_server(0, host=host)

    def test_defaults_allow_localhost_at_actual_listener_port(self):
        with running_server() as server:
            authority = f"localhost:{server.server_port}"
            self.assertEqual(get(server, host=authority, origin="http://" + authority)[0], 200)

    def test_defaults_reject_a_different_mapped_port(self):
        with running_server() as server:
            port = 9876 if server.server_port != 9876 else 9877
            self.assertEqual(get(server, host=f"localhost:{port}")[0], 403)

    def test_explicit_mapped_authority_and_its_origin_are_allowed(self):
        with running_server(allowed_authorities=("localhost:9876",)) as server:
            self.assertEqual(get(server, host="localhost:9876", origin="http://localhost:9876"), (200, {"status": "ok"}))

    def test_explicit_authority_permits_nonbrowser_health_get_without_origin(self):
        with running_server(allowed_authorities=("localhost:9876",)) as server:
            self.assertEqual(get(server, host="localhost:9876"), (200, {"status": "ok"}))

    def test_explicit_authority_applies_to_demo_api_too(self):
        with running_server(allowed_authorities=("localhost:9876",)) as server:
            status, report = get(server, "/api/demo", host="localhost:9876", origin="http://localhost:9876")
            self.assertEqual(status, 200)
            self.assertEqual(report["summary"]["total_calls"], 12)

    def test_unknown_host_is_still_denied_when_mapped_authority_is_configured(self):
        with running_server(allowed_authorities=("localhost:9876",)) as server:
            for authority in ("evil.example:9876", "localhost:9877", "localhost", "0.0.0.0:9876"):
                with self.subTest(authority=authority):
                    self.assertEqual(get(server, host=authority)[0], 403)

    def test_untrusted_mismatched_null_and_non_http_origins_denied(self):
        with running_server(allowed_authorities=("localhost:9876",)) as server:
            for origin in ("http://evil.example:9876", "http://localhost:9877", "http://127.0.0.1:9876", "https://localhost:9876", "null", "http://localhost:9876/"):
                with self.subTest(origin=origin):
                    self.assertEqual(get(server, host="localhost:9876", origin=origin)[0], 403)

    def test_invalid_authority_formats_fail_closed(self):
        for authority in (
            "*", "*:9876", "*.example.com:9876", "http://localhost:9876",
            "https://localhost:9876", "localhost:9876/", "localhost:9876/path",
            "user@localhost:9876", "localhost:9876?x=1", "localhost:9876#fragment",
            "localhost:0", "localhost:65536", "localhost:-1", "localhost:not-a-port",
            "localhost:9876\r\nInjected: yes", " localhost:9876", "localhost:9876 ",
        ):
            with self.subTest(authority=authority):
                with self.assertRaises((ValidationError, ValueError)):
                    create_server(0, allowed_authorities=(authority,))

    def test_nonstring_authorities_fail_closed(self):
        for authority in (None, 9876, True, {}, []):
            with self.subTest(authority=authority):
                with self.assertRaises((ValidationError, ValueError)):
                    create_server(0, allowed_authorities=(authority,))

    def test_invalid_authority_collections_fail_closed(self):
        for authorities in ((), [], "localhost:9876", {"localhost:9876"}, ("localhost:9876",) * 11):
            with self.subTest(authorities=authorities):
                with self.assertRaises((ValidationError, ValueError)):
                    create_server(0, allowed_authorities=authorities)

    def test_allowed_local_alias_is_not_same_origin_as_different_host_header(self):
        with running_server(allowed_authorities=("localhost:9876", "127.0.0.1:9876")) as server:
            self.assertEqual(get(server, host="localhost:9876", origin="http://127.0.0.1:9876")[0], 403)

    def test_duplicate_host_or_origin_headers_are_ambiguous_and_denied(self):
        with running_server(allowed_authorities=("localhost:9876",)) as server:
            for extra_header in (("Host", "localhost:9876"), ("Origin", "http://localhost:9876")):
                with self.subTest(extra_header=extra_header):
                    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        connection.putrequest("GET", "/healthz", skip_host=True)
                        connection.putheader("Host", "localhost:9876")
                        connection.putheader("Origin", "http://localhost:9876")
                        connection.putheader(*extra_header)
                        connection.endheaders()
                        response = connection.getresponse()
                        self.assertEqual(response.status, 403)
                        response.read()
                    finally:
                        connection.close()


if __name__ == "__main__":
    unittest.main()

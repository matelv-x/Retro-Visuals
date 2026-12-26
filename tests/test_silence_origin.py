from http.client import HTTPMessage
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "files" / "classes"))
from retro_silence import update_request


class SilenceOriginTests(TestCase):
    def check_request(self, host, origin, allowed, *, peer="192.168.1.8",
                      site="same-origin", content_type="application/json",
                      forwarded=()):
        headers = HTTPMessage()
        headers["Host"] = host
        headers["Content-Type"] = content_type
        if origin is not None:
            headers["Origin"] = origin
        if site is not None:
            headers["Sec-Fetch-Site"] = site
        for value in forwarded:
            headers["X-Forwarded-Host"] = value
        handler = SimpleNamespace(headers=headers, client_address=(peer, 42001), stargate=object())
        message = ("Expected a boolean enabled value." if allowed
                   else "Use a same-origin JSON request.")
        self.assertEqual(update_request(handler, {}), {"success": False, "message": message})

    def test_direct_requests_keep_host_check(self):
        self.check_request("gate.local:8080", "http://gate.local:8080", True)
        self.check_request("gate.local:8080", "http://other.local:8080", False)
        self.check_request("localhost:8080", "http://gate.local", False,
                           forwarded=("gate.local",))
        self.check_request("gate.local:8080", "http://other.local", False,
                           peer="127.0.0.1", forwarded=("other.local",))

    def test_origin_uses_last_host_from_local_apache(self):
        self.check_request("localhost:8080", "http://192.168.1.200", True,
                           peer="127.0.0.1", forwarded=("192.168.1.200",))
        self.check_request("[::1]:8080", "https://gate.local:8443", True,
                           peer="::1", forwarded=("untrusted.local, gate.local:8443",))
        self.check_request("localhost:8080", "http://untrusted.local", False,
                           peer="127.0.0.1", forwarded=("untrusted.local", "gate.local"))
        self.check_request("localhost:8080", "http://localhost:8080", False,
                           peer="127.0.0.1", forwarded=("gate.local",))

    def test_rejects_unsafe_requests(self):
        for site in ("cross-site", "same-site"):
            with self.subTest(site=site):
                self.check_request("localhost:8080", "http://gate.local", False,
                                   peer="127.0.0.1", site=site, forwarded=("gate.local",))
        self.check_request("gate.local", "http://gate.local", False, content_type="text/plain")
        self.check_request("gate.local", "null", False)
        self.check_request("gate.local", "http://[malformed", False)

    def test_preserves_originless_json_client(self):
        self.check_request("localhost:8080", None, True, peer="127.0.0.1", site=None)

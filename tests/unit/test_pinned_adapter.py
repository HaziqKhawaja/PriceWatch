import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

from app.services.pinned_adapter import PinnedAdapter


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def session(hosts: frozenset[str]) -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    s.mount("http://", PinnedAdapter(lambda: hosts, label="URL"))
    return s


def test_loopback_blocked_with_label():
    with pytest.raises(requests.ConnectionError, match="Blocked: URL must not point"):
        session(frozenset()).get("http://127.0.0.1:9/", timeout=2)


def test_allow_listed_host_connects(server, fake_dns):
    resp = session(frozenset({"localhost"})).get(f"http://localhost:{server}/", timeout=2)
    assert resp.text == "ok"


def test_public_ip_is_pinned(monkeypatch, fake_dns):
    seen: list[tuple] = []

    def fake_create(address, *args, **kwargs):
        seen.append(address)
        raise OSError("refused")

    monkeypatch.setattr("app.services.pinned_adapter.create_connection", fake_create)
    fake_dns["pin.example"] = ["93.184.215.14"]
    with pytest.raises(requests.ConnectionError):
        session(frozenset()).get("http://pin.example:8081/", timeout=2)
    assert seen == [("93.184.215.14", 8081)]

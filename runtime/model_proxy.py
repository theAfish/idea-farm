"""Host-side inference gateway. One fixed upstream per session, one Unix socket."""

import http.client
import json
import os
import socketserver
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

ROUTES = {"/v1/chat/completions", "/v1/responses", "/v1/messages"}


def provider(alias):
    prefix = "IDEA_FARM_" + alias
    url = urlsplit(os.getenv(prefix + "_URL", "").rstrip("/"))
    if (
        not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
        or (
            url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("127.0.0.1", "::1"))
        )
    ):
        raise ValueError(f"Set {prefix}_URL to an HTTPS API base or loopback HTTP URL")
    key = os.getenv(prefix + "_KEY")
    if not key and url.scheme == "https":
        raise ValueError(f"Set {prefix}_KEY on the host")
    return url, key


class Request(BaseHTTPRequestHandler):
    timeout = 60

    def log_message(self, *_):
        pass

    def do_POST(self):
        if self.path not in ROUTES or "Transfer-Encoding" in self.headers:
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16 * 1024 * 1024:
                return self.send_error(413)
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                return self.send_error(400)
            if self.server.model:
                payload["model"] = self.server.model
            data = json.dumps(payload, allow_nan=False).encode()
        except (ValueError, RecursionError):
            return self.send_error(400)
        url, key = self.server.upstream
        headers = {"Content-Type": "application/json"}
        if self.path == "/v1/messages":
            headers["anthropic-version"] = "2023-06-01"
            if key:
                headers["x-api-key"] = key
        elif key:
            headers["Authorization"] = "Bearer " + key
        client = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        conn = client(url.hostname, url.port, timeout=300)
        started = False
        try:
            conn.request("POST", url.path + self.path[3:], body=data, headers=headers)
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                # No redirects, upstream headers or verbose authentication errors.
                return self.send_error(response.status if 400 <= response.status < 600 else 502)
            self.send_response(response.status)
            self.send_header("Content-Type", response.getheader("Content-Type", "application/json"))
            self.end_headers()
            started = True
            while chunk := response.read1(65536):
                self.wfile.write(chunk)
        except (OSError, http.client.HTTPException, ValueError):
            if not started:
                self.send_error(502)
        finally:
            conn.close()


class Gateway(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path, handler):
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(path, handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, *_):
        # Never log client input or upstream secrets on disconnect.
        pass


@contextmanager
def gateway(profile):
    alias = profile.get("provider")
    if not alias:
        yield []
        return
    upstream = provider(alias)
    with tempfile.TemporaryDirectory(prefix="idea-model-", dir="/tmp") as tmp:
        path = str(Path(tmp) / "model.sock")
        with Gateway(path, Request) as server:
            server.upstream = upstream
            server.model = profile.get("model")
            thread = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
            thread.start()
            try:
                yield ["--ro-bind", path, "/run/idea-model.sock"]
            finally:
                server.shutdown()
                thread.join()

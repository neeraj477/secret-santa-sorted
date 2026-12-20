"""Run the app locally: python dev_server.py, then open http://localhost:8000
Serves frontend/ and sends /api/* to the same Lambda handler used on AWS
(with an in-memory store instead of DynamoDB)."""
import json
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "backend"))
import app  # noqa: E402


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=os.path.join(ROOT, "frontend"), **k)

    def _api(self, method):
        u = urlsplit(self.path)
        n = int(self.headers.get("content-length") or 0)
        ev = {"requestContext": {"http": {"method": method}}, "rawPath": u.path[4:],
              "queryStringParameters": dict(parse_qsl(u.query)),
              "headers": {k.lower(): v for k, v in self.headers.items()}, "body": self.rfile.read(n).decode() if n else "{}"}
        r = app.handler(ev)
        body = r["body"].encode()
        self.send_response(r["statusCode"])
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/"):
            return self._api("GET")
        if self.path.startswith("/config.js"):
            body = b'window.API_BASE="/api";'
            self.send_response(200)
            self.send_header("content-type", "application/javascript")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        return super().do_GET()

    def do_POST(self):
        return self._api("POST")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print(f"http://localhost:{port}")
    ThreadingHTTPServer.request_queue_size = 256  # many friends joining at once
    ThreadingHTTPServer(("", port), H).serve_forever()

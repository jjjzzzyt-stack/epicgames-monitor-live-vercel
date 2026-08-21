import json
from http.server import BaseHTTPRequestHandler

APP_VERSION = "2026.08.21-epic-all-v1"


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        encoded = json.dumps({
            "ok": True,
            "service": "epic-games-all-in-one-monitor",
            "version": APP_VERSION,
            "mode": "vercel-request-driven",
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(encoded)

from http.server import BaseHTTPRequestHandler, HTTPServer
import os

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"QX MCP Bridge environment ready")

port = int(os.environ.get("PORT", "10000"))
server = HTTPServer(("0.0.0.0", port), Handler)
print(f"Listening on port {port}", flush=True)
server.serve_forever()

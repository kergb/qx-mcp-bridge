from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPConnection
import os
import socket
import struct

UPSTREAM_HOST = os.environ.get("QX_HOST", "100.100.44.1")
UPSTREAM_PORT = int(os.environ.get("QX_PORT", "9979"))
UPSTREAM_PATH = os.environ.get("QX_PATH", "/mcp")
QX_TOKEN = os.environ.get("QX_MCP_TOKEN", "")
SOCKS_HOST = "127.0.0.1"
SOCKS_PORT = 1055


def socks_connect(host, port):
    s = socket.create_connection((SOCKS_HOST, SOCKS_PORT), timeout=20)
    s.sendall(b"\x05\x01\x00")
    if s.recv(2) != b"\x05\x00":
        raise RuntimeError("SOCKS5 authentication failed")

    address = socket.inet_aton(host)
    s.sendall(b"\x05\x01\x00\x01" + address + struct.pack("!H", port))
    reply = s.recv(4)

    if len(reply) != 4 or reply[1] != 0:
        raise RuntimeError("SOCKS5 connection failed")

    atyp = reply[3]
    if atyp == 1:
        s.recv(4)
    elif atyp == 3:
        length = s.recv(1)[0]
        s.recv(length)
    elif atyp == 4:
        s.recv(16)

    s.recv(2)
    return s


class SocksHTTPConnection(HTTPConnection):
    def connect(self):
        self.sock = socks_connect(self.host, self.port)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.proxy()

    def do_POST(self):
        self.proxy()

    def do_DELETE(self):
        self.proxy()

    def proxy(self):
        if self.path != UPSTREAM_PATH:
            self.send_error(404)
            return

        if not QX_TOKEN:
            self.send_error(503, "QX_MCP_TOKEN is not configured")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length else None

            conn = SocksHTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=60)

            headers = {
                "Authorization": "Bearer " + QX_TOKEN,
                "Content-Type": self.headers.get("Content-Type", "application/json"),
                "Accept": self.headers.get("Accept", "application/json, text/event-stream"),
            }

            for name in ("MCP-Session-Id", "Last-Event-ID"):
                if self.headers.get(name):
                    headers[name] = self.headers[name]

            conn.request(self.command, UPSTREAM_PATH, body=body, headers=headers)
            response = conn.getresponse()

            self.send_response(response.status)
            for name in ("Content-Type", "MCP-Session-Id", "MCP-Protocol-Version"):
                value = response.getheader(name)
                if value:
                    self.send_header(name, value)

            self.send_header("Cache-Control", "no-cache")
            self.end_headers()

            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()

            conn.close()

        except Exception as e:
            print("Proxy error:", repr(e), flush=True)
            try:
                self.send_error(502, "MCP upstream connection failed")
            except Exception:
                pass


port = int(os.environ.get("PORT", "10000"))
print("Starting QX MCP bridge", flush=True)
ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()

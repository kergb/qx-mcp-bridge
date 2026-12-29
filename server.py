from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPConnection
from urllib.parse import urlsplit
import os
import socket
import struct

UPSTREAM_HOST = os.environ.get("QX_HOST", "100.100.44.1")
UPSTREAM_PORT = int(os.environ.get("QX_PORT", "9979"))
UPSTREAM_PATH = os.environ.get("QX_PATH", "/mcp")
QX_TOKEN = os.environ.get("QX_MCP_TOKEN", "")

SOCKS_HOST = "127.0.0.1"
SOCKS_PORT = 1055

DOWNLOAD_PREFIX = "/download/resource/"


def socks_connect(host, port):
    s = socket.create_connection(
        (SOCKS_HOST, SOCKS_PORT), timeout=20
    )

    s.sendall(b"\x05\x01\x00")

    if s.recv(2) != b"\x05\x00":
        raise RuntimeError("SOCKS5 authentication failed")

    address = socket.inet_aton(host)

    s.sendall(
        b"\x05\x01\x00\x01"
        + address
        + struct.pack("!H", port)
    )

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

    def do_HEAD(self):
        self.proxy()

    def proxy(self):

        parsed = urlsplit(self.path)
        request_path = parsed.path

        # MCP 请求
        is_mcp = request_path == UPSTREAM_PATH

        # QX 下载请求
        is_download = request_path.startswith(DOWNLOAD_PREFIX)

        if not is_mcp and not is_download:
            self.send_error(404)
            return

        # 下载请求只允许 GET 和 HEAD
        if is_download and self.command not in ("GET", "HEAD"):
            self.send_error(405)
            return

        if is_mcp and not QX_TOKEN:
            self.send_error(503, "QX_MCP_TOKEN is not configured")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length else None

            conn = SocksHTTPConnection(
                UPSTREAM_HOST,
                UPSTREAM_PORT,
                timeout=60
            )

            # 保留完整路径和签名参数
            target = self.path

            headers = {}

            if is_mcp:
                headers["Authorization"] = "Bearer " + QX_TOKEN
                headers["Content-Type"] = self.headers.get(
                    "Content-Type", "application/json"
                )
                headers["Accept"] = self.headers.get(
                    "Accept",
                    "application/json, text/event-stream"
                )

                for name in (
                    "MCP-Session-Id",
                    "Last-Event-ID"
                ):
                    if self.headers.get(name):
                        headers[name] = self.headers[name]

            else:
                # 下载请求不转发 QX MCP Token
                for name in (
                    "Range",
                    "If-Modified-Since",
                    "If-None-Match"
                ):
                    if self.headers.get(name):
                        headers[name] = self.headers[name]

            conn.request(
                self.command,
                target,
                body=body,
                headers=headers
            )

            response = conn.getresponse()

            self.send_response(response.status)

            # 转发必要的响应头
            response_headers = (
                "Content-Type",
                "Content-Length",
                "Content-Disposition",
                "Cache-Control",
                "ETag",
                "Last-Modified",
                "Accept-Ranges",
                "Content-Range",
                "Content-Encoding",
                "MCP-Session-Id",
                "MCP-Protocol-Version"
            )

            for name in response_headers:
                value = response.getheader(name)
                if value:
                    self.send_header(name, value)

            if is_mcp:
                self.send_header("Cache-Control", "no-cache")

            self.end_headers()

            # HEAD 只返回响应头
            if self.command != "HEAD":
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
                self.send_error(
                    502,
                    "Upstream connection failed"
                )
            except Exception:
                pass


port = int(os.environ.get("PORT", "10000"))

print("Starting QX MCP bridge", flush=True)

ThreadingHTTPServer(
    ("0.0.0.0", port),
    Handler
).serve_forever()

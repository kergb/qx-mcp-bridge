from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPConnection
from urllib.parse import urlsplit
import os
import socket
import struct
import json
import ipaddress

UPSTREAM_HOST = os.environ.get("QX_HOST", "100.100.44.1")
UPSTREAM_PORT = int(os.environ.get("QX_PORT", "9979"))
UPSTREAM_PATH = os.environ.get("QX_PATH", "/mcp")
QX_TOKEN = os.environ.get("QX_MCP_TOKEN", "")

SOCKS_HOST = "127.0.0.1"
SOCKS_PORT = 1055

DOWNLOAD_PREFIX = "/download/resource/"

MAX_SCRIPT_SIZE = 2 * 1024 * 1024
MAX_MCP_SIZE = 12 * 1024 * 1024


def recv_exact(sock, size):
    data = b""

    while len(data) < size:
        chunk = sock.recv(size - len(data))

        if not chunk:
            raise RuntimeError("Unexpected SOCKS5 response")

        data += chunk

    return data


def socks_connect(host, port):
    s = socket.create_connection(
        (SOCKS_HOST, SOCKS_PORT),
        timeout=20
    )

    s.sendall(b"\x05\x01\x00")

    if recv_exact(s, 2) != b"\x05\x00":
        s.close()
        raise RuntimeError("SOCKS5 authentication failed")

    address = socket.inet_aton(host)

    s.sendall(
        b"\x05\x01\x00\x01"
        + address
        + struct.pack("!H", port)
    )

    reply = recv_exact(s, 4)

    if reply[1] != 0:
        s.close()
        raise RuntimeError("SOCKS5 connection failed")

    atyp = reply[3]

    if atyp == 1:
        recv_exact(s, 4)
    elif atyp == 3:
        length = recv_exact(s, 1)[0]
        recv_exact(s, length)
    elif atyp == 4:
        recv_exact(s, 16)
    else:
        s.close()
        raise RuntimeError("Unknown SOCKS5 address type")

    recv_exact(s, 2)

    return s


class SocksHTTPConnection(HTTPConnection):

    def connect(self):
        self.sock = socks_connect(
            self.host,
            self.port
        )


def valid_download_url(url):
    parsed = urlsplit(url)

    if parsed.scheme != "http":
        return False

    if parsed.username or parsed.password:
        return False

    if parsed.path.startswith(DOWNLOAD_PREFIX) is False:
        return False

    if parsed.port != UPSTREAM_PORT:
        return False

    try:
        actual = ipaddress.ip_address(parsed.hostname)
        expected = ipaddress.ip_address(UPSTREAM_HOST)
        return actual == expected
    except ValueError:
        return parsed.hostname == UPSTREAM_HOST


def download_script(url):
    if not valid_download_url(url):
        raise RuntimeError("Rejected invalid QX download URL")

    parsed = urlsplit(url)

    target = parsed.path

    if parsed.query:
        target += "?" + parsed.query

    conn = SocksHTTPConnection(
        UPSTREAM_HOST,
        UPSTREAM_PORT,
        timeout=60
    )

    conn.request(
        "GET",
        target,
        headers={
            "Accept": "*/*",
            "Accept-Encoding": "identity"
        }
    )

    response = conn.getresponse()

    if response.status != 200:
        status = response.status
        response.read()
        conn.close()
        raise RuntimeError(
            "QX download failed with HTTP " + str(status)
        )

    result = bytearray()

    while True:
        chunk = response.read(65536)

        if not chunk:
            break

        result.extend(chunk)

        if len(result) > MAX_SCRIPT_SIZE:
            conn.close()
            raise RuntimeError("Script exceeds 2 MB limit")

    content_type = response.getheader(
        "Content-Type",
        "text/plain"
    )

    conn.close()

    return result.decode("utf-8", errors="replace"), content_type


def enrich_resource(obj):
    """
    识别 MCP 返回内容中的 download_url，
    自动下载脚本并添加正文。
    """

    if isinstance(obj, list):
        return [
            enrich_resource(item)
            for item in obj
        ]

    if not isinstance(obj, dict):
        return obj

    result = dict(obj)

    download_url = result.get("download_url")

    if isinstance(download_url, str):

        try:
            print(
                "Downloading QX resource:",
                urlsplit(download_url).path,
                flush=True
            )

            content, content_type = download_script(
                download_url
            )

            result["content"] = content
            result["content_type"] = content_type
            result["content_loaded"] = True

            print(
                "QX resource downloaded successfully:",
                len(content),
                "characters",
                flush=True
            )

        except Exception as e:

            result["content_loaded"] = False
            result["content_error"] = str(e)

            print(
                "QX resource download failed:",
                repr(e),
                flush=True
            )

    # 处理 MCP content 文本块
    for key, value in list(result.items()):

        if key == "content" and isinstance(value, str):
            continue

        if isinstance(value, list):
            result[key] = [
                enrich_resource(item)
                for item in value
            ]

        elif isinstance(value, dict):
            result[key] = enrich_resource(value)

        elif key == "text" and isinstance(value, str):

            try:
                parsed = json.loads(value)

                if isinstance(parsed, (dict, list)):
                    parsed = enrich_resource(parsed)

                    result[key] = json.dumps(
                        parsed,
                        ensure_ascii=False
                    )

            except (ValueError, TypeError):
                pass

    return result


def enrich_mcp_json(data):
    try:
        obj = json.loads(data.decode("utf-8"))

        obj = enrich_resource(obj)

        return json.dumps(
            obj,
            ensure_ascii=False
        ).encode("utf-8")

    except Exception as e:

        print(
            "MCP JSON processing failed:",
            repr(e),
            flush=True
        )

        return data


def enrich_sse_event(event):
    lines = event.splitlines()

    data_lines = [
        line[5:].lstrip()
        for line in lines
        if line.startswith("data:")
    ]

    if not data_lines:
        return event

    raw_data = "\n".join(data_lines)

    try:
        obj = json.loads(raw_data)

        obj = enrich_resource(obj)

        new_data = json.dumps(
            obj,
            ensure_ascii=False
        )

        other_lines = [
            line for line in lines
            if not line.startswith("data:")
        ]

        other_lines.extend([
            "data: " + new_data
        ])

        return "\n".join(other_lines)

    except Exception as e:

        print(
            "SSE event processing skipped:",
            repr(e),
            flush=True
        )

        return event


def process_sse(response, handler):

    event_lines = []

    while True:

        line = response.readline()

        if not line:
            break

        if line in (b"\n", b"\r\n"):

            if event_lines:
                event = b"".join(event_lines).decode(
                    "utf-8",
                    errors="replace"
                )

                processed = enrich_sse_event(event)

                handler.wfile.write(
                    processed.encode("utf-8") + b"\n\n"
                )

                handler.wfile.flush()

                event_lines = []

            else:
                handler.wfile.write(line)
                handler.wfile.flush()

        else:
            event_lines.append(line)

    if event_lines:

        event = b"".join(event_lines).decode(
            "utf-8",
            errors="replace"
        )

        processed = enrich_sse_event(event)

        handler.wfile.write(
            processed.encode("utf-8")
        )

        handler.wfile.flush()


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

        is_mcp = request_path == UPSTREAM_PATH

        is_download = request_path.startswith(
            DOWNLOAD_PREFIX
        )

        if not is_mcp and not is_download:
            self.send_error(404)
            return

        if is_download and self.command not in ("GET", "HEAD"):
            self.send_error(405)
            return

        if is_mcp and not QX_TOKEN:
            self.send_error(
                503,
                "QX_MCP_TOKEN is not configured"
            )
            return

        try:

            length = int(
                self.headers.get("Content-Length", "0")
            )

            body = self.rfile.read(length) if length else None

            conn = SocksHTTPConnection(
                UPSTREAM_HOST,
                UPSTREAM_PORT,
                timeout=60
            )

            headers = {}

            if is_mcp:

                headers["Authorization"] = (
                    "Bearer " + QX_TOKEN
                )

                headers["Content-Type"] = (
                    self.headers.get(
                        "Content-Type",
                        "application/json"
                    )
                )

                headers["Accept"] = (
                    self.headers.get(
                        "Accept",
                        "application/json, text/event-stream"
                    )
                )

                headers["Accept-Encoding"] = "identity"

                for name in (
                    "MCP-Session-Id",
                    "Last-Event-ID"
                ):

                    if self.headers.get(name):
                        headers[name] = self.headers[name]

            else:

                for name in (
                    "Range",
                    "If-Modified-Since",
                    "If-None-Match"
                ):

                    if self.headers.get(name):
                        headers[name] = self.headers[name]

                headers["Accept-Encoding"] = "identity"

            conn.request(
                self.command,
                self.path,
                body=body,
                headers=headers
            )

            response = conn.getresponse()

            content_type = response.getheader(
                "Content-Type",
                ""
            )

            self.send_response(response.status)

            if is_mcp and "text/event-stream" in content_type:

                self.send_header(
                    "Content-Type",
                    content_type
                )

                self.send_header(
                    "Cache-Control",
                    "no-cache"
                )

                self.send_header(
                    "Connection",
                    "keep-alive"
                )

                for name in (
                    "MCP-Session-Id",
                    "MCP-Protocol-Version"
                ):

                    value = response.getheader(name)

                    if value:
                        self.send_header(name, value)

                self.end_headers()

                if self.command != "HEAD":
                    process_sse(response, self)

            else:

                response_headers = (
                    "Content-Type",
                    "Content-Disposition",
                    "Cache-Control",
                    "ETag",
                    "Last-Modified",
                    "Accept-Ranges",
                    "Content-Range",
                    "MCP-Session-Id",
                    "MCP-Protocol-Version"
                )

                for name in response_headers:

                    value = response.getheader(name)

                    if value:
                        self.send_header(name, value)

                if is_mcp:
                    self.send_header(
                        "Cache-Control",
                        "no-cache"
                    )

                if self.command == "HEAD":

                    value = response.getheader("Content-Length")

                    if value:
                        self.send_header("Content-Length", value)

                    self.end_headers()

                elif is_mcp:

                    data = response.read(MAX_MCP_SIZE + 1)

                    if len(data) > MAX_MCP_SIZE:
                        raise RuntimeError(
                            "MCP response exceeds size limit"
                        )

                    if "application/json" in content_type:
                        data = enrich_mcp_json(data)

                    self.send_header(
                        "Content-Length",
                        str(len(data))
                    )

                    self.end_headers()

                    self.wfile.write(data)
                    self.wfile.flush()

                else:

                    value = response.getheader("Content-Length")

                    if value:
                        self.send_header("Content-Length", value)

                    self.end_headers()

                    while True:

                        chunk = response.read(65536)

                        if not chunk:
                            break

                        self.wfile.write(chunk)
                        self.wfile.flush()

            conn.close()

        except Exception as e:

            print(
                "Proxy error:",
                repr(e),
                flush=True
            )

            try:
                if not self.wfile.closed:
                    self.send_error(
                        502,
                        "MCP upstream connection failed"
                    )
            except Exception:
                pass


port = int(os.environ.get("PORT", "10000"))

print("Starting QX MCP bridge", flush=True)

ThreadingHTTPServer(
    ("0.0.0.0", port),
    Handler
).serve_forever()

# qx-mcp-bridge
FROM python:3.12-alpine

WORKDIR /app

RUN echo ‘from http.server import BaseHTTPRequestHandler, HTTPServer\nimport os\n\nclass Handler(BaseHTTPRequestHandler):\n    def do_GET(self):\n        self.send_response(200)\n        self.end_headers()\n        self.wfile.write(b”QX MCP Bridge environment ready”)\n\nport = int(os.environ.get(“PORT”, 10000))\nHTTPServer((“0.0.0.0”, port), Handler).serve_forever()’ > server.py

EXPOSE 10000

CMD [“python”, “server.py”]

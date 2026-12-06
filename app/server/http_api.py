# -*- coding: utf-8 -*-
"""桌面端本地 HTTP 服务（纯标准库）：把 core.api 的路由表接到 HTTP 上，并托管静态页面。"""
from __future__ import annotations

import json
import mimetypes
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from core.api import Router  # 路由表与 APK 共用

STATIC_DIR = Path(__file__).resolve().parent / "static"


class Handler(BaseHTTPRequestHandler):
    server_version = "fish-msget/0.1"
    protocol_version = "HTTP/1.1"
    router: Router = None  # 由 serve() 注入

    def log_message(self, fmt, *args):  # 静音默认访问日志
        return

    # ---------- 基础设施 ----------
    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def _send(self, status: int, payload: dict):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path):
        if not path.exists() or not path.is_file():
            self._send(404, {"ok": False, "error": "文件不存在"})
            return
        raw = path.read_bytes()
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    # ---------- 路由 ----------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/api/"):
            query = dict(urllib.parse.parse_qsl(parsed.query))
            status, payload = self.router.dispatch("GET", parsed.path, query, {})
            if parsed.path == "/api/export" and status == 200:
                return self._send_file(Path(payload["path"]))
            return self._send(status, payload)

        rel = parsed.path.lstrip("/") or "index.html"
        target = (STATIC_DIR / rel).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())):
            return self._send(403, {"ok": False, "error": "越界"})
        return self._send_file(target)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        query = dict(urllib.parse.parse_qsl(parsed.query))
        body = self._read_json()
        status, payload = self.router.dispatch("POST", parsed.path, query, body)
        return self._send(status, payload)


def serve(service, host: str = "127.0.0.1", port: int = 8787) -> ThreadingHTTPServer:
    Handler.router = Router(service)
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    return httpd

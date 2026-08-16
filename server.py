#!/usr/bin/env python3
# 材料价格库 · 后端（无第三方依赖，标准库即可运行）
# 职责：托管前端 + 分享数据(只读) + 我的库(云端同步，按 libId 存取)
import http.server
import socketserver
import sqlite3
import os
import json
import uuid
import datetime
import re

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.db")
ROOT = os.path.dirname(os.path.abspath(__file__))

# PWA 静态资源（仅允许这些文件名，避免目录穿越）
STATIC = {
    "/manifest.webmanifest": "application/manifest+json",
    "/sw.js": "application/javascript",
    "/icon.svg": "image/svg+xml",
    "/icon-180.png": "image/png",
    "/icon-192.png": "image/png",
    "/icon-512.png": "image/png",
}


def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute(
        """CREATE TABLE IF NOT EXISTS shares (
            id TEXT PRIMARY KEY, data TEXT, created_at TEXT, updated_at TEXT)"""
    )
    c.execute(
        """CREATE TABLE IF NOT EXISTS libs (
            id TEXT PRIMARY KEY, data TEXT, updated_at TEXT)"""
    )
    conn.commit()
    conn.close()


def now_iso():
    return datetime.datetime.utcnow().isoformat()


def valid_id(s):
    return bool(re.fullmatch(r"[\w-]{4,40}", s or ""))


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, fn, ctype="text/html"):
        path = os.path.join(ROOT, fn)
        try:
            with open(path, "rb") as f:
                body = f.read()
            self._send(200, body, ctype)
        except FileNotFoundError:
            self._send(404, "not found", "text/plain")

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            obj = json.loads(raw)
        except Exception:
            obj = None
        return obj, raw

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        from urllib.parse import urlparse

        p = urlparse(self.path)
        path = p.path
        if path in STATIC:
            self._serve_file(path.lstrip("/"), STATIC[path])
            return
        if path in ("/", "/index.html"):
            self._serve_file("index.html")
        elif path.startswith("/share/"):
            self._serve_file("index.html")
        elif path.startswith("/api/share/"):
            sid = path.split("/")[-1]
            conn = sqlite3.connect(DB)
            row = conn.execute("SELECT data FROM shares WHERE id=?", (sid,)).fetchone()
            conn.close()
            if row:
                self._send(200, row[0])
            else:
                self._send(404, json.dumps({"error": "not found"}))
        elif path.startswith("/api/lib/") and path.endswith("/meta"):
            lid = path.split("/")[-2]
            conn = sqlite3.connect(DB)
            row = conn.execute("SELECT updated_at FROM libs WHERE id=?", (lid,)).fetchone()
            conn.close()
            if row:
                self._send(200, json.dumps({"updated_at": row[0]}))
            else:
                self._send(404, json.dumps({"error": "not found"}))
        elif path.startswith("/api/lib/"):
            lid = path.split("/")[-1]
            if not valid_id(lid):
                self._send(400, json.dumps({"error": "bad id"}))
                return
            conn = sqlite3.connect(DB)
            row = conn.execute("SELECT data FROM libs WHERE id=?", (lid,)).fetchone()
            conn.close()
            if row:
                self._send(200, row[0])
            else:
                self._send(404, json.dumps({"error": "not found"}))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        from urllib.parse import urlparse

        p = urlparse(self.path)
        if p.path == "/api/share":
            obj, raw = self._read_json()
            if not isinstance(obj, dict) or "materials" not in obj:
                self._send(400, json.dumps({"error": "invalid body"}))
                return
            sid = uuid.uuid4().hex[:10]
            ts = now_iso()
            conn = sqlite3.connect(DB)
            conn.execute("INSERT INTO shares VALUES (?,?,?,?)", (sid, raw.decode("utf-8"), ts, ts))
            conn.commit(); conn.close()
            self._send(200, json.dumps({"id": sid, "url": "/share/" + sid}))
        elif p.path == "/api/lib":
            obj, raw = self._read_json()
            if not isinstance(obj, dict):
                self._send(400, json.dumps({"error": "invalid body"}))
                return
            lid = uuid.uuid4().hex[:12]
            ts = now_iso()
            conn = sqlite3.connect(DB)
            conn.execute("INSERT INTO libs VALUES (?,?,?)", (lid, raw.decode("utf-8"), ts))
            conn.commit(); conn.close()
            self._send(200, json.dumps({"id": lid}))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_PUT(self):
        from urllib.parse import urlparse

        p = urlparse(self.path)
        if p.path.startswith("/api/share/"):
            sid = p.path.split("/")[-1]
            obj, raw = self._read_json()
            ts = now_iso()
            conn = sqlite3.connect(DB)
            cur = conn.execute("UPDATE shares SET data=?, updated_at=? WHERE id=?",
                               (raw.decode("utf-8"), ts, sid))
            conn.commit(); affected = cur.rowcount; conn.close()
            self._send(200 if affected else 404, json.dumps({"ok": bool(affected)}))
        elif p.path.startswith("/api/lib/"):
            lid = p.path.split("/")[-1]
            if not valid_id(lid):
                self._send(400, json.dumps({"error": "bad id"}))
                return
            obj, raw = self._read_json()
            if obj is None:
                self._send(400, json.dumps({"error": "invalid body"}))
                return
            ts = now_iso()
            conn = sqlite3.connect(DB)
            exists = conn.execute("SELECT 1 FROM libs WHERE id=?", (lid,)).fetchone()
            if exists:
                conn.execute("UPDATE libs SET data=?, updated_at=? WHERE id=?", (raw.decode("utf-8"), ts, lid))
            else:
                conn.execute("INSERT INTO libs VALUES (?,?,?)", (lid, raw.decode("utf-8"), ts))
            conn.commit(); conn.close()
            self._send(200, json.dumps({"ok": True, "updated_at": ts}))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 10000))
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("0.0.0.0", port), Handler) as httpd:
        print(f"材料价格库 running on port {port}")
        httpd.serve_forever()

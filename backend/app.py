#!/usr/bin/env python3
"""XMKTI Panel: server HTTP lokal di 127.0.0.1:5758."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import traceback
import urllib.request
import webbrowser
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlsplit

if __package__ in (None, ""):
    sys.path[0] = str(Path(__file__).resolve().parent.parent)

from backend.api import ROUTES, Download, Panel
from backend.config import APP_DIR, HOST, PORT, VERSION, WINDOWS, data_dir
from backend.errors import PanelError

COOKIE = "xmkti_session"
MAX_JSON = 8 * 1024 * 1024
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".woff2": "font/woff2"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Body:
    """Badan permintaan yang menghitung sisa byte, agar koneksi tetap sinkron."""

    def __init__(self, raw, length):
        self.raw, self.left = raw, length

    def read(self, size):
        data = self.raw.read(min(size, self.left))
        self.left -= len(data)
        return data


class Request:
    def __init__(self, query, length, body):
        self.query, self.length, self._body, self.body = query, length, body, {}

    def stream(self):
        return self._body


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "XMKTI-Panel"
    sys_version = ""
    timeout = 120

    @property
    def panel(self) -> Panel:
        return self.server.panel

    def log_message(self, *_args):
        pass

    # ---- respons

    def _headers(self, status, kind, length, extra=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store" if kind.startswith("application") else "no-cache")
        for key, value in extra:
            self.send_header(key, value)
        if self.body.left:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()

    def _json(self, data, status=200, extra=()):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8", "replace")
        self._headers(status, "application/json; charset=utf-8", len(raw), extra)
        self.wfile.write(raw)

    def _file(self, item: Download):
        try:
            with open(item.path, "rb") as fh:
                size = os.fstat(fh.fileno()).st_size
                name = "attachment; filename*=UTF-8''" + quote(item.name)
                self._headers(200, "application/octet-stream", size, [("Content-Disposition", name)])
                shutil.copyfileobj(fh, self.wfile, 1 << 20)
        finally:
            if item.temporary:
                item.path.unlink()

    def _static(self, path):
        root = APP_DIR / "frontend"
        target = (root / unquote(path).lstrip("/")).resolve() if path != "/" else root / "index.html"
        if root not in target.parents or not target.is_file() or target.suffix not in TYPES:
            return self._json({"error": "Halaman tidak ditemukan."}, 404)
        raw = target.read_bytes()
        self._headers(200, TYPES[target.suffix], len(raw))
        if self.command != "HEAD":
            self.wfile.write(raw)

    # ---- keamanan

    def _token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return cookie[COOKIE].value if COOKIE in cookie else ""

    def _guard(self):
        """Tolak DNS rebinding (Host asing) dan permintaan dari website lain (CSRF)."""
        port = self.server.server_address[1]
        hosts = ("%s:%d" % (HOST, port), "localhost:%d" % port)
        if self.headers.get("Host", "").lower() not in hosts:
            raise PanelError("Buka panel lewat http://%s:%d." % (HOST, port), 421)
        origin = self.headers.get("Origin")
        if origin and origin not in ["http://" + h for h in hosts]:
            raise PanelError("Permintaan dari website lain ditolak.", 403)
        if self.command not in ("GET", "HEAD") and self.headers.get("X-XMKTI") != "1":
            raise PanelError("Permintaan ditolak: header panel tidak ada.", 403)

    def _session(self, token):
        return [("Set-Cookie", "%s=%s; Path=/; HttpOnly; SameSite=Strict" % (COOKIE, token))]

    def _public(self, path, req):
        """Rute yang bisa dipanggil sebelum login."""
        auth = self.panel.auth
        if (self.command, path) == ("GET", "/api/session"):
            return self._json({"app": "xmkti-panel", "configured": auth.configured, "active": auth.valid(self._token()),
                               "version": VERSION, "platform": self.panel.platform.id})
        if (self.command, path) == ("POST", "/api/setup"):
            return self._json({}, extra=self._session(auth.setup(req.body.get("password"))))
        if (self.command, path) == ("POST", "/api/login"):
            return self._json({}, extra=self._session(auth.login(req.body.get("password"))))
        return False

    # ---- alur utama

    def handle_request(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        self.body = Body(self.rfile, max(length, 0))
        try:
            self._guard()
            if length < 0 or self.headers.get("Transfer-Encoding"):
                self.close_connection = True
                raise PanelError("Permintaan tanpa panjang yang jelas tidak didukung.", 411)
            url = urlsplit(self.path)
            if not url.path.startswith("/api/"):
                if self.command not in ("GET", "HEAD"):
                    raise PanelError("Metode tidak didukung.", 405)
                return self._static(url.path)
            req = Request(dict(parse_qsl(url.query, keep_blank_values=True)), length, self.body)
            if self.command != "PUT" and length:
                if length > MAX_JSON:
                    raise PanelError("Data terlalu besar.", 413)
                req.body = json.loads(self.body.read(length).decode("utf-8"))
                if not isinstance(req.body, dict):
                    raise PanelError("Data tidak valid.")
            if self._public(url.path, req) is not False:
                return None
            token = self._token()
            if not self.panel.auth.valid(token):
                raise PanelError("Sesi berakhir. Silakan masuk lagi.", 401)
            if (self.command, url.path) == ("POST", "/api/logout"):
                self.panel.auth.logout(token)
                return self._json({}, extra=self._session("; Max-Age=0"))
            if (self.command, url.path) == ("POST", "/api/password"):
                new = self.panel.auth.change(req.body.get("old"), req.body.get("new"))
                return self._json({}, extra=self._session(new))
            handler = ROUTES.get((self.command, url.path))
            if not handler:
                raise PanelError("Alamat API tidak dikenal.", 404)
            result = handler(self.panel, req)
            return self._file(result) if isinstance(result, Download) else self._json(result)
        except PanelError as error:
            return self._json({"error": str(error)}, error.status)
        except ConnectionError:
            self.close_connection = True
        except (ValueError, OSError, RuntimeError) as error:
            # Izin ditolak, disk penuh, input rusak: pesannya berguna bagi pengguna.
            return self._json({"error": getattr(error, "strerror", None) and "%s: %s" % (
                error.strerror, error.filename or "") or str(error)}, 400)
        except Exception:
            traceback.print_exc()
            return self._json({"error": "Terjadi kesalahan di dalam panel. Detailnya ada di terminal."}, 500)
        return None

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = handle_request


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Di Windows, SO_REUSEADDR membolehkan dua proses memakai port yang sama.
    allow_reuse_address = not WINDOWS


def make_server(folder, port=PORT) -> Server:
    server = Server((HOST, port), Handler)
    server.panel = Panel(Path(folder).resolve())
    server.panel.stop = server.shutdown
    return server


def already_running(port) -> bool:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://%s:%d/api/session" % (HOST, port), timeout=3) as reply:
            return json.load(reply).get("app") == "xmkti-panel"
    except (OSError, ValueError):
        return False


def main():
    parser = argparse.ArgumentParser(prog="xmkti-panel", description="Panel kontrol web lokal")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true", help="jangan buka browser")
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command")
    task = sub.add_parser("backup", help="backup satu website (dipakai oleh cron)")
    task.add_argument("domain")
    task.add_argument("--db", default="", help="nama database, pisahkan dengan koma")
    reset = sub.add_parser("reset-password", help="hapus password panel yang terlupa")
    reset.set_defaults(domain="")
    args = parser.parse_args()

    if not WINDOWS and os.geteuid() == 0:
        parser.error("jangan jalankan panel sebagai root; gunakan user biasa")
    if args.command == "backup":
        panel = Panel(data_dir().resolve())
        try:
            panel.backups.create(args.domain, [n for n in args.db.split(",") if n], lambda t: print(t, end=""))
        except (PanelError, ValueError, OSError) as error:
            sys.exit("Backup gagal: %s" % error)
        return
    url = "http://%s:%d" % (HOST, args.port)
    if already_running(args.port):
        if args.command == "reset-password":
            sys.exit("Matikan panel dulu, lalu ulangi perintah ini.")
        print("XMKTI Panel sudah berjalan di " + url)
        if not args.no_browser:
            webbrowser.open(url)
        return
    if args.command == "reset-password":
        Panel(data_dir().resolve()).state.update(auth=None)
        print("Password dihapus. Buka panel untuk membuat password baru.")
        return
    try:
        server = make_server(data_dir(), args.port)
    except OSError as error:
        sys.exit("Port %d tidak bisa dipakai: %s" % (args.port, error))
    print("XMKTI Panel %s berjalan di %s\nTekan Ctrl+C untuk mematikan." % (VERSION, url), flush=True)
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print("Panel dimatikan.")


if __name__ == "__main__":
    main()

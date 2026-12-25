"""Rute REST. Setiap fungsi menerima ``Request`` dan mengembalikan data JSON."""
from __future__ import annotations

import os
import shlex
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from core import validate

from . import system
from .auth import Auth
from .backup import Backups
from .config import APP_DIR, VERSION, WINDOWS, State
from .cron import Cron
from .database import Database
from .errors import PanelError
from .files import Files, save_stream
from .jobs import Jobs, stream
from .sites import Sites

MAX_SQL = 4 * 1024 ** 3
ROUTES = {}


def route(method, path):
    def wrap(func):
        ROUTES[method, path] = func
        return func
    return wrap


class Download:
    """Respons berupa file. ``temporary`` dihapus setelah terkirim."""

    def __init__(self, path, name, temporary=False):
        self.path, self.name, self.temporary = Path(path), name, temporary


class Panel:
    def __init__(self, folder):
        self.state = State(folder)
        if WINDOWS:
            from .windows import Windows as Platform
        else:
            from .linux import Linux as Platform
        self.platform = Platform(self.state)
        self.auth = Auth(self.state)
        self.jobs = Jobs()
        self.files = Files(self.state, self.platform)
        self.db = Database(self.state, self.platform)
        self.sites = Sites(self.state, self.platform, self.files)
        self.backups = Backups(self.state, self.files, self.db)
        self.cron = Cron()
        self.stop = lambda: None

    def web_root(self):
        return self.state.get("web_root") or self.platform.default_web_root()


# ---------------------------------------------------------------- dasbor

@route("GET", "/api/overview")
def overview(panel, _req):
    return {
        "services": panel.platform.services(),
        "webserver": panel.platform.current_webserver(),
        "webservers": list(panel.platform.webservers),
        "ports": {"http": panel.platform.http_port, "https": panel.platform.https_port},
        "php": panel.platform.php_versions(),
        "pma": panel.platform.pma_available(),
        "sites": panel.sites.list(),
        "web_root": panel.web_root(),
        "job": next((j.view() for j in list(panel.jobs.items.values()) if j.status == "running"), None),
    }


@route("GET", "/api/system")
def system_info(_panel, _req):
    return system.snapshot()


@route("POST", "/api/service")
def service(panel, req):
    action = req.body.get("action")
    if action not in ("start", "stop", "restart", "enable", "disable"):
        raise PanelError("Aksi tidak dikenal.")
    panel.platform.service(req.body.get("id"), action)
    return {}


@route("POST", "/api/webserver")
def webserver(panel, req):
    return panel.sites.set_webserver(req.body.get("name"))


@route("POST", "/api/install")
def install(panel, req):
    component = str(req.body.get("component"))
    cmd, stdin = panel.platform.install_command(component)

    def work(job):
        stream(job, cmd, stdin)
        # Komponen baru (misalnya phpMyAdmin) bisa melengkapi website yang sudah ada.
        if panel.state.get("sites") and panel.platform.current_webserver():
            panel.sites.reapply()
    return panel.jobs.start("Memasang " + component, work)


@route("GET", "/api/job")
def job(panel, req):
    return panel.jobs.get(req.query.get("id"))


# ---------------------------------------------------------------- website

@route("POST", "/api/sites")
def site_add(panel, req):
    return panel.sites.add(req.body)


@route("PATCH", "/api/sites")
def site_update(panel, req):
    allowed = ("type", "root", "php", "port", "ssl", "pma", "enabled")
    return panel.sites.update(req.query.get("domain"), {k: v for k, v in req.body.items() if k in allowed})


@route("DELETE", "/api/sites")
def site_remove(panel, req):
    return panel.sites.remove(req.query.get("domain"), req.query.get("files") == "1")


@route("GET", "/api/ssl/ca")
def ssl_ca(panel, _req):
    path = Path(panel.platform.ca_file())
    if not path.exists():
        raise PanelError("Sertifikat CA dibuat saat SSL pertama kali diaktifkan pada sebuah website.", 404)
    return Download(path, "xmkti-panel-ca.crt")


# ---------------------------------------------------------------- database

@route("GET", "/api/databases")
def databases(panel, _req):
    return panel.db.overview()


@route("POST", "/api/databases")
def database_add(panel, req):
    panel.db.create(req.body.get("name"), req.body.get("user"), req.body.get("password"))
    return {}


@route("DELETE", "/api/databases")
def database_remove(panel, req):
    panel.db.drop(req.query.get("name"))
    return {}


@route("POST", "/api/databases/user")
def database_password(panel, req):
    panel.db.set_password(req.body.get("user"), req.body.get("password"))
    return {}


@route("DELETE", "/api/databases/user")
def database_user_remove(panel, req):
    panel.db.drop_user(req.query.get("user"))
    return {}


@route("GET", "/api/databases/export")
def database_export(panel, req):
    name = validate.db_name(req.query.get("name"))
    target = panel.state.folder / ("export-%s.sql.gz" % uuid.uuid4().hex)
    panel.db.dump(name, target)
    return Download(target, "%s_%s.sql.gz" % (name, time.strftime("%Y%m%d-%H%M%S")), temporary=True)


@route("PUT", "/api/databases/import")
def database_import(panel, req):
    if req.length > MAX_SQL:
        raise PanelError("File SQL terlalu besar.", 413)
    name = validate.db_name(req.query.get("name"))
    with tempfile.TemporaryDirectory(dir=str(panel.state.folder)) as tmp:
        source = Path(tmp) / "import.sql"
        save_stream(req.stream(), req.length, source)
        panel.db.load(name, source)
    return {}


# ---------------------------------------------------------------- PHP

@route("GET", "/api/php")
def php_info(panel, req):
    return panel.platform.php_info(req.query.get("version"))


@route("POST", "/api/php")
def php_set(panel, req):
    panel.platform.php_set(req.body.get("version"), req.body.get("settings"))
    return {}


@route("POST", "/api/php/extension")
def php_ext(panel, req):
    panel.platform.php_ext(req.body.get("version"), req.body.get("name"), bool(req.body.get("enabled")))
    return {}


# ---------------------------------------------------------------- file

@route("GET", "/api/files")
def files_list(panel, req):
    path = req.query.get("path")
    if not path:
        root = panel.web_root()
        path = root if os.path.isdir(root) else str(panel.files.roots()[0])
    return panel.files.list(path)


@route("GET", "/api/files/text")
def files_read(panel, req):
    return panel.files.read(req.query.get("path"))


@route("GET", "/api/files/download")
def files_download(panel, req):
    path = panel.files.follow(req.query.get("path"))
    if not path.is_file():
        raise PanelError("Folder tidak bisa diunduh langsung. Kompres dulu menjadi zip.")
    return Download(path, path.name)


@route("PUT", "/api/files/upload")
def files_upload(panel, req):
    panel.files.upload(req.query.get("path"), req.query.get("name"), req.stream(), req.length,
                       req.query.get("overwrite") == "1")
    return {}


@route("POST", "/api/files")
def files_action(panel, req):
    body, files = req.body, panel.files
    action, paths = body.get("action"), body.get("paths") or []
    if not isinstance(paths, list):
        raise PanelError("Daftar file tidak valid.")
    if action == "write":
        return files.write(body.get("path"), body.get("text", ""), body.get("mtime", ""))
    if action == "mkdir" or action == "touch":
        files.create(body.get("path"), body.get("name"), action == "mkdir")
    elif action == "rename":
        files.rename(body.get("path"), body.get("name"))
    elif action in ("move", "copy"):
        files.transfer(paths, body.get("path"), action == "move")
    elif action == "chmod":
        files.chmod(body.get("path"), body.get("mode"))
    elif action == "delete":
        files.delete(paths)
    elif action == "compress":
        files.compress(paths, body.get("name"))
    elif action == "extract":
        files.extract(body.get("path"))
    else:
        raise PanelError("Aksi tidak dikenal.")
    return {}


@route("GET", "/api/trash")
def trash(panel, _req):
    return panel.files.trash_list()


@route("POST", "/api/trash")
def trash_restore(panel, req):
    panel.files.trash_restore(req.body.get("id"))
    return {}


@route("DELETE", "/api/trash")
def trash_empty(panel, _req):
    panel.files.trash_empty()
    return {}


# ---------------------------------------------------------------- backup

@route("GET", "/api/backups")
def backups(panel, _req):
    return {"items": panel.backups.list(), "folder": str(panel.backups.folder)}


@route("POST", "/api/backups")
def backup_create(panel, req):
    domain, names = req.body.get("domain"), req.body.get("databases") or []
    return panel.jobs.start("Backup %s" % domain, lambda job: panel.backups.create(domain, names, job.log))


@route("POST", "/api/backups/restore")
def backup_restore(panel, req):
    name = req.body.get("name")
    panel.backups.path(name)
    return panel.jobs.start("Memulihkan %s" % name, lambda job: panel.backups.restore(name, job.log))


@route("DELETE", "/api/backups")
def backup_delete(panel, req):
    panel.backups.delete(req.query.get("name"))
    return {}


@route("GET", "/api/backups/download")
def backup_download(panel, req):
    path = panel.backups.path(req.query.get("name"))
    return Download(path, path.name)


# ---------------------------------------------------------------- cron

def need_cron(panel):
    if not panel.platform.has_cron:
        raise PanelError("Cron hanya tersedia di Linux.")
    return panel.cron


@route("GET", "/api/cron")
def cron_list(panel, _req):
    script = " ".join(shlex.quote(p) for p in (sys.executable, str(APP_DIR / "backend/app.py")))
    return {"items": need_cron(panel).list(), "backup_command": script + " backup"}


@route("POST", "/api/cron")
def cron_add(panel, req):
    need_cron(panel).add(req.body.get("name"), req.body.get("schedule"), req.body.get("command"))
    return {}


@route("PATCH", "/api/cron")
def cron_toggle(panel, req):
    need_cron(panel).toggle(req.query.get("id"), bool(req.body.get("enabled")))
    return {}


@route("DELETE", "/api/cron")
def cron_remove(panel, req):
    need_cron(panel).remove(req.query.get("id"))
    return {}


# ---------------------------------------------------------------- log

@route("GET", "/api/logs")
def logs(panel, _req):
    return panel.platform.logs(panel.state.get("sites"))


@route("GET", "/api/log")
def log(panel, req):
    lines = int(req.query.get("lines") or 200)
    return panel.platform.log(str(req.query.get("key")), max(1, min(lines, 2000)))


# ---------------------------------------------------------------- pengaturan

@route("GET", "/api/settings")
def settings(panel, _req):
    creds = panel.state.get("db")
    return {
        "web_root": panel.web_root(), "backup_keep": panel.state.get("backup_keep"),
        "xampp": panel.state.get("xampp"), "data": str(panel.state.folder), "version": VERSION,
        "db": {k: creds[k] for k in ("user", "host", "port")} if creds else None,
        "ca": Path(panel.platform.ca_file()).exists(),
    }


@route("POST", "/api/settings")
def settings_save(panel, req):
    body, changes = req.body, {}
    if "web_root" in body:
        changes["web_root"] = validate.path(body["web_root"], WINDOWS)
        panel.files.resolve(changes["web_root"], must_exist=False)
    if "backup_keep" in body:
        keep = str(body["backup_keep"])
        if not keep.isdigit() or not 1 <= int(keep) <= 100:
            raise PanelError("Jumlah backup harus 1 sampai 100.")
        changes["backup_keep"] = int(keep)
    if "xampp" in body:
        folder = str(body["xampp"]).strip()
        if folder:
            folder = validate.path(folder, True)
            if not (Path(folder) / "apache/bin/httpd.exe").exists():
                raise PanelError("XAMPP tidak ditemukan di %s." % folder)
        changes["xampp"] = folder
    panel.state.update(**changes)
    return {}


@route("POST", "/api/settings/db")
def settings_db(panel, req):
    """Simpan akun admin database, tetapi hanya jika akunnya benar-benar bisa masuk."""
    old = panel.state.get("db")
    if req.body.get("reset"):
        new = panel.platform.default_db_credentials()
    else:
        host = str(req.body.get("host") or "localhost")
        if host not in ("localhost", "127.0.0.1"):
            raise PanelError("Host database harus localhost atau 127.0.0.1.")
        new = {"user": validate.db_user(req.body.get("user")), "password": validate.db_password(req.body.get("password")),
               "host": host, "port": validate.port(req.body["port"]) if req.body.get("port") else 0}
    panel.state.update(db=new)
    try:
        panel.db.query("SELECT 1")
    except PanelError:
        panel.state.update(db=old)
        raise
    return {}


@route("POST", "/api/shutdown")
def shutdown(panel, _req):
    if panel.jobs.busy():
        raise PanelError("Masih ada pekerjaan yang berjalan. Tunggu sampai selesai.", 409)
    threading.Timer(0.3, panel.stop).start()
    return {}

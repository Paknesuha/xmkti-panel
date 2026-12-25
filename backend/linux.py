"""Debian/Ubuntu: systemd, apt, dan helper root lewat sudo."""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

from core import certs

from . import phpini
from .errors import PanelError

HELPER = "/usr/local/lib/xmkti-panel/xmkti-helper"
CA_FILE = certs.ca_paths("/etc/xmkti-panel/ssl")[0]


class Linux:
    id = "linux"
    http_port = 80
    https_port = 443
    webservers = ("nginx", "apache2")
    has_cron = True

    def __init__(self, state):
        self.state = state
        self._ports = {}
        self._ports_key = None

    # ---- jembatan ke helper

    def helper(self, command, **data):
        done = subprocess.run(["sudo", "-n", HELPER, command], input=json.dumps(data).encode(),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            result = json.loads(done.stdout.decode("utf-8", "replace"))
        except ValueError:
            detail = done.stderr.decode("utf-8", "replace").strip()
            raise PanelError("Komponen root panel tidak bisa dijalankan. Jalankan ulang install.sh.\n" + detail, 500)
        if "error" in result:
            raise PanelError(result["error"])
        return result

    # ---- layanan

    @staticmethod
    def php_versions():
        found = [Path(p).parts[3] for p in glob.glob("/etc/php/*/fpm/php.ini")]
        return sorted((v for v in found if re.fullmatch(r"\d\.\d{1,2}", v)),
                      key=lambda v: [int(n) for n in v.split(".")])

    @staticmethod
    def _db_unit():
        if os.path.exists("/usr/sbin/mariadbd"):
            return "mariadb"
        return "mysql" if os.path.exists("/usr/sbin/mysqld") else ""

    @staticmethod
    def _unit_info(units):
        """Properti systemd untuk beberapa unit dalam satu panggilan."""
        if not units:
            return {}
        try:
            text = subprocess.run(["systemctl", "show", "-p", "Id,ActiveState,SubState,UnitFileState,MainPID"]
                                  + [u + ".service" for u in units],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode()
        except OSError:
            raise PanelError("systemd tidak ditemukan. XMKTI Panel membutuhkan systemd.", 500)
        result = {}
        for unit, block in zip(units, text.strip().split("\n\n")):
            result[unit] = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        return result

    def _listening(self, info):
        """Port per proses; helper hanya dipanggil lagi jika ada PID yang berubah."""
        key = tuple(sorted((unit, data.get("MainPID")) for unit, data in info.items()))
        if key != self._ports_key:
            try:
                self._ports = self.helper("ports")
            except PanelError:
                self._ports = {}
            self._ports_key = key
        return self._ports

    def services(self):
        items = [
            {"id": "nginx", "name": "Nginx", "role": "Web server", "unit": "nginx",
             "installed": os.path.exists("/usr/sbin/nginx"), "procs": ["nginx"], "install": ["nginx"]},
            {"id": "apache2", "name": "Apache", "role": "Web server", "unit": "apache2",
             "installed": os.path.exists("/usr/sbin/apache2"), "procs": ["apache2"], "install": ["apache2"]},
        ]
        db = self._db_unit()
        items.append({"id": "db", "name": {"mariadb": "MariaDB", "mysql": "MySQL"}.get(db, "MariaDB atau MySQL"),
                      "role": "Database", "unit": db, "installed": bool(db), "procs": ["mariadbd", "mysqld"],
                      "install": ["mariadb", "mysql"]})
        versions = self.php_versions()
        for version in versions:
            items.append({"id": "php" + version, "name": "PHP " + version, "role": "PHP-FPM",
                          "unit": "php%s-fpm" % version, "installed": True, "procs": [], "install": [],
                          "socket": "/run/php/php%s-fpm.sock" % version})
        if not versions:
            items.append({"id": "php", "name": "PHP", "role": "PHP-FPM", "unit": "", "installed": False,
                          "procs": [], "install": ["php"]})
        info = self._unit_info([item["unit"] for item in items if item["installed"]])
        ports = self._listening(info)
        for item in items:
            data = info.get(item["unit"], {}) if item["installed"] else {}
            item["active"] = data.get("ActiveState") == "active"
            item["failed"] = data.get("ActiveState") == "failed"
            item["enabled"] = data.get("UnitFileState") == "enabled"
            item["pid"] = int(data.get("MainPID") or 0)
            names = item.pop("procs")
            item["ports"] = sorted({p for n in names for p in ports.get(n, [])}) if item["active"] else []
            item["can_autostart"] = True
        items.append({"id": "phpmyadmin", "name": "phpMyAdmin", "role": "Antarmuka database", "unit": "",
                      "installed": self.pma_available(), "install": ["phpmyadmin"], "app": True,
                      "active": False, "failed": False, "enabled": False, "pid": 0, "ports": []})
        return items

    def service(self, service_id, action):
        unit = next((s["unit"] for s in self.services() if s["id"] == service_id and s["installed"] and s["unit"]), None)
        if not unit:
            raise PanelError("Layanan tidak ditemukan.", 404)
        if action == "start" and unit in self.webservers:
            other = next(s for s in self.services() if s["id"] in self.webservers and s["id"] != unit)
            if other["active"]:
                raise PanelError("%s sedang memakai port 80. Pakai tombol 'Jadikan web server utama' untuk berpindah."
                                 % other["name"])
        self.helper("service", unit=unit, action=action)
        self._ports_key = None

    def install_command(self, component):
        if component not in ("nginx", "apache2", "mariadb", "mysql", "php", "phpmyadmin"):
            raise PanelError("Paket tidak dikenal.")
        return ["sudo", "-n", HELPER, "install"], json.dumps({"component": component})

    # ---- website

    def current_webserver(self):
        """Pilihan tersimpan; jika belum ada, pakai yang sedang berjalan atau terpasang."""
        saved = self.state.get("webserver")
        installed = [n for n in self.webservers if os.path.exists("/usr/sbin/" + n)]
        if saved in installed:
            return saved
        if not installed:
            return ""
        info = self._unit_info(installed)
        running = [n for n in installed if info.get(n, {}).get("ActiveState") == "active"]
        return (running or installed)[0]

    def apply(self, sites, server=None):
        server = server or self.current_webserver()
        if not server:
            raise PanelError("Pasang Nginx atau Apache dulu dari Dasbor.")
        for site in sites:
            if site["enabled"]:
                allow_traverse(site["root"])
        result = self.helper("apply", server=server, sites=sites)
        self._ports_key = None
        return result

    def set_webserver(self, name, sites):
        if name not in self.webservers:
            raise PanelError("Web server tidak dikenal.")
        result = self.apply(sites, name)
        self.helper("webserver", server=name)
        self._ports_key = None
        self.state.update(webserver=name)
        return dict(result, running=True)

    @staticmethod
    def pma_available():
        return os.path.exists("/usr/share/phpmyadmin/index.php")

    @staticmethod
    def default_web_root():
        return str(Path.home() / "www")

    @staticmethod
    def file_roots():
        return [str(Path.home())] + [p for p in ("/var/www", "/srv") if os.path.isdir(p)]

    @staticmethod
    def ca_file():
        return CA_FILE

    # ---- PHP

    def php_info(self, version):
        self._need_php(version)
        base = Path("/etc/php") / version
        texts = []
        for path in [base / "fpm/php.ini"] + sorted((base / "fpm/conf.d").glob("*.ini")):
            try:
                texts.append(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
        enabled = {re.sub(r"^\d+-", "", p.stem) for p in (base / "fpm/conf.d").glob("*.ini")}
        names = sorted(p.stem for p in (base / "mods-available").glob("*.ini"))
        return {"version": version, "file": str(base / "fpm/conf.d/99-xmkti.ini"),
                "settings": phpini.read_settings(*texts),
                "extensions": [{"name": n, "enabled": n in enabled} for n in names]}

    def _need_php(self, version):
        if version not in self.php_versions():
            raise PanelError("PHP %s belum terpasang." % version, 404)

    def php_set(self, version, settings):
        self._need_php(version)
        self.helper("php-set", version=version, settings=settings)

    def php_ext(self, version, name, enabled):
        self._need_php(version)
        self.helper("php-ext", version=version, name=name, enabled=enabled)

    # ---- database

    def default_db_credentials(self):
        created = self.helper("db-bootstrap")
        return {"user": created["user"], "password": created["password"], "host": "localhost", "port": 0}

    @staticmethod
    def db_tool(*names):
        return next((p for p in map(shutil.which, names) if p), None)

    # ---- log

    def logs(self, sites):
        items = []
        for name, label in (("nginx", "Nginx"), ("apache2", "Apache")):
            if os.path.exists("/usr/sbin/" + name):
                items += [{"key": name + "-error", "label": label + ": error"},
                          {"key": name + "-access", "label": label + ": akses"}]
        db = self._db_unit()
        if db:
            items.append({"key": db, "label": "Database"})
        items += [{"key": "php-" + v, "label": "PHP-FPM " + v} for v in self.php_versions()]
        server = self.current_webserver()
        for site in sites:
            for kind, label in (("error", "error"), ("access", "akses")):
                items.append({"key": "site-%s-%s:%s" % (server, kind, site["domain"]),
                              "label": "%s: %s" % (site["domain"], label)})
        return items

    def log(self, key, lines):
        return self.helper("log", key=key, lines=lines)


def allow_traverse(root):
    """Izinkan www-data melewati folder induk milik user (home Ubuntu berizin 0750).

    Hanya hak lewat (x) yang diberikan, bukan hak melihat isi folder.
    """
    chain, current = [], Path(root).resolve()
    while True:
        chain.append(current)
        if current == current.parent:
            break
        current = current.parent
    for folder in chain:
        try:
            info = folder.stat()
        except OSError:
            continue
        needed = stat.S_IXOTH | (stat.S_IROTH if folder == chain[0] else 0)
        if info.st_uid != os.getuid() or info.st_mode & needed == needed:
            continue
        rights = "rx" if folder == chain[0] else "x"
        setfacl = shutil.which("setfacl")
        if setfacl and subprocess.run([setfacl, "-m", "u:www-data:" + rights, str(folder)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            continue
        folder.chmod(stat.S_IMODE(info.st_mode) | needed)

"""Windows: mengendalikan XAMPP yang sudah terpasang."""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import time
from pathlib import Path

from core import certs, hostsfile, validate, vhost

from . import phpini, winadmin
from .errors import PanelError

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | NO_WINDOW
CANDIDATES = (r"C:\xampp", r"D:\xampp", r"E:\xampp", r"C:\Program Files\xampp")
VHOST_FILE = "conf/extra/xmkti-vhosts.conf"
INCLUDE = 'Include "conf/extra/xmkti-vhosts.conf"'


def read(path) -> str:
    return Path(path).read_text(encoding="utf-8", errors="surrogateescape")


def write(path, text):
    """Tulis dengan akhir baris Windows dan simpan salinan sebelum perubahan pertama."""
    path = Path(path)
    backup = path.with_name(path.name + ".xmkti-bak")
    if path.exists() and not backup.exists():
        backup.write_bytes(path.read_bytes())
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="\r\n") as fh:
        fh.write(text)


def processes(names) -> list:
    """[(pid, nama, path)] lewat Toolhelp; path kosong jika tidak boleh dibaca."""
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                    ("exe", wintypes.WCHAR * 260)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    for function in (kernel.Process32FirstW, kernel.Process32NextW):
        function.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                  ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]

    found = []
    snap = kernel.CreateToolhelp32Snapshot(0x2, 0)
    entry = Entry()
    entry.size = ctypes.sizeof(Entry)
    more = kernel.Process32FirstW(snap, ctypes.byref(entry))
    while more:
        if entry.exe.lower() in names:
            path = ""
            handle = kernel.OpenProcess(0x1000, False, entry.pid)
            if handle:
                buffer, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
                if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                    path = buffer.value
                kernel.CloseHandle(handle)
            found.append((entry.pid, entry.exe.lower(), path))
        more = kernel.Process32NextW(snap, ctypes.byref(entry))
    kernel.CloseHandle(snap)
    return found


def listening() -> dict:
    """pid -> port. Dikenali dari alamat lawan 0.0.0.0:0, bukan teks yang ikut bahasa Windows."""
    text = subprocess.run(["netstat", "-ano", "-p", "TCP"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=NO_WINDOW).stdout.decode("ascii", "replace")
    result = {}
    for line in text.splitlines():
        cols = line.split()
        if len(cols) >= 5 and cols[0] == "TCP" and cols[2] == "0.0.0.0:0" and cols[-1].isdigit():
            result.setdefault(int(cols[-1]), set()).add(int(cols[1].rsplit(":", 1)[1]))
    return result


class Windows:
    id = "windows"
    webservers = ("apache",)
    has_cron = False

    def __init__(self, state):
        self.state = state
        self._php_cache = (None, [])

    # ---- lokasi XAMPP

    def base(self, required=True):
        options = [self.state.get("xampp"), os.environ.get("XAMPP_HOME", "")] + list(CANDIDATES)
        for option in options:
            if option and (Path(option) / "apache/bin/httpd.exe").exists():
                return Path(option)
        if required:
            raise PanelError("XAMPP tidak ditemukan. Pasang XAMPP, atau isi lokasinya di menu Pengaturan.")
        return None

    def _ports_from(self, name, default):
        base = self.base(False)
        if not base:
            return default
        try:
            hits = re.findall(r"^\s*Listen\s+(?:\S+:)?(\d+)", read(base / "apache/conf" / name), re.M | re.I)
        except OSError:
            hits = []
        return int(hits[0]) if hits else default

    @property
    def http_port(self):
        return self._ports_from("httpd.conf", 80)

    @property
    def https_port(self):
        return self._ports_from("extra/httpd-ssl.conf", 443)

    # ---- layanan

    def _running(self, base, exe):
        """PID proses milik XAMPP ini saja, bukan server lain yang kebetulan bernama sama."""
        wanted = str(base).lower().replace("/", "\\").rstrip("\\") + "\\"
        return [pid for pid, _name, path in processes({exe}) if not path or path.lower().startswith(wanted)]

    def services(self):
        base = self.base(False)
        ports = listening() if base else {}
        items = []
        for sid, name, role, exe, marker in (
                ("apache", "Apache", "Web server", "httpd.exe", "apache/bin/httpd.exe"),
                ("mysql", "MySQL/MariaDB", "Database", "mysqld.exe", "mysql/bin/mysqld.exe")):
            installed = bool(base) and (base / marker).exists()
            pids = self._running(base, exe) if installed else []
            as_service = bool(installed and winadmin._state(winadmin.SERVICES[sid]))
            items.append({"id": sid, "name": name, "role": role, "unit": winadmin.SERVICES[sid] if as_service else "",
                          "installed": installed, "install": [], "active": bool(pids), "failed": False,
                          "enabled": as_service, "can_autostart": True, "pid": pids[0] if pids else 0,
                          "ports": sorted({p for pid in pids for p in ports.get(pid, ())})})
        for sid, name, role, ok in (
                ("php", "PHP " + (self.php_versions() or [""])[0], "Modul Apache", bool(self.php_versions())),
                ("phpmyadmin", "phpMyAdmin", "Antarmuka database", self.pma_available())):
            items.append({"id": sid, "name": name.strip(), "role": role, "unit": "", "installed": ok, "install": [],
                          "app": True, "active": False, "failed": False, "enabled": False, "pid": 0, "ports": []})
        return items

    def service(self, service_id, action):
        if service_id not in winadmin.SERVICES:
            raise PanelError("Layanan tidak ditemukan.", 404)
        base = self.base()
        managed = bool(winadmin._state(winadmin.SERVICES[service_id]))
        exe = "httpd.exe" if service_id == "apache" else "mysqld.exe"
        running = bool(self._running(base, exe))
        if action == "enable":
            if not managed:
                if running:
                    self._stop(base, service_id)
                try:
                    self._elevate([{"op": "install", "service": service_id, "xampp": str(base), "start": running}])
                except PanelError:
                    if running:  # izin ditolak atau gagal: kembalikan seperti semula
                        self._start(base, service_id)
                    raise
        elif action == "disable":
            if managed:
                self._elevate([{"op": "stop", "service": service_id}, {"op": "remove", "service": service_id}])
                if running:
                    self._start(base, service_id)
        elif managed:
            steps = {"start": ["start"], "stop": ["stop"], "restart": ["stop", "start"]}[action]
            self._elevate([{"op": op, "service": service_id} for op in steps])
        else:
            if action in ("stop", "restart") and running:
                self._stop(base, service_id)
            if action in ("start", "restart"):
                self._start(base, service_id)

    @staticmethod
    def _elevate(actions):
        try:
            winadmin.elevate(actions)
        except (RuntimeError, OSError) as error:
            raise PanelError(str(error))

    def _start(self, base, service_id):
        if service_id == "apache":
            cmd, exe = [str(base / "apache/bin/httpd.exe")], "httpd.exe"
            self._configtest(base)
        else:
            cmd = [str(base / "mysql/bin/mysqld.exe"), "--defaults-file=" + str(base / "mysql/bin/my.ini"),
                   "--standalone"]
            exe = "mysqld.exe"
        if self._running(base, exe):
            return
        # Kesalahan awal (misalnya port terpakai) hanya ditulis ke stderr, belum ke file log.
        output = self.state.folder / (service_id + "-start.log")
        with open(output, "wb") as out:
            proc = subprocess.Popen(cmd, cwd=str(base), stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                    creationflags=DETACHED, close_fds=True)
        limit = time.monotonic() + 30
        while time.monotonic() < limit:
            if proc.poll() is not None:
                detail = output.read_text(encoding="utf-8", errors="replace").strip()[-1500:]
                raise PanelError("%s langsung berhenti. Penyebab tersering: port dipakai program lain "
                                 "(IIS, Skype, MySQL lain).\n%s" % (exe, detail or "Periksa menu Log."))
            if any(pid in listening() for pid in self._running(base, exe)):
                return
            time.sleep(0.4)
        raise PanelError("%s belum siap setelah 30 detik. Periksa menu Log." % exe)

    def _stop(self, base, service_id):
        exe = "httpd.exe" if service_id == "apache" else "mysqld.exe"
        if service_id == "mysql":
            # Matikan dengan rapi dulu supaya tabel InnoDB tidak perlu dipulihkan.
            creds = self.state.get("db") or self.default_db_credentials()
            env = dict(os.environ, MYSQL_PWD=creds["password"])
            subprocess.run([str(base / "mysql/bin/mysqladmin.exe"), "-u", creds["user"], "-h", "127.0.0.1",
                            "-P", str(creds["port"] or 3306), "shutdown"], env=env, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            if self._gone(base, exe, 15):
                return
        for pid in self._running(base, exe):
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        if not self._gone(base, exe, 10):
            raise PanelError("%s tidak bisa dihentikan. Coba dari XAMPP Control Panel." % exe)
        pid_file = base / "apache/logs/httpd.pid"
        if service_id == "apache" and pid_file.exists():
            pid_file.unlink()

    def _gone(self, base, exe, seconds):
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            if not self._running(base, exe):
                return True
            time.sleep(0.3)
        return False

    @staticmethod
    def install_command(_component):
        raise PanelError("Di Windows, komponen dipasang lewat penginstal XAMPP.")

    # ---- website

    def current_webserver(self):
        return "apache" if self.base(False) else ""

    @staticmethod
    def _configtest(base):
        done = subprocess.run([str(base / "apache/bin/httpd.exe"), "-t"], cwd=str(base), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        if done.returncode:
            raise PanelError("Uji konfigurasi Apache gagal.\n" + done.stdout.decode("utf-8", "replace").strip())

    def _cert(self, base, domain):
        crt, key = certs.ensure_cert(str(self.state.folder / "ssl"), domain, str(base / "apache/bin/openssl.exe"))
        return crt.replace("\\", "/"), key.replace("\\", "/")

    def render(self, base, sites):
        root = str(base).replace("\\", "/")
        logs, http, https = root + "/apache/logs", self.http_port, self.https_port
        # Vhost pertama menjadi bawaan, jadi localhost tetap membuka htdocs.
        text = vhost.MARK + '<VirtualHost *:%d>\n    ServerName localhost\n    DocumentRoot "%s/htdocs"\n' \
                            '</VirtualHost>\n' % (http, root)
        for site in sites:
            if not site["enabled"]:
                continue
            cert = self._cert(base, site["domain"]) if site["ssl"] else None
            text += "\n" + vhost.apache(site["domain"], site["root"].replace("\\", "/"), site["type"],
                                        port=site["port"], cert=cert, log_dir=logs, http_port=http, https_port=https)
            if site["pma"]:
                name = vhost.pma_domain(site["domain"])
                cert = self._cert(base, name) if site["ssl"] else None
                text += "\n" + vhost.apache(name, root + "/phpMyAdmin", "php", cert=cert, log_dir=logs,
                                            local_only=True, http_port=http, https_port=https)
        return text

    def apply(self, sites, server=None):
        base = self.base()
        conf, target = base / "apache/conf/httpd.conf", base / "apache" / VHOST_FILE
        old_conf = read(conf)
        old_vhosts = read(target) if target.exists() else None
        new_conf = old_conf
        if INCLUDE not in new_conf:
            new_conf = new_conf.rstrip("\n") + "\n\n# XMKTI Panel\n" + INCLUDE + "\n"
        if any(s["type"] == "proxy" for s in sites):
            for module in ("proxy_module", "proxy_http_module"):
                new_conf = re.sub(r"(?m)^\s*#\s*(LoadModule\s+%s\s)" % module, r"\1", new_conf)
        try:
            write(target, self.render(base, sites))
            if new_conf != old_conf:
                write(conf, new_conf)
            self._configtest(base)
            self._hosts(sites)
        except Exception:
            if new_conf != old_conf:
                write(conf, old_conf)
            if old_vhosts is None:
                if target.exists():
                    target.unlink()
            else:
                write(target, old_vhosts)
            raise
        running = bool(self._running(base, "httpd.exe"))
        if running:
            self.service("apache", "restart")
        warnings = []
        if any(s["pma"] and s["enabled"] for s in sites) and not self.pma_available():
            warnings.append("Folder phpMyAdmin tidak ada di XAMPP.")
        return {"running": running, "warnings": warnings}

    def _hosts(self, sites):
        """Minta izin admin hanya jika isi file hosts memang perlu berubah."""
        names = vhost.host_names(sites)
        current = read(winadmin.hosts_path()).replace("\r\n", "\n")
        if hostsfile.render(current, names) != current and (names or hostsfile.BEGIN in current):
            self._elevate([{"op": "hosts", "domains": names}])

    def set_webserver(self, _name, _sites):
        raise PanelError("XAMPP hanya memakai Apache.")

    def pma_available(self):
        base = self.base(False)
        return bool(base) and (base / "phpMyAdmin/index.php").exists()

    def default_web_root(self):
        base = self.base(False)
        return str(base / "htdocs") if base else str(Path.home() / "www")

    def file_roots(self):
        base = self.base(False)
        return ([str(base / "htdocs")] if base else []) + [str(Path.home())]

    def ca_file(self):
        return certs.ca_paths(str(self.state.folder / "ssl"))[0]

    # ---- PHP

    def php_versions(self):
        base = self.base(False)
        if not (base and (base / "php/php.ini").exists() and (base / "php/php.exe").exists()):
            return []
        exe = base / "php/php.exe"
        key = (str(exe), exe.stat().st_mtime)
        if self._php_cache[0] != key:
            done = subprocess.run([str(exe), "-n", "-v"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  creationflags=NO_WINDOW)
            hit = re.match(r"PHP (\d+\.\d+)", done.stdout.decode("ascii", "replace"))
            self._php_cache = (key, [hit.group(1)] if hit else [])
        return list(self._php_cache[1])

    def php_info(self, version):
        path = self.base() / "php/php.ini"
        text = read(path)
        return {"version": version, "file": str(path), "settings": phpini.read_settings(text),
                "extensions": [{"name": n, "enabled": on} for n, on in sorted(phpini.list_extensions(text).items())]}

    def _edit_ini(self, change):
        base = self.base()
        path = base / "php/php.ini"
        old = read(path)
        write(path, change(old))
        try:
            self._configtest(base)
            if self._running(base, "httpd.exe"):
                self.service("apache", "restart")
        except PanelError:
            write(path, old)
            raise

    def php_set(self, _version, settings):
        values = validate.php_settings(settings)
        self._edit_ini(lambda text: phpini.write_settings(text, values))

    def php_ext(self, _version, name, enabled):
        name = validate.extension(name)
        try:
            self._edit_ini(lambda text: phpini.toggle_extension(text, name, enabled))
        except KeyError:
            raise PanelError("Ekstensi %s tidak ada di php.ini." % name)

    # ---- database

    def default_db_credentials(self):
        port = 3306
        base = self.base(False)
        if base:
            try:
                hit = re.search(r"^\s*port\s*=\s*(\d+)", read(base / "mysql/bin/my.ini"), re.M)
                port = int(hit.group(1)) if hit else port
            except OSError:
                pass
        return {"user": "root", "password": "", "host": "127.0.0.1", "port": port}

    def db_tool(self, *names):
        base = self.base(False)
        if base:
            for name in names:
                path = base / "mysql/bin" / (name + ".exe")
                if path.exists():
                    return str(path)
        return None

    # ---- log

    def _log_files(self, sites):
        base = self.base(False)
        if not base:
            return {}
        logs = base / "apache/logs"
        files = {"apache-error": ("Apache: error", logs / "error.log"),
                 "apache-access": ("Apache: akses", logs / "access.log"),
                 "php": ("PHP: error", base / "php/logs/php_error_log"),
                 "mysql": ("Database", base / "mysql/data/mysql_error.log")}
        for site in sites:
            for kind, label in (("error", "error"), ("access", "akses")):
                files["site-%s:%s" % (kind, site["domain"])] = (
                    "%s: %s" % (site["domain"], label), logs / ("xmkti-%s.%s.log" % (site["domain"], kind)))
        return files

    def logs(self, sites):
        return [{"key": key, "label": label} for key, (label, _path) in self._log_files(sites).items()]

    def log(self, key, lines):
        files = self._log_files(self.state.get("sites"))
        if key not in files:
            raise PanelError("Log tidak dikenal.", 404)
        path = files[key][1]
        if not path.exists():
            return {"path": str(path), "text": ""}
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 512 * 1024))
            text = fh.read().decode("utf-8", "replace")
        return {"path": str(path), "text": "\n".join(text.splitlines()[-lines:])}

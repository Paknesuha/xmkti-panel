"""Operasi MariaDB/MySQL lewat program klien resmi (tanpa driver Python)."""
from __future__ import annotations

import gzip
import os
import re
import shutil
import subprocess
import zlib

from core import validate

from .config import write_private
from .errors import PanelError

SYSTEM_DBS = {"mysql", "information_schema", "performance_schema", "sys", "phpmyadmin"}
SYSTEM_USERS = {"root", "mysql", "mariadb.sys", "mysql.sys", "mysql.session", "mysql.infoschema",
                "debian-sys-maint", "xmkti_admin", "pma", "phpmyadmin", ""}
HOSTS = ("localhost", "127.0.0.1")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def literal(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def grant_pattern(name: str) -> str:
    """Garis bawah adalah wildcard pada GRANT, jadi harus di-escape."""
    return "`" + name.replace("_", "\\_") + "`"


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "0": "\0"}.get(m.group(1), m.group(1)), value)


class Database:
    def __init__(self, state, platform):
        self.state = state
        self.platform = platform

    # ---- koneksi

    def credentials(self):
        saved = self.state.get("db")
        if saved:
            return saved
        created = self.platform.default_db_credentials()
        self.state.update(db=created)
        return created

    def _tool(self, *names):
        path = self.platform.db_tool(*names)
        if not path:
            raise PanelError("Program klien database tidak ditemukan. Pasang MariaDB/MySQL dulu.")
        return path

    def _command(self, *names):
        creds = self.credentials()
        lines = ["[client]", "user=\"%s\"" % creds["user"], "host=\"%s\"" % creds.get("host", "localhost")]
        lines.append('password="%s"' % creds["password"].replace("\\", "\\\\").replace('"', '\\"'))
        if creds.get("port"):
            lines.append("port=%d" % creds["port"])
        conf = self.state.folder / "db-client.cnf"
        text = "\n".join(lines) + "\n"
        with self.state.lock:
            if not conf.exists() or conf.read_text(encoding="utf-8") != text:
                write_private(conf, text)
        return [self._tool(*names), "--defaults-extra-file=" + str(conf)]

    @staticmethod
    def _explain(stderr: bytes) -> PanelError:
        text = stderr.decode("utf-8", "replace").strip()
        if re.search(r"ERROR (2002|2003|2013)|Can't connect", text):
            return PanelError("Server database belum berjalan. Nyalakan dulu dari Dasbor.\n" + text, 503)
        if "Access denied for user" in text:
            return PanelError("Login admin database ditolak. Periksa akunnya di menu Pengaturan.\n" + text, 502)
        return PanelError(text or "Perintah database gagal.")

    def query(self, sql: str) -> list:
        cmd = self._command("mariadb", "mysql") + ["--batch", "--skip-column-names",
                                                  "--default-character-set=utf8mb4", "--connect-timeout=5"]
        done = subprocess.run(cmd, input=sql.encode("utf-8"), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              creationflags=NO_WINDOW)
        if done.returncode:
            raise self._explain(done.stderr)
        rows = done.stdout.decode("utf-8", "replace").splitlines()
        return [[_unescape(col) for col in row.split("\t")] for row in rows]

    # ---- baca

    def overview(self) -> dict:
        version = self.query("SELECT VERSION()")[0][0]
        sizes = {}
        for name, tables, size in self.query(
                "SELECT s.schema_name, COUNT(t.table_name), COALESCE(SUM(t.data_length + t.index_length), 0) "
                "FROM information_schema.schemata s LEFT JOIN information_schema.tables t "
                "ON t.table_schema = s.schema_name GROUP BY s.schema_name ORDER BY s.schema_name"):
            sizes[name] = {"name": name, "tables": int(tables), "size": int(float(size)), "users": []}
        for pattern, user in self.query("SELECT DISTINCT Db, User FROM mysql.db ORDER BY User"):
            name = pattern.replace("\\_", "_").replace("\\%", "%")
            if name in sizes and user not in SYSTEM_USERS:
                sizes[name]["users"].append(user)
        users = [row[0] for row in self.query("SELECT DISTINCT User FROM mysql.user ORDER BY User")]
        return {
            "version": version,
            "databases": [item for name, item in sizes.items() if name not in SYSTEM_DBS],
            "users": [user for user in users if user not in SYSTEM_USERS],
        }

    def names(self):
        return [item["name"] for item in self.overview()["databases"]]

    def _own_db(self, name):
        name = validate.db_name(name)
        if name.lower() in SYSTEM_DBS:
            raise PanelError("Database sistem tidak boleh diubah dari panel.")
        return name

    def _own_user(self, user):
        user = validate.db_user(user)
        if user.lower() in SYSTEM_USERS:
            raise PanelError("User sistem tidak boleh diubah dari panel.")
        return user

    # ---- tulis

    def create(self, name, user="", password=""):
        name = self._own_db(name)
        user = self._own_user(user) if user else ""
        password = validate.db_password(password)
        if user:
            known = [row[0] for row in self._hosts_of(user)]
            if known and password:
                raise PanelError("User '%s' sudah ada. Kosongkan password untuk memakai user itu, "
                                 "atau ganti passwordnya di daftar user." % user)
            if not known and not password:
                raise PanelError("Isi password untuk user baru '%s'." % user)
        if self.query("SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name = %s"
                      % literal(name))[0][0] != "0":
            raise PanelError("Database '%s' sudah ada." % name)
        sql = "CREATE DATABASE `%s` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n" % name
        if user:
            sql += self._grant_sql(name, user, password, known or HOSTS)
        self.query(sql)

    def _hosts_of(self, user):
        return self.query("SELECT Host FROM mysql.user WHERE User = %s" % literal(user))

    @staticmethod
    def _grant_sql(name, user, password, hosts):
        sql = ""
        for host in hosts:
            account = "%s@%s" % (literal(user), literal(host))
            if password:
                sql += "CREATE USER IF NOT EXISTS %s IDENTIFIED BY %s;\n" % (account, literal(password))
            sql += "GRANT ALL PRIVILEGES ON %s.* TO %s;\n" % (grant_pattern(name), account)
        return sql

    def drop(self, name):
        self.query("DROP DATABASE `%s`" % self._own_db(name))

    def set_password(self, user, password):
        user, password = self._own_user(user), validate.db_password(password)
        if not password:
            raise PanelError("Password baru tidak boleh kosong.")
        rows = self._hosts_of(user)
        if not rows:
            raise PanelError("User '%s' tidak ditemukan." % user)
        self.query("".join("ALTER USER %s@%s IDENTIFIED BY %s;\n" % (literal(user), literal(row[0]), literal(password))
                           for row in rows))

    def drop_user(self, user):
        user = self._own_user(user)
        rows = self._hosts_of(user)
        if not rows:
            raise PanelError("User '%s' tidak ditemukan." % user)
        self.query("".join("DROP USER %s@%s;\n" % (literal(user), literal(row[0])) for row in rows))

    # ---- ekspor & impor

    def dump(self, name, target):
        """Simpan dump SQL ke ``target`` (gzip bila berakhiran .gz)."""
        name = self._own_db(name)
        cmd = self._command("mariadb-dump", "mysqldump") + [
            "--single-transaction", "--routines", "--triggers", "--default-character-set=utf8mb4", name]
        opener = gzip.open if str(target).endswith(".gz") else open
        errors = self.state.folder / "dump-error.log"
        with open(errors, "w+b") as err, opener(target, "wb") as out:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, creationflags=NO_WINDOW)
            with proc.stdout:
                shutil.copyfileobj(proc.stdout, out, 1 << 20)
            code = proc.wait()
            err.seek(0)
            message = err.read()
        errors.unlink()
        if code:
            os.unlink(target)
            raise self._explain(message)

    def load(self, name, source):
        """Impor file .sql / .sql.gz ke database yang sudah ada."""
        name = self._own_db(name)
        with open(source, "rb") as fh:
            packed = fh.read(2) == b"\x1f\x8b"
        opener = gzip.open if packed else open
        cmd = self._command("mariadb", "mysql") + ["--default-character-set=utf8mb4", name]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                creationflags=NO_WINDOW)
        try:
            with opener(source, "rb") as fh:
                shutil.copyfileobj(fh, proc.stdin, 1 << 20)
        except (gzip.BadGzipFile, EOFError, zlib.error):
            proc.kill()
            proc.wait()
            raise PanelError("File .gz rusak.")
        except OSError:
            pass  # klien berhenti lebih dulu; pesannya ada di stderr
        try:
            proc.stdin.close()
        except OSError:
            pass
        with proc.stderr:
            message = proc.stderr.read()
        if proc.wait():
            raise self._explain(message)

    def ensure(self, name):
        self.query("CREATE DATABASE IF NOT EXISTS `%s` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                   % self._own_db(name))

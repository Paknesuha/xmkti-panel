"""Aksi Windows yang butuh hak Administrator: file hosts dan Windows Service.

Panel sendiri berjalan tanpa hak admin. Saat dibutuhkan, modul ini dijalankan
ulang lewat dialog UAC dengan daftar aksi pada file JSON sementara.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import hostsfile, validate

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SERVICES = {"apache": "Apache2.4", "mysql": "mysql"}


def hosts_path() -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "drivers", "etc", "hosts")


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def _run(*cmd, cwd=None):
    done = subprocess.run(list(cmd), cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                          creationflags=NO_WINDOW)
    if done.returncode:
        raise RuntimeError("%s\n%s" % (" ".join(cmd), done.stdout.decode("utf-8", "replace").strip()))


def _state(name) -> str:
    done = subprocess.run(["sc.exe", "query", name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=NO_WINDOW)
    if done.returncode:
        return ""
    # Baris STATE memuat angka yang sama di semua bahasa Windows.
    hit = re.search(r":\s+([1-7])\s+[A-Z_]+", "\n".join(done.stdout.decode("utf-8", "replace").splitlines()[3:]))
    return {"1": "stopped", "4": "running"}.get(hit.group(1), "pending") if hit else "pending"


def _wait(name, wanted, seconds=30):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        if _state(name) == wanted:
            return
        time.sleep(0.4)
    raise RuntimeError("Layanan %s tidak mencapai status %s." % (name, wanted))


def perform(actions):
    for item in actions:
        op = item["op"]
        if op == "hosts":
            hostsfile.update(hosts_path(), [validate.domain(d) for d in item["domains"]])
            continue
        name = SERVICES[item["service"]]
        if op == "stop" and _state(name) == "running":
            _run("sc.exe", "stop", name)
            _wait(name, "stopped")
        elif op == "start" and _state(name) != "running":
            _run("sc.exe", "start", name)
            _wait(name, "running")
        elif op == "install" and not _state(name):
            base = Path(validate.path(item["xampp"], windows=True))
            if item["service"] == "apache":
                cmd = [str(base / "apache/bin/httpd.exe"), "-k", "install", "-n", name]
            else:
                cmd = [str(base / "mysql/bin/mysqld.exe"), "--install", name,
                       "--defaults-file=" + str(base / "mysql/bin/my.ini")]
            try:
                # XAMPP portable memakai path tanpa huruf drive, jadi drive kerjanya harus sama.
                _run(*cmd, cwd=str(base))
                if item.get("start"):
                    _run("sc.exe", "start", name)
                    _wait(name, "running")
            except RuntimeError:
                if _state(name):
                    _run("sc.exe", "delete", name)
                raise
        elif op == "remove" and _state(name):
            _run("sc.exe", "delete", name)


def elevate(actions):
    """Jalankan aksi; tampilkan UAC jika proses ini bukan admin."""
    if is_admin():
        return perform(actions)
    with tempfile.TemporaryDirectory(prefix="xmkti-") as folder:
        job, out = Path(folder) / "job.json", Path(folder) / "result.json"
        job.write_text(json.dumps(actions), encoding="utf-8")

        def quoted(text):
            return "'" + str(text).replace("'", "''") + "'"
        args = ",".join(quoted('"%s"' % a) for a in (Path(__file__).resolve(), job, out))
        script = "Start-Process -FilePath %s -ArgumentList %s -Verb RunAs -WindowStyle Hidden -Wait" % (
            quoted(sys.executable), args)
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        if not out.exists():
            raise RuntimeError("Izin Administrator tidak diberikan, jadi perubahan ini dibatalkan.")
        error = json.loads(out.read_text(encoding="utf-8"))["error"]
        if error:
            raise RuntimeError(error)
    return None


def main():
    job, out = sys.argv[1:3]
    error = ""
    try:
        perform(json.loads(Path(job).read_text(encoding="utf-8")))
    except Exception as problem:  # dikirim balik ke panel
        error = str(problem) or problem.__class__.__name__
    Path(out).write_text(json.dumps({"error": error}), encoding="utf-8")


if __name__ == "__main__":
    main()

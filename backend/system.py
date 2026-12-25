"""Pemakaian CPU, RAM, dan disk tanpa pustaka tambahan."""
from __future__ import annotations

import os
import platform
import shutil
import threading
import time
from pathlib import Path

from .config import WINDOWS

_lock = threading.Lock()
_previous = None
_last_cpu = 0.0


def _windows_times():
    import ctypes
    from ctypes import wintypes
    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))

    def number(value):
        return (value.dwHighDateTime << 32) + value.dwLowDateTime
    # Waktu kernel di Windows sudah termasuk idle.
    return number(idle), number(kernel) + number(user)


def _linux_times():
    with open("/proc/stat") as fh:
        values = [int(v) for v in fh.readline().split()[1:9]]
    return values[3] + values[4], sum(values)


def cpu_percent() -> float:
    """Rata-rata sejak pemanggilan sebelumnya."""
    global _previous, _last_cpu
    read = _windows_times if WINDOWS else _linux_times
    with _lock:
        if _previous is None:
            _previous = read()
            time.sleep(0.15)
        idle, total = read()
        spent = total - _previous[1]
        if spent > 0:
            _last_cpu = round(100.0 * (1 - (idle - _previous[0]) / spent), 1)
            _previous = (idle, total)
        return max(0.0, min(100.0, _last_cpu))


def memory():
    if WINDOWS:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in
                ("total", "avail", "page_total", "page_avail", "virt_total", "virt_avail", "virt_ext")]
        status = Status()
        status.length = ctypes.sizeof(Status)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return {"total": status.total, "used": status.total - status.avail}
    info = {}
    with open("/proc/meminfo") as fh:
        for line in fh:
            key, value = line.split(":")
            info[key] = int(value.split()[0]) * 1024
    return {"total": info["MemTotal"], "used": info["MemTotal"] - info.get("MemAvailable", info["MemFree"])}


def uptime() -> int:
    if WINDOWS:
        import ctypes
        tick = ctypes.windll.kernel32.GetTickCount64
        tick.restype = ctypes.c_ulonglong
        return int(tick() / 1000)
    with open("/proc/uptime") as fh:
        return int(float(fh.read().split()[0]))


def os_name() -> str:
    if not WINDOWS:
        try:
            with open("/etc/os-release") as fh:
                for line in fh:
                    if line.startswith("PRETTY_NAME="):
                        return line.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return "%s %s" % (platform.system(), platform.release())


def snapshot() -> dict:
    disk = shutil.disk_usage(str(Path.home()))
    return {
        "cpu": cpu_percent(),
        "cores": os.cpu_count() or 1,
        "memory": memory(),
        "disk": {"total": disk.total, "used": disk.total - disk.free},
        "uptime": uptime(),
        "os": os_name(),
        "hostname": platform.node(),
    }

"""Tugas terjadwal pada crontab milik user (Linux).

Setiap tugas panel didahului baris penanda; baris lain tidak disentuh.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import uuid

from .errors import PanelError

_MARK = re.compile(r"^# xmkti:([0-9a-f]{8}) (.*)$")
_FIELD = r"(?:\*|\d{1,2}(?:-\d{1,2})?)(?:/\d{1,2})?"
_SCHEDULE = re.compile(r"%s(?:,%s)*" % (_FIELD, _FIELD))
_LIMITS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
OFF = "#off# "


def check_schedule(text):
    fields = str(text or "").split()
    ok = len(fields) == 5 and all(_SCHEDULE.fullmatch(f) for f in fields)
    if ok:
        for field, (low, high) in zip(fields, _LIMITS):
            for part in field.split(","):
                values = [int(n) for n in re.findall(r"\d+", part.split("/")[0])]
                step = int(part.split("/")[1]) if "/" in part else 1
                ok = ok and step > 0 and all(low <= n <= high for n in values) and values == sorted(values)
    if not ok:
        raise PanelError("Jadwal tidak valid. Contoh: '0 2 * * *' untuk setiap hari pukul 02.00.")
    return " ".join(fields)


class Cron:
    @staticmethod
    def _load() -> list:
        if not shutil.which("crontab"):
            raise PanelError("Program cron belum terpasang. Jalankan: sudo apt install cron")
        done = subprocess.run(["crontab", "-l"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if done.returncode and b"no crontab" not in done.stderr:
            # Jangan pernah menimpa crontab yang gagal dibaca.
            raise PanelError("Crontab tidak bisa dibaca.\n" + done.stderr.decode("utf-8", "replace").strip())
        return done.stdout.decode("utf-8", "surrogateescape").splitlines()

    @staticmethod
    def _save(lines):
        text = "\n".join(lines) + "\n" if lines else ""
        done = subprocess.run(["crontab", "-"], input=text.encode("utf-8", "surrogateescape"),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if done.returncode:
            raise PanelError("Crontab ditolak.\n" + done.stdout.decode("utf-8", "replace").strip())

    def list(self):
        lines, items = self._load(), []
        for i, line in enumerate(lines[:-1]):
            hit = _MARK.match(line)
            if hit:
                body = lines[i + 1]
                enabled = not body.startswith(OFF)
                fields = (body if enabled else body[len(OFF):]).split(None, 5)
                if len(fields) == 6:
                    items.append({"id": hit.group(1), "name": hit.group(2), "schedule": " ".join(fields[:5]),
                                  "command": fields[5].replace("\\%", "%"), "enabled": enabled})
        return items

    def add(self, name, schedule, command):
        schedule = check_schedule(schedule)
        name, command = str(name or "").strip()[:80], str(command or "").strip()
        if not command or any(ord(c) < 32 for c in command + name):
            raise PanelError("Isi perintah dalam satu baris.")
        # Di crontab, tanda % berarti baris baru kecuali di-escape.
        self._save(self._load() + ["# xmkti:%s %s" % (uuid.uuid4().hex[:8], name or command[:40]),
                                   "%s %s" % (schedule, command.replace("%", "\\%"))])

    def _edit(self, item_id, change):
        lines = self._load()
        for i, line in enumerate(lines[:-1]):
            hit = _MARK.match(line)
            if hit and hit.group(1) == item_id:
                lines[i:i + 2] = change(line, lines[i + 1])
                return self._save(lines)
        raise PanelError("Tugas tidak ditemukan.", 404)

    def remove(self, item_id):
        self._edit(item_id, lambda mark, body: [])

    def toggle(self, item_id, enabled):
        def change(mark, body):
            bare = body[len(OFF):] if body.startswith(OFF) else body
            return [mark, bare if enabled else OFF + bare]
        self._edit(item_id, change)

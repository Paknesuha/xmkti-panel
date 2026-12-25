"""Pembacaan dan penyuntingan php.ini tanpa merusak komentar di dalamnya."""
from __future__ import annotations

import re

from core.validate import PHP_SETTINGS

_EXT = re.compile(r'^(\s*;?\s*)(zend_)?extension\s*=\s*"?(?:php_)?(\w+?)(?:\.dll|\.so)?"?\s*(?:;.*)?$')


def read_settings(*texts) -> dict:
    """Nilai terakhir menang, seperti urutan baca PHP."""
    values = {key: "" for key in PHP_SETTINGS}
    for text in texts:
        for line in text.splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() in values:
                values[key.strip()] = value.split(";")[0].strip().strip('"')
    shown = values["display_errors"].lower()
    values["display_errors"] = "On" if shown in ("on", "1", "stdout", "true", "yes") else "Off"
    return values


def write_settings(text: str, values: dict) -> str:
    lines = text.splitlines()
    for key, value in values.items():
        active = re.compile(r"^\s*%s\s*=" % re.escape(key))
        hits = [i for i, line in enumerate(lines) if active.match(line)]
        if hits:
            for i in hits:
                lines[i] = "%s=%s" % (key, value)
            continue
        commented = re.compile(r"^\s*;\s*%s\s*=" % re.escape(key))
        spot = next((i for i, line in enumerate(lines) if commented.match(line)), None)
        if spot is not None:
            lines[spot] = "%s=%s" % (key, value)
            continue
        section = next((i for i, line in enumerate(lines) if line.strip().lower() == "[php]"), -1)
        lines.insert(section + 1, "%s=%s" % (key, value))
    return "\n".join(lines) + "\n"


def list_extensions(text: str) -> dict:
    """nama -> aktif? dari baris ``extension=`` di php.ini."""
    found = {}
    for line in text.splitlines():
        hit = _EXT.match(line)
        # Kalimat contoh pada komentar php.ini diawali "; " dan bukan ekstensi nyata.
        if hit and not re.match(r"^\s*;\s+", line):
            found[hit.group(3)] = found.get(hit.group(3), False) or ";" not in hit.group(1)
    return found


def toggle_extension(text: str, name: str, enabled: bool) -> str:
    lines, done = text.splitlines(), False
    for i, line in enumerate(lines):
        hit = _EXT.match(line)
        if not hit or hit.group(3) != name or re.match(r"^\s*;\s+", line):
            continue
        bare = line.strip().lstrip(";").strip()
        # Baris ganda untuk ekstensi yang sama hanya diaktifkan sekali.
        lines[i] = bare if enabled and not done else ";" + bare
        done = True
    if not done:
        raise KeyError(name)
    return "\n".join(lines) + "\n"

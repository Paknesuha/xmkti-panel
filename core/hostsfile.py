"""Blok terkelola di file hosts. Baris milik pengguna tidak pernah disentuh."""
from __future__ import annotations

import os
import shutil
import tempfile

BEGIN = "# >>> xmkti-panel (jangan diubah manual)"
END = "# <<< xmkti-panel"


def render(current: str, domains) -> str:
    kept, inside = [], False
    lines = current.splitlines()
    # Tanpa penutup, blok dianggap rusak dan hanya baris pembukanya yang dibuang.
    has_end = END in (line.strip() for line in lines)
    for line in lines:
        mark = line.strip()
        if mark == BEGIN:
            inside = has_end
            continue
        if mark == END:
            inside = False
            continue
        if not inside:
            kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    names = sorted(set(domains))
    if names:
        kept += ["", BEGIN] + ["127.0.0.1 %s" % name for name in names] + [END]
    return "\n".join(kept) + "\n"


def update(path: str, domains) -> bool:
    """Tulis ulang blok terkelola. True jika isi file berubah."""
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        current = fh.read()
    eol = "\r\n" if "\r\n" in current else "\n"
    wanted = render(current, domains).replace("\n", eol)
    if wanted == current or (not domains and BEGIN not in current):
        return False
    shutil.copy2(path, path + ".xmkti-bak")
    folder = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".hosts-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
            fh.write(wanted)
        shutil.copystat(path, tmp)
        os.replace(tmp, path)
    except OSError:
        # /etc/hosts bisa berupa bind mount (container) dan tidak bisa di-replace.
        if os.path.exists(tmp):
            os.unlink(tmp)
        with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
            fh.write(wanted)
    return True

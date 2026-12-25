"""Lokasi data dan penyimpanan keadaan panel (satu file JSON)."""
from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
from pathlib import Path

import core

WINDOWS = os.name == "nt"
APP_DIR = Path(__file__).resolve().parent.parent
HOST = "127.0.0.1"
PORT = 5758
VERSION = core.VERSION


def data_dir() -> Path:
    custom = os.environ.get("XMKTI_DATA")
    if custom:
        base = Path(custom)
    elif WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "xmkti-panel" / "data"
    else:
        base = Path.home() / ".local/share/xmkti-panel/data"
    base.mkdir(parents=True, exist_ok=True)
    if not WINDOWS:
        base.chmod(0o700)
    return base


def write_private(path: Path, text: str) -> None:
    """Tulis atomik dengan izin 0600."""
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


DEFAULTS = {
    "auth": None,
    "webserver": "",
    "sites": [],
    "db": None,          # {"user", "password", "host", "port"}
    "web_root": "",
    "xampp": "",
    "backup_keep": 7,
}


class State:
    """Pembacaan mengembalikan salinan; perubahan lewat ``update``."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.file = folder / "state.json"
        self.lock = threading.RLock()
        self._data = copy.deepcopy(DEFAULTS)
        if self.file.exists():
            self._data.update(json.loads(self.file.read_text(encoding="utf-8")))

    def get(self, key):
        with self.lock:
            return copy.deepcopy(self._data[key])

    def update(self, **values):
        with self.lock:
            unknown = set(values) - set(DEFAULTS)
            if unknown:
                raise KeyError(unknown)
            merged = dict(self._data, **copy.deepcopy(values))
            write_private(self.file, json.dumps(merged, indent=2, ensure_ascii=False))
            self._data = merged

"""Password panel dan sesi login (sesi hanya hidup di memori)."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time

from .errors import PanelError

ITERATIONS = 300_000
SESSION_SECONDS = 12 * 3600
MAX_FAILURES = 5
LOCK_SECONDS = 30


def _digest(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS).hex()


class Auth:
    def __init__(self, state):
        self.state = state
        self.sessions = {}
        self.failures = 0
        self.locked_until = 0.0
        self.lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.state.get("auth"))

    def _save(self, password):
        if len(str(password or "")) < 8:
            raise PanelError("Password minimal 8 karakter.")
        salt = secrets.token_hex(16)
        self.state.update(auth={"salt": salt, "hash": _digest(str(password), salt)})

    def _check(self, password):
        with self.lock:
            wait = self.locked_until - time.monotonic()
            if wait > 0:
                raise PanelError("Terlalu banyak percobaan. Coba lagi dalam %d detik." % (wait + 1), 429)
        saved = self.state.get("auth")
        good = bool(saved) and hmac.compare_digest(_digest(str(password or ""), saved["salt"]), saved["hash"])
        with self.lock:
            if good:
                self.failures = 0
                return
            self.failures += 1
            if self.failures >= MAX_FAILURES:
                self.failures = 0
                self.locked_until = time.monotonic() + LOCK_SECONDS
        raise PanelError("Password salah.", 403)

    def _open(self) -> str:
        token = secrets.token_urlsafe(32)
        now = time.monotonic()
        with self.lock:
            self.sessions = {t: end for t, end in self.sessions.items() if end > now}
            self.sessions[token] = now + SESSION_SECONDS
        return token

    def setup(self, password) -> str:
        with self.state.lock:
            if self.configured:
                raise PanelError("Password sudah dibuat. Silakan masuk.", 409)
            self._save(password)
        return self._open()

    def login(self, password) -> str:
        self._check(password)
        return self._open()

    def change(self, old, new) -> str:
        """Ganti password dan keluarkan semua sesi lain."""
        self._check(old)
        self._save(new)
        with self.lock:
            self.sessions.clear()
        return self._open()

    def valid(self, token) -> bool:
        with self.lock:
            return self.sessions.get(token or "", 0) > time.monotonic()

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)

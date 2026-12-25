"""Validasi input. Semua nilai yang masuk ke file konfigurasi lewat sini."""
from __future__ import annotations

import re

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN = re.compile(r"%s(?:\.%s)+" % (_LABEL, _LABEL))
# Karakter yang aman di dalam tanda kutip ganda pada konfigurasi Nginx & Apache.
_POSIX_PATH = re.compile(r"/[\w./@+, ()-]*")
_WIN_PATH = re.compile(r"[A-Za-z]:[/\\][\w./\\@+, ()-]*")
_PHP_VERSION = re.compile(r"\d\.\d{1,2}")
_IDENT = re.compile(r"[A-Za-z0-9_]{1,64}")
_DBUSER = re.compile(r"[A-Za-z0-9_]{1,32}")
_EXTENSION = re.compile(r"[A-Za-z0-9_]{1,40}")

SITE_TYPES = ("php", "static", "proxy")

# nama -> (pola nilai, keterangan)
PHP_SETTINGS = {
    "memory_limit": (re.compile(r"-1|\d{1,6}[KMG]?"), "contoh: 256M"),
    "upload_max_filesize": (re.compile(r"\d{1,6}[KMG]?"), "contoh: 64M"),
    "post_max_size": (re.compile(r"\d{1,6}[KMG]?"), "contoh: 64M"),
    "max_execution_time": (re.compile(r"\d{1,5}"), "detik, contoh: 120"),
    "max_input_vars": (re.compile(r"\d{1,7}"), "contoh: 3000"),
    "display_errors": (re.compile(r"On|Off"), "On atau Off"),
    "date.timezone": (re.compile(r"[A-Za-z_]+(?:/[A-Za-z_+-]+){0,2}|"), "contoh: Asia/Jakarta"),
}


class Invalid(ValueError):
    """Input ditolak; pesannya ditampilkan apa adanya ke pengguna."""


def domain(value) -> str:
    text = str(value or "").strip().lower()
    if len(text) > 200 or not _DOMAIN.fullmatch(text):
        raise Invalid("Nama domain tidak valid. Pakai format seperti siakad.test.")
    if re.fullmatch(r"[\d.]+", text):
        raise Invalid("Isi dengan nama domain, bukan alamat IP.")
    return text


def path(value, windows: bool = False) -> str:
    text = str(value or "").strip()
    pattern = _WIN_PATH if windows else _POSIX_PATH
    if len(text) > 500 or not pattern.fullmatch(text):
        raise Invalid("Path folder tidak valid. Pakai path lengkap tanpa simbol khusus.")
    if ".." in re.split(r"[/\\]", text):
        raise Invalid("Path folder tidak boleh memuat '..'.")
    if len(text) > 1 and not re.fullmatch(r"[A-Za-z]:[/\\]", text):
        text = text.rstrip("/\\") or "/"
    return text


def port(value) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 0
    if not 1 <= number <= 65535:
        raise Invalid("Port harus berupa angka 1 sampai 65535.")
    return number


def php_version(value) -> str:
    text = str(value or "")
    if not _PHP_VERSION.fullmatch(text):
        raise Invalid("Versi PHP tidak valid.")
    return text


def extension(value) -> str:
    text = str(value or "")
    if not _EXTENSION.fullmatch(text):
        raise Invalid("Nama ekstensi PHP tidak valid.")
    return text


def db_name(value) -> str:
    text = str(value or "").strip()
    if not _IDENT.fullmatch(text):
        raise Invalid("Nama database hanya boleh huruf, angka, dan garis bawah (maks. 64).")
    return text


def db_user(value) -> str:
    text = str(value or "").strip()
    if not _DBUSER.fullmatch(text):
        raise Invalid("Nama user database hanya boleh huruf, angka, dan garis bawah (maks. 32).")
    return text


def db_password(value) -> str:
    text = str(value or "")
    if len(text) > 128 or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise Invalid("Password database memuat karakter yang tidak didukung.")
    return text


def php_settings(values) -> dict:
    if not isinstance(values, dict):
        raise Invalid("Pengaturan PHP tidak valid.")
    clean = {}
    for key, value in values.items():
        if key not in PHP_SETTINGS:
            raise Invalid("Pengaturan PHP '%s' tidak didukung." % key)
        pattern, hint = PHP_SETTINGS[key]
        text = str(value).strip()
        if not pattern.fullmatch(text):
            raise Invalid("Nilai %s tidak valid (%s)." % (key, hint))
        clean[key] = text
    return clean


def site(raw, windows: bool = False) -> dict:
    """Kembalikan salinan bersih dari definisi website."""
    if not isinstance(raw, dict):
        raise Invalid("Data website tidak valid.")
    kind = raw.get("type", "php")
    if kind not in SITE_TYPES:
        raise Invalid("Jenis website tidak dikenal.")
    name = domain(raw.get("domain"))
    if name.startswith("pma."):
        raise Invalid("Awalan 'pma.' dipakai panel untuk phpMyAdmin. Pilih nama lain.")
    clean = {
        "domain": name,
        "type": kind,
        "root": path(raw.get("root"), windows),
        "php": "",
        "port": 0,
        "ssl": bool(raw.get("ssl")),
        "pma": bool(raw.get("pma")),
        "enabled": bool(raw.get("enabled", True)),
    }
    if kind == "php" and not windows:
        clean["php"] = php_version(raw.get("php"))
    if kind == "proxy":
        clean["port"] = port(raw.get("port"))
    return clean

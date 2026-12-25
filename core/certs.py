"""CA lokal dan sertifikat per domain memakai program ``openssl``."""
from __future__ import annotations

import os
import subprocess
import tempfile
import time

CA_DAYS = 3650
CERT_DAYS = 820  # batas yang masih diterima Safari/Chrome untuk CA lokal

_CA_CONF = """[req]
distinguished_name = dn
x509_extensions = v3_ca
prompt = no
[dn]
CN = XMKTI Panel CA lokal
O = XMKTI Panel
[v3_ca]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
"""

_LEAF_CONF = """[req]
distinguished_name = dn
prompt = no
[dn]
CN = %(cn)s
[v3]
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = DNS:%(domain)s
authorityKeyIdentifier = keyid
"""


def _run(openssl, *args):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    done = subprocess.run([openssl] + list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=flags)
    if done.returncode:
        raise RuntimeError("openssl gagal: " + done.stdout.decode("utf-8", "replace")[-400:])


def _fresh(path: str, days: int) -> bool:
    """True jika file ada dan masih jauh dari kedaluwarsa."""
    return os.path.exists(path) and time.time() - os.path.getmtime(path) < (days - 60) * 86400


def ca_paths(folder: str):
    return os.path.join(folder, "ca.crt"), os.path.join(folder, "ca.key")


def ensure_ca(folder: str, openssl: str = "openssl"):
    os.makedirs(folder, mode=0o755, exist_ok=True)
    crt, key = ca_paths(folder)
    if _fresh(crt, CA_DAYS) and os.path.exists(key):
        return crt, key
    conf = os.path.join(folder, "ca.cnf")
    with open(conf, "w", encoding="ascii") as fh:
        fh.write(_CA_CONF)
    old = os.umask(0o077)
    try:
        _run(openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", str(CA_DAYS),
             "-config", conf, "-keyout", key, "-out", crt)
    finally:
        os.umask(old)
    os.chmod(crt, 0o644)
    return crt, key


def ensure_cert(folder: str, domain: str, openssl: str = "openssl"):
    """Kembalikan (sertifikat, kunci) untuk domain; dibuat bila belum ada."""
    ca_crt, ca_key = ensure_ca(folder, openssl)
    crt = os.path.join(folder, domain + ".crt")
    key = os.path.join(folder, domain + ".key")
    if _fresh(crt, CERT_DAYS) and os.path.exists(key) and os.path.getmtime(crt) >= os.path.getmtime(ca_crt):
        return crt, key
    old = os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            conf, csr = os.path.join(tmp, "leaf.cnf"), os.path.join(tmp, "leaf.csr")
            with open(conf, "w", encoding="ascii") as fh:
                # CN dibatasi 64 karakter; browser hanya membaca subjectAltName.
                fh.write(_LEAF_CONF % {"cn": domain[:64], "domain": domain})
            _run(openssl, "req", "-new", "-newkey", "rsa:2048", "-nodes", "-sha256", "-config", conf,
                 "-keyout", key, "-out", csr)
            _run(openssl, "x509", "-req", "-in", csr, "-CA", ca_crt, "-CAkey", ca_key,
                 "-set_serial", "0x" + os.urandom(16).hex(), "-sha256", "-days", str(CERT_DAYS),
                 "-extfile", conf, "-extensions", "v3", "-out", crt)
    finally:
        os.umask(old)
    os.chmod(crt, 0o644)
    return crt, key

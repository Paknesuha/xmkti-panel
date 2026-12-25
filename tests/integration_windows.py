"""Uji menyeluruh di Windows dengan XAMPP sungguhan (dipakai CI, dijalankan sebagai admin)."""
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import winadmin
from backend.app import make_server
from tests.client import ApiError, Client, fetch

XAMPP = Path(os.environ.get("XAMPP_HOME", r"C:\xampp"))
DATA = Path(tempfile.mkdtemp())
SERVER = make_server(DATA, 0)
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
api = Client(SERVER.server_address[1])
HTDOCS = XAMPP / "htdocs"
# Runner CI sudah admin sehingga dialog UAC tidak muncul, tetapi seluruh jalur
# "jalankan ulang sebagai admin" tetap dilewati seperti pada komputer pengguna.
winadmin.is_admin = lambda: False


def service(sid):
    return next(s for s in api.call("GET", "/api/overview")["services"] if s["id"] == sid)


def act(sid, action):
    api.call("POST", "/api/service", {"id": sid, "action": action})


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        api.call("POST", "/api/setup", {"password": "rahasia-ci-123"})

    def test_01_start_stop(self):
        for sid, port in (("apache", 80), ("mysql", 3306)):
            self.assertTrue(service(sid)["installed"])
            self.assertFalse(service(sid)["active"])
            act(sid, "start")
            info = service(sid)
            self.assertTrue(info["active"] and info["pid"])
            self.assertIn(port, info["ports"])
            act(sid, "restart")
            act(sid, "stop")
            self.assertFalse(service(sid)["active"])
            act(sid, "start")
        self.assertRegex(service("php")["name"], r"^PHP \d\.\d$")
        self.assertGreater(api.call("GET", "/api/system")["memory"]["used"], 0)

    def test_02_site(self):
        before = fetch("localhost")[1]
        root = str(HTDOCS / "ci siakad")
        result = api.call("POST", "/api/sites", {"domain": "siakad.test", "type": "php", "root": root, "ssl": True, "pma": True})
        self.assertEqual(result, {"running": True, "warnings": []})
        self.assertIn("siakad.test sudah aktif", fetch("siakad.test")[1])
        (Path(root) / "index.php").write_text("<?php echo 'php ', $_SERVER['HTTPS'] ?? 'http';")
        (Path(root) / ".env").write_text("SECRET=1")
        self.assertEqual(fetch("siakad.test"), (200, "php http"))
        self.assertEqual(fetch("siakad.test", "/.env")[0], 403)
        context = ssl.create_default_context(cafile=str(DATA / "ssl/ca.crt"))
        self.assertEqual(fetch("siakad.test", port=443, tls=context), (200, "php on"))
        self.assertIn("phpMyAdmin", fetch("pma.siakad.test")[1])
        self.assertEqual(fetch("localhost")[1], before)
        hosts = Path(winadmin.hosts_path()).read_text()
        self.assertIn("127.0.0.1 siakad.test", hosts)
        self.assertIn("127.0.0.1 pma.siakad.test", hosts)

    def test_03_proxy(self):
        server = subprocess.Popen([sys.executable, "-m", "http.server", "3999", "--bind", "127.0.0.1"], cwd=str(DATA))
        self.addCleanup(server.wait)
        self.addCleanup(server.kill)
        api.call("POST", "/api/sites", {"domain": "node.lokal", "type": "proxy", "root": str(HTDOCS / "node"), "port": 3999})
        self.assertIn("Directory listing", fetch("node.lokal")[1])

    def test_04_php(self):
        api.call("POST", "/api/php", {"version": "", "settings": {"memory_limit": "333M"}})
        (HTDOCS / "ci siakad/index.php").write_text("<?php echo ini_get('memory_limit'), extension_loaded('sockets') ? '+' : '-';")
        self.assertEqual(fetch("siakad.test")[1], "333M-")
        api.call("POST", "/api/php/extension", {"version": "", "name": "sockets", "enabled": True})
        self.assertEqual(fetch("siakad.test")[1], "333M+")

    def test_05_database(self):
        api.call("POST", "/api/databases", {"name": "db_siakad", "user": "siakad", "password": "p'a\\s\"s"})
        api.call("PUT", "/api/databases/import", "CREATE TABLE s (n VARCHAR(20)); INSERT INTO s VALUES ('é🎓');".encode(), name="db_siakad")
        info = api.call("GET", "/api/databases")
        self.assertEqual([(d["tables"], d["users"]) for d in info["databases"] if d["name"] == "db_siakad"], [(1, ["siakad"])])
        script = DATA / "konek.php"
        script.write_text("<?php $d = new PDO('mysql:host=127.0.0.1;dbname=db_siakad;charset=utf8mb4', 'siakad', 'p\\'a\\\\s\"s');"
                          "echo bin2hex($d->query('SELECT n FROM s')->fetchColumn());")
        # php.ini XAMPP portable memakai path tanpa huruf drive, jadi harus dijalankan dari drive yang sama.
        out = subprocess.check_output([str(XAMPP / "php/php.exe"), str(script)], text=True, cwd=str(XAMPP))
        self.assertEqual(out, "é🎓".encode().hex())
        self.assertEqual(api.raw("GET", "/api/databases/export", name="db_siakad")[1][:2], b"\x1f\x8b")

    def test_06_backup(self):
        api.wait(api.call("POST", "/api/backups", {"domain": "siakad.test", "databases": ["db_siakad"]}))
        name = api.call("GET", "/api/backups")["items"][0]["name"]
        page = HTDOCS / "ci siakad/index.php"
        text = page.read_text()
        page.write_text("rusak")
        api.call("DELETE", "/api/databases", name="db_siakad")
        api.wait(api.call("POST", "/api/backups/restore", {"name": name}))
        self.assertEqual(page.read_text(), text)
        self.assertIn("db_siakad", [d["name"] for d in api.call("GET", "/api/databases")["databases"]])

    def test_07_autostart_as_service(self):
        for sid in ("apache", "mysql"):
            act(sid, "enable")
            info = service(sid)
            self.assertTrue(info["enabled"] and info["active"], info)
            act(sid, "restart")
            act(sid, "disable")
            info = service(sid)
            self.assertTrue(info["active"] and not info["enabled"], info)

    def test_08_logs(self):
        for item in api.call("GET", "/api/logs"):
            api.call("GET", "/api/log", key=item["key"])
        self.assertIn("GET /", api.call("GET", "/api/log", key="site-access:siakad.test")["text"])

    def test_09_rollback(self):
        broken = XAMPP / "apache/conf/extra/httpd-vhosts.conf"
        good = broken.read_bytes()
        broken.write_bytes(good + b"\nNgawur 1\n")
        try:
            with self.assertRaises(ApiError) as caught:
                api.call("POST", "/api/sites", {"domain": "gagal.test", "type": "static", "root": str(HTDOCS / "gagal")})
            self.assertIn("Ngawur", str(caught.exception))
        finally:
            broken.write_bytes(good)
        self.assertNotIn("gagal.test", (XAMPP / "apache/conf/extra/xmkti-vhosts.conf").read_text())
        self.assertFalse((HTDOCS / "gagal").exists())

    def test_10_remove(self):
        for domain in ("siakad.test", "node.lokal"):
            api.call("DELETE", "/api/sites", domain=domain, files=1)
        self.assertNotIn("xmkti-panel", Path(winadmin.hosts_path()).read_text())
        self.assertFalse((HTDOCS / "ci siakad").exists())
        act("apache", "stop")
        act("mysql", "stop")


if __name__ == "__main__":
    unittest.main(verbosity=2, failfast=True)

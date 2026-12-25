"""Uji menyeluruh di mesin Linux sungguhan (dipakai CI).

Prasyarat: install.sh sudah dijalankan; Nginx, Apache, MariaDB/MySQL, PHP-FPM,
dan phpMyAdmin terpasang; panel berjalan di port 5758 dengan data kosong.
JANGAN jalankan di komputer kerja: web server akan dinyalakan dan dimatikan.
"""
import os
import pwd
import ssl
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.client import ApiError, Client, fetch

HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
api = Client()
PROBE = "<?php echo get_current_user(), '|', posix_geteuid(), '|', ini_get('memory_limit'), '|', $_SERVER['HTTPS'] ?? '';"


class Integration(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        fresh = not api.call("GET", "/api/session")["configured"]
        api.call("POST", "/api/setup" if fresh else "/api/login", {"password": "rahasia-ci-123"})
        cls.php = api.call("GET", "/api/overview")["php"][-1]

    def service(self, sid):
        return next(s for s in api.call("GET", "/api/overview")["services"] if s["id"] == sid)

    def test_01_services(self):
        for sid in ("nginx", "db", "php" + self.php):
            if self.service(sid)["active"]:
                api.call("POST", "/api/service", {"id": sid, "action": "stop"})
            self.assertFalse(self.service(sid)["active"])
        api.call("POST", "/api/webserver", {"name": "nginx"})
        for sid in ("db", "php" + self.php):
            api.call("POST", "/api/service", {"id": sid, "action": "start"})
        nginx, database = self.service("nginx"), self.service("db")
        self.assertTrue(nginx["active"] and nginx["enabled"] and nginx["pid"])
        self.assertIn(80, nginx["ports"])
        self.assertIn(3306, database["ports"])
        self.assertFalse(self.service("apache2")["active"])
        with self.assertRaises(ApiError):  # port 80 bentrok
            api.call("POST", "/api/service", {"id": "apache2", "action": "start"})

    def test_02_autostart(self):
        api.call("POST", "/api/service", {"id": "db", "action": "disable"})
        self.assertFalse(self.service("db")["enabled"])
        api.call("POST", "/api/service", {"id": "db", "action": "enable"})
        self.assertTrue(self.service("db")["enabled"])

    def check_sites(self):
        root = HOME / "www/ci siakad"
        (root / "index.php").write_text(PROBE)
        (root / "index.html").unlink() if (root / "index.html").exists() else None
        (root / ".env").write_text("SECRET=1")
        (root / "tulis.php").write_text("<?php echo file_put_contents(__DIR__.'/hasil.txt', 'ok');")
        status, text = fetch("siakad.test")
        self.assertEqual(status, 200, text)
        self.assertEqual(text.split("|")[1], str(os.getuid()))
        self.assertEqual(fetch("siakad.test", "/.env")[0], 403)
        # Gaya URL CodeIgniter: /index.php/pengendali/aksi
        (root / "sub folder").mkdir(exist_ok=True)
        (root / "sub folder/info.php").write_text("<?php echo $_SERVER['PATH_INFO'] ?? '-', __FILE__;")
        self.assertEqual(fetch("siakad.test", "/sub%20folder/info.php/a/b?c=1"), (200, "/a/b%s/sub folder/info.php" % root))
        self.assertEqual(fetch("siakad.test", "/tulis.php")[1], "2")
        self.assertEqual((root / "hasil.txt").stat().st_uid, os.getuid())
        context = ssl.create_default_context(cafile="/etc/xmkti-panel/ssl/ca.crt")
        self.assertTrue(fetch("siakad.test", port=443, tls=context)[1].endswith("|on"))
        status, text = fetch("pma.siakad.test")
        self.assertEqual(status, 200, text[:500])
        self.assertIn("phpMyAdmin", text)
        self.assertEqual(fetch("pma.siakad.test", port=443, tls=context)[0], 200)

    def test_03_site_nginx(self):
        root = str(HOME / "www/ci siakad")
        result = api.call("POST", "/api/sites", {"domain": "siakad.test", "type": "php", "root": root, "php": self.php,
                                                 "ssl": True, "pma": True})
        self.assertEqual(result, {"running": True, "warnings": []})
        self.assertEqual(os.stat(root).st_uid, os.getuid())
        self.assertIn("siakad.test sudah aktif", fetch("siakad.test")[1])
        hosts = Path("/etc/hosts").read_text()
        self.assertIn("127.0.0.1 siakad.test\n", hosts)
        self.assertIn("127.0.0.1 pma.siakad.test\n", hosts)
        self.check_sites()

    def test_04_proxy_and_static(self):
        server = subprocess.Popen([sys.executable, "-m", "http.server", "3999", "--bind", "127.0.0.1"], cwd="/usr/share")
        self.addCleanup(server.wait)
        self.addCleanup(server.kill)
        api.call("POST", "/api/sites", {"domain": "node.lokal", "type": "proxy", "root": str(HOME / "www/node"), "port": 3999})
        api.call("POST", "/api/sites", {"domain": "statis.lokal", "type": "static", "root": str(HOME / "www/statis")})
        self.assertIn("Directory listing", fetch("node.lokal")[1])
        self.assertIn("statis.lokal", fetch("statis.lokal")[1])
        self.assertEqual(fetch("statis.lokal", "/tidak-ada")[0], 404)

    def test_05_switch_to_apache_and_back(self):
        api.call("POST", "/api/webserver", {"name": "apache2"})
        self.assertTrue(self.service("apache2")["active"])
        self.assertFalse(self.service("nginx")["active"])
        self.check_sites()
        self.assertEqual(fetch("statis.lokal", "/tidak-ada")[0], 404)
        self.assertFalse(list(Path("/etc/nginx/sites-enabled").glob("xmkti-*")))
        api.call("POST", "/api/webserver", {"name": "nginx"})
        self.check_sites()

    def test_06_php(self):
        api.call("POST", "/api/php", {"version": self.php, "settings": {"memory_limit": "333M", "date.timezone": "Asia/Jakarta"}})
        self.assertEqual(fetch("siakad.test")[1].split("|")[2], "333M")
        info = api.call("GET", "/api/php", version=self.php)
        self.assertEqual(info["settings"]["memory_limit"], "333M")
        api.call("POST", "/api/php/extension", {"version": self.php, "name": "shmop", "enabled": False})
        states = {e["name"]: e["enabled"] for e in api.call("GET", "/api/php", version=self.php)["extensions"]}
        self.assertFalse(states["shmop"])
        api.call("POST", "/api/php/extension", {"version": self.php, "name": "shmop", "enabled": True})
        with self.assertRaises(ApiError):
            api.call("POST", "/api/php", {"version": self.php, "settings": {"memory_limit": "1M\nauto_prepend_file=/x"}})

    def connect(self, user, password, database):
        code = "<?php try { $d = new PDO('mysql:host=%s;dbname=%s', '%s', $argv[1]); echo $d->query('SELECT 7')->fetchColumn(); }" \
               " catch (Exception $e) { echo $e->getMessage(); }"
        script = HOME / "www/konek.php"
        result = []
        for host in ("localhost", "127.0.0.1"):
            script.write_text(code % (host, database, user))
            result.append(subprocess.check_output(["php", str(script), password], text=True))
        script.unlink()
        return result

    def test_07_database(self):
        password = "p'a\\s\"s $wörd;"
        api.call("POST", "/api/databases", {"name": "db_siakad", "user": "siakad", "password": password})
        self.assertEqual(self.connect("siakad", password, "db_siakad"), ["7", "7"])
        info = api.call("GET", "/api/databases")
        self.assertEqual([d["users"] for d in info["databases"] if d["name"] == "db_siakad"], [["siakad"]])
        # Garis bawah tidak boleh menjadi wildcard ke database lain.
        api.call("POST", "/api/databases", {"name": "dbxsiakad", "user": "", "password": ""})
        self.assertIn("denied", self.connect("siakad", password, "dbxsiakad")[0])
        with self.assertRaises(ApiError):
            api.call("POST", "/api/databases", {"name": "lain", "user": "siakad", "password": "beda"})
        self.assertNotIn("lain", [d["name"] for d in api.call("GET", "/api/databases")["databases"]])
        api.call("POST", "/api/databases", {"name": "kedua", "user": "siakad", "password": ""})
        self.assertEqual(self.connect("siakad", password, "kedua"), ["7", "7"])
        api.call("POST", "/api/databases/user", {"user": "siakad", "password": "baru123"})
        self.assertEqual(self.connect("siakad", "baru123", "db_siakad"), ["7", "7"])
        for bad in ("mysql", "a`b", "x;drop"):
            with self.assertRaises(ApiError):
                api.call("DELETE", "/api/databases", name=bad)
        api.call("DELETE", "/api/databases", name="kedua")

    def test_08_import_export(self):
        sql = "CREATE TABLE siswa (id INT, nama VARCHAR(50)); INSERT INTO siswa VALUES (1, 'Nājiyah 🎓');"
        api.call("PUT", "/api/databases/import", sql.encode(), name="db_siakad")
        with self.assertRaises(ApiError):
            api.call("PUT", "/api/databases/import", b"INI BUKAN SQL;", name="db_siakad")
        status, data = api.raw("GET", "/api/databases/export", name="db_siakad")
        self.assertEqual((status, data[:2]), (200, b"\x1f\x8b"))
        api.call("PUT", "/api/databases/import", data, name="dbxsiakad")
        sizes = {d["name"]: d["tables"] for d in api.call("GET", "/api/databases")["databases"]}
        self.assertEqual(sizes["dbxsiakad"], 1)

    def test_09_backup_restore(self):
        root = HOME / "www/ci siakad"
        (root / "tautan").symlink_to("index.php")
        api.wait(api.call("POST", "/api/backups", {"domain": "siakad.test", "databases": ["db_siakad"]}))
        name = api.call("GET", "/api/backups")["items"][0]["name"]
        (root / "index.php").write_text("rusak")
        (root / "tautan").unlink()
        api.call("DELETE", "/api/databases", name="db_siakad")
        api.wait(api.call("POST", "/api/backups/restore", {"name": name}))
        self.assertEqual((root / "index.php").read_text(), PROBE)
        self.assertEqual(os.readlink(root / "tautan"), "index.php")
        self.assertEqual({d["name"]: d["tables"] for d in api.call("GET", "/api/databases")["databases"]}["db_siakad"], 1)
        app = HOME / ".local/share/xmkti-panel/backend/app.py"
        out = subprocess.check_output([sys.executable, str(app), "backup", "siakad.test", "--db", "db_siakad"], text=True)
        self.assertIn("Selesai", out)

    def test_10_cron(self):
        subprocess.run(["crontab", "-"], input=b"# milik saya\n5 5 * * 1 /bin/true\n", check=True)
        api.call("POST", "/api/cron", {"name": "tes", "schedule": "*/5 0-6 1,15 * *", "command": "date +%F > /dev/null"})
        item = api.call("GET", "/api/cron")["items"][0]
        self.assertEqual(item["command"], "date +%F > /dev/null")
        api.call("PATCH", "/api/cron", {"enabled": False}, id=item["id"])
        self.assertFalse(api.call("GET", "/api/cron")["items"][0]["enabled"])
        api.call("DELETE", "/api/cron", id=item["id"])
        self.assertEqual(subprocess.check_output(["crontab", "-l"]), b"# milik saya\n5 5 * * 1 /bin/true\n")
        with self.assertRaises(ApiError):
            api.call("POST", "/api/cron", {"name": "x", "schedule": "99 * * * *", "command": "date"})

    def test_11_logs(self):
        for item in api.call("GET", "/api/logs"):
            api.call("GET", "/api/log", key=item["key"], lines=50)
        self.assertIn("GET /", api.call("GET", "/api/log", key="site-nginx-access:siakad.test", lines=50)["text"])
        for bad in ("../../etc/shadow", "site-nginx-error:../../x", "php-9.9"):
            with self.assertRaises(ApiError):
                api.call("GET", "/api/log", key=bad)

    def helper(self, command, data):
        return subprocess.run(["sudo", "-n", "/usr/local/lib/xmkti-panel/xmkti-helper", command], input=data.encode(),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def test_12_helper_refuses_abuse(self):
        site = '{"domain":"%s","type":"php","root":"%s","php":"' + self.php + '","enabled":true}'
        for command, data in (
                ("apply", '{"server":"nginx","sites":[%s]}' % (site % ("a.test", "/etc"))),
                ("apply", '{"server":"nginx","sites":[%s]}' % (site % ("a.test;x", str(HOME)))),
                ("apply", '{"server":"nginx","sites":[%s]}' % (site % ("a.test", str(HOME) + "/x\\\"; }"))),
                ("service", '{"unit":"ssh","action":"stop"}'),
                ("service", '{"unit":"nginx","action":"mask"}'),
                ("install", '{"component":"netcat"}'),
                ("php-ext", '{"version":"%s","name":"../x","enabled":true}' % self.php),
                ("log", '{"key":"/etc/shadow"}')):
            self.assertEqual(self.helper(command, data).returncode, 1, data)
        self.assertEqual(fetch("siakad.test")[0], 200)

    def test_13_failed_configtest_rolls_back(self):
        broken = Path("/etc/nginx/conf.d/xmkti-ci-broken.conf")
        before = sorted(p.name for p in Path("/etc/nginx/sites-enabled").iterdir())
        subprocess.run(["sudo", "-n", "tee", str(broken)], input=b"ngawur;\n", stdout=subprocess.DEVNULL, check=True)
        try:
            with self.assertRaises(ApiError) as caught:
                api.call("POST", "/api/sites", {"domain": "gagal.test", "type": "static", "root": str(HOME / "www/gagal")})
            self.assertIn("ngawur", str(caught.exception))
        finally:
            subprocess.run(["sudo", "-n", "rm", str(broken)], check=True)
        self.assertEqual(before, sorted(p.name for p in Path("/etc/nginx/sites-enabled").iterdir()))
        self.assertNotIn("gagal.test", Path("/etc/hosts").read_text())
        self.assertFalse((HOME / "www/gagal").exists())

    def test_14_disable_and_remove(self):
        api.call("PATCH", "/api/sites", {"enabled": False}, domain="siakad.test")
        self.assertNotIn("siakad.test", Path("/etc/hosts").read_text())
        for domain in ("siakad.test", "node.lokal", "statis.lokal"):
            api.call("DELETE", "/api/sites", domain=domain, files=1)
        self.assertNotIn("xmkti-panel", Path("/etc/hosts").read_text())
        self.assertFalse((HOME / "www/ci siakad").exists())
        api.call("POST", "/api/trash", {"id": next(i["id"] for i in api.call("GET", "/api/trash") if "siakad" in i["path"])})
        self.assertTrue((HOME / "www/ci siakad/index.php").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2, failfast=True)

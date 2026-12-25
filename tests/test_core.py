import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import phpini
from backend.cron import check_schedule
from backend.database import grant_pattern, literal
from backend.errors import PanelError
from core import hostsfile, validate, vhost


class Validate(unittest.TestCase):
    def test_domain(self):
        self.assertEqual(validate.domain(" Siakad.TEST "), "siakad.test")
        for bad in ("", "localhost", "a..b", "-a.test", "a.test;", "a b.test", "a.test\n127.0.0.1 x.id", "10.0.0.1", "x" * 64 + ".test"):
            with self.assertRaises(validate.Invalid, msg=bad):
                validate.domain(bad)

    def test_path(self):
        self.assertEqual(validate.path("/home/a/www/x/"), "/home/a/www/x")
        self.assertEqual(validate.path("C:\\xampp\\htdocs\\", True), "C:\\xampp\\htdocs")
        self.assertEqual(validate.path("D:\\", True), "D:\\")
        for bad in ("relatif", "/a/../b", '/a";', "/a\nb", "/a$b", "/a{b}", "C:\\x"):
            with self.assertRaises(validate.Invalid, msg=bad):
                validate.path(bad)

    def test_site(self):
        with self.assertRaises(validate.Invalid):
            validate.site({"domain": "pma.a.test", "root": "/a", "type": "static"})
        with self.assertRaises(validate.Invalid):
            validate.site({"domain": "a.test", "root": "/a", "type": "proxy", "port": "80;"})

    def test_php_settings(self):
        with self.assertRaises(validate.Invalid):
            validate.php_settings({"auto_prepend_file": "/x"})
        with self.assertRaises(validate.Invalid):
            validate.php_settings({"memory_limit": "1M\nx=1"})


class Hosts(unittest.TestCase):
    ORIGINAL = "127.0.0.1 localhost\n\n# punya saya\n10.0.0.2 server\n"

    def test_round_trip(self):
        first = hostsfile.render(self.ORIGINAL, ["b.test", "a.test"])
        self.assertTrue(first.startswith(self.ORIGINAL))
        self.assertLess(first.index("a.test"), first.index("b.test"))
        self.assertEqual(hostsfile.render(first, ["a.test", "b.test"]), first)
        self.assertEqual(hostsfile.render(first, []), self.ORIGINAL)

    def test_lines_after_block_and_missing_end_survive(self):
        text = hostsfile.render(self.ORIGINAL, ["a.test"]) + "10.0.0.3 lain\n"
        self.assertIn("10.0.0.3 lain", hostsfile.render(text, ["b.test"]))
        broken = hostsfile.BEGIN + "\n127.0.0.1 a.test\n10.0.0.3 lain\n"
        self.assertIn("10.0.0.3 lain", hostsfile.render(broken, []))

    def test_update_keeps_crlf_and_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "hosts")
            Path(path).write_bytes(self.ORIGINAL.replace("\n", "\r\n").encode())
            self.assertTrue(hostsfile.update(path, ["a.test"]))
            self.assertFalse(hostsfile.update(path, ["a.test"]))
            raw = Path(path).read_bytes()
            self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))
            self.assertEqual(Path(path + ".xmkti-bak").read_bytes(), self.ORIGINAL.replace("\n", "\r\n").encode())


class Vhost(unittest.TestCase):
    def test_local_only_and_ports(self):
        self.assertIn("deny all;", vhost.nginx("pma.a.test", "/x", "php", socket="/s", local_only=True))
        text = vhost.apache("pma.a.test", "/x", "php", local_only=True, http_port=8080, cert=("c", "k"), https_port=4433)
        self.assertIn("Require local", text)
        self.assertIn("<VirtualHost *:8080>", text)
        self.assertIn("<VirtualHost *:4433>", text)
        self.assertNotIn("SetHandler", text)

    def test_host_names(self):
        sites = [{"domain": "a.test", "pma": True, "enabled": True}, {"domain": "b.test", "pma": True, "enabled": False}]
        self.assertEqual(vhost.host_names(sites), ["a.test", "pma.a.test"])


INI = """[PHP]
; To enable: extension=modulename
memory_limit=128M ; batas
;date.timezone =
display_errors=Off
extension=curl
;extension=gd
;extension=php_ldap.dll
zend_extension=opcache
[Session]
session.name=x
"""


class PhpIni(unittest.TestCase):
    def test_settings(self):
        text = phpini.write_settings(INI, {"memory_limit": "512M", "date.timezone": "Asia/Jakarta", "max_input_vars": "3000"})
        values = phpini.read_settings(text)
        self.assertEqual((values["memory_limit"], values["date.timezone"], values["max_input_vars"]),
                         ("512M", "Asia/Jakarta", "3000"))
        self.assertLess(text.index("max_input_vars"), text.index("[Session]"))
        self.assertIn("session.name=x", text)

    def test_extensions(self):
        self.assertEqual(phpini.list_extensions(INI), {"curl": True, "gd": False, "ldap": False, "opcache": True})
        text = phpini.toggle_extension(INI, "gd", True)
        self.assertIn("\nextension=gd\n", text)
        self.assertIn("\n;extension=curl\n", phpini.toggle_extension(text, "curl", False))
        with self.assertRaises(KeyError):
            phpini.toggle_extension(INI, "tidakada", True)


class Misc(unittest.TestCase):
    def test_sql_quoting(self):
        self.assertEqual(literal("a'b\\c"), "'a\\'b\\\\c'")
        self.assertEqual(grant_pattern("db_a"), "`db\\_a`")

    def test_schedule(self):
        for good in ("* * * * *", "*/5 0-6 1,15 * 1-5", "0 2 * * 0"):
            check_schedule(good)
        for bad in ("* * * *", "60 * * * *", "*/0 * * * *", "5-1 * * * *", "@reboot x x x x", "* * * * *\n* "):
            with self.assertRaises(PanelError, msg=bad):
                check_schedule(bad)


if __name__ == "__main__":
    unittest.main()

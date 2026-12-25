"""Keamanan HTTP dan file manager; berjalan di semua sistem tanpa web stack."""
import io
import os
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.app import make_server
from tests.client import ApiError, Client


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.root = self.base / "home"
        self.root.mkdir()
        (self.base / "luar.txt").write_text("rahasia")
        (self.root / "data").mkdir()
        self.server = make_server(self.root / "data", 0)
        self.server.panel.platform.file_roots = lambda: [str(self.root)]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.api = Client(self.server.server_address[1])

    def denied(self, status, *args, **query):
        with self.assertRaises(ApiError) as caught:
            self.api.call(*args, **query)
        self.assertEqual(caught.exception.status, status, str(caught.exception))


class Security(Base):
    def test_setup_login_logout(self):
        self.denied(401, "GET", "/api/files")
        self.denied(400, "POST", "/api/setup", {"password": "pendek"})
        self.api.call("POST", "/api/setup", {"password": "rahasia123"})
        self.api.call("GET", "/api/files")
        self.denied(409, "POST", "/api/setup", {"password": "timpa12345"})
        self.api.call("POST", "/api/logout", {})
        self.denied(401, "GET", "/api/files")
        self.denied(403, "POST", "/api/login", {"password": "salah"})
        self.api.call("POST", "/api/login", {"password": "rahasia123"})
        other = Client(self.api.port)
        other.call("POST", "/api/login", {"password": "rahasia123"})
        self.api.call("POST", "/api/password", {"old": "rahasia123", "new": "baru-sekali"})
        self.api.call("GET", "/api/files")
        with self.assertRaises(ApiError):
            other.call("GET", "/api/files")

    def test_lockout(self):
        self.api.call("POST", "/api/setup", {"password": "rahasia123"})
        for _ in range(5):
            self.denied(403, "POST", "/api/login", {"password": "salah"})
        self.denied(429, "POST", "/api/login", {"password": "rahasia123"})

    def test_foreign_requests(self):
        self.api.call("POST", "/api/setup", {"password": "rahasia123"})
        self.assertEqual(self.api.raw("GET", "/", headers={"Host": "jahat.example"})[0], 421)
        self.assertEqual(self.api.raw("GET", "/api/files", headers={"Origin": "http://jahat.example"})[0], 403)
        self.assertEqual(self.api.raw("POST", "/api/logout", b"{}", headers={"X-XMKTI": None})[0], 403)
        self.api.call("GET", "/api/files")

    def test_static(self):
        self.assertEqual(self.api.raw("GET", "/")[0], 200)
        for path in ("/../backend/app.py", "/%2e%2e/backend/app.py", "/..%5cbackend%5capp.py", "/tidakada.js"):
            self.assertEqual(self.api.raw("GET", path)[0], 404, path)


class FileManager(Base):
    def setUp(self):
        super().setUp()
        self.api.call("POST", "/api/setup", {"password": "rahasia123"})

    def act(self, action, **body):
        return self.api.call("POST", "/api/files", dict(body, action=action))

    def names(self, path=None):
        return [i["name"] for i in self.api.call("GET", "/api/files", path=str(path or self.root))["items"] if i["name"] != "data"]

    def test_crud(self):
        self.act("mkdir", path=str(self.root), name="proyek")
        folder = self.root / "proyek"
        self.api.call("PUT", "/api/files/upload", b"isi \xc3\xa9", path=str(folder), name="a b.txt")
        self.denied(409, "PUT", "/api/files/upload", b"x", path=str(folder), name="a b.txt")
        text = self.api.call("GET", "/api/files/text", path=str(folder / "a b.txt"))
        saved = self.act("write", path=text["path"], text="baru\n", mtime=text["mtime"])
        self.assertEqual((folder / "a b.txt").read_bytes(), b"baru\n")
        os.utime(folder / "a b.txt", ns=(1, 1))
        with self.assertRaises(ApiError):
            self.act("write", path=text["path"], text="timpa", mtime=saved["mtime"])
        self.act("rename", path=text["path"], name="c.txt")
        self.act("copy", paths=[str(folder / "c.txt")], path=str(folder))
        self.assertEqual(self.names(folder), ["c (salinan).txt", "c.txt"])
        self.act("move", paths=[str(folder / "c.txt")], path=str(self.root))
        self.act("delete", paths=[str(folder)])
        self.assertEqual(self.names(), ["c.txt"])
        self.api.call("POST", "/api/trash", {"id": self.api.call("GET", "/api/trash")[0]["id"]})
        self.assertEqual(self.names(), ["proyek", "c.txt"])
        self.assertEqual(self.api.raw("GET", "/api/files/download", path=str(self.root / "c.txt")), (200, b"baru\n"))

    def test_confinement(self):
        for path in (str(self.base), str(self.root / ".."), str(self.base / "luar.txt"), str(self.root) + "/../luar.txt"):
            self.denied(403, "GET", "/api/files", path=path)
        for name in ("../x", "..", "a/b", ""):
            self.denied(400, "PUT", "/api/files/upload", b"x", path=str(self.root), name=name)
        for path in (self.root, self.root / "data"):
            self.denied(403, "POST", "/api/files", {"action": "delete", "paths": [str(path)]})
        self.denied(400, "GET", "/api/files", path="relatif")

    @unittest.skipIf(os.name == "nt", "symlink butuh hak khusus di Windows")
    def test_symlink_escape(self):
        (self.root / "keluar").symlink_to(self.base)
        self.denied(403, "GET", "/api/files", path=str(self.root / "keluar"))
        self.denied(403, "GET", "/api/files/text", path=str(self.root / "keluar/luar.txt"))
        self.act("delete", paths=[str(self.root / "keluar")])  # hanya tautannya yang hilang
        self.assertTrue((self.base / "luar.txt").exists())

    def test_archives(self):
        (self.root / "a").mkdir()
        (self.root / "a/x.txt").write_text("x")
        self.act("compress", paths=[str(self.root / "a")], name="arsip")
        self.act("extract", path=str(self.root / "arsip.zip"))
        self.assertEqual((self.root / "arsip/a/x.txt").read_text(), "x")
        with zipfile.ZipFile(self.root / "jahat.zip", "w") as archive:
            archive.writestr("../../lolos.txt", "x")
        with tarfile.open(self.root / "jahat2.tar", "w") as archive:
            link = tarfile.TarInfo("tautan")
            link.type, link.linkname = tarfile.SYMTYPE, str(self.base)
            archive.addfile(link)
            entry = tarfile.TarInfo("tautan/lolos.txt")
            entry.size = 1
            archive.addfile(entry, io.BytesIO(b"x"))
        self.denied(400, "POST", "/api/files", {"action": "extract", "path": str(self.root / "jahat.zip")})
        self.assertFalse((self.root / "jahat").exists())
        self.act("extract", path=str(self.root / "jahat2.tar"))
        self.assertFalse((self.base / "lolos.txt").exists())

    def test_failed_site_leaves_nothing(self):
        with mock.patch.object(self.server.panel.platform, "apply", side_effect=RuntimeError("gagal")):
            self.denied(400, "POST", "/api/sites", {"domain": "a.test", "type": "static", "root": str(self.root / "w/a")})
        self.assertEqual(self.names(), [])
        self.denied(400, "POST", "/api/sites", {"domain": "a.test", "type": "static", "root": str(self.base / "x")})
        self.assertEqual(self.server.panel.sites.list(), [])


if __name__ == "__main__":
    unittest.main()

"""Daftar website: sumber kebenarannya ada di panel, sistem mengikuti."""
from __future__ import annotations

import html
import threading
from pathlib import Path

from core import validate

from .config import WINDOWS
from .errors import PanelError

WELCOME = """<!doctype html>
<html lang="id">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{domain}</title>
<style>body{{font:18px/1.6 system-ui,sans-serif;max-width:36rem;margin:18vh auto;padding:0 1.5rem;color:#17302a}}
code{{background:#e6eeea;padding:.1em .4em;border-radius:4px;word-break:break-all}}</style>
<h1>{domain} sudah aktif</h1>
<p>Ganti isi folder ini dengan proyek Anda: <code>{root}</code></p>
</html>
"""


class Sites:
    def __init__(self, state, platform, files):
        self.state, self.platform, self.files = state, platform, files
        self.lock = threading.Lock()

    def list(self):
        return [dict(site, exists=Path(site["root"]).is_dir()) for site in self.state.get("sites")]

    def _commit(self, sites):
        result = self.platform.apply(sites)
        self.state.update(sites=sites)
        return result

    def _prepare_root(self, site):
        """Buat folder web root (milik user ini) dan halaman awal bila masih kosong."""
        if site["type"] == "proxy":
            Path(site["root"]).mkdir(parents=True, exist_ok=True)
            return []
        root = Path(site["root"])
        created = [p for p in [root] + list(root.parents) if not p.exists()]
        root.mkdir(parents=True, exist_ok=True)
        if not any(root.iterdir()):
            page = root / "index.html"
            page.write_text(WELCOME.format(domain=site["domain"], root=html.escape(str(root))), encoding="utf-8")
            created.insert(0, page)
        return created

    def _check_root(self, site):
        root = Path(site["root"])
        existing = root
        while not existing.exists() and existing != existing.parent:
            existing = existing.parent
        if not self.files.inside(existing.resolve()):
            raise PanelError("Folder website harus berada di dalam: %s."
                             % ", ".join(str(r) for r in self.files.roots()))
        if root.exists() and not root.is_dir():
            raise PanelError("%s adalah file, bukan folder." % root)

    def add(self, raw):
        site = validate.site(raw, WINDOWS)
        with self.lock:
            sites = self.state.get("sites")
            if any(s["domain"] == site["domain"] for s in sites):
                raise PanelError("Domain %s sudah terdaftar." % site["domain"], 409)
            self._check_root(site)
            created = self._prepare_root(site)
            try:
                return self._commit(sites + [site])
            except Exception:
                for path in created:  # dari yang terdalam; hanya yang baru dibuat
                    path.unlink() if path.is_file() else path.rmdir()
                raise

    def update(self, domain, changes):
        with self.lock:
            sites = self.state.get("sites")
            index = self._find(sites, domain)
            site = validate.site(dict(sites[index], **changes, domain=sites[index]["domain"]), WINDOWS)
            if site["enabled"]:
                self._check_root(site)
                self._prepare_root(site)
            sites[index] = site
            return self._commit(sites)

    def remove(self, domain, delete_files=False):
        with self.lock:
            sites = self.state.get("sites")
            site = sites.pop(self._find(sites, domain))
            if delete_files:
                root = Path(site["root"])
                for other in sites:
                    if root == Path(other["root"]) or root in Path(other["root"]).parents:
                        raise PanelError("Folder ini juga dipakai oleh %s, jadi tidak dihapus." % other["domain"])
                if root.exists():
                    self.files.changeable(str(root))
            result = self._commit(sites)
            if delete_files and Path(site["root"]).exists():
                self.files.delete([site["root"]])
            return result

    def reapply(self):
        with self.lock:
            return self.platform.apply(self.state.get("sites"))

    def set_webserver(self, name):
        with self.lock:
            return self.platform.set_webserver(name, self.state.get("sites"))

    @staticmethod
    def _find(sites, domain):
        for index, site in enumerate(sites):
            if site["domain"] == domain:
                return index
        raise PanelError("Website tidak ditemukan.", 404)

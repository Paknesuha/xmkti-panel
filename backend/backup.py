"""Backup folder website dan database ke satu file .tar.gz."""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import tarfile
import tempfile
import time
from pathlib import Path

from core import validate

from .config import VERSION, WINDOWS
from .errors import PanelError
from .files import safe_member

_NAME = re.compile(r"[a-z0-9.-]+_\d{8}-\d{6}\.tar\.gz")


class Backups:
    def __init__(self, state, files, database):
        self.state, self.files, self.database = state, files, database
        self.folder = state.folder / "backups"

    def list(self):
        self.folder.mkdir(exist_ok=True)
        items = []
        for path in self.folder.glob("*.tar.gz"):
            if _NAME.fullmatch(path.name):
                info = path.stat()
                items.append({"name": path.name, "site": path.name.rsplit("_", 1)[0], "size": info.st_size,
                              "time": int(info.st_mtime)})
        return sorted(items, key=lambda i: -i["time"])

    def path(self, name) -> Path:
        path = self.folder / str(name)
        if not _NAME.fullmatch(str(name)) or not path.exists():
            raise PanelError("Backup tidak ditemukan.", 404)
        return path

    def delete(self, name):
        self.path(name).unlink()

    def source_for(self, site):
        """Untuk Laravel dkk. (docroot .../public), yang dibackup adalah folder proyeknya."""
        root = Path(site["root"])
        parent_is_project = root.name in ("public", "public_html", "web") and any(
            (root.parent / f).exists() for f in ("composer.json", "artisan", "spark", ".env"))
        return root.parent if parent_is_project else root

    def create(self, domain, databases, log=lambda text: None):
        site = next((s for s in self.state.get("sites") if s["domain"] == domain), None)
        if not site:
            raise PanelError("Website tidak ditemukan.", 404)
        databases = [validate.db_name(name) for name in databases]
        source = self.files.follow(str(self.source_for(site)))
        self.folder.mkdir(exist_ok=True)
        name = "%s_%s.tar.gz" % (domain, time.strftime("%Y%m%d-%H%M%S"))
        part = self.folder / (name + ".part")
        manifest = {"panel": VERSION, "domain": domain, "folder": str(source), "databases": databases,
                    "time": int(time.time())}
        try:
            with tempfile.TemporaryDirectory(dir=str(self.folder)) as tmp, \
                    tarfile.open(part, "w:gz", compresslevel=6, format=tarfile.PAX_FORMAT) as archive:
                raw = json.dumps(manifest, indent=2).encode()
                entry = tarfile.TarInfo("manifest.json")
                entry.size, entry.mtime = len(raw), manifest["time"]
                archive.addfile(entry, io.BytesIO(raw))
                for database in databases:
                    log("Mengekspor database %s...\n" % database)
                    dump = Path(tmp) / (database + ".sql")
                    self.database.dump(database, dump)
                    archive.add(dump, "databases/%s.sql" % database)
                log("Mengarsipkan %s...\n" % source)
                own = self.state.folder.resolve()

                def skip_own(item):
                    # Folder data panel (berisi backup ini) tidak ikut diarsipkan.
                    absolute = source / os.path.relpath(item.name, "files")
                    return None if absolute == own else item
                archive.add(source, "files", filter=skip_own)
            os.replace(part, self.folder / name)
        finally:
            if part.exists():
                part.unlink()
        self._rotate(domain)
        log("Selesai: %s\n" % name)
        return name

    def _rotate(self, domain):
        keep = max(1, int(self.state.get("backup_keep")))
        for old in [b for b in self.list() if b["site"] == domain][keep:]:
            self.delete(old["name"])

    def restore(self, name, log=lambda text: None):
        """Timpa file & database dari backup. File baru yang tidak ada di backup dibiarkan."""
        path = self.path(name)
        with tempfile.TemporaryDirectory(dir=str(self.folder)) as tmp, tarfile.open(path, "r:gz") as archive:
            first = archive.next()
            if first is None or first.name != "manifest.json":
                raise PanelError("File ini bukan backup XMKTI Panel.")
            manifest = json.load(archive.extractfile(first))
            goal = Path(manifest["folder"])
            goal.parent.mkdir(parents=True, exist_ok=True)
            if not self.files.inside(goal.parent.resolve() / goal.name):
                raise PanelError("Folder tujuan backup berada di luar area yang diizinkan.")
            goal.mkdir(exist_ok=True)
            log("Memulihkan file ke %s...\n" % goal)
            links, dumps = [], []
            for member in archive:
                top, _, rest = member.name.partition("/")
                if top == "databases" and member.isreg():
                    dump = Path(tmp) / Path(rest).name
                    with archive.extractfile(member) as source, open(dump, "wb") as out:
                        shutil.copyfileobj(source, out, 1 << 20)
                    dumps.append(dump)
                elif top == "files" and rest:
                    target = safe_member(goal, rest)
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    elif member.issym():
                        links.append((target, member.linkname))
                    elif member.isreg() or member.islnk():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        if target.is_symlink():
                            target.unlink()
                        with archive.extractfile(member) as source, open(target, "wb") as out:
                            shutil.copyfileobj(source, out, 1 << 20)
                        if not WINDOWS:
                            target.chmod(member.mode & 0o777)
            # Tautan dibuat terakhir supaya tidak ada file yang tertulis menembusnya.
            for target, link in links:
                if not WINDOWS and not os.path.lexists(str(target)):
                    os.symlink(link, str(target))
            for dump in dumps:
                log("Mengimpor database %s...\n" % dump.stem)
                self.database.ensure(dump.stem)
                self.database.load(dump.stem, dump)
        log("Pemulihan selesai.\n")

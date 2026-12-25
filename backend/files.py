"""File manager yang dibatasi pada folder home dan web root."""
from __future__ import annotations

import json
import os
import shutil
import stat
import tarfile
import time
import uuid
import zipfile
from pathlib import Path

from .config import WINDOWS, write_private
from .errors import PanelError

MAX_EDIT = 2 * 1024 * 1024
MAX_LIST = 5000
MAX_UNPACKED = 5 * 1024 ** 3


class Files:
    def __init__(self, state, platform):
        self.platform = platform
        self.trash = state.folder / "trash"

    # ---- keamanan path

    def roots(self):
        return [Path(p).resolve() for p in self.platform.file_roots() if os.path.isdir(p)]

    def resolve(self, value, must_exist=True) -> Path:
        """Path mutlak di dalam folder yang diizinkan. Folder induk sudah tanpa symlink."""
        text = str(value or "")
        if "\0" in text or not os.path.isabs(text):
            raise PanelError("Path tidak valid.")
        path = Path(os.path.normpath(text))
        real = path.parent.resolve() / path.name if path.name else path.resolve()
        if not self.inside(real):
            raise PanelError("Folder ini di luar area yang diizinkan.", 403)
        if must_exist and not os.path.lexists(str(real)):
            raise PanelError("%s tidak ditemukan." % path.name, 404)
        return real

    def inside(self, path) -> bool:
        return any(path == root or root in path.parents for root in self.roots())

    def follow(self, value) -> Path:
        """Seperti ``resolve`` tetapi mengikuti symlink terakhir, lalu diperiksa lagi."""
        real = self.resolve(value).resolve()
        if not self.inside(real):
            raise PanelError("Tautan ini mengarah ke luar area yang diizinkan.", 403)
        if not real.exists():
            raise PanelError("Tautan rusak: tujuannya tidak ada.", 404)
        return real

    def changeable(self, value) -> Path:
        path = self.resolve(value)
        if path in self.roots() or path == self.trash or path in self.trash.parents:
            raise PanelError("Folder ini tidak boleh diubah.", 403)
        return path

    @staticmethod
    def name(value) -> str:
        text = str(value or "").strip()
        bad = '/\\\0' + ('<>:"|?*' if WINDOWS else "")
        if not text or text in (".", "..") or len(text) > 200 or any(c in bad or ord(c) < 32 for c in text):
            raise PanelError("Nama file atau folder tidak valid.")
        return text

    def _free(self, folder: Path, name) -> Path:
        target = folder / self.name(name)
        if os.path.lexists(str(target)):
            raise PanelError("'%s' sudah ada di folder ini." % target.name, 409)
        return target

    # ---- baca

    def list(self, value):
        folder = self.follow(value)
        if not folder.is_dir():
            raise PanelError("Ini bukan folder.")
        items = []
        with os.scandir(folder) as entries:
            for entry in entries:
                try:
                    info = entry.stat(follow_symlinks=False)
                    is_dir = entry.is_dir()
                except OSError:
                    continue
                items.append({"name": entry.name, "dir": is_dir, "link": entry.is_symlink(),
                              "size": 0 if is_dir else info.st_size, "mtime": int(info.st_mtime),
                              "mode": "%03o" % (stat.S_IMODE(info.st_mode) & 0o777)})
                if len(items) >= MAX_LIST:
                    break
        items.sort(key=lambda i: (not i["dir"], i["name"].lower()))
        parent = folder.parent
        return {"path": str(folder), "parent": str(parent) if self.inside(parent) else "",
                "roots": [str(r) for r in self.roots()], "items": items, "truncated": len(items) >= MAX_LIST,
                "chmod": not WINDOWS}

    def read(self, value):
        path = self.follow(value)
        if not path.is_file():
            raise PanelError("Ini bukan file.")
        if path.stat().st_size > MAX_EDIT:
            raise PanelError("File lebih besar dari 2 MB. Unduh untuk membukanya.")
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        if text is None or "\0" in text:
            raise PanelError("File ini bukan teks UTF-8, jadi tidak bisa disunting di sini.")
        return {"path": str(path), "text": text, "mtime": path.stat().st_mtime_ns.__str__()}

    # ---- tulis

    def write(self, value, text, mtime=""):
        path = self.follow(value)
        if not path.is_file():
            raise PanelError("Ini bukan file.")
        if mtime and str(path.stat().st_mtime_ns) != str(mtime):
            raise PanelError("File berubah di luar editor sejak dibuka. Salin perubahan Anda, lalu buka ulang.", 409)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(str(text))
        return {"mtime": str(path.stat().st_mtime_ns)}

    def create(self, folder, name, is_dir):
        target = self._free(self.follow(folder), name)
        if is_dir:
            target.mkdir()
        else:
            target.touch(exist_ok=False)

    def rename(self, value, name):
        path = self.changeable(value)
        path.rename(self._free(path.parent, name))

    def transfer(self, paths, folder, move):
        target = self.follow(folder)
        if not target.is_dir():
            raise PanelError("Folder tujuan tidak ditemukan.")
        for value in paths:
            source = self.changeable(value) if move else self.resolve(value)
            if source == target or source in target.parents:
                raise PanelError("Folder tidak bisa dipindah atau disalin ke dalam dirinya sendiri.")
            if move and source.parent == target:
                continue
            name = source.name
            if not move and source.parent == target:
                name = "%s (salinan)%s" % (source.stem, source.suffix)
            goal = self._free(target, name)
            if move:
                shutil.move(str(source), str(goal))
            elif source.is_dir() and not source.is_symlink():
                shutil.copytree(source, goal, symlinks=True)
            else:
                shutil.copy2(source, goal, follow_symlinks=False)

    def chmod(self, value, mode):
        if WINDOWS:
            raise PanelError("Windows tidak memakai izin gaya Linux.")
        try:
            number = int(str(mode), 8)
        except ValueError:
            number = -1
        if not 0 <= number <= 0o777:
            raise PanelError("Izin harus tiga angka 0 sampai 7, misalnya 755.")
        path = self.resolve(value)
        if path.is_symlink():
            raise PanelError("Izin tautan tidak bisa diubah.")
        path.chmod(number)

    def upload(self, folder, name, stream, length, overwrite=False):
        target_dir = self.follow(folder)
        target = target_dir / self.name(name) if overwrite else self._free(target_dir, name)
        if target.is_dir() or target.is_symlink():
            raise PanelError("'%s' sudah ada dan bukan file biasa." % target.name, 409)
        save_stream(stream, length, target)

    # ---- tempat sampah

    def delete(self, paths):
        self.trash.mkdir(parents=True, exist_ok=True)
        for path in [self.changeable(value) for value in paths]:
            slot = self.trash / uuid.uuid4().hex
            slot.mkdir()
            write_private(slot / "info.json", json.dumps({"path": str(path), "time": int(time.time())}))
            try:
                shutil.move(str(path), str(slot / "item"))
            except BaseException:
                if not os.path.lexists(str(slot / "item")):
                    shutil.rmtree(slot)
                raise

    def trash_list(self):
        items = []
        for info in self.trash.glob("*/info.json"):
            data = json.loads(info.read_text(encoding="utf-8"))
            items.append({"id": info.parent.name, "path": data["path"], "time": data["time"],
                          "dir": (info.parent / "item").is_dir()})
        return sorted(items, key=lambda i: -i["time"])

    def _slot(self, item_id):
        slot = next((p for p in self.trash.glob("*") if p.name == item_id), None)
        if not slot:
            raise PanelError("Item tidak ada di tempat sampah.", 404)
        return slot

    def trash_restore(self, item_id):
        slot = self._slot(item_id)
        goal = Path(json.loads((slot / "info.json").read_text(encoding="utf-8"))["path"])
        if os.path.lexists(str(goal)):
            raise PanelError("'%s' sudah ada di lokasi asal. Ganti namanya dulu." % goal.name, 409)
        goal.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(slot / "item"), str(goal))
        shutil.rmtree(slot)

    def trash_empty(self):
        if self.trash.exists():
            shutil.rmtree(self.trash)

    # ---- arsip

    def compress(self, paths, name):
        sources = [self.resolve(value) for value in paths]
        if not sources:
            raise PanelError("Pilih file atau folder dulu.")
        name = self.name(name)
        target = self._free(sources[0].parent, name if name.lower().endswith(".zip") else name + ".zip")
        part = target.with_name(target.name + ".part")
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as archive:
                for source in sources:
                    for item in walk(source):
                        if item != part and not item.is_symlink():
                            archive.write(item, str(item.relative_to(source.parent)))
            part.rename(target)
        finally:
            if part.exists():
                part.unlink()

    def extract(self, value):
        """Ekstrak ke folder baru bernama sama dengan arsipnya."""
        path = self.follow(value)
        stem = path.name
        for suffix in (".tar.gz", ".tar.bz2", ".tar.xz", ".tgz", ".zip", ".tar"):
            if stem.lower().endswith(suffix):
                stem = stem[:-len(suffix)]
                break
        else:
            raise PanelError("Format arsip yang didukung: zip, tar, tar.gz, tar.bz2, tar.xz.")
        goal = self._free(path.parent, stem)
        goal.mkdir()
        try:
            if path.name.lower().endswith(".zip"):
                with zipfile.ZipFile(path) as archive:
                    members = [(i.filename, i.is_dir(), i.file_size, lambda i=i: archive.open(i), 0)
                               for i in archive.infolist() if not stat.S_ISLNK(i.external_attr >> 16)]
                    unpack(members, goal)
            else:
                with tarfile.open(path) as archive:
                    members = [(m.name, m.isdir(), m.size, lambda m=m: archive.extractfile(m), m.mode)
                               for m in archive if m.isdir() or m.isreg()]
                    unpack(members, goal)
        except (zipfile.BadZipFile, tarfile.TarError, EOFError, RuntimeError, NotImplementedError) as error:
            shutil.rmtree(goal)
            raise PanelError("Arsip rusak atau memakai password. (%s)" % error)
        except BaseException:
            shutil.rmtree(goal, ignore_errors=True)
            raise


def walk(source: Path):
    yield source
    if source.is_dir() and not source.is_symlink():
        for folder, dirs, names in os.walk(source):
            for name in dirs + names:
                yield Path(folder) / name


def safe_member(goal: Path, name: str) -> Path:
    parts = name.replace("\\", "/").split("/")
    if name.startswith(("/", "\\")) or ".." in parts or (WINDOWS and ":" in name):
        raise PanelError("Arsip memuat path berbahaya: %s" % name[:100])
    return goal.joinpath(*[p for p in parts if p not in ("", ".")])


def unpack(members, goal: Path):
    """Ekstrak folder dan file biasa saja; tautan sengaja dilewati."""
    if sum(size for _n, _d, size, _o, _m in members) > MAX_UNPACKED:
        raise PanelError("Isi arsip lebih besar dari 5 GB.")
    for name, is_dir, _size, opener, mode in members:
        target = safe_member(goal, name)
        if is_dir:
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with opener() as source, open(target, "wb") as out:
            shutil.copyfileobj(source, out, 1 << 20)
        if mode and not WINDOWS:
            target.chmod((mode & 0o755) | 0o600)


def save_stream(stream, length, target: Path):
    """Simpan badan permintaan HTTP; file setengah jadi tidak pernah muncul."""
    part = target.with_name(".%s.%s.part" % (target.name[:100], uuid.uuid4().hex[:8]))
    try:
        with open(part, "wb") as out:
            left = length
            while left > 0:
                chunk = stream.read(min(1 << 20, left))
                if not chunk:
                    raise PanelError("Unggahan terputus.")
                out.write(chunk)
                left -= len(chunk)
        os.replace(part, target)
    finally:
        if part.exists():
            part.unlink()

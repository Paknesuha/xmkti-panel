"""Pekerjaan panjang (instalasi, backup) yang berjalan di latar belakang."""
from __future__ import annotations

import subprocess
import threading
import time
import uuid

from .errors import PanelError

MAX_OUTPUT = 200_000


class Job:
    def __init__(self, title):
        self.id = uuid.uuid4().hex
        self.title = title
        self.status = "running"
        self.output = ""
        self.started = time.time()

    def log(self, text):
        self.output = (self.output + text)[-MAX_OUTPUT:]

    def view(self):
        return {"id": self.id, "title": self.title, "status": self.status, "output": self.output}


class Jobs:
    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()

    def start(self, title, work) -> dict:
        """Jalankan ``work(job)`` di thread. Hanya satu pekerjaan dalam satu waktu."""
        with self.lock:
            if any(job.status == "running" for job in self.items.values()):
                raise PanelError("Masih ada pekerjaan lain yang berjalan. Tunggu sampai selesai.", 409)
            job = Job(title)
            self.items[job.id] = job
            for old in sorted(self.items.values(), key=lambda j: j.started)[:-20]:
                del self.items[old.id]

        def body():
            try:
                work(job)
                job.status = "done"
            except Exception as error:  # dilaporkan ke pengguna
                job.log("\nGAGAL: %s\n" % error)
                job.status = "failed"

        threading.Thread(target=body, daemon=True).start()
        return job.view()

    def get(self, job_id):
        job = self.items.get(job_id)
        if not job:
            raise PanelError("Pekerjaan tidak ditemukan.", 404)
        return job.view()

    def busy(self):
        return any(job.status == "running" for job in list(self.items.values()))


def stream(job, cmd, stdin_text=""):
    """Jalankan perintah dan salurkan keluarannya ke log pekerjaan."""
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    proc.stdin.write(stdin_text.encode())
    proc.stdin.close()
    for line in proc.stdout:
        job.log(line.decode("utf-8", "replace"))
    if proc.wait():
        raise RuntimeError("perintah berhenti dengan kode %d" % proc.returncode)

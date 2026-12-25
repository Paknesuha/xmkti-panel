"""Klien HTTP kecil untuk pengujian."""
import http.client
import json
import time
from urllib.parse import urlencode


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__("%d %s" % (status, message))
        self.status = status


class Client:
    def __init__(self, port=5758):
        self.port, self.cookie = port, ""

    def raw(self, method, url, body=None, /, headers=None, **query):
        if query:
            url += "?" + urlencode(query)
        head = {"X-XMKTI": "1", "Cookie": self.cookie}
        head.update(headers or {})
        head = {k: v for k, v in head.items() if v is not None}
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)
        conn.request(method, url, body, head)
        reply = conn.getresponse()
        data = reply.read()
        if reply.getheader("Set-Cookie"):
            self.cookie = reply.getheader("Set-Cookie").split(";")[0]
        conn.close()
        return reply.status, data

    def call(self, method, url, body=None, /, **query):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
        status, data = self.raw(method, url, raw, **query)
        result = json.loads(data)
        if status != 200:
            raise ApiError(status, result.get("error"))
        return result

    def wait(self, job):
        while job["status"] == "running":
            time.sleep(0.3)
            job = self.call("GET", "/api/job", id=job["id"])
        if job["status"] != "done":
            raise AssertionError(job["output"])
        return job


def fetch(host, path="/", port=80, tls=None):
    """Ambil halaman website lokal lewat 127.0.0.1 dengan nama host tertentu."""
    if tls:
        import socket
        sock = tls.wrap_socket(socket.create_connection(("127.0.0.1", port), 10), server_hostname=host)
        conn = http.client.HTTPSConnection(host, port, timeout=30)
        conn.sock = sock
    else:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request("GET", path, headers={"Host": host})
    reply = conn.getresponse()
    text = reply.read().decode("utf-8", "replace")
    conn.close()
    return reply.status, text

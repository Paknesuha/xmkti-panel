"""CI: pasang web stack lewat tombol 'Pasang' milik panel pada mesin yang masih kosong."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.client import Client

PASSWORD = "rahasia-ci-123"
api = Client()
if api.call("GET", "/api/session")["configured"]:
    api.call("POST", "/api/login", {"password": PASSWORD})
else:
    api.call("POST", "/api/setup", {"password": PASSWORD})
for name in ("nginx", "mariadb", "php", "phpmyadmin", "apache2"):
    job = api.wait(api.call("POST", "/api/install", {"component": name}))
    print(name, "->", job["output"].strip().splitlines()[-1])
services = {s["id"]: s for s in api.call("GET", "/api/overview")["services"]}
print({k: (v["installed"], v["active"], v["enabled"]) for k, v in services.items()})
assert all(s["installed"] for s in services.values()), services
assert services["nginx"]["active"] and not services["apache2"]["active"] and not services["apache2"]["enabled"]

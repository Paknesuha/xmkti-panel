#!/usr/bin/env bash
# Menjalankan XMKTI Panel dan membuka browser. Panel hanya hidup selama skrip ini berjalan.
set -euo pipefail

app_dir="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"

if [[ $EUID -eq 0 ]]; then
    echo "Jangan jalankan panel dengan sudo. Pakai user biasa." >&2
    exit 1
fi
if [[ ! -x /usr/local/lib/xmkti-panel/xmkti-helper ]]; then
    echo "Komponen root belum terpasang. Jalankan dulu: bash install.sh" >&2
    exit 1
fi
exec python3 "$app_dir/backend/app.py" "$@"

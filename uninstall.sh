#!/usr/bin/env bash
# Menghapus XMKTI Panel. Website, database, Nginx, PHP, dan lainnya tidak dihapus.
#   --purge  ikut menghapus data panel (pengaturan, backup, tempat sampah)
set -euo pipefail

dest="$HOME/.local/share/xmkti-panel"
helper="/usr/local/lib/xmkti-panel/xmkti-helper"

[[ $EUID -ne 0 ]] || { echo "Jalankan sebagai user biasa, tanpa sudo." >&2; exit 1; }
sudo -v

sudo rm -f /etc/nginx/sites-enabled/xmkti-*.conf /etc/nginx/sites-available/xmkti-*.conf \
    /etc/apache2/sites-enabled/xmkti-*.conf /etc/apache2/sites-available/xmkti-*.conf \
    /etc/php/*/fpm/pool.d/xmkti-*.conf /etc/php/*/fpm/conf.d/99-xmkti.ini
sudo sed -i '/^# >>> xmkti-panel/,/^# <<< xmkti-panel/d' /etc/hosts
for unit in nginx apache2 $(cd /etc/php 2>/dev/null && ls -d [0-9]* | sed 's/.*/php&-fpm/'); do
    if systemctl is-active --quiet "$unit"; then sudo systemctl restart "$unit"; fi
done
sudo rm -rf "$(dirname "$helper")" /etc/xmkti-panel /etc/sudoers.d/xmkti-panel

rm -f "$HOME/.local/bin/xmkti-panel" "$HOME/.local/share/applications/xmkti-panel.desktop"
rm -rf "$dest"/{backend,core,frontend,bin,LICENSE,uninstall.sh}
if [[ "${1:-}" == "--purge" ]]; then
    rm -rf "$dest"
    echo "XMKTI Panel dan datanya sudah dihapus."
else
    echo "XMKTI Panel dihapus. Data dan backup tetap ada di $dest/data"
fi
echo "Akun database 'xmkti_admin' masih ada. Hapus lewat: sudo mariadb -e \"DROP USER 'xmkti_admin'@'localhost', 'xmkti_admin'@'127.0.0.1'\""

#!/usr/bin/env bash
# Pemasang XMKTI Panel untuk Debian/Ubuntu/Kubuntu dan turunannya.
# Jalankan sebagai user biasa; sudo hanya dipakai pada langkah yang membutuhkannya.
set -euo pipefail

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dest="$HOME/.local/share/xmkti-panel"
root_dir="/usr/local/lib/xmkti-panel"
user="$(id -un)"

fail() { echo "GAGAL: $*" >&2; exit 1; }

[[ $EUID -ne 0 ]] || fail "jalankan sebagai user biasa, tanpa sudo."
command -v apt-get >/dev/null || fail "hanya mendukung distro berbasis Debian/Ubuntu."
command -v systemctl >/dev/null || fail "systemd tidak ditemukan."
[[ "$user" =~ ^[a-z_][a-z0-9_-]*$ ]] || fail "nama user '$user' tidak didukung pada aturan sudoers."
[[ "$src" != "$dest" ]] || fail "jalankan install.sh dari folder hasil unduhan, bukan dari folder terpasang."

echo "XMKTI Panel akan dipasang untuk user '$user'. sudo mungkin meminta password Anda."
sudo -v

missing=()
command -v python3 >/dev/null || missing+=(python3)
command -v openssl >/dev/null || missing+=(openssl)
command -v setfacl >/dev/null || missing+=(acl)
command -v crontab >/dev/null || missing+=(cron)
command -v ss >/dev/null || missing+=(iproute2)
if ((${#missing[@]})); then
    echo "Memasang paket pendukung: ${missing[*]}"
    sudo apt-get update -qq
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${missing[@]}"
fi
/usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || fail "butuh Python 3.8 atau lebih baru."

echo "Menyalin aplikasi ke $dest"
mkdir -p "$dest"
# Folder data/ (password, daftar website, backup) tidak pernah disentuh.
for item in backend core frontend bin; do
    rm -rf "${dest:?}/$item"
    cp -R "$src/$item" "$dest/$item"
done
cp "$src/LICENSE" "$src/uninstall.sh" "$dest/"
chmod +x "$dest/bin/xmkti-panel.sh"

echo "Memasang komponen root ke $root_dir"
sudo rm -rf "$root_dir"
sudo install -d -o root -g root -m 755 "$root_dir" "$root_dir/core"
sudo install -o root -g root -m 644 "$src"/core/*.py "$root_dir/core/"
sudo install -o root -g root -m 755 "$src/helper/xmkti-helper" "$root_dir/xmkti-helper"

rules="$(mktemp)"
trap 'rm -f "$rules"' EXIT
sed "s/@USER@/$user/" "$src/sudoers.d/xmkti-panel" > "$rules"
sudo visudo -cqf "$rules" || fail "aturan sudoers tidak valid, tidak ada yang diubah."
sudo install -o root -g root -m 440 "$rules" /etc/sudoers.d/xmkti-panel

mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/www"
ln -sf "$dest/bin/xmkti-panel.sh" "$HOME/.local/bin/xmkti-panel"
cat > "$HOME/.local/share/applications/xmkti-panel.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=XMKTI Panel
Comment=Panel kontrol web lokal
Exec="$dest/bin/xmkti-panel.sh"
Icon=$dest/frontend/icon.svg
Terminal=false
Categories=Development;
DESKTOP

echo
echo "Selesai. Buka 'XMKTI Panel' dari menu aplikasi, atau jalankan:"
echo "  $HOME/.local/bin/xmkti-panel"

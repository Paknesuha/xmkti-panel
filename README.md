# XMKTI Panel

[![Uji](https://github.com/Paknesuha/xmkti-panel/actions/workflows/ci.yml/badge.svg)](https://github.com/Paknesuha/xmkti-panel/actions/workflows/ci.yml)

Panel kontrol web lokal yang ringan, seperti cPanel atau aaPanel, untuk komputer Anda sendiri.
Berjalan di **Linux** (Debian/Ubuntu/Kubuntu) dan **Windows** (dengan XAMPP).

![Dasbor XMKTI Panel](docs/dasbor.png)

## Fitur

| Fitur | Linux | Windows (XAMPP) |
|---|---|---|
| Jalankan, hentikan, dan mulai ulang layanan | Nginx, Apache, MariaDB/MySQL, PHP-FPM | Apache, MySQL |
| Nyala otomatis saat boot | systemd | Windows Service |
| Pasang komponen dari panel | Ya, lewat `apt` | Tidak, pakai penginstal XAMPP |
| Domain lokal, virtual host, dan file hosts | Ya | Ya |
| Website PHP, statis, dan proxy (Node.js dll.) | Ya | Ya |
| SSL lokal dengan CA sendiri | Ya | Ya |
| phpMyAdmin per website (`pma.siakad.test`) | Ya | Ya |
| Database, user, ekspor, dan impor | Ya | Ya |
| File manager, editor, zip, dan tempat sampah | Ya | Ya |
| Pengaturan `php.ini` dan ekstensi | Ya, per versi PHP | Ya |
| Backup dan pemulihan file + database | Ya | Ya |
| Log, grafik CPU/RAM, dan disk | Ya | Ya |
| Tugas terjadwal (cron) | Ya | Tidak |

Panel tidak memakai memori saat ditutup, tidak butuh internet, dan tidak memasang pustaka Python tambahan.

## Pasang di Linux

Butuh Python 3.8+, systemd, dan user yang boleh memakai `sudo`.

```bash
git clone https://github.com/Paknesuha/xmkti-panel.git
```

```bash
bash xmkti-panel/install.sh
```

Buka **XMKTI Panel** dari menu aplikasi, atau jalankan:

```bash
~/.local/bin/xmkti-panel
```

Browser terbuka ke <http://127.0.0.1:5758>. Buat password, lalu pasang Nginx, MariaDB, PHP, dan
phpMyAdmin dari Dasbor.

Untuk memperbarui, jalankan `git pull` lalu `install.sh` lagi. Data Anda tetap ada.

## Pasang di Windows

1. Pasang [XAMPP](https://www.apachefriends.org/download.html).
2. Pasang [Python 3.8+](https://www.python.org/downloads/).
3. Unduh [repo ini sebagai ZIP](https://github.com/Paknesuha/xmkti-panel/archive/refs/heads/main.zip), lalu ekstrak.
4. Klik dua kali `xmkti-panel.bat`.

Windows meminta izin Administrator hanya saat panel mengubah file hosts atau layanan autostart.
XAMPP di folder selain `C:\xampp` bisa diatur di menu Pengaturan.

## Pertanyaan umum

**Panel bisa dibuka dari komputer lain?** Tidak, dan itu disengaja karena panel bisa mengubah file dan
database. *Website* yang dibuat panel tetap bisa dibuka dari jaringan jika komputer itu mengarahkan domainnya
ke IP Anda. phpMyAdmin hanya bisa dibuka dari komputer ini.

**Browser memperingatkan soal SSL?** Pasang sertifikat CA dari menu Pengaturan. Cukup sekali.

**Domain apa yang aman dipakai?** `.test` paling aman. Hindari `.com` atau `.id`, karena website aslinya
jadi tidak bisa dibuka dari komputer ini.

**Lupa password panel?** Matikan panel, lalu jalankan perintah berikut. Di Windows, pakai
`xmkti-panel.bat reset-password`.

```bash
~/.local/bin/xmkti-panel reset-password
```

**Cara menghapus panel?** Website dan database Anda tidak ikut terhapus.

```bash
bash ~/.local/share/xmkti-panel/uninstall.sh
```

## Keamanan

- Panel hanya mendengarkan di `127.0.0.1` dan memakai login.
- Di Linux, hanya satu program milik root yang boleh berjalan tanpa password, dan perintahnya terbatas.
- Konfigurasi web server diuji sebelum dipakai, dan dikembalikan jika gagal.

Alasan di balik rancangannya ada di [docs/DESIGN.md](docs/DESIGN.md).

## Pengembangan

```bash
python3 -m unittest tests.test_core tests.test_http
```

`tests/integration_linux.py` dan `tests/integration_windows.py` menguji web server dan database sungguhan.
Keduanya dijalankan otomatis oleh GitHub Actions. Jangan jalankan di komputer kerja.

## Lisensi

[MIT](LICENSE) © 2026 [paknesuha](https://github.com/Paknesuha), [smktiannajiyah.sch.id](https://smktiannajiyah.sch.id)

Huruf Plus Jakarta Sans memakai [SIL Open Font License](frontend/fonts/OFL.txt).

# Rancangan XMKTI Panel

## Tujuan
Mengelola web lokal (siakad, CBT, dan proyek lain) tanpa mengetik perintah, untuk satu
pengguna di komputernya sendiri. Panel hanya memakai memori selama dijalankan.

## Yang sengaja tidak dibuat
- Akses dari komputer lain. Panel hanya mendengarkan di `127.0.0.1`.
- Banyak pengguna, chroot, atau kuota.
- Terminal web.

## Bagian-bagian

| Bagian | Hak akses | Tugas |
|---|---|---|
| `frontend/` | browser | Tampilan. JavaScript biasa, tanpa build dan tanpa CDN |
| `backend/` | user biasa | API REST, file, backup, database, cron |
| `backend/linux.py` | user biasa | Membaca status systemd, memanggil helper |
| `backend/windows.py` | user biasa | Mengendalikan XAMPP |
| `backend/winadmin.py` | admin lewat UAC | File hosts dan Windows Service |
| `helper/xmkti-helper` | root lewat sudo | Satu-satunya kode Linux yang berjalan sebagai root |
| `core/` | keduanya | Validasi, template virtual host, file hosts, sertifikat |

## Keputusan penting

**Helper root terpisah.** Aturan sudo tanpa password hanya mengizinkan satu program milik
root di `/usr/local/lib/xmkti-panel`. Jika aturan itu menunjuk ke folder home, program apa
pun milik user bisa mengubah skripnya dan menjadi root. Helper menerima data JSON, bukan
isi konfigurasi, lalu memvalidasi dan membuat konfigurasinya sendiri.

**Konfigurasi bersifat deklaratif.** Panel mengirim seluruh daftar website, lalu helper
menyamakan sistem dengan daftar itu. Tambah, ubah, hapus, dan ganti web server memakai
jalur yang sama. Jika `nginx -t` atau `apache2ctl configtest` gagal, semua file dikembalikan.

**PHP berjalan sebagai pemilik file.** Setiap versi PHP mendapat pool FPM atas nama user,
sehingga unggahan dan cache bisa ditulis tanpa `chmod 777`. phpMyAdmin tetap memakai pool
bawaan Debian karena konfigurasinya hanya terbaca oleh `www-data`.

**SQL tidak dijalankan oleh root.** Helper hanya sekali membuat akun `xmkti_admin`. Setelah
itu semua perintah SQL berjalan sebagai user biasa, sebab klien `mysql` bisa menjalankan
perintah shell dari isi file SQL.

**Host dan Origin diperiksa.** Website jahat di browser tidak bisa mengendalikan panel lewat
DNS rebinding atau CSRF.

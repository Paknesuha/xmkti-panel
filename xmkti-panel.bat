@echo off
rem Menjalankan XMKTI Panel di Windows. Butuh XAMPP dan Python 3.8+.
setlocal
title XMKTI Panel
cd /d "%~dp0"

set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1 && set "PY=py -3"
if not defined PY (
    python -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo Python 3.8 atau lebih baru belum terpasang.
    echo Pasang dengan perintah: winget install -e --id Python.Python.3.13
    echo atau unduh dari https://www.python.org/downloads/
    echo Setelah itu, jalankan lagi file ini.
    pause
    exit /b 1
)

%PY% "%~dp0backend\app.py" %*
if errorlevel 1 pause

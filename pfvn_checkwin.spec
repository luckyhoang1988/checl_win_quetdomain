# PyInstaller spec — PFVN Check Win (onedir, windowed, UAC admin).
# Build: .venv\Scripts\pyinstaller pfvn_checkwin.spec --noconfirm
# Onedir (không onefile): khởi động nhanh, ít bị antivirus chặn; Inno Setup gói lại 1 file.
# CHECKWIN_NO_UAC=1: build bản test không manifest admin — để smoke test tự động
# từ shell thường (UAC prompt không bấm được trong CI/agent). Bản phát hành KHÔNG đặt biến này.
import os

_uac_admin = os.environ.get("CHECKWIN_NO_UAC") != "1"

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("vendor/smartctl", "vendor/smartctl"),  # smart_service resolve qua parents[2]
        ("assets/checkwin.ico", "assets"),       # icon cửa sổ app (main.py)
    ],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PFVN_CheckWin",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    uac_admin=_uac_admin,  # manifest requireAdministrator — UAC hiện ngay khi mở
    icon="assets/checkwin.ico",
    version="version_info.txt",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="PFVN_CheckWin",
)

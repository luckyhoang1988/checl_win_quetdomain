"""Các hành động Fix cho trang Chẩn đoán sâu — không Qt, dùng Worker.

Mỗi hàm nhận progress_cb / log_cb tùy chọn (Worker tự nối).
Tất cả hàm cần admin đều kiểm tra elevation.is_admin() và raise RuntimeError nếu thiếu.
"""
import subprocess
import winreg

from app.core import elevation
from app.services import repair_service


# ---------------------------------------------------------------------------
# Fix 1: Lỗi ổ đĩa → CHKDSK /f
# ---------------------------------------------------------------------------

def fix_disk(drives: list[str], progress_cb=None, log_cb=None) -> dict:
    """Lên lịch CHKDSK /f cho từng ổ trong danh sách drives.

    Ổ hệ thống (không unmount được) sẽ được lên lịch quét lúc reboot.
    Trả {results: [{drive, ok, message}]}.
    """
    def emit(msg: str):
        if log_cb:
            log_cb(msg)

    if not elevation.is_admin():
        raise RuntimeError("Cần quyền Administrator để chạy CHKDSK /f.")

    results = []
    total = len(drives)
    for idx, drive in enumerate(drives, 1):
        emit(f"── CHKDSK /f {drive} ──")
        ok, out = repair_service.schedule_chkdsk_fix(drive)
        emit(out.strip() or "(không có output)")
        results.append({"drive": drive, "ok": ok, "message": out.strip()})
        if progress_cb:
            progress_cb(int(idx / total * 100))

    return {"results": results}


# ---------------------------------------------------------------------------
# Fix 2: Service crash → Restart service
# ---------------------------------------------------------------------------

def fix_services(names: list[str], progress_cb=None, log_cb=None) -> dict:
    """Restart danh sách service bằng PowerShell Restart-Service.

    Trả {results: [{name, ok, message}]}.
    """
    def emit(msg: str):
        if log_cb:
            log_cb(msg)

    if not elevation.is_admin():
        raise RuntimeError("Cần quyền Administrator để restart service.")

    results = []
    total = len(names)
    for idx, svc in enumerate(names, 1):
        emit(f"── Restart-Service '{svc}' ──")
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive",
                 "-Command", f"Restart-Service -Name '{svc}' -Force -ErrorAction Stop"],
                capture_output=True, text=True, timeout=60,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if proc.returncode == 0:
                msg = f"✅ Service '{svc}' đã restart thành công."
                ok = True
            else:
                msg = f"⚠ Service '{svc}': {(proc.stderr or proc.stdout).strip()}"
                ok = False
        except Exception as exc:
            msg = f"❌ Lỗi restart '{svc}': {exc}"
            ok = False
        emit(msg)
        results.append({"name": svc, "ok": ok, "message": msg})
        if progress_cb:
            progress_cb(int(idx / total * 100))

    return {"results": results}


# ---------------------------------------------------------------------------
# Fix 3: Shutdown bất thường → Tắt Fast Startup
# ---------------------------------------------------------------------------

def fix_disable_fast_startup(progress_cb=None, log_cb=None) -> dict:
    """Tắt Fast Startup bằng cách set HiberbootEnabled=0 trong registry.

    HKLM\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Power
    Trả {ok: bool, message: str}.
    """
    def emit(msg: str):
        if log_cb:
            log_cb(msg)

    if not elevation.is_admin():
        raise RuntimeError("Cần quyền Administrator để thay đổi registry.")

    emit("── Tắt Fast Startup (HiberbootEnabled → 0) ──")
    key_path = r"SYSTEM\CurrentControlSet\Control\Session Manager\Power"
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, key_path,
            0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, "HiberbootEnabled", 0, winreg.REG_DWORD, 0)
        msg = "✅ Đã tắt Fast Startup (HiberbootEnabled=0)."
        emit(msg)
        if progress_cb:
            progress_cb(100)
        return {"ok": True, "message": msg}
    except OSError as exc:
        msg = f"❌ Không ghi được registry: {exc}"
        emit(msg)
        return {"ok": False, "message": msg}


# ---------------------------------------------------------------------------
# Fix 4: BSOD → SFC + DISM ScanHealth
# ---------------------------------------------------------------------------

def fix_bsod(progress_cb=None, log_cb=None) -> dict:
    """Chạy SFC /scannow + DISM ScanHealth (gọi lại repair_service).

    Trả kết quả y hệt repair_service.run_repair().
    """
    if not elevation.is_admin():
        raise RuntimeError("Cần quyền Administrator để chạy SFC/DISM.")

    return repair_service.run_repair(
        steps=["sfc", "dism_scan"],
        progress_cb=progress_cb,
        log_cb=log_cb,
    )


# ---------------------------------------------------------------------------
# Fix 5: Driver lỗi → Mở Device Manager
# ---------------------------------------------------------------------------

def open_device_manager() -> None:
    """Mở Device Manager (devmgmt.msc). Không cần admin, không cần Worker."""
    subprocess.Popen(
        ["mmc", "devmgmt.msc"],
        creationflags=subprocess.CREATE_NO_WINDOW,
        close_fds=True,
    )


# ---------------------------------------------------------------------------
# Helpers: parse service names từ detail string
# ---------------------------------------------------------------------------

def parse_service_names_from_events(detail: str) -> list[str]:
    """Trích tên service từ chuỗi detail của evt_service.

    Ví dụ detail: "5 sự kiện service lỗi — mới nhất: [2024-...] Service Control Manager #7034: ..."
    Vì tên service trong event log nằm trong Message (không trích được ở đây),
    ta dùng PowerShell Get-WinEvent để lấy lại danh sách tên service thực.
    Fallback: trả [] nếu không query được.
    """
    import re
    from app.core import ps

    script = (
        "$ev = Get-WinEvent -FilterHashtable @{LogName='System'; Level=1,2; "
        "StartTime=(Get-Date).AddDays(-7); Id=7000,7001,7031,7034} "
        "-MaxEvents 50 -ErrorAction SilentlyContinue; "
        "@($ev | ForEach-Object { "
        "   if ($_.Message) { "
        "       $m = [regex]::Match($_.Message, 'service ([\\w\\s.\\-]+) (terminated|failed|stopped|exited)', "
        "           [System.Text.RegularExpressions.RegexOptions]::IgnoreCase); "
        "       if ($m.Success) { $m.Groups[1].Value.Trim() } "
        "   } "
        "} | Select-Object -Unique) | ConvertTo-Json -Compress"
    )
    data, _ = ps.run_ps_json(script, timeout=30)
    if not data:
        return []
    if isinstance(data, str):
        return [data]
    return [str(n) for n in data if n]

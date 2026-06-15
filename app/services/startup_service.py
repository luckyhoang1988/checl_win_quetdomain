"""Liệt kê + bật/tắt chương trình khởi động cùng Windows — không Qt.

Nguồn: registry Run/RunOnce (HKLM 64+32bit, HKCU), thư mục Startup (user + common),
scheduled task trigger at-logon (chỉ hiển thị, chưa cho tắt ở bản này).

Cơ chế tắt/bật dùng ĐÚNG cách Task Manager dùng — key ``StartupApproved``:
value Run gốc giữ nguyên, chỉ ghi cờ 12 byte (02=enabled, 03+FILETIME=disabled)
→ undo tuyệt đối an toàn, trạng thái đồng bộ với Task Manager.

Chạy độc lập để smoke test (chỉ liệt kê): python -m app.services.startup_service
"""
import os
import struct
import time
import winreg
from pathlib import Path

from app.core import db, ps

_RUN = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
_RUNONCE = r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce"
_APPROVED = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"

# (root, root_label, view_flag, approved_subkey)
_REG_SOURCES = [
    (winreg.HKEY_LOCAL_MACHINE, "HKLM", winreg.KEY_WOW64_64KEY, "Run"),
    (winreg.HKEY_LOCAL_MACHINE, "HKLM(32)", winreg.KEY_WOW64_32KEY, "Run32"),
    (winreg.HKEY_CURRENT_USER, "HKCU", 0, "Run"),
]


def _startup_folders() -> list[tuple[str, Path]]:
    out = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        out.append(("StartupFolder(user)",
                    Path(appdata) / r"Microsoft\Windows\Start Menu\Programs\Startup"))
    programdata = os.environ.get("ProgramData")
    if programdata:
        out.append(("StartupFolder(common)",
                    Path(programdata) / r"Microsoft\Windows\Start Menu\Programs\Startup"))
    return out


def _read_approved(root, subkey: str, name: str) -> bool:
    """Đọc cờ StartupApproved: không có value hoặc byte đầu chẵn (0x02) = enabled."""
    try:
        with winreg.OpenKey(root, f"{_APPROVED}\\{subkey}") as key:
            raw, _ = winreg.QueryValueEx(key, name)
    except OSError:
        return True
    return not (raw and raw[0] & 0x01 == 0x01)  # 0x03 = disabled (bit thấp = 1)


def _write_approved(root, subkey: str, name: str, enable: bool) -> None:
    # FILETIME = số 100ns từ 1601-01-01
    if enable:
        raw = b"\x02" + b"\x00" * 11
    else:
        filetime = int((time.time() + 11644473600) * 10_000_000)
        raw = b"\x03" + b"\x00" * 3 + struct.pack("<Q", filetime)
    with winreg.CreateKeyEx(root, f"{_APPROVED}\\{subkey}", 0,
                            winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_BINARY, raw)


def _resolve_lnk(path: Path) -> str:
    """Đọc target của shortcut .lnk — cần COM đã CoInitialize (Worker lo, __main__ tự lo)."""
    try:
        import win32com.client

        shell = win32com.client.Dispatch("WScript.Shell")
        lnk = shell.CreateShortcut(str(path))
        target = lnk.TargetPath or ""
        args = lnk.Arguments or ""
        return f"{target} {args}".strip() or str(path)
    except Exception:
        return str(path)


def list_items(log_cb=None) -> list[dict]:
    """Trả list item: {key, name, command, location, kind, enabled, can_toggle}."""
    items: list[dict] = []

    # 1. Registry Run / RunOnce
    for root, root_label, view, approved_sub in _REG_SOURCES:
        for reg_path, is_runonce in [(_RUN, False), (_RUNONCE, True)]:
            try:
                key = winreg.OpenKey(root, reg_path, 0, winreg.KEY_READ | view)
            except OSError:
                continue
            with key:
                i = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(key, i)
                    except OSError:
                        break
                    i += 1
                    location = f"{root_label}\\...\\{'RunOnce' if is_runonce else 'Run'}"
                    items.append({
                        "key": f"reg|{root_label}|{approved_sub}|{name}|{is_runonce}",
                        "name": name,
                        "command": str(value),
                        "location": location,
                        "kind": "registry",
                        # RunOnce không có StartupApproved → không toggle được
                        "enabled": True if is_runonce
                                   else _read_approved(root, approved_sub, name),
                        "can_toggle": not is_runonce,
                    })

    # 2. Thư mục Startup
    for label, folder in _startup_folders():
        if not folder.is_dir():
            continue
        for f in sorted(folder.iterdir()):
            if f.name.lower() == "desktop.ini" or not f.is_file():
                continue
            command = _resolve_lnk(f) if f.suffix.lower() == ".lnk" else str(f)
            # StartupFolder approved nằm trong HKCU cho cả user lẫn common
            items.append({
                "key": f"folder|{label}|{f.name}",
                "name": f.stem,
                "command": command,
                "location": label,
                "kind": "folder",
                "enabled": _read_approved(winreg.HKEY_CURRENT_USER, "StartupFolder", f.name),
                "can_toggle": True,
                "file_name": f.name,
            })

    # 3. Scheduled task at-logon (read-only)
    if log_cb:
        log_cb("Đọc scheduled task at-logon…")
    script = (
        "@(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {"
        "$_.State -ne 'Disabled' -and ($_.Triggers | Where-Object {"
        "$_.CimClass.CimClassName -eq 'MSFT_TaskLogonTrigger'})} | "
        "Select-Object TaskName, TaskPath, "
        "@{n='Action';e={($_.Actions | Select-Object -First 1).Execute}}) "
        "| ConvertTo-Json -Compress -Depth 3"
    )
    data, _ = ps.run_ps_json(script, timeout=90)
    if isinstance(data, dict):
        data = [data]
    for task in data or []:
        # Task nội bộ của Windows — không phải app người dùng cài, bỏ cho đỡ nhiễu
        if (task.get("TaskPath") or "").startswith("\\Microsoft\\Windows\\"):
            continue
        items.append({
            "key": f"task|{task.get('TaskPath', '')}{task.get('TaskName', '')}",
            "name": task.get("TaskName", "?"),
            "command": task.get("Action") or "",
            "location": f"Task Scheduler{task.get('TaskPath', '')}",
            "kind": "task",
            "enabled": True,
            "can_toggle": False,
        })

    return items


def _registry_root(root_label: str):
    return winreg.HKEY_CURRENT_USER if root_label == "HKCU" else winreg.HKEY_LOCAL_MACHINE


def set_enabled(item: dict, enable: bool) -> None:
    """Bật/tắt 1 startup item qua StartupApproved. Item HKLM cần quyền admin."""
    if not item.get("can_toggle"):
        raise ValueError(f"Mục '{item['name']}' không hỗ trợ bật/tắt")
    if item["kind"] == "registry":
        _, root_label, approved_sub, name, _ = item["key"].split("|")
        _write_approved(_registry_root(root_label), approved_sub, name, enable)
    elif item["kind"] == "folder":
        _write_approved(winreg.HKEY_CURRENT_USER, "StartupFolder",
                        item["file_name"], enable)
    else:
        raise ValueError(f"Loại '{item['kind']}' chưa hỗ trợ bật/tắt")
    db.log_startup_action(
        "enable" if enable else "disable", item["location"], item["name"],
        {"command": item.get("command", ""), "kind": item["kind"]},
    )


if __name__ == "__main__":
    import json
    import sys

    import pythoncom

    sys.stdout.reconfigure(encoding="utf-8")
    pythoncom.CoInitialize()
    try:
        res = list_items(log_cb=print)
    finally:
        pythoncom.CoUninitialize()
    print(json.dumps(res, indent=2, ensure_ascii=False))
    print(f"Tổng: {len(res)} mục")

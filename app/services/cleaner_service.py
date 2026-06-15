"""Dọn rác an toàn — thuần Python, không Qt.

Quy trình bắt buộc: scan() (chỉ đọc, tính dung lượng) → người dùng chọn mục → clean(keys).
Chỉ dọn các mục trong whitelist DEFAULT_SPECS — không bao giờ nhận đường dẫn tùy ý từ UI.
File đang bị khóa: bỏ qua + đếm, không lỗi.

Chạy độc lập để smoke test (chỉ scan, không xóa): python -m app.services.cleaner_service
"""
import ctypes
import os
from pathlib import Path

import psutil

from app.core import db, runner

# ---- Định nghĩa các mục dọn (whitelist) -------------------------------------

def default_specs() -> dict[str, dict]:
    win = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    roaming = Path(os.environ.get("APPDATA", ""))
    return {
        "user_temp": {
            "label": "Temp người dùng (%TEMP%)",
            "kind": "dir",
            "paths": [Path(os.environ.get("TEMP", ""))],
            "default_checked": True,
        },
        "windows_temp": {
            "label": "Temp hệ thống (C:\\Windows\\Temp)",
            "kind": "dir",
            "paths": [win / "Temp"],
            "default_checked": True,
            "needs_admin": True,
        },
        "recycle_bin": {
            "label": "Thùng rác (Recycle Bin)",
            "kind": "recycle",
            "default_checked": True,
        },
        "wu_cache": {
            "label": "Windows Update cache",
            "kind": "wu_cache",
            "paths": [win / "SoftwareDistribution" / "Download"],
            "default_checked": False,  # mặc định KHÔNG tick — phải dừng service wuauserv
            "needs_admin": True,
            "note": "Sẽ dừng tạm service Windows Update trong lúc dọn",
        },
        "recent": {
            "label": "Recent Files (shortcut gần đây)",
            "kind": "dir",
            "paths": [roaming / "Microsoft" / "Windows" / "Recent"],
            "default_checked": False,
            "pattern": "*.lnk",  # chỉ xóa shortcut, không đụng thư mục con hệ thống
        },
        "browser_cache": {
            "label": "Cache trình duyệt (Chrome/Edge/Firefox)",
            "kind": "dir",
            "paths": _browser_cache_dirs(local),
            "default_checked": False,
            "processes": ["chrome.exe", "msedge.exe", "firefox.exe"],
            "note": "Bỏ qua nếu trình duyệt đang mở",
        },
    }


def _browser_cache_dirs(local: Path) -> list[Path]:
    dirs: list[Path] = []
    for base, sub in [
        (local / "Google" / "Chrome" / "User Data", "Cache"),
        (local / "Microsoft" / "Edge" / "User Data", "Cache"),
    ]:
        if base.is_dir():
            for profile in base.glob("*"):
                cache = profile / sub
                if cache.is_dir():
                    dirs.append(cache)
                code_cache = profile / "Code Cache"
                if code_cache.is_dir():
                    dirs.append(code_cache)
    ff = local / "Mozilla" / "Firefox" / "Profiles"
    if ff.is_dir():
        dirs.extend(p / "cache2" for p in ff.glob("*") if (p / "cache2").is_dir())
    return dirs


# ---- Scan (chỉ đọc) ----------------------------------------------------------

def scan(specs: dict | None = None, progress_cb=None, log_cb=None) -> list[dict]:
    """Tính dung lượng từng mục. Trả [{key, label, bytes, files, available, note,
    default_checked}] — không xóa gì."""
    specs = specs if specs is not None else default_specs()
    results = []
    total = max(len(specs), 1)
    for idx, (key, spec) in enumerate(specs.items()):
        if log_cb:
            log_cb(f"Đang quét: {spec['label']}…")
        item = {
            "key": key,
            "label": spec["label"],
            "bytes": 0,
            "files": 0,
            "available": True,
            "note": spec.get("note", ""),
            "default_checked": spec.get("default_checked", False),
        }
        if spec["kind"] == "recycle":
            size, files = _recycle_bin_size()
            item["bytes"], item["files"] = size, files
        else:
            running = _running_processes(spec.get("processes", []))
            if running:
                item["available"] = False
                item["note"] = f"Đang mở: {', '.join(running)} — đóng lại rồi quét lại"
            else:
                for path in spec.get("paths", []):
                    size, files = _dir_size(path, spec.get("pattern"))
                    item["bytes"] += size
                    item["files"] += files
        results.append(item)
        if progress_cb:
            progress_cb(int((idx + 1) / total * 100))
    return results


def _dir_size(path: Path, pattern: str | None = None) -> tuple[int, int]:
    size = files = 0
    if not path or not path.is_dir():
        return 0, 0
    if pattern:
        entries = path.glob(pattern)
    else:
        entries = (Path(root) / f for root, _, fs in os.walk(path, topdown=True) for f in fs)
    for f in entries:
        try:
            if f.is_file():
                size += f.stat().st_size
                files += 1
        except OSError:
            continue
    return size, files


class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("i64Size", ctypes.c_longlong),
        ("i64NumItems", ctypes.c_longlong),
    ]


def _recycle_bin_size() -> tuple[int, int]:
    info = _SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) == 0:
        return info.i64Size, info.i64NumItems
    return 0, 0


def _running_processes(names: list[str]) -> list[str]:
    if not names:
        return []
    wanted = {n.lower() for n in names}
    found = set()
    for proc in psutil.process_iter(["name"]):
        name = (proc.info["name"] or "").lower()
        if name in wanted:
            found.add(name)
    return sorted(found)


# ---- Clean (xóa thật — chỉ những key được truyền vào) -------------------------

def clean(keys: list[str], specs: dict | None = None, progress_cb=None, log_cb=None,
          save: bool = True) -> dict:
    specs = specs if specs is not None else default_specs()
    freed = 0
    skipped = 0
    detail: dict[str, dict] = {}
    todo = [(k, specs[k]) for k in keys if k in specs]
    total = max(len(todo), 1)

    for idx, (key, spec) in enumerate(todo):
        if log_cb:
            log_cb(f"Đang dọn: {spec['label']}…")
        f = s = 0
        if spec["kind"] == "recycle":
            f = _empty_recycle_bin()
        elif spec["kind"] == "wu_cache":
            f, s = _clean_wu_cache(spec, log_cb)
        else:
            if _running_processes(spec.get("processes", [])):
                detail[key] = {"freed": 0, "skipped": 0, "note": "bỏ qua: trình duyệt đang mở"}
                continue
            for path in spec.get("paths", []):
                df, ds = _clean_dir(path, spec.get("pattern"))
                f += df
                s += ds
        freed += f
        skipped += s
        detail[key] = {"freed": f, "skipped": s}
        if progress_cb:
            progress_cb(int((idx + 1) / total * 100))

    result = {"freed_bytes": freed, "skipped_files": skipped, "detail": detail}
    if save:
        db.save_clean(freed, skipped, detail)
    return result


def _clean_dir(path: Path, pattern: str | None = None) -> tuple[int, int]:
    """Xóa nội dung path (không xóa chính path). Trả (bytes_freed, files_skipped)."""
    freed = skipped = 0
    if not path or not path.is_dir():
        return 0, 0
    if pattern:
        for f in list(path.glob(pattern)):
            freed_f, ok = _try_delete_file(f)
            freed += freed_f
            skipped += 0 if ok else 1
        return freed, skipped
    for root, dirs, files in os.walk(path, topdown=False):
        for name in files:
            freed_f, ok = _try_delete_file(Path(root) / name)
            freed += freed_f
            skipped += 0 if ok else 1
        for name in dirs:
            try:
                (Path(root) / name).rmdir()  # chỉ xóa được khi đã rỗng
            except OSError:
                pass
    return freed, skipped


def _try_delete_file(f: Path) -> tuple[int, bool]:
    try:
        size = f.stat().st_size
        f.unlink()
        return size, True
    except OSError:
        return 0, False


_SHERB_NO_UI = 0x1 | 0x2 | 0x4  # NOCONFIRMATION | NOPROGRESSUI | NOSOUND


def _empty_recycle_bin() -> int:
    size, _ = _recycle_bin_size()
    ret = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, _SHERB_NO_UI)
    # S_OK=0; 0x8000FFFF (E_UNEXPECTED) khi thùng rác đã rỗng — coi như OK
    return size if ret in (0, -2147418113) else 0


def _clean_wu_cache(spec: dict, log_cb=None) -> tuple[int, int]:
    if log_cb:
        log_cb("Dừng service Windows Update…")
    runner.run_command(["net", "stop", "wuauserv"], timeout=120)
    try:
        freed = skipped = 0
        for path in spec.get("paths", []):
            f, s = _clean_dir(path)
            freed += f
            skipped += s
        return freed, skipped
    finally:
        if log_cb:
            log_cb("Khởi động lại service Windows Update…")
        runner.run_command(["net", "start", "wuauserv"], timeout=120)


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    items = scan(log_cb=print)
    print(json.dumps(items, indent=2, ensure_ascii=False))

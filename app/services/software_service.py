"""Inventory phần mềm đã cài (registry Uninstall) + export CSV — không Qt.

Chạy độc lập để smoke test: python -m app.services.software_service
"""
import csv
import winreg
from datetime import datetime

_UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"

# (root, view_flag) — HKLM 64bit, HKLM 32bit (WOW6432Node), HKCU
_SOURCES = [
    (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
    (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
    (winreg.HKEY_CURRENT_USER, 0),
]


def _value(key, name):
    try:
        return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _fmt_install_date(raw) -> str:
    """InstallDate chuẩn là 'yyyymmdd' nhưng nhiều app để trống/format lạ — giữ nguyên nếu lạ."""
    s = str(raw or "").strip()
    if len(s) == 8 and s.isdigit():
        try:
            return datetime.strptime(s, "%Y%m%d").strftime("%d/%m/%Y")
        except ValueError:
            pass
    return s


def list_software(log_cb=None) -> list[dict]:
    """Trả list {name, version, publisher, install_date, size_bytes} đã khử trùng lặp."""
    seen: set[tuple[str, str]] = set()
    items: list[dict] = []

    for root, view in _SOURCES:
        try:
            base = winreg.OpenKey(root, _UNINSTALL, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with base:
            i = 0
            while True:
                try:
                    sub_name = winreg.EnumKey(base, i)
                except OSError:
                    break
                i += 1
                try:
                    sub = winreg.OpenKey(base, sub_name, 0, winreg.KEY_READ | view)
                except OSError:
                    continue
                with sub:
                    name = _value(sub, "DisplayName")
                    if not name or not str(name).strip():
                        continue
                    name = str(name).strip()
                    # Bỏ component hệ thống và bản vá
                    if _value(sub, "SystemComponent") == 1:
                        continue
                    if _value(sub, "ParentKeyName"):
                        continue
                    if name.startswith("KB") and name[2:9].replace(" ", "").isdigit():
                        continue
                    version = str(_value(sub, "DisplayVersion") or "")
                    dedupe = (name.lower(), version)
                    if dedupe in seen:
                        continue
                    seen.add(dedupe)
                    size_kb = _value(sub, "EstimatedSize")
                    items.append({
                        "name": name,
                        "version": version,
                        "publisher": str(_value(sub, "Publisher") or ""),
                        "install_date": _fmt_install_date(_value(sub, "InstallDate")),
                        "size_bytes": int(size_kb) * 1024 if isinstance(size_kb, int) else None,
                    })

    items.sort(key=lambda x: x["name"].lower())
    if log_cb:
        log_cb(f"Tìm thấy {len(items)} phần mềm.")
    return items


def export_csv(items: list[dict], path: str) -> None:
    """Xuất CSV — utf-8-sig (BOM) để Excel mở đúng tiếng Việt."""
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Tên phần mềm", "Phiên bản", "Nhà phát hành",
                         "Ngày cài", "Dung lượng (MB)"])
        for it in items:
            mb = f"{it['size_bytes'] / 1048576:.1f}" if it.get("size_bytes") else ""
            writer.writerow([it["name"], it["version"], it["publisher"],
                             it["install_date"], mb])


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    res = list_software(log_cb=print)
    for it in res[:10]:
        print(f"- {it['name']} {it['version']} | {it['publisher']} | {it['install_date']}")
    print(f"… tổng {len(res)} phần mềm")

"""Quét sức khỏe tổng hợp: CPU, RAM, Disk, SMART → chấm điểm 🟢🟡🔴 — không Qt.

Chạy độc lập để smoke test: python -m app.services.health_service
"""
import psutil

from app.core import db
from app.services import smart_service

GOOD, WARNING, CRITICAL, INFO = "good", "warning", "critical", "info"
_RANK = {INFO: -1, GOOD: 0, WARNING: 1, CRITICAL: 2}

DEFAULT_THRESHOLDS = {
    "cpu_warn": 85, "cpu_crit": 95,            # % CPU
    "ram_warn": 85, "ram_crit": 95,            # % RAM
    "disk_free_warn": 15, "disk_free_crit": 7, # % dung lượng trống còn lại
    "disk_temp_warn": 55, "disk_temp_crit": 65,        # °C ổ đĩa
    "nvme_used_warn": 80, "nvme_used_crit": 95,        # % tuổi thọ NVMe đã dùng
    "realloc_warn": 1, "realloc_crit": 50,             # sector hỏng đã thay (ATA)
}


def thresholds() -> dict:
    saved = db.get_setting("health_thresholds", {})
    return {**DEFAULT_THRESHOLDS, **saved}


def _grade(value, warn, crit, reverse=False) -> str:
    """reverse=True nghĩa là giá trị CÀNG THẤP càng xấu (vd: % trống)."""
    if value is None:
        return INFO
    if reverse:
        return CRITICAL if value <= crit else WARNING if value <= warn else GOOD
    return CRITICAL if value >= crit else WARNING if value >= warn else GOOD


def run_check(progress_cb=None, log_cb=None, save: bool = True) -> dict:
    th = thresholds()
    items: list[dict] = []

    def report(pct, msg):
        if progress_cb:
            progress_cb(pct)
        if log_cb:
            log_cb(msg)

    # --- CPU ---
    report(5, "Đang đo CPU (3 giây)…")
    cpu_pct = psutil.cpu_percent(interval=3)
    items.append({
        "key": "cpu", "label": "CPU",
        "status": _grade(cpu_pct, th["cpu_warn"], th["cpu_crit"]),
        "detail": f"Đang dùng {cpu_pct:.0f}% — {psutil.cpu_count(logical=False)} core / "
                  f"{psutil.cpu_count(logical=True)} thread",
        "value": cpu_pct,
    })

    # --- RAM ---
    report(25, "Kiểm tra RAM…")
    ram = psutil.virtual_memory()
    gb = 1024 ** 3
    items.append({
        "key": "ram", "label": "RAM",
        "status": _grade(ram.percent, th["ram_warn"], th["ram_crit"]),
        "detail": f"Đang dùng {ram.percent:.0f}% — {ram.used / gb:.1f}/{ram.total / gb:.1f} GB, "
                  f"trống {ram.available / gb:.1f} GB",
        "value": ram.percent,
    })

    # --- Dung lượng đĩa ---
    report(40, "Kiểm tra dung lượng ổ đĩa…")
    for part in psutil.disk_partitions():
        if "fixed" not in part.opts:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        free_pct = 100 - usage.percent
        items.append({
            "key": f"disk:{part.mountpoint}", "label": f"Ổ {part.mountpoint}",
            "status": _grade(free_pct, th["disk_free_warn"], th["disk_free_crit"], reverse=True),
            "detail": f"Trống {usage.free / gb:.1f}/{usage.total / gb:.1f} GB ({free_pct:.0f}%)",
            "value": usage.percent,
        })

    # --- SMART ---
    report(60, "Đọc SMART ổ đĩa (smartctl)…")
    smart_drives = smart_service.collect()
    for drive in smart_drives:
        name = drive.get("model") or drive.get("device", "?")
        if drive.get("error"):
            items.append({
                "key": f"smart:{drive.get('device')}", "label": f"SMART {name}",
                "status": INFO, "detail": f"Không đọc được: {drive['error']}",
            })
            continue
        status = GOOD
        notes = []
        if drive.get("passed") is False:
            status = CRITICAL
            notes.append("SMART: FAILING — backup dữ liệu ngay!")
        for field, warn_key, crit_key, label in [
            ("temp_c", "disk_temp_warn", "disk_temp_crit", "nhiệt độ"),
            ("percentage_used", "nvme_used_warn", "nvme_used_crit", "tuổi thọ đã dùng"),
            ("reallocated", "realloc_warn", "realloc_crit", "sector hỏng"),
        ]:
            value = drive.get(field)
            grade = _grade(value, th[warn_key], th[crit_key])
            if grade != INFO and _RANK[grade] > _RANK[status]:
                status = grade
            if value is not None:
                unit = "°C" if field == "temp_c" else "%" if field == "percentage_used" else ""
                notes.append(f"{label} {value}{unit}")
        if drive.get("power_on_hours") is not None:
            notes.append(f"đã chạy {drive['power_on_hours']:,} giờ")
        items.append({
            "key": f"smart:{drive.get('device')}", "label": f"SMART {name}",
            "status": status,
            "detail": ", ".join(notes) if notes else "OK",
        })

    # --- Tổng kết ---
    report(95, "Tổng hợp kết quả…")
    graded = [i["status"] for i in items if i["status"] != INFO]
    overall = max(graded, key=lambda s: _RANK[s]) if graded else INFO
    result = {"overall": overall, "items": items, "smart_raw": smart_drives}

    if save:
        db.save_health(overall, result)
    report(100, "Xong.")
    return result


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")  # console cp1252 không in được tiếng Việt
    res = run_check(log_cb=print, save=False)
    print(json.dumps(res, indent=2, ensure_ascii=False))

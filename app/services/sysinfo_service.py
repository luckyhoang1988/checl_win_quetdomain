"""Thu thập thông tin tổng quan máy — thuần Python, không Qt.

Chạy độc lập để smoke test: python -m app.services.sysinfo_service
"""
import getpass
import platform
import socket
import time

import psutil

from app.core import wmi_helper


def collect() -> dict:
    """Trả về dict thông tin máy. Gọi từ thread đã CoInitialize (Worker lo)."""
    info: dict = {
        "hostname": socket.gethostname(),
        "username": getpass.getuser(),
        "os": platform.platform(),
        "os_build": platform.version(),
        "uptime_seconds": int(time.time() - psutil.boot_time()),
        "cpu_model": platform.processor(),
        "cpu_cores": psutil.cpu_count(logical=False),
        "cpu_threads": psutil.cpu_count(logical=True),
        "ram_total": psutil.virtual_memory().total,
        "disks": [],
    }

    # WMI cho tên đẹp hơn (Caption "Windows 11 Pro", tên CPU đầy đủ) — lỗi thì giữ platform
    try:
        conn = wmi_helper.get_wmi()
        os_info = wmi_helper.first(conn, "Win32_OperatingSystem")
        if os_info:
            info["os"] = f"{os_info.Caption.strip()} (build {os_info.BuildNumber})"
        cpu = wmi_helper.first(conn, "Win32_Processor")
        if cpu:
            info["cpu_model"] = cpu.Name.strip()
    except Exception as exc:
        info["wmi_error"] = str(exc)

    for part in psutil.disk_partitions():
        if "fixed" not in part.opts:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        info["disks"].append(
            {
                "mountpoint": part.mountpoint,
                "fstype": part.fstype,
                "total": usage.total,
                "free": usage.free,
                "percent_used": usage.percent,
            }
        )
    return info


if __name__ == "__main__":
    import json

    print(json.dumps(collect(), indent=2, ensure_ascii=False))

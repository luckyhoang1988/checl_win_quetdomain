"""Helper WMI — chỉ được gọi từ thread đã CoInitialize (Worker lo việc này)."""
from typing import Any


def get_wmi():
    import wmi

    return wmi.WMI()


def first(wmi_conn, class_name: str) -> Any | None:
    """Lấy instance đầu tiên của 1 WMI class, None nếu không có/lỗi."""
    try:
        items = getattr(wmi_conn, class_name)()
        return items[0] if items else None
    except Exception:
        return None

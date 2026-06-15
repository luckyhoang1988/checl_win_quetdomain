"""Format số liệu cho UI."""

_GB = 1024 ** 3


def human_bytes(n: int | float | None) -> str:
    if n is None:
        return "?"
    if n >= _GB:
        return f"{n / _GB:.1f} GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.0f} MB"
    return f"{n / 1024:.0f} KB"


def human_uptime(seconds: int | None) -> str:
    if seconds is None:
        return "?"
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    parts = []
    if days:
        parts.append(f"{days} ngày")
    if hours:
        parts.append(f"{hours} giờ")
    parts.append(f"{minutes} phút")
    return " ".join(parts)

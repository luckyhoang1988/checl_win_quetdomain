"""Kiểm tra & xin quyền Administrator (UAC)."""
import ctypes
import sys


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(extra_args: list[str] | None = None) -> bool:
    """Mở lại chính app này với quyền admin qua UAC.

    Trả về True nếu đã mở được tiến trình mới (tiến trình hiện tại nên thoát).
    Trả về False nếu người dùng từ chối UAC hoặc lỗi.
    """
    params = []
    # Chạy từ source: python.exe main.py <args>; đóng gói PyInstaller: exe đã chứa script.
    if not getattr(sys, "frozen", False):
        params.append(f'"{sys.argv[0]}"')
    params.extend(extra_args or [])

    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, " ".join(params), None, 1
    )
    return ret > 32  # ShellExecute: >32 = thành công

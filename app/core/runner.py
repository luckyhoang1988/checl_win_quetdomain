"""Chạy lệnh hệ thống và stream output theo dòng.

Lưu ý encoding trên Windows:
- ``sfc /scannow`` xuất UTF-16LE qua pipe → dùng encoding="utf-16-le".
- Đa số lệnh console khác (DISM, chkdsk, ipconfig...) dùng OEM code page → mặc định "oem".
"""
import subprocess
from collections.abc import Callable

# Flag ẩn cửa sổ console con khi app chạy dạng GUI
_NO_WINDOW = subprocess.CREATE_NO_WINDOW


def stream_command(
    cmd: list[str],
    encoding: str = "oem",
    on_line: Callable[[str], None] | None = None,
) -> tuple[int, list[str]]:
    """Chạy lệnh, gọi on_line() từng dòng output, trả (returncode, toàn bộ dòng)."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=_NO_WINDOW,
    )
    assert proc.stdout is not None
    lines: list[str] = []

    def emit(raw: bytes):
        line = _decode(raw, encoding)
        lines.append(line)
        if on_line:
            on_line(line)

    buffer = b""
    while True:
        chunk = proc.stdout.read(4096)
        if not chunk:
            break
        buffer += chunk
        *full, buffer = buffer.split(b"\n")
        for raw in full:
            emit(raw)
    if buffer:
        emit(buffer)
    proc.wait()
    return proc.returncode, lines


def run_command(cmd: list[str], encoding: str = "oem", timeout: int = 300) -> tuple[int, str]:
    """Chạy lệnh ngắn, trả (returncode, output)."""
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=_NO_WINDOW,
        timeout=timeout,
    )
    return proc.returncode, _decode(proc.stdout or b"", encoding)


def _decode(raw: bytes, encoding: str) -> str:
    if encoding == "utf-16-le":
        # sfc đôi khi để byte lẻ sau khi split theo b"\n" (b"\n" cũng là nửa ký tự UTF-16)
        if len(raw) % 2 == 1:
            raw += b"\x00"
        return raw.decode("utf-16-le", errors="replace").strip("\r\x00\n")
    return raw.decode(encoding, errors="replace").rstrip("\r")

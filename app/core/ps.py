"""Chạy PowerShell trả JSON — dùng chung cho diagnostics/security/startup/network.

Vì sao cần riêng: output PowerShell mặc định đi qua OEM code page sẽ vỡ tiếng Việt
(tên thiết bị, message event log). Helper này ép console UTF-8 ngay trong script
rồi decode UTF-8 phía Python, sau đó tự tìm khối JSON trong output (bỏ qua warning
rác đầu/cuối nếu có).

Quy ước viết script PS:
- Luôn bọc kết quả list bằng ``@(...)`` trước ``ConvertTo-Json`` để 1 phần tử vẫn ra list.
- Mỗi section bọc ``try/catch`` trả ``$null`` — cmdlet thiếu (máy Home/Server) không
  được làm chết cả batch.
"""
import base64
import json
import os
import queue
import subprocess
import threading
import time
from typing import Any, Callable

from app.core import runner

_PREFIX = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "


def run_ps_json(script: str, timeout: int = 120) -> tuple[Any | None, str]:
    """Chạy script PowerShell, parse JSON từ output. Trả (data | None, raw_output)."""
    try:
        rc, out = runner.run_command(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PREFIX + script],
            encoding="utf-8",
            timeout=timeout,
        )
    except Exception as exc:  # timeout, không tìm thấy powershell…
        return None, str(exc)
    return _extract_json(out), out


def stream_ps_ndjson(
    script: str,
    on_obj: Callable[[dict], None],
    env_extra: dict[str, str] | None = None,
    cancel_event=None,
    timeout: int = 900,
) -> tuple[int, list[str]]:
    """Chạy script PowerShell dài, parse từng dòng JSON (NDJSON) ngay khi in ra.

    Dùng cho quét domain: mỗi máy xong là 1 dòng ``ConvertTo-Json -Compress`` →
    ``on_obj(dict)`` được gọi ngay (progress thật theo từng máy). Khác run_ps_json:
    - ``-EncodedCommand`` (base64 UTF-16LE) → script dài/ký tự đặc biệt không vỡ quoting.
    - ``env_extra`` truyền secret (mật khẩu) qua biến môi trường — KHÔNG nằm trong
      command line nên không lộ qua process list.
    - ``cancel_event`` (threading.Event) → kill process trong ≤1s khi user bấm Dừng.

    Đọc output bằng reader-thread + queue vì readline() có thể block hàng phút khi
    Invoke-Command im lặng — vòng chính vẫn phải tỉnh để check cancel/deadline.
    Trả (returncode, các dòng không phải JSON — đưa vào log). Cancel/timeout → rc -1.
    """
    full = "[Console]::OutputEncoding=[Text.Encoding]::UTF8\n$ProgressPreference='SilentlyContinue'\n" + script
    encoded = base64.b64encode(full.encode("utf-16-le")).decode("ascii")
    proc = subprocess.Popen(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
        env={**os.environ, **(env_extra or {})},
    )

    q: queue.Queue = queue.Queue()
    _EOF = object()

    stdout = proc.stdout

    def _reader():
        for raw_line in stdout or ():
            q.put(raw_line)
        q.put(_EOF)

    threading.Thread(target=_reader, daemon=True).start()

    raw_lines: list[str] = []
    deadline = time.monotonic() + timeout
    while True:
        if (cancel_event and cancel_event.is_set()) or time.monotonic() > deadline:
            proc.kill()
            proc.wait()
            return -1, raw_lines
        try:
            item = q.get(timeout=1)
        except queue.Empty:
            continue
        if item is _EOF:
            break
        line = item.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        if line.startswith("{"):
            try:
                on_obj(json.loads(line))
                continue
            except json.JSONDecodeError:
                pass
        raw_lines.append(line)
    return proc.wait(), raw_lines


def _extract_json(text: str) -> Any | None:
    """Tìm khối JSON đầu tiên ({...} hoặc [...]) trong text, parse; lỗi → None."""
    for opener, closer in [("{", "}"), ("[", "]")]:
        start = text.find(opener)
        if start == -1:
            continue
        end = text.rfind(closer)
        if end <= start:
            continue
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            continue
    return None


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    data, raw = run_ps_json("@{now=(Get-Date).ToString('s'); pid=$PID} | ConvertTo-Json -Compress")
    print("data:", data)
    print("raw:", raw)

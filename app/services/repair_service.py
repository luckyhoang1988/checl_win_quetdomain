"""Sửa lỗi Windows: sfc /scannow, DISM ScanHealth/RestoreHealth, chkdsk — không Qt.

- Tất cả đều cần quyền Administrator; thiếu quyền → trả SKIPPED, không chạy.
- chkdsk mặc định CHỈ read-only (không tham số). Chế độ /f tách riêng
  (schedule_chkdsk_fix) — UI phải confirm 2 lần trước khi gọi.
- sfc xuất UTF-16LE qua pipe (runner xử lý). Thông điệp kết quả bị bản địa hóa
  theo ngôn ngữ Windows → parse cả EN lẫn VI, không nhận ra thì trả WARNING kèm log.

Chạy độc lập (cần console admin): python -m app.services.repair_service
"""
import subprocess
from datetime import datetime

import psutil

from app.core import db, elevation, runner

PASS, WARNING, FAIL, SKIPPED = "PASS", "WARNING", "FAIL", "SKIPPED"

# (phrase chuyển thường, status, tóm tắt) — thử theo thứ tự
_SFC_RULES = [
    ("did not find any integrity violations", PASS, "Không phát hiện file hệ thống hỏng"),
    ("không tìm thấy bất kỳ vi phạm toàn vẹn nào", PASS, "Không phát hiện file hệ thống hỏng"),
    ("successfully repaired them", PASS, "Có file hỏng và đã sửa thành công"),
    ("đã sửa chữa thành công", PASS, "Có file hỏng và đã sửa thành công"),
    ("unable to fix some of them", FAIL, "Có file hỏng KHÔNG sửa được — chạy DISM RestoreHealth rồi sfc lại"),
    ("không thể sửa", FAIL, "Có file hỏng KHÔNG sửa được — chạy DISM RestoreHealth rồi sfc lại"),
    ("could not perform the requested operation", FAIL, "sfc không chạy được (thử reboot rồi chạy lại)"),
]
_DISM_RULES = [
    ("no component store corruption detected", PASS, "Kho component không bị hỏng"),
    ("không phát hiện lỗi kho thành phần", PASS, "Kho component không bị hỏng"),
    ("the component store is repairable", WARNING, "Kho component bị hỏng nhưng SỬA ĐƯỢC — nên chạy RestoreHealth"),
    ("repairable", WARNING, "Kho component bị hỏng nhưng SỬA ĐƯỢC — nên chạy RestoreHealth"),
    ("the restore operation completed successfully", PASS, "RestoreHealth hoàn tất thành công"),
    ("is not repairable", FAIL, "Kho component hỏng KHÔNG sửa online được — cần media Windows"),
]


def _parse(lines: list[str], rules) -> tuple[str, str] | None:
    text = "\n".join(lines).lower()
    for phrase, status, summary in rules:
        if phrase in text:
            return status, summary
    return None


def _log_file():
    log_dir = db.data_dir() / "logs"
    log_dir.mkdir(exist_ok=True)
    path = log_dir / f"repair_{datetime.now():%Y%m%d_%H%M%S}.log"
    return path, path.open("w", encoding="utf-8")


def fixed_drives() -> list[str]:
    return [p.mountpoint.rstrip("\\") for p in psutil.disk_partitions() if "fixed" in p.opts]


def run_repair(steps: list[str] | None = None, progress_cb=None, log_cb=None) -> dict:
    """steps: tập con của ["sfc", "dism_scan", "chkdsk"]. Mặc định chạy cả 3."""
    steps = steps or ["sfc", "dism_scan", "chkdsk"]
    results: list[dict] = []
    log_path, log_fh = _log_file()

    def emit(line: str):
        log_fh.write(line + "\n")
        if log_cb:
            log_cb(line)

    if not elevation.is_admin():
        for key in steps:
            results.append({"key": key, "label": key, "status": SKIPPED,
                            "summary": "Cần quyền Administrator"})
        emit("⚠ Không có quyền Administrator — bỏ qua toàn bộ. Mở lại app và chấp nhận UAC.")
        log_fh.close()
        return {"steps": results, "log_path": str(log_path)}

    total = len(steps) + (len(fixed_drives()) - 1 if "chkdsk" in steps else 0)
    done = 0

    def step_done():
        nonlocal done
        done += 1
        if progress_cb:
            progress_cb(int(done / max(total, 1) * 100))

    try:
        if "sfc" in steps:
            emit("===== SFC /SCANNOW =====")
            rc, lines = runner.stream_command(
                ["sfc", "/scannow"], encoding="utf-16-le", on_line=emit
            )
            parsed = _parse(lines, _SFC_RULES) or (
                WARNING, f"Không nhận diện được kết quả (exit {rc}) — xem log")
            results.append({"key": "sfc", "label": "SFC /scannow",
                            "status": parsed[0], "summary": parsed[1]})
            step_done()

        if "dism_scan" in steps:
            emit("===== DISM /Online /Cleanup-Image /ScanHealth =====")
            rc, lines = runner.stream_command(
                ["DISM", "/Online", "/Cleanup-Image", "/ScanHealth"], on_line=emit
            )
            parsed = _parse(lines, _DISM_RULES) or (
                (PASS, "Hoàn tất, không phát hiện hỏng") if rc == 0
                else (FAIL, f"DISM lỗi (exit {rc}) — xem log"))
            results.append({"key": "dism_scan", "label": "DISM ScanHealth",
                            "status": parsed[0], "summary": parsed[1]})
            step_done()

        if "chkdsk" in steps:
            for drive in fixed_drives():
                emit(f"===== CHKDSK {drive} (chỉ kiểm tra, không sửa) =====")
                rc, lines = runner.stream_command(["chkdsk", drive], on_line=emit)
                if rc == 0:
                    status, summary = PASS, "Không phát hiện lỗi file system"
                elif rc == 3:
                    status, summary = FAIL, "CÓ LỖI file system — cần chạy chkdsk /f (lên lịch reboot)"
                else:
                    status, summary = WARNING, f"exit {rc} — xem log"
                results.append({"key": f"chkdsk:{drive}", "label": f"CHKDSK {drive}",
                                "status": status, "summary": summary})
                step_done()
    finally:
        log_fh.close()

    return {"steps": results, "log_path": str(log_path)}


def run_dism_restore(progress_cb=None, log_cb=None) -> dict:
    """DISM RestoreHealth — chạy riêng khi ScanHealth báo repairable. Có thể mất 10-30 phút."""
    log_path, log_fh = _log_file()

    def emit(line: str):
        log_fh.write(line + "\n")
        if log_cb:
            log_cb(line)

    if not elevation.is_admin():
        log_fh.close()
        return {"steps": [{"key": "dism_restore", "label": "DISM RestoreHealth",
                           "status": SKIPPED, "summary": "Cần quyền Administrator"}],
                "log_path": str(log_path)}
    try:
        emit("===== DISM /Online /Cleanup-Image /RestoreHealth =====")
        rc, lines = runner.stream_command(
            ["DISM", "/Online", "/Cleanup-Image", "/RestoreHealth"], on_line=emit
        )
        parsed = _parse(lines, _DISM_RULES) or (
            (PASS, "RestoreHealth hoàn tất") if rc == 0 else (FAIL, f"Lỗi (exit {rc}) — xem log"))
    finally:
        log_fh.close()
    if progress_cb:
        progress_cb(100)
    return {"steps": [{"key": "dism_restore", "label": "DISM RestoreHealth",
                       "status": parsed[0], "summary": parsed[1]}],
            "log_path": str(log_path)}


def schedule_chkdsk_fix(drive: str) -> tuple[bool, str]:
    """chkdsk /f — ổ hệ thống sẽ hỏi lên lịch lúc reboot, tự trả lời Y.
    UI PHẢI confirm 2 lần trước khi gọi. Trả (ok, output)."""
    if not elevation.is_admin():
        return False, "Cần quyền Administrator"
    proc = subprocess.run(
        ["chkdsk", drive, "/f"],
        input=b"y\r\n",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=600,
    )
    out = proc.stdout.decode("oem", errors="replace")
    scheduled = proc.returncode == 0 or "schedule" in out.lower() or "lịch" in out.lower()
    return scheduled, out


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    res = run_repair(steps=["chkdsk"], log_cb=print)
    print(json.dumps(res["steps"], indent=2, ensure_ascii=False))

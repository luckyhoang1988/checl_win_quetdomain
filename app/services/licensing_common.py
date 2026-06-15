"""Phần dùng chung giữa kiểm tra bản quyền Windows và Office — không Qt.

Chứa: hằng số verdict, bảng trạng thái SPP, danh sách dấu vết tool crack
(thư mục/task/service/KMS host), các hàm quét dùng chung và luật phán định
Windows (decide_windows_verdict) — dùng cho cả license_service (máy local)
lẫn domain_scan_service (dữ liệu thu từ máy remote).
"""
import os
import re
from pathlib import Path

from app.core import runner

GENUINE, PIRATED, SUSPECT, UNACTIVATED = "genuine", "pirated", "suspect", "unactivated"

LICENSE_STATUS_TEXT = {
    0: "Chưa có giấy phép (Unlicensed)",
    1: "Đã kích hoạt (Licensed)",
    2: "Hạn dùng thử ban đầu (OOB Grace)",
    3: "Hết hạn KMS, đang gia hạn (OOT Grace)",
    4: "Không chính hãng (Non-Genuine Grace)",
    5: "Hết hạn — đang nhắc kích hoạt (Notification)",
    6: "Gia hạn mở rộng (Extended Grace)",
}

# Dấu vết tool crack phổ biến (KMSpico, AutoKMS, KMSAuto, vlmcsd…)
CRACK_DIRS = [
    r"C:\Windows\AutoKMS",
    r"C:\Windows\KMS",
    r"%ProgramFiles%\KMSpico",
    r"%ProgramFiles(x86)%\KMSpico",
    r"%ProgramData%\KMSAuto",
    r"%ProgramFiles%\KMS_VL_ALL",
]
CRACK_TASK_KEYWORDS = ["autokms", "autopico", "kmspico", "kms_vl", "kmsauto", "activator"]
CRACK_SERVICE_KEYWORDS = ["kmspico", "kmseldi", "kmsemulator", "vlmcsd", "autokms"]
# KMS server crack công khai hay gặp ở VN
CRACK_KMS_HOSTS = [
    "msguides.com", "kms.digiboy.ir", "kms.loli.beer", "kms.03k.org",
    "kms.chinancce.com", "kms.lotro.cc", "s8.uk.to", "kms.cangshui.net",
    "kms.library.hk", "kms.moeclub.org",
]


# ApplicationID cố định của Windows trong SoftwareLicensingProduct
WINDOWS_APP_ID = "55c92734-d682-4d71-983e-d6ec3f16059f"

# Kênh OEM/Retail = mua lẻ hoặc theo máy → hợp lệ nếu Licensed
LEGIT_CHANNELS = ("RETAIL", "OEM_DM", "OEM_SLP", "OEM_COA", "OEM_NONSLP")


def mask_key(key: str) -> str:
    """Che key đầy đủ, chỉ giữ 5 ký tự cuối — không bao giờ trả key trọn vẹn."""
    return "…-" + key.rsplit("-", 1)[-1] if key else ""


def parse_channel(description: str) -> str:
    """Description dạng 'Windows(R) Operating System, VOLUME_KMSCLIENT channel'."""
    m = re.search(r"([A-Z0-9_:]+)\s+channel", description or "", re.IGNORECASE)
    return m.group(1).upper() if m else "?"


def decide_windows_verdict(info: dict, traces: list[dict]) -> tuple[str, list[str]]:
    """Phán định verdict Windows + danh sách lý do (PFVN không có KMS/Volume License).

    info: dict thuần với license_status (int|None), channel, kms_host — chấp nhận cả
    dữ liệu thu từ máy remote (license_status_text/bios_oem_key_present có thể thiếu).
    """
    reasons: list[str] = []
    status, channel = info["license_status"], info["channel"]

    if channel == "VOLUME_KMSCLIENT":
        reasons.append("Kích hoạt kiểu KMS volume — PFVN không có KMS server nội bộ")
    if info["kms_host"]:
        reasons.append(f"Có cấu hình KMS server: {info['kms_host']}")
    if status == 4:
        reasons.append("Windows tự báo Non-Genuine (không chính hãng)")
    for t in traces:
        reasons.append(f"Dấu vết tool crack ({t['kind']}): {t['detail']}")
    if reasons:
        return PIRATED, reasons

    if channel == "VOLUME_MAK":
        return SUSPECT, ["Key MAK volume — công ty không mua Volume License, cần xác minh nguồn key"]
    if status in (2, 3, 6):
        return SUSPECT, [f"Đang trong thời gian gia hạn: {info.get('license_status_text', '?')}"]

    if status in (0, 5) or status is None:
        return UNACTIVATED, ["Windows chưa kích hoạt (không có dấu vết crack)"]

    if status == 1 and channel in LEGIT_CHANNELS:
        r = [f"Đã kích hoạt, kênh {channel} hợp lệ, không có dấu vết crack"]
        if info.get("bios_oem_key_present"):
            r.append("Máy có key OEM gốc trong BIOS/UEFI")
        return GENUINE, r

    return SUSPECT, [f"Đã kích hoạt nhưng kênh '{channel}' không xác định — cần xem thủ công"]


def verdict_label(verdict: str, channel: str) -> str:
    """Nhãn hiển thị verdict Windows, kèm kênh nếu xác định được."""
    base = {
        GENUINE: "🟢 Bản quyền",
        PIRATED: "🔴 Key lậu / crack",
        SUSPECT: "🟡 Nghi vấn",
        UNACTIVATED: "🟡 Chưa kích hoạt",
    }[verdict]
    return f"{base} ({channel})" if channel and channel != "?" else base


def scan_machine_traces(conn, log_cb=None) -> list[dict]:
    """Quét dấu vết tool crack mức MÁY: thư mục, scheduled task, service KMS emulator.

    Dùng chung cho cả Windows lẫn Office (các tool này kích hoạt cả hai).
    conn: kết nối WMI sẵn có (gọi từ thread đã CoInitialize).
    """
    traces: list[dict] = []

    for raw in CRACK_DIRS:
        path = Path(os.path.expandvars(raw))
        if "%" not in str(path) and path.exists():
            traces.append({"kind": "folder", "detail": str(path)})

    try:
        rc, out = runner.run_command(["schtasks", "/query", "/fo", "csv"], timeout=60)
        if rc == 0:
            for line in out.splitlines():
                low = line.lower()
                if any(k in low for k in CRACK_TASK_KEYWORDS):
                    name = line.split('","')[0].strip('"')
                    traces.append({"kind": "task", "detail": name})
    except Exception as exc:
        if log_cb:
            log_cb(f"Không đọc được scheduled tasks: {exc}")

    try:
        for s in conn.Win32_Service():
            text = f"{s.Name or ''} {s.DisplayName or ''} {s.PathName or ''}".lower()
            if any(k in text for k in CRACK_SERVICE_KEYWORDS):
                traces.append({"kind": "service", "detail": f"{s.Name} ({s.PathName})"})
    except Exception as exc:
        if log_cb:
            log_cb(f"Không đọc được danh sách service: {exc}")

    return traces


def classify_kms_host(host: str | None) -> dict | None:
    """Phán định KMS host: trỏ localhost (KMS emulator) hoặc server crack công khai.

    Trả trace dict {"kind": "kms_host", "detail": ...} nếu đáng ngờ, None nếu sạch/rỗng.
    """
    host = (host or "").lower()
    if not host:
        return None
    if host.startswith("127.") or host in ("localhost", "::1"):
        return {"kind": "kms_host", "detail": f"KMS trỏ về chính máy ({host})"}
    if any(crack in host for crack in CRACK_KMS_HOSTS):
        return {"kind": "kms_host", "detail": f"KMS server crack công khai ({host})"}
    return None

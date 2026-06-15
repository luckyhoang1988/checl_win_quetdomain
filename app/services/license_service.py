"""Kiểm tra bản quyền Windows: key thuộc kênh nào, kích hoạt thật hay crack — không Qt.

Nguồn dữ liệu: WMI SoftwareLicensingProduct/SoftwareLicensingService (không cần admin)
+ quét dấu vết tool crack (thư mục, scheduled task, service KMS emulator).

Bối cảnh PFVN: công ty KHÔNG có KMS/Volume License nội bộ → mọi kích hoạt kênh
VOLUME_KMSCLIENT đều bị coi là nghi crack.

Giới hạn: máy crack bằng HWID (digital license giả) không phân biệt được với Digital
License thật bằng dữ liệu cục bộ — chỉ phát hiện được nếu còn dấu vết tool.

Chạy độc lập để smoke test: python -m app.services.license_service
"""
import json
import os

from app.core import db, runner, wmi_helper
from app.services.licensing_common import (
    LICENSE_STATUS_TEXT,
    WINDOWS_APP_ID as _WINDOWS_APP_ID,
    classify_kms_host,
    decide_windows_verdict as _decide,
    mask_key as _mask_key,
    parse_channel as _parse_channel,
    scan_machine_traces,
    verdict_label as _verdict_label,
)


def _collect_wmi(conn=None) -> dict:
    """Đọc thông tin licensing từ WMI. Gọi từ thread đã CoInitialize (Worker lo).

    conn: tái dùng kết nối WMI sẵn có (mỗi kết nối tốn vài trăm ms); None = tự mở.
    """
    conn = conn or wmi_helper.get_wmi()
    info: dict = {
        "edition": None, "license_status": None, "license_status_text": "?",
        "channel": "?", "partial_key": None, "kms_host": None,
        "grace_minutes": 0, "bios_oem_key_present": False, "bios_oem_key_masked": "",
        "bios_oem_key_description": "",
    }

    rows = conn.query(
        "SELECT Name, Description, LicenseStatus, PartialProductKey,"
        " KeyManagementServiceMachine, DiscoveredKeyManagementServiceMachineName,"
        " GracePeriodRemaining"
        f" FROM SoftwareLicensingProduct WHERE ApplicationID = '{_WINDOWS_APP_ID}'"
        " AND PartialProductKey IS NOT NULL"
    )
    if rows:
        # Nếu có nhiều bản ghi (hiếm), ưu tiên bản đang Licensed
        p = next((r for r in rows if r.LicenseStatus == 1), rows[0])
        info["edition"] = p.Name
        info["license_status"] = int(p.LicenseStatus)
        info["license_status_text"] = LICENSE_STATUS_TEXT.get(
            info["license_status"], f"Không rõ ({p.LicenseStatus})"
        )
        info["channel"] = _parse_channel(p.Description)
        info["partial_key"] = p.PartialProductKey
        info["grace_minutes"] = int(p.GracePeriodRemaining or 0)
        info["kms_host"] = (
            getattr(p, "KeyManagementServiceMachine", None)
            or getattr(p, "DiscoveredKeyManagementServiceMachineName", None)
            or None
        )

    svc = wmi_helper.first(conn, "SoftwareLicensingService")
    if svc:
        oem_key = getattr(svc, "OA3xOriginalProductKey", None)
        if oem_key:
            info["bios_oem_key_present"] = True
            info["bios_oem_key_masked"] = _mask_key(oem_key)
            info["bios_oem_key_description"] = (
                getattr(svc, "OA3xOriginalProductKeyDescription", "") or ""
            )
        # slmgr /skms ghi KMS host ở mức service — cũng là dấu hiệu
        if not info["kms_host"]:
            info["kms_host"] = getattr(svc, "KeyManagementServiceMachine", None) or None
    return info


def _scan_traces(wmi_info: dict, conn=None, log_cb=None, machine_traces=None) -> list[dict]:
    """Tìm dấu vết tool crack: thư mục, scheduled task, service, KMS host đáng ngờ.

    machine_traces: kết quả scan_machine_traces() sẵn có (check_all quét 1 lần dùng
    chung cho cả Windows + Office); None = tự quét.
    """
    if machine_traces is None:
        conn = conn or wmi_helper.get_wmi()
        machine_traces = scan_machine_traces(conn, log_cb=log_cb)
    traces = list(machine_traces)

    kms_trace = classify_kms_host(wmi_info.get("kms_host"))
    if kms_trace:
        traces.append(kms_trace)
    return traces


_EDITION_WORDS = ["Enterprise", "Education", "Professional", "Home", "Pro", "Core"]


def _edition_word(text: str) -> str | None:
    """Rút từ khoá edition (Professional/Home/Enterprise…) để so khớp BIOS vs đang cài."""
    for w in _EDITION_WORDS:
        if w.lower() in (text or "").lower():
            return "Professional" if w == "Pro" else ("Home" if w == "Core" else w)
    return None


def _oem_key_assessment(info: dict) -> dict:
    """Đánh giá 'key đi theo máy' (OEM nhúng BIOS/UEFI): có hay không, dùng được không.

    status: none (không có) | in_use (đang dùng chính key này) | usable (có, dùng được để
    kích hoạt) | mismatch (có nhưng khác edition đang cài).
    """
    if not info["bios_oem_key_present"]:
        return {"status": "none",
                "message": "Máy KHÔNG có key OEM đi theo máy trong BIOS/UEFI "
                           "(thường gặp ở máy tự ráp hoặc mua Windows lẻ).",
                "recommend": None}

    masked = info["bios_oem_key_masked"]
    desc = info["bios_oem_key_description"] or "OEM"
    bios_ed = _edition_word(desc)
    cur_ed = _edition_word(info.get("edition") or "")
    base = f"Máy CÓ key OEM đi theo máy ({desc}, {masked})."

    # Đang chạy đúng kênh OEM và đã Licensed → đang dùng chính key này
    if info["channel"].startswith("OEM") and info["license_status"] == 1:
        return {"status": "in_use",
                "message": base + " Windows đang kích hoạt bằng chính key này.",
                "recommend": None}

    # Có key OEM nhưng đang chạy bằng kênh khác (MAK/KMS/Retail) hoặc chưa kích hoạt
    if bios_ed and cur_ed and bios_ed != cur_ed:
        return {"status": "mismatch",
                "message": base + f" Nhưng key này dành cho Windows {bios_ed}, máy đang cài "
                                  f"{cur_ed} — không kích hoạt trực tiếp được (phải cài đúng edition).",
                "recommend": None}

    return {"status": "usable",
            "message": base + " Có thể dùng key này để kích hoạt lại thành bản quyền hợp lệ.",
            "recommend": "Mở CMD/PowerShell quyền Administrator chạy: slmgr /ipk <KEY-OEM> "
                         "rồi slmgr /ato (key đọc bằng: (Get-CimInstance SoftwareLicensingService)"
                         ".OA3xOriginalProductKey). Edition phải khớp với bản đang cài."}


def check(progress_cb=None, log_cb=None, machine_traces=None) -> dict:
    """Kiểm tra đầy đủ: WMI licensing + key OEM BIOS + quét dấu vết crack.

    Trả về dict: verdict, edition, license_status(_text), channel, partial_key,
    bios_oem_key_*, kms_host, grace_minutes, traces[], reasons[], label.
    Không chứa key đầy đủ ở bất kỳ trường nào.
    machine_traces: kết quả scan_machine_traces() sẵn có (check_all truyền vào); None = tự quét.
    """
    def report(pct, msg):
        if progress_cb:
            progress_cb(pct)
        if log_cb:
            log_cb(msg)

    report(10, "Đọc thông tin giấy phép Windows (WMI)…")
    conn = wmi_helper.get_wmi()  # tái dùng 1 kết nối cho cả lần check
    info = _collect_wmi(conn)

    report(45, "Quét dấu vết tool crack (thư mục, task, service)…")
    traces = _scan_traces(info, conn=conn, log_cb=log_cb, machine_traces=machine_traces)

    report(85, "Phân tích kết quả…")
    verdict, reasons = _decide(info, traces)

    result = {
        **info,
        "verdict": verdict,
        "label": _verdict_label(verdict, info["channel"]),
        "traces": traces,
        "reasons": reasons,
        "oem_key": _oem_key_assessment(info),
    }
    try:
        db.save_license(verdict, result)
    except Exception as exc:
        if log_cb:
            log_cb(f"Không lưu được lịch sử: {exc}")
    report(100, "Xong.")
    return result


def _slmgr_path() -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "slmgr.vbs")


def has_bios_key() -> dict:
    """Quét nhanh xem máy có key OEM đi theo máy trong BIOS/UEFI không.

    Trả về assessment giống trường 'oem_key' của check(): status/message/recommend.
    """
    return _oem_key_assessment(_collect_wmi())


def activate_with_bios_key(progress_cb=None, log_cb=None) -> dict:
    """Cài key OEM gốc trong BIOS rồi kích hoạt Windows (slmgr /ipk + /ato).

    CẦN QUYỀN ADMIN. Dùng cscript //nologo để slmgr in ra console thay vì bật popup
    (wscript mặc định). Không log key đầy đủ — output slmgr chỉ hiện 5 ký tự cuối.
    Trả về: {"success", "output", "license_status_text", "channel"}.
    """
    def report(pct, msg):
        if progress_cb:
            progress_cb(pct)
        if log_cb:
            log_cb(msg)

    report(5, "Đọc key OEM trong BIOS…")
    conn = wmi_helper.get_wmi()  # dùng lại cho cả lần đọc key lẫn kiểm tra lại sau kích hoạt
    svc = wmi_helper.first(conn, "SoftwareLicensingService")
    key = getattr(svc, "OA3xOriginalProductKey", None) if svc else None
    if not key:
        return {"success": False,
                "output": "Máy KHÔNG có key OEM trong BIOS/UEFI để kích hoạt.",
                "license_status_text": "?", "channel": "?"}

    slmgr = _slmgr_path()
    report(20, "Cài key OEM gốc (slmgr /ipk)…")
    _, out1 = runner.run_command(["cscript", "//nologo", slmgr, "/ipk", key], timeout=120)
    report(55, "Kích hoạt với máy chủ Microsoft (slmgr /ato)…")
    _, out2 = runner.run_command(["cscript", "//nologo", slmgr, "/ato"], timeout=180)

    report(90, "Kiểm tra lại trạng thái kích hoạt…")
    info = _collect_wmi(conn)  # nguồn sự thật: hỏi lại WMI thay vì đoán theo text slmgr
    success = info["license_status"] == 1 and info["channel"].startswith("OEM")
    report(100, "Xong.")
    return {
        "success": success,
        "output": "\n".join(s.strip() for s in (out1, out2) if s.strip()),
        "license_status_text": info["license_status_text"],
        "channel": info["channel"],
    }


def quick_verdict() -> dict:
    """Bản rút gọn cho card Dashboard: chỉ WMI, bỏ quét dấu vết (nhanh <1s)."""
    info = _collect_wmi()
    verdict, reasons = _decide(info, traces=[])
    return {
        "verdict": verdict,
        "label": _verdict_label(verdict, info["channel"]),
        "edition": info["edition"],
        "reasons": reasons,
    }


def check_all(progress_cb=None, log_cb=None) -> dict:
    """Một lượt cả Windows (progress 0-50%) lẫn Office (50-100%).

    Quét dấu vết mức máy (schtasks/service — chậm vài giây) đúng 1 lần rồi dùng chung.
    Mỗi service vẫn tự lưu lịch sử riêng. Trả {"windows": ..., "office": ...}.
    """
    from app.services import office_service

    if log_cb:
        log_cb("Quét dấu vết tool crack mức máy (task, service)…")
    machine_traces = scan_machine_traces(wmi_helper.get_wmi(), log_cb=log_cb)

    win = check(
        progress_cb=(lambda p: progress_cb(p // 2)) if progress_cb else None,
        log_cb=log_cb, machine_traces=machine_traces,
    )
    office = office_service.check(
        progress_cb=(lambda p: progress_cb(50 + p // 2)) if progress_cb else None,
        log_cb=log_cb, machine_traces=machine_traces,
    )
    return {"windows": win, "office": office}


def quick_verdict_all() -> dict:
    """Cho card Dashboard: verdict Windows + Office trên 1 dòng."""
    from app.services import office_service

    w = quick_verdict()
    o = office_service.quick_verdict()
    # 1 dòng duy nhất — QLabel nhiều dòng trong QFormLayout của Dashboard bị Qt cắt chữ
    return {
        "windows": w, "office": o,
        "label": f"Win {w['label']}  |  Office {o['label']}",
    }


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    res = check(log_cb=print)
    print(json.dumps(res, indent=2, ensure_ascii=False))

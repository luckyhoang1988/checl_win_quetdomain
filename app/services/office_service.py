"""Kiểm tra bản quyền Microsoft Office: kênh key, kích hoạt thật hay crack — không Qt.

Nguồn dữ liệu: registry Click-to-Run + WMI SoftwareLicensingProduct (Office 2013+ đăng ký
license vào SPP của Windows, ApplicationID riêng) + quét dấu vết Ohook/KMS — không cần admin.
KHÔNG dùng ospp.vbs: nó chỉ là wrapper VBScript quanh đúng class WMI này, chậm 3-10 lần.

Bối cảnh PFVN: kênh Office đa dạng (retail lẻ, M365, volume…) không có chuẩn công ty →
luật phán định THẬN TRỌNG, khác Windows: VOLUME không tự động = lậu; chỉ kết luận PIRATED
khi có bằng chứng rõ (Ohook, KMS localhost/server crack, SPP tự báo Non-Genuine).

M365 (vNext) không đăng ký key vào SPP — nhận diện qua thư mục license
%LOCALAPPDATA%\\Microsoft\\Office\\Licenses; license theo tài khoản nên chỉ xác minh
được subscription qua admin portal.

Chạy độc lập để smoke test: python -m app.services.office_service
"""
import glob
import json
import os
import re
import winreg
from pathlib import Path

from app.core import db, wmi_helper
from app.services.licensing_common import (
    GENUINE,
    LICENSE_STATUS_TEXT,
    PIRATED,
    SUSPECT,
    UNACTIVATED,
    classify_kms_host,
    scan_machine_traces,
)

# ApplicationID cố định của Office trong SoftwareLicensingProduct
# (public — domain_scan_service dùng để sinh script quét remote)
OFFICE_APP_ID = "0ff1ce15-a989-479d-af46-f275c6370663"
_OFFICE_APP_ID = OFFICE_APP_ID

NOT_INSTALLED = "not_installed"  # verdict riêng Office: máy không cài

VERDICT_RANK = {PIRATED: 3, SUSPECT: 2, UNACTIVATED: 1, GENUINE: 0}
_VERDICT_RANK = VERDICT_RANK

_C2R_CONFIG_KEY = r"SOFTWARE\Microsoft\Office\ClickToRun\Configuration"

# Ohook (MAS) đặt sppc*.dll giả cạnh Office để hook SPP — sppc.dll thật CHỈ ở System32
# (~500KB, ký Microsoft). Danh sách dir cố định, không quét recursive (chậm).
OHOOK_SUBDIRS = [
    r"Microsoft Office\root",
    r"Microsoft Office\root\vfs\System",
    r"Microsoft Office\root\vfs\System32",
    r"Microsoft Office\root\vfs\SystemX86",
    r"Microsoft Office\Office16",
    r"Microsoft Office\Office15",
    r"Microsoft Office\Office14",
]

_MSI_OFFICE_RE = re.compile(r"^Microsoft (Office|Visio|Project|365)", re.IGNORECASE)


def _program_files_bases() -> list[Path]:
    bases = []
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        v = os.environ.get(env)
        if v:
            bases.append(Path(v))
    return bases


def _detect_installs() -> list[dict]:
    """Phát hiện Office cài trên máy: ưu tiên C2R (Office 2016+/M365), fallback MSI cũ."""
    installs: list[dict] = []
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, _C2R_CONFIG_KEY, 0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as k:
            def val(name):
                try:
                    return winreg.QueryValueEx(k, name)[0]
                except OSError:
                    return ""
            ids = val("ProductReleaseIds")
            if ids:
                installs.append({
                    "kind": "C2R",
                    "name": "Microsoft Office (Click-to-Run)",
                    "products": [p for p in ids.split(",") if p],
                    "version": val("VersionToReport") or val("ClientVersionToReport"),
                    "platform": val("Platform"),
                })
    except OSError:
        pass

    if installs:
        return installs

    # Không có C2R → tra MSI (Office 2013/2016 volume cũ) qua registry Uninstall
    from app.services import software_service

    seen = set()
    for item in software_service.list_software():
        name = item["name"]
        if _MSI_OFFICE_RE.match(name) and name.lower() not in seen:
            seen.add(name.lower())
            installs.append({
                "kind": "MSI",
                "name": name,
                "products": [],
                "version": item["version"],
                "platform": "",
            })
    # Folder Office cổ điển (đề phòng entry uninstall bị thiếu)
    if not installs:
        for base in _program_files_bases():
            for sub in ("Office16", "Office15", "Office14"):
                d = base / "Microsoft Office" / sub
                if (d / "WINWORD.EXE").exists() or (d / "EXCEL.EXE").exists():
                    installs.append({
                        "kind": "MSI", "name": f"Microsoft Office ({sub})",
                        "products": [], "version": "", "platform": "",
                    })
                    break
    return installs


def _collect_spp(conn) -> list[dict]:
    """Đọc các key Office đăng ký trong SPP. Mỗi row = 1 product (ProPlus/Visio/Project…)."""
    rows = conn.query(
        "SELECT Name, Description, LicenseFamily, LicenseStatus, ProductKeyChannel,"
        " PartialProductKey, KeyManagementServiceMachine,"
        " DiscoveredKeyManagementServiceMachineName, GracePeriodRemaining"
        f" FROM SoftwareLicensingProduct WHERE ApplicationID = '{_OFFICE_APP_ID}'"
        " AND PartialProductKey IS NOT NULL"
    )
    products = []
    for r in rows:
        status = int(r.LicenseStatus)
        # Office có thuộc tính ProductKeyChannel (vd 'Volume:MAK', 'Retail') — tin cậy hơn
        # parse Description (regex kiểu Windows không match 'RETAIL(MAK) channel')
        channel = getattr(r, "ProductKeyChannel", None) or ""
        if not channel:
            m = re.search(r"([A-Za-z0-9_:()]+)\s+channel", r.Description or "")
            channel = m.group(1) if m else "?"
        products.append({
            "name": r.Name,
            "family": getattr(r, "LicenseFamily", "") or "",
            "status": status,
            "status_text": LICENSE_STATUS_TEXT.get(status, f"Không rõ ({status})"),
            "channel": channel,
            "partial_key": r.PartialProductKey,
            "kms_host": (
                getattr(r, "KeyManagementServiceMachine", None)
                or getattr(r, "DiscoveredKeyManagementServiceMachineName", None)
                or None
            ),
            "grace_minutes": int(r.GracePeriodRemaining or 0),
        })
    return products


def _scan_office_traces() -> list[dict]:
    """Quét Ohook: file sppc*.dll trong cây Office (không bao giờ có ở Office hợp lệ)."""
    traces = []
    for base in _program_files_bases():
        for sub in OHOOK_SUBDIRS:
            d = base / sub
            if not d.is_dir():
                continue
            for f in glob.glob(str(d / "sppc*.dll")):
                size = os.path.getsize(f)
                traces.append({
                    "kind": "ohook",
                    "detail": f"{f} ({size} bytes — sppc*.dll không bao giờ nằm trong "
                              "thư mục Office hợp lệ)",
                })
    return traces


def _detect_vnext() -> dict:
    """Nhận diện license M365/vNext (theo tài khoản, không qua SPP)."""
    lic_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Office" / "Licenses"
    n_files = sum(1 for p in lic_dir.rglob("*") if p.is_file()) if lic_dir.is_dir() else 0
    detail = (
        f"Thư mục license vNext có {n_files} file ({lic_dir})" if n_files
        else "Không có thư mục license vNext"
    )
    return {"present": n_files > 0, "license_files": n_files, "detail": detail}


def decide_office_product(p: dict) -> tuple[str, list[str]]:
    """Verdict cho 1 key Office (luật thận trọng — VOLUME không tự động = lậu)."""
    status, channel = p["status"], p["channel"]

    kms_trace = classify_kms_host(p["kms_host"])
    if kms_trace:
        return PIRATED, [kms_trace["detail"]]
    if status == 4:
        return PIRATED, ["SPP tự báo Non-Genuine (không chính hãng)"]

    name_family = f"{p['family']} {p['name']}".lower()
    if status == 1 and "grace" in name_family:
        return SUSPECT, ["Key Grace placeholder hiển thị 'Đã kích hoạt' — dấu hiệu Ohook"]
    if channel == "Volume:GVLK" and status == 1:
        return SUSPECT, [f"KMS client kích hoạt nhưng không xác minh được KMS server"
                         f"{' (' + p['kms_host'] + ')' if p['kms_host'] else ''} — IT kiểm tra nguồn"]
    if status in (2, 3, 6):
        return SUSPECT, [f"Đang trong thời gian gia hạn: {p['status_text']}"]
    if status == 1:
        return GENUINE, [f"Đã kích hoạt, kênh {channel}"]
    return UNACTIVATED, [f"Chưa kích hoạt: {p['status_text']}"]


_decide_product = decide_office_product


def office_verdict_label(verdict: str) -> str:
    return {
        GENUINE: "🟢 Bản quyền",
        PIRATED: "🔴 Key lậu / crack",
        SUSPECT: "🟡 Nghi vấn",
        UNACTIVATED: "🟡 Chưa kích hoạt",
        NOT_INSTALLED: "⚪ Không cài Office",
    }[verdict]


_verdict_label = office_verdict_label


def decide_office_overall(installs, spp_products, traces, vnext) -> tuple[str, list[str]]:
    """Verdict tổng cho cả máy: bằng chứng crack thắng tất; còn lại lấy worst per-product."""
    if not installs and not spp_products:
        return NOT_INSTALLED, ["Máy không cài Microsoft Office"]

    reasons: list[str] = []
    has_ohook = any(t["kind"] == "ohook" for t in traces)
    if has_ohook:
        reasons.append("Ohook giả mạo SPP — mọi trạng thái 'Đã kích hoạt' bên dưới không đáng tin")
    for t in traces:
        reasons.append(f"Dấu vết tool crack ({t['kind']}): {t['detail']}")
    if any(p["verdict"] == PIRATED for p in spp_products):
        reasons.extend(r for p in spp_products if p["verdict"] == PIRATED for r in p["reasons"])
    if reasons:
        return PIRATED, reasons

    if not spp_products:
        if vnext["present"]:
            return GENUINE, ["License M365 theo tài khoản (vNext) — xác minh subscription "
                             "qua admin portal nếu cần"]
        return UNACTIVATED, ["Office đã cài nhưng không có key nào trong hệ thống licensing"]

    worst = max(spp_products, key=lambda p: _VERDICT_RANK[p["verdict"]])
    if _VERDICT_RANK[worst["verdict"]] == 0:
        return GENUINE, ["Tất cả key Office đã kích hoạt, không có dấu vết crack"]
    reasons = [f"{p['name']}: {r}" for p in spp_products
               if p["verdict"] == worst["verdict"] for r in p["reasons"]]
    return worst["verdict"], reasons


_decide_overall = decide_office_overall


def check(progress_cb=None, log_cb=None, machine_traces=None) -> dict:
    """Kiểm tra đầy đủ Office: cài đặt + key SPP + dấu vết Ohook/KMS + vNext.

    Trả về dict: installed, installs[], spp_products[] (kèm verdict/reasons từng key),
    vnext{}, traces[], verdict, label, reasons[]. Key luôn che dạng '…-XXXXX'.
    machine_traces: kết quả scan_machine_traces() sẵn có (check_all truyền vào); None = tự quét.
    """
    def report(pct, msg):
        if progress_cb:
            progress_cb(pct)
        if log_cb:
            log_cb(msg)

    report(10, "Phát hiện Office cài trên máy…")
    installs = _detect_installs()

    report(30, "Đọc key Office trong hệ thống licensing (WMI)…")
    conn = wmi_helper.get_wmi()
    spp_products = _collect_spp(conn)
    for p in spp_products:
        p["verdict"], p["reasons"] = _decide_product(p)
        p["partial_key"] = f"…-{p['partial_key']}" if p["partial_key"] else ""

    report(60, "Quét dấu vết crack Office (Ohook, KMS)…")
    traces = _scan_office_traces()
    if machine_traces is None:
        machine_traces = scan_machine_traces(conn, log_cb=log_cb)
    traces += machine_traces

    report(85, "Kiểm tra license M365 (vNext) và phân tích…")
    vnext = _detect_vnext()
    verdict, reasons = _decide_overall(installs, spp_products, traces, vnext)

    result = {
        "installed": bool(installs or spp_products),
        "installs": installs,
        "spp_products": spp_products,
        "vnext": vnext,
        "traces": traces,
        "verdict": verdict,
        "label": _verdict_label(verdict),
        "reasons": reasons,
    }
    try:
        db.save_office(verdict, result)
    except Exception as exc:
        if log_cb:
            log_cb(f"Không lưu được lịch sử: {exc}")
    report(100, "Xong.")
    return result


def quick_verdict() -> dict:
    """Bản rút gọn cho card Dashboard: detect cài + WMI + glob Ohook (rẻ, <100ms);
    bỏ quét schtasks/service (chậm vài giây)."""
    installs = _detect_installs()
    spp_products = _collect_spp(wmi_helper.get_wmi())
    for p in spp_products:
        p["verdict"], p["reasons"] = _decide_product(p)
    traces = _scan_office_traces()
    verdict, reasons = _decide_overall(installs, spp_products, traces, _detect_vnext())
    return {"verdict": verdict, "label": _verdict_label(verdict), "reasons": reasons}


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    res = check(log_cb=print)
    print(json.dumps(res, indent=2, ensure_ascii=False))

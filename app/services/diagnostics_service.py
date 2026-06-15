"""Chẩn đoán sâu: Event Log (7 ngày) + BSOD/minidump + driver/thiết bị lỗi — không Qt.

Event Log đọc qua PowerShell Get-WinEvent (render sẵn Message, không phụ thuộc
ngôn ngữ OS như win32evtlog). Driver lỗi đọc qua WMI Win32_PnPEntity.

Chạy độc lập để smoke test: python -m app.services.diagnostics_service
"""
import re
from datetime import datetime, timedelta
from pathlib import Path

import psutil

from app.core import db, ps

GOOD, WARNING, CRITICAL, INFO = "good", "warning", "critical", "info"
_RANK = {INFO: -1, GOOD: 0, WARNING: 1, CRITICAL: 2}

DAYS_BACK = 7

# Provider tính là lỗi tầng đĩa/storage (so sánh lowercase, prefix-match cho iaStor*)
_DISK_PROVIDERS = ("disk", "ntfs", "storahci", "stornvme", "iastor", "volmgr", "partmgr")
_DISK_IDS = {7, 51, 55, 98, 129, 153}

_SCM_IDS = {7000, 7001, 7031, 7034}          # Service Control Manager: service lỗi/crash
_SHUTDOWN_IDS = {6008, 41}                    # shutdown bất thường / Kernel-Power 41

# Mã bugcheck BSOD phổ biến → gợi ý tiếng Việt
_BUGCHECK_HINTS = {
    "0x00000124": "lỗi phần cứng (WHEA) — CPU/RAM/nguồn",
    "0x0000007e": "driver hoặc phần cứng lỗi",
    "0x00000050": "RAM hoặc driver lỗi (PAGE_FAULT)",
    "0x0000003b": "driver lỗi (SYSTEM_SERVICE_EXCEPTION)",
    "0x0000001e": "driver lỗi (KMODE_EXCEPTION)",
    "0x0000009f": "driver power lỗi (DRIVER_POWER_STATE)",
    "0x00000133": "driver treo DPC (DPC_WATCHDOG)",
    "0x000000ef": "process hệ thống chết (CRITICAL_PROCESS_DIED)",
    "0x0000007a": "lỗi đọc pagefile — nghi ổ đĩa (KERNEL_DATA_INPAGE)",
}

# ConfigManagerErrorCode → mô tả tiếng Việt (Device Manager)
_PNP_ERRORS = {
    1: "thiết bị chưa cấu hình đúng",
    3: "driver hỏng hoặc thiếu bộ nhớ",
    10: "thiết bị không khởi động được (Code 10)",
    12: "thiếu tài nguyên hệ thống",
    14: "cần khởi động lại máy",
    18: "cần cài lại driver",
    19: "thông tin registry của thiết bị hỏng",
    24: "thiết bị không hiện diện hoặc driver thiếu",
    28: "chưa cài driver (Code 28)",
    31: "driver không nạp được",
    37: "driver khởi tạo lỗi",
    39: "driver hỏng hoặc thiếu file (Code 39)",
    43: "thiết bị báo lỗi (Code 43)",
}
# Mã coi là nhiễu, không tính vào điểm: 22 = bị disable chủ động, 45 = thiết bị không cắm
_PNP_IGNORE = {22, 45}


def _query_events(log_name: str, levels: str | None, start_days: int,
                  max_events: int, extra: str = "") -> list[dict]:
    """Get-WinEvent → list[{Id, ProviderName, TimeCreated, Msg}]. Lỗi/không có event → []."""
    filt = f"LogName='{log_name}';StartTime=(Get-Date).AddDays(-{start_days})"
    if levels:
        filt += f";Level={levels}"
    if extra:
        filt += f";{extra}"
    script = (
        f"$ev = Get-WinEvent -FilterHashtable @{{{filt}}} -MaxEvents {max_events} "
        "-ErrorAction SilentlyContinue; "
        "@($ev | Select-Object Id, ProviderName, "
        "@{n='Time';e={$_.TimeCreated.ToString('s')}}, "
        "@{n='Msg';e={if($_.Message){($_.Message -split \"`n\")[0].Trim()}else{''}}}) "
        "| ConvertTo-Json -Compress"
    )
    data, _ = ps.run_ps_json(script, timeout=120)
    if data is None:
        return []
    return data if isinstance(data, list) else [data]


def _fmt_event(ev: dict) -> str:
    t = (ev.get("Time") or "").replace("T", " ")
    msg = (ev.get("Msg") or "").strip()
    return f"[{t}] {ev.get('ProviderName')} #{ev.get('Id')}: {msg[:160]}"


def run_check(progress_cb=None, log_cb=None, save: bool = True) -> dict:
    items: list[dict] = []
    detail_log: list[str] = []

    def report(pct, msg):
        if progress_cb:
            progress_cb(pct)
        if log_cb:
            log_cb(msg)

    # --- 1. System Event Log (Critical + Error, 7 ngày) ---
    report(5, f"Đọc System Event Log ({DAYS_BACK} ngày gần nhất)…")
    sys_events = _query_events("System", "1,2", DAYS_BACK, 800)

    disk_evts, scm_evts, shutdown_evts = [], [], []
    for ev in sys_events:
        prov = (ev.get("ProviderName") or "").lower()
        eid = ev.get("Id")
        if eid in _DISK_IDS and any(prov.startswith(p) for p in _DISK_PROVIDERS):
            disk_evts.append(ev)
        elif prov == "service control manager" and eid in _SCM_IDS:
            scm_evts.append(ev)
        elif eid in _SHUTDOWN_IDS and prov in ("eventlog", "microsoft-windows-kernel-power"):
            shutdown_evts.append(ev)

    # Lỗi đĩa — lấy danh sách ổ fixed để truyền cho CHKDSK
    _fixed_drives = [p.mountpoint.rstrip("\\") for p in psutil.disk_partitions() if "fixed" in p.opts]
    if disk_evts:
        last = _fmt_event(disk_evts[0])
        items.append({
            "key": "evt_disk", "label": f"Lỗi ổ đĩa (Event Log {DAYS_BACK} ngày)",
            "status": CRITICAL,
            "detail": f"{len(disk_evts)} lỗi disk/ntfs/storage — mới nhất: {last}",
            "fixable": True,
            "fix_meta": {"action": "chkdsk", "drives": _fixed_drives},
        })
        detail_log += ["── Lỗi ổ đĩa ──"] + [_fmt_event(e) for e in disk_evts[:20]]
    else:
        items.append({"key": "evt_disk", "label": f"Lỗi ổ đĩa (Event Log {DAYS_BACK} ngày)",
                      "status": GOOD, "detail": "Không có lỗi disk/ntfs/storage",
                      "fixable": False, "fix_meta": {}})

    # Service crash — trích tên service để restart
    report(25, "Phân tích lỗi service…")
    if scm_evts:
        status = WARNING if len(scm_evts) >= 3 else INFO
        # Trích tên service từ message: dòng đầu thường là tên service
        _svc_names: list[str] = []
        for ev in scm_evts[:10]:
            m = re.search(r"service\s+['\"]?([\w.\- ]+?)['\"]?\s+(terminated|failed|stopped|exited|crash)",
                          (ev.get("Msg") or ""), re.IGNORECASE)
            if m:
                sname = m.group(1).strip()
                if sname and sname not in _svc_names:
                    _svc_names.append(sname)
        items.append({
            "key": "evt_service", "label": "Service lỗi/crash",
            "status": status,
            "detail": f"{len(scm_evts)} sự kiện service lỗi — mới nhất: {_fmt_event(scm_evts[0])}",
            "fixable": status == WARNING,
            "fix_meta": {"action": "restart_services", "names": _svc_names},
        })
        detail_log += ["── Service lỗi ──"] + [_fmt_event(e) for e in scm_evts[:20]]
    else:
        items.append({"key": "evt_service", "label": "Service lỗi/crash",
                      "status": GOOD, "detail": "Không có service crash",
                      "fixable": False, "fix_meta": {}})

    # Shutdown bất thường → gợi ý tắt Fast Startup
    if shutdown_evts:
        status = CRITICAL if len(shutdown_evts) >= 3 else WARNING
        items.append({
            "key": "evt_shutdown", "label": "Tắt máy bất thường",
            "status": status,
            "detail": f"{len(shutdown_evts)} lần mất điện/treo cứng (event 6008/41) trong "
                      f"{DAYS_BACK} ngày — nghi nguồn điện, RAM hoặc quá nhiệt",
            "fixable": True,
            "fix_meta": {"action": "disable_fast_startup"},
        })
        detail_log += ["── Tắt máy bất thường ──"] + [_fmt_event(e) for e in shutdown_evts[:10]]
    else:
        items.append({"key": "evt_shutdown", "label": "Tắt máy bất thường",
                      "status": GOOD, "detail": "Không có lần tắt máy bất thường nào",
                      "fixable": False, "fix_meta": {}})

    # WHEA (lỗi phần cứng) — event 19 là Informational nên query riêng không lọc Level
    # Lỗi WHEA là phần cứng → không tự sửa được bằng phần mềm
    report(40, "Kiểm tra lỗi phần cứng (WHEA)…")
    whea = _query_events("System", None, DAYS_BACK, 50,
                         extra="ProviderName='Microsoft-Windows-WHEA-Logger'")
    fatal = [e for e in whea if e.get("Id") == 18]
    corrected = [e for e in whea if e.get("Id") == 19]
    if fatal:
        items.append({"key": "evt_whea", "label": "Lỗi phần cứng (WHEA)", "status": CRITICAL,
                      "detail": f"{len(fatal)} lỗi phần cứng KHÔNG sửa được (event 18) — "
                                f"kiểm tra CPU/RAM/mainboard",
                      "fixable": False, "fix_meta": {}})
        detail_log += ["── WHEA fatal ──"] + [_fmt_event(e) for e in fatal[:10]]
    elif corrected:
        items.append({"key": "evt_whea", "label": "Lỗi phần cứng (WHEA)", "status": WARNING,
                      "detail": f"{len(corrected)} lỗi phần cứng đã tự sửa (event 19) — "
                                f"theo dõi thêm, có thể là dấu hiệu sớm",
                      "fixable": False, "fix_meta": {}})
    else:
        items.append({"key": "evt_whea", "label": "Lỗi phần cứng (WHEA)",
                      "status": GOOD, "detail": "Không ghi nhận lỗi phần cứng",
                      "fixable": False, "fix_meta": {}})

    # --- 2. Application Event Log: app crash lặp lại ---
    report(55, "Đọc Application Event Log…")
    app_events = _query_events("Application", "1,2", DAYS_BACK, 300)
    crash_by_app: dict[str, list[dict]] = {}
    for ev in app_events:
        if (ev.get("ProviderName") or "") == "Application Error" and ev.get("Id") == 1000:
            # Tên exe là từ đầu tiên kết thúc .exe trong dòng message đầu
            m = re.search(r"([\w.\- ]+\.exe)", ev.get("Msg") or "", re.IGNORECASE)
            name = (m.group(1).strip().lower() if m else "?")
            crash_by_app.setdefault(name, []).append(ev)
    repeat = {n: evs for n, evs in crash_by_app.items() if len(evs) >= 3}
    if repeat:
        _crash_names = sorted(repeat.items(), key=lambda kv: -len(kv[1]))[:5]
        names = ", ".join(f"{n} ({len(v)} lần)" for n, v in _crash_names)
        _crash_app_list = [f"{n} ({len(v)} lần)" for n, v in _crash_names]
        items.append({"key": "evt_appcrash", "label": "Ứng dụng crash lặp lại",
                      "status": WARNING, "detail": f"App crash ≥3 lần/{DAYS_BACK} ngày: {names}",
                      "fixable": True,
                      "fix_meta": {"action": "info_only", "apps": _crash_app_list}})
        detail_log += ["── App crash ──"] + [
            _fmt_event(e) for evs in repeat.values() for e in evs[:3]]
    elif crash_by_app:
        total = sum(len(v) for v in crash_by_app.values())
        items.append({"key": "evt_appcrash", "label": "Ứng dụng crash lặp lại", "status": INFO,
                      "detail": f"{total} crash lẻ tẻ ({len(crash_by_app)} app) — chưa thành mẫu",
                      "fixable": False, "fix_meta": {}})
    else:
        items.append({"key": "evt_appcrash", "label": "Ứng dụng crash lặp lại",
                      "status": GOOD, "detail": "Không có app crash",
                      "fixable": False, "fix_meta": {}})

    # --- 3. BSOD ---
    report(70, "Kiểm tra BSOD (minidump + BugCheck)…")
    dumps = []
    minidump_dir = Path(r"C:\Windows\Minidump")
    if minidump_dir.is_dir():
        try:
            dumps = sorted(minidump_dir.glob("*.dmp"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            pass

    bugchecks = _query_events("System", None, 3650, 10,
                              extra="ProviderName='Microsoft-Windows-WER-SystemErrorReporting';Id=1001")
    recent_cut = datetime.now() - timedelta(days=DAYS_BACK)
    bsod_lines = []
    recent_bsod = False
    for ev in bugchecks:
        code_m = re.search(r"0x[0-9a-fA-F]{8}", ev.get("Msg") or "")
        code = code_m.group(0).lower() if code_m else "?"
        hint = _BUGCHECK_HINTS.get(code, "")
        t = (ev.get("Time") or "")
        try:
            if datetime.fromisoformat(t) >= recent_cut:
                recent_bsod = True
        except ValueError:
            pass
        bsod_lines.append(f"[{t.replace('T', ' ')}] BSOD {code}" + (f" — {hint}" if hint else ""))
    for d in dumps[:5]:
        ts = datetime.fromtimestamp(d.stat().st_mtime)
        if ts >= recent_cut:
            recent_bsod = True
        bsod_lines.append(f"[{ts:%Y-%m-%d %H:%M}] minidump: {d.name}")

    if recent_bsod:
        items.append({"key": "bsod", "label": "Màn hình xanh (BSOD)", "status": CRITICAL,
                      "detail": f"Có BSOD trong {DAYS_BACK} ngày gần đây — {bsod_lines[0]}",
                      "fixable": True, "fix_meta": {"action": "sfc_dism"}})
    elif bsod_lines:
        items.append({"key": "bsod", "label": "Màn hình xanh (BSOD)", "status": WARNING,
                      "detail": f"Có {len(bsod_lines)} BSOD cũ (ngoài {DAYS_BACK} ngày) — "
                                f"gần nhất: {bsod_lines[0]}",
                      "fixable": True, "fix_meta": {"action": "sfc_dism"}})
    else:
        items.append({"key": "bsod", "label": "Màn hình xanh (BSOD)",
                      "status": GOOD, "detail": "Không có BSOD nào được ghi nhận",
                      "fixable": False, "fix_meta": {}})
    if bsod_lines:
        detail_log += ["── BSOD ──"] + bsod_lines

    # --- 4. Driver / thiết bị lỗi (WMI) ---
    report(85, "Quét thiết bị lỗi trong Device Manager…")
    bad_devices = []
    try:
        import wmi

        conn = wmi.WMI()
        for dev in conn.query(
            "SELECT Name, DeviceID, ConfigManagerErrorCode FROM Win32_PnPEntity "
            "WHERE ConfigManagerErrorCode <> 0"
        ):
            code = int(dev.ConfigManagerErrorCode or 0)
            bad_devices.append({
                "name": dev.Name or dev.DeviceID or "?",
                "code": code,
                "desc": _PNP_ERRORS.get(code, f"mã lỗi {code}"),
                "ignored": code in _PNP_IGNORE,
            })
    except Exception as exc:
        items.append({"key": "drivers", "label": "Thiết bị / driver lỗi",
                      "status": INFO, "detail": f"Không đọc được WMI: {exc}"})
        bad_devices = None

    if bad_devices is not None:
        real = [d for d in bad_devices if not d["ignored"]]
        if real:
            names = "; ".join(f"{d['name']} ({d['desc']})" for d in real[:4])
            items.append({"key": "drivers", "label": "Thiết bị / driver lỗi",
                          "status": WARNING,
                          "detail": f"{len(real)} thiết bị lỗi: {names}",
                          "fixable": True, "fix_meta": {"action": "open_devmgmt"}})
            detail_log += ["── Thiết bị lỗi ──"] + [
                f"{d['name']} — Code {d['code']}: {d['desc']}" for d in real]
        else:
            extra = f" ({len(bad_devices)} thiết bị bị disable/không cắm — bình thường)" \
                if bad_devices else ""
            items.append({"key": "drivers", "label": "Thiết bị / driver lỗi",
                          "status": GOOD, "detail": f"Mọi thiết bị hoạt động bình thường{extra}",
                          "fixable": False, "fix_meta": {}})

    # --- Tổng kết ---
    report(95, "Tổng hợp kết quả…")
    graded = [i["status"] for i in items if i["status"] != INFO]
    overall = max(graded, key=lambda s: _RANK[s]) if graded else INFO
    result = {"overall": overall, "items": items, "detail_log": detail_log}

    if save:
        db.save_diag(overall, result)
    report(100, "Xong.")
    return result


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    res = run_check(log_cb=print, save=False)
    print(json.dumps(res, indent=2, ensure_ascii=False))

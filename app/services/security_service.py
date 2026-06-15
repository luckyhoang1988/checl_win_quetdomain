"""Kiểm tra bảo mật: Defender/AV, Firewall, BitLocker, SMBv1, RDP, UAC, local admin,
Windows Update — chấm điểm 🟢🟡🔴 như Health — không Qt.

Các check cần PowerShell gom vào 1 batch duy nhất (tiết kiệm thời gian khởi động PS),
mỗi section try/catch độc lập — cmdlet thiếu (máy Home/Server) trả null chứ không
làm chết cả batch. Check registry đọc trực tiếp bằng winreg.

Chạy độc lập để smoke test: python -m app.services.security_service
"""
import winreg
from datetime import datetime, timedelta

from app.core import db, ps

GOOD, WARNING, CRITICAL, INFO = "good", "warning", "critical", "info"
_RANK = {INFO: -1, GOOD: 0, WARNING: 1, CRITICAL: 2}

# Tài khoản admin chuẩn (so phần sau dấu \, lowercase). Override: setting security_admin_whitelist
DEFAULT_ADMIN_WHITELIST = ["administrator", "vnadmin"]

_PS_BATCH = r"""
$r = @{}
try { $m = Get-MpComputerStatus -ErrorAction Stop
      $r.defender = @{rt=$m.RealTimeProtectionEnabled; av=$m.AntivirusEnabled;
                      sigAge=$m.AntivirusSignatureAge;
                      sigDate=$m.AntivirusSignatureLastUpdated.ToString('s')}
} catch { $r.defender = $null }
try { $r.avProducts = @(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction Stop |
      Select-Object displayName, productState) } catch { $r.avProducts = $null }
try { $r.firewall = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled) } catch { $r.firewall = $null }
try { $r.bitlocker = @(Get-BitLockerVolume -MountPoint C: -ErrorAction Stop |
      Select-Object @{n='VolumeStatus';e={[string]$_.VolumeStatus}},
                    @{n='ProtectionStatus';e={[string]$_.ProtectionStatus}},
                    EncryptionPercentage) } catch { $r.bitlocker = $null }
try { $r.smb1 = (Get-SmbServerConfiguration -ErrorAction Stop).EnableSMB1Protocol } catch { $r.smb1 = $null }
try { $r.admins = @(Get-LocalGroupMember -SID 'S-1-5-32-544' -ErrorAction Stop |
      Select-Object Name, @{n='ObjectClass';e={[string]$_.ObjectClass}},
                    @{n='Source';e={[string]$_.PrincipalSource}}) } catch { $r.admins = $null }
try { $hot = Get-CimInstance Win32_QuickFixEngineering -ErrorAction Stop |
      Sort-Object {[datetime]$_.InstalledOn} -Descending | Select-Object -First 1
      $r.lastUpdate = ([datetime]$hot.InstalledOn).ToString('yyyy-MM-dd') } catch { $r.lastUpdate = $null }
$r | ConvertTo-Json -Compress -Depth 4
"""


def _reg_value(root, path: str, name: str):
    """Đọc 1 registry value, None nếu không có."""
    try:
        with winreg.OpenKey(root, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _reg_key_exists(root, path: str) -> bool:
    try:
        with winreg.OpenKey(root, path):
            return True
    except OSError:
        return False


def _windows_edition() -> str:
    return str(_reg_value(winreg.HKEY_LOCAL_MACHINE,
                          r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "EditionID") or "")


def run_check(progress_cb=None, log_cb=None, save: bool = True) -> dict:
    items: list[dict] = []

    def report(pct, msg):
        if progress_cb:
            progress_cb(pct)
        if log_cb:
            log_cb(msg)

    report(5, "Thu thập trạng thái bảo mật (PowerShell)…")
    data, raw = ps.run_ps_json(_PS_BATCH, timeout=150)
    if data is None:
        data = {}
        if log_cb:
            log_cb(f"⚠ PowerShell batch lỗi, một số check sẽ thiếu:\n{raw[:500]}")

    # --- 1. Antivirus / Defender ---
    report(35, "Đánh giá antivirus…")
    defender = data.get("defender")
    av_products = data.get("avProducts")
    if defender:
        sig_age = defender.get("sigAge")
        if not defender.get("rt"):
            items.append({"key": "av", "label": "Antivirus (Defender)", "status": CRITICAL,
                          "detail": "Real-time protection đang TẮT — máy không được bảo vệ"})
        elif sig_age is not None and sig_age > 30:
            items.append({"key": "av", "label": "Antivirus (Defender)", "status": CRITICAL,
                          "detail": f"Định nghĩa virus quá cũ ({sig_age} ngày) — cần update ngay"})
        elif sig_age is not None and sig_age > 7:
            items.append({"key": "av", "label": "Antivirus (Defender)", "status": WARNING,
                          "detail": f"Định nghĩa virus cũ {sig_age} ngày — nên update"})
        else:
            items.append({"key": "av", "label": "Antivirus (Defender)", "status": GOOD,
                          "detail": f"Real-time bật, định nghĩa virus mới "
                                    f"(cập nhật {defender.get('sigDate', '?')[:10]})"})
    elif av_products:
        # Máy dùng AV bên thứ 3 — decode productState bitmask của SecurityCenter2
        active = []
        for av in av_products:
            state = int(av.get("productState") or 0)
            enabled = bool(state & 0x1000)
            outdated = bool(state & 0x10)
            if enabled:
                active.append((av.get("displayName", "?"), outdated))
        if any(not outdated for _, outdated in active):
            names = ", ".join(n for n, _ in active)
            items.append({"key": "av", "label": "Antivirus", "status": GOOD,
                          "detail": f"Đang dùng: {names}"})
        elif active:
            items.append({"key": "av", "label": "Antivirus", "status": WARNING,
                          "detail": f"{active[0][0]} bật nhưng định nghĩa virus cũ"})
        else:
            names = ", ".join(av.get("displayName", "?") for av in av_products)
            items.append({"key": "av", "label": "Antivirus", "status": CRITICAL,
                          "detail": f"Có cài ({names}) nhưng KHÔNG bật real-time"})
    elif av_products is None and defender is None:
        items.append({"key": "av", "label": "Antivirus", "status": INFO,
                      "detail": "Không đọc được trạng thái AV (Windows Server?)"})
    else:
        items.append({"key": "av", "label": "Antivirus", "status": CRITICAL,
                      "detail": "Không tìm thấy antivirus nào"})

    # --- 2. Firewall ---
    report(45, "Kiểm tra Firewall…")
    fw = data.get("firewall")
    if fw:
        off = [p["Name"] for p in fw if not p.get("Enabled")]
        if not off:
            items.append({"key": "firewall", "label": "Windows Firewall", "status": GOOD,
                          "detail": "Bật đủ 3 profile (Domain/Private/Public)"})
        elif len(off) == len(fw):
            items.append({"key": "firewall", "label": "Windows Firewall", "status": CRITICAL,
                          "detail": "TẮT toàn bộ profile — rủi ro cao"})
        else:
            items.append({"key": "firewall", "label": "Windows Firewall", "status": WARNING,
                          "detail": f"Profile đang tắt: {', '.join(off)}"})
    else:
        items.append({"key": "firewall", "label": "Windows Firewall", "status": INFO,
                      "detail": "Không đọc được trạng thái firewall"})

    # --- 3. BitLocker ---
    report(55, "Kiểm tra BitLocker ổ C:…")
    bl = data.get("bitlocker")
    if bl:
        v = bl[0]
        vs, prot = v.get("VolumeStatus", ""), v.get("ProtectionStatus", "")
        if vs == "FullyEncrypted" and prot == "On":
            items.append({"key": "bitlocker", "label": "BitLocker (ổ C:)", "status": GOOD,
                          "detail": "Đã mã hóa toàn bộ, protection đang bật"})
        elif "InProgress" in vs:
            items.append({"key": "bitlocker", "label": "BitLocker (ổ C:)", "status": INFO,
                          "detail": f"Đang mã hóa… {v.get('EncryptionPercentage', '?')}%"})
        elif vs == "FullyEncrypted":
            items.append({"key": "bitlocker", "label": "BitLocker (ổ C:)", "status": WARNING,
                          "detail": "Đã mã hóa nhưng protection đang TẠM TẮT (suspended)"})
        else:
            items.append({"key": "bitlocker", "label": "BitLocker (ổ C:)", "status": WARNING,
                          "detail": "Chưa mã hóa ổ hệ thống — laptop nên bật BitLocker"})
    else:
        edition = _windows_edition()
        if "Home" in edition or "Core" in edition:
            items.append({"key": "bitlocker", "label": "BitLocker (ổ C:)", "status": INFO,
                          "detail": f"Windows {edition} không hỗ trợ BitLocker"})
        else:
            items.append({"key": "bitlocker", "label": "BitLocker (ổ C:)", "status": INFO,
                          "detail": "Không đọc được trạng thái BitLocker"})

    # --- 4. SMBv1 ---
    report(62, "Kiểm tra SMBv1…")
    smb1 = data.get("smb1")
    if smb1 is True:
        items.append({"key": "smb1", "label": "Giao thức SMBv1", "status": CRITICAL,
                      "detail": "SMBv1 đang BẬT — lỗ hổng WannaCry/EternalBlue, cần tắt"})
    elif smb1 is False:
        items.append({"key": "smb1", "label": "Giao thức SMBv1", "status": GOOD,
                      "detail": "Đã tắt"})
    else:
        # Fallback registry: service mrxsmb10 Start=4 nghĩa là disabled
        start = _reg_value(winreg.HKEY_LOCAL_MACHINE,
                           r"SYSTEM\CurrentControlSet\Services\mrxsmb10", "Start")
        if start is None or start == 4:
            items.append({"key": "smb1", "label": "Giao thức SMBv1", "status": GOOD,
                          "detail": "Đã tắt (driver SMBv1 không chạy)"})
        else:
            items.append({"key": "smb1", "label": "Giao thức SMBv1", "status": WARNING,
                          "detail": "Driver SMBv1 client còn bật — nên tắt"})

    # --- 5. RDP ---
    report(68, "Kiểm tra Remote Desktop…")
    deny = _reg_value(winreg.HKEY_LOCAL_MACHINE,
                      r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections")
    if deny == 0:
        nla = _reg_value(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp",
            "UserAuthentication")
        extra = "" if nla == 1 else " — KHÔNG bật NLA, rủi ro cao hơn"
        items.append({"key": "rdp", "label": "Remote Desktop (RDP)", "status": WARNING,
                      "detail": f"RDP đang BẬT{extra} — tắt nếu không dùng"})
    else:
        items.append({"key": "rdp", "label": "Remote Desktop (RDP)", "status": GOOD,
                      "detail": "RDP đang tắt"})

    # --- 6. UAC ---
    report(74, "Kiểm tra UAC…")
    pol = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
    enable_lua = _reg_value(winreg.HKEY_LOCAL_MACHINE, pol, "EnableLUA")
    consent = _reg_value(winreg.HKEY_LOCAL_MACHINE, pol, "ConsentPromptBehaviorAdmin")
    if enable_lua == 0:
        items.append({"key": "uac", "label": "UAC", "status": CRITICAL,
                      "detail": "UAC bị TẮT hoàn toàn — mọi app chạy thẳng quyền admin"})
    elif consent == 0:
        items.append({"key": "uac", "label": "UAC", "status": WARNING,
                      "detail": "UAC bật nhưng nâng quyền KHÔNG hỏi (ConsentPromptBehaviorAdmin=0)"})
    else:
        items.append({"key": "uac", "label": "UAC", "status": GOOD,
                      "detail": "UAC bật, có hỏi khi nâng quyền"})

    # --- 7. Local admin lạ ---
    report(80, "Kiểm tra nhóm Administrators…")
    admins = data.get("admins")
    whitelist = {w.lower() for w in
                 db.get_setting("security_admin_whitelist", DEFAULT_ADMIN_WHITELIST)}
    if admins:
        strange = []
        member_names = []
        for m in admins:
            full = m.get("Name", "")
            short = full.split("\\")[-1].lower()
            member_names.append(full)
            # Nhóm domain (Domain Admins…) coi là chuẩn; chỉ soi user
            if m.get("ObjectClass", "").lower() == "group":
                continue
            if short not in whitelist:
                strange.append(full)
        if strange:
            items.append({"key": "admins", "label": "Tài khoản admin", "status": WARNING,
                          "detail": f"Tài khoản admin ngoài danh sách chuẩn: "
                                    f"{', '.join(strange)}"})
        else:
            items.append({"key": "admins", "label": "Tài khoản admin", "status": GOOD,
                          "detail": f"Thành viên Administrators: {', '.join(member_names)}"})
    else:
        items.append({"key": "admins", "label": "Tài khoản admin", "status": INFO,
                      "detail": "Không liệt kê được nhóm Administrators"})

    # --- 8. Windows Update ---
    report(88, "Kiểm tra Windows Update…")
    last_update = data.get("lastUpdate")
    if last_update:
        try:
            age = (datetime.now() - datetime.strptime(last_update, "%Y-%m-%d")).days
        except ValueError:
            age = None
        if age is None:
            items.append({"key": "wu", "label": "Windows Update", "status": INFO,
                          "detail": f"Bản vá cuối: {last_update}"})
        elif age > 180:
            items.append({"key": "wu", "label": "Windows Update", "status": CRITICAL,
                          "detail": f"Bản vá cuối đã {age} ngày ({last_update}) — quá lâu"})
        elif age > 60:
            items.append({"key": "wu", "label": "Windows Update", "status": WARNING,
                          "detail": f"Bản vá cuối đã {age} ngày ({last_update}) — nên update"})
        else:
            items.append({"key": "wu", "label": "Windows Update", "status": GOOD,
                          "detail": f"Bản vá cuối: {last_update} ({age} ngày trước)"})
    else:
        items.append({"key": "wu", "label": "Windows Update", "status": INFO,
                      "detail": "Không đọc được lịch sử update"})

    # Pending reboot
    pending = (
        _reg_key_exists(winreg.HKEY_LOCAL_MACHINE,
                        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing"
                        r"\RebootPending")
        or _reg_key_exists(winreg.HKEY_LOCAL_MACHINE,
                           r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate"
                           r"\Auto Update\RebootRequired")
    )
    if pending:
        items.append({"key": "reboot", "label": "Khởi động lại chờ xử lý", "status": WARNING,
                      "detail": "Có update đã cài chờ KHỞI ĐỘNG LẠI máy để hoàn tất"})
    else:
        items.append({"key": "reboot", "label": "Khởi động lại chờ xử lý", "status": GOOD,
                      "detail": "Không có update nào chờ reboot"})

    # --- Tổng kết ---
    report(95, "Tổng hợp kết quả…")
    graded = [i["status"] for i in items if i["status"] != INFO]
    overall = max(graded, key=lambda s: _RANK[s]) if graded else INFO
    result = {"overall": overall, "items": items}

    if save:
        db.save_security(overall, result)
    report(100, "Xong.")
    return result


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    res = run_check(log_cb=print, save=False)
    print(json.dumps(res, indent=2, ensure_ascii=False))

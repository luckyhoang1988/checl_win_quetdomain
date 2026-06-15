# PFVN Check Win — Windows Health & Repair Tool

Công cụ nội bộ phòng IT PFVN: kiểm tra sức khỏe máy, dọn rác an toàn, sửa lỗi Windows
(sfc/DISM/chkdsk), chẩn đoán mạng. Kế hoạch đầy đủ 3 phase: xem plan của dự án.

## Chạy từ source (dev)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py              # tự xin quyền admin (UAC)
.venv\Scripts\python main.py --no-elevate # dev: bỏ qua UAC, tính năng repair bị hạn chế
.venv\Scripts\python main.py --smoke      # mở 2s rồi thoát (smoke test)
```

## Build bộ cài (cho IT)

Yêu cầu 1 lần: Inno Setup 6 (`winget install -e JRSoftware.InnoSetup --source winget`)
và `pip install -r requirements-build.txt` vào `.venv`.

```powershell
.\build.ps1       # PyInstaller (onedir, uac_admin) + ISCC → installer\Output\PFVN_CheckWin_Setup_<ver>.exe
.\build_msi.ps1   # (chạy SAU build.ps1) WiX 3.14 → installer\Output\PFVN_CheckWin_<ver>.msi cho GPO
```

- PyInstaller cấu hình trong `pfvn_checkwin.spec` (bundle `vendor/smartctl` + `assets/`),
  version resource trong `version_info.txt`, Inno Setup trong `installer/checkwin.iss`.
- Icon `assets/checkwin.ico` commit sẵn; đổi icon: sửa `tools/make_icon.py` rồi chạy lại.
- Đổi version: sửa `MyAppVersion` trong `checkwin.iss` + `version_info.txt`
  (MSI tự đọc version từ `checkwin.iss` — một nguồn duy nhất).
- **MSI cho GPO** (`installer/checkwin.wxs` + `build_msi.ps1`): cần WiX **3.14**
  (`winget install -e WiXToolset.WiXToolset --source winget`) — KHÔNG dùng WiX v5+
  (đòi phí OSMF cho tổ chức). Per-machine (ALLUSERS=1), UpgradeCode cố định nên version
  mới tự gỡ bản cũ; deploy: GPO Computer Config → Software installation → Assigned,
  hoặc thủ công `msiexec /i PFVN_CheckWin_<ver>.msi /qn`.

## Cài đặt trên máy người dùng

Chạy `PFVN_CheckWin_Setup_<ver>.exe` (cần quyền admin) → cài vào `Program Files\PFVN Check Win`,
shortcut Start Menu (+ Desktop nếu tick). Mỗi lần mở app sẽ hiện UAC (app cần admin để
sfc/DISM/SMART). Gỡ qua Settings → Apps; dữ liệu lịch sử quét ở `%LOCALAPPDATA%\PFVN_CheckWin`
được giữ lại khi gỡ.

## Cấu trúc

- `app/core/` — hạ tầng: worker thread (QThread + COM init), elevation UAC, chạy lệnh
  streaming (xử lý encoding UTF-16LE của sfc), SQLite (`%LOCALAPPDATA%\PFVN_CheckWin\checkwin.db`).
- `app/services/` — logic thuần Python, **không import Qt** (tái dùng cho agent headless Phase 3).
- `app/ui/` — PyQt6: MainWindow sidebar + các trang chức năng.
- `app/strings_vi.py` — toàn bộ chuỗi tiếng Việt.

## Tiến độ

- [x] Sprint 0 — khung app: sidebar 5 trang, dark theme, worker demo, SQLite schema, elevation
- [x] Sprint 1 — Dashboard + Health Check: thông tin máy (WMI+psutil), quét CPU/RAM/Disk/SMART
      (smartctl 7.5 bundle trong `vendor/smartctl/`, fallback PowerShell), chấm điểm 🟢🟡🔴,
      lưu lịch sử SQLite, so sánh lần quét trước
- [x] Sprint 2 — Junk Cleaner: Scan → Preview (tick chọn, mục nhạy cảm mặc định bỏ tick) →
      xác nhận → Clean; Recycle Bin qua API shell32, WU cache có dừng/mở lại wuauserv,
      skip browser đang mở + file bị khóa
- [x] Sprint 3 — Windows Repair: SFC + DISM ScanHealth (+ nút RestoreHealth khi cần) +
      CHKDSK read-only, log realtime + lưu file, parse kết quả EN/VI, chặn khi thiếu admin
- [x] Sprint 4 — Network Diagnostic: chuỗi adapter → gateway → Internet → DNS, chỉ điểm đứt;
      nút sửa flushdns / release+renew / winsock reset (có confirm)
- [x] Bổ sung — trang **Dung lượng** (kiểu TreeSize): quét cây thư mục cộng dồn dung lượng,
      sắp giảm dần + %, lazy-load để quét cả ổ C:, skip junction/symlink chống lặp,
      top 50 file lớn nhất, nút Dừng giữa chừng (trả kết quả phần đã quét)
- [x] Bổ sung — trang **Bản quyền**: kiểm tra key Windows bản quyền hay lậu (WMI
      SoftwareLicensingProduct: kênh RETAIL/OEM/KMS/MAK, trạng thái, key OEM BIOS che 5 ký tự)
      + quét dấu vết tool crack (KMSpico/AutoKMS: thư mục, task, service, KMS host);
      PFVN không có KMS nội bộ → VOLUME_KMSCLIENT = 🔴 lậu, MAK = 🟡 nghi vấn;
      card tóm tắt trên Tổng quan, lịch sử lưu `license_history`
- [x] Sprint 5 — Đóng gói: PyInstaller onedir (`uac_admin`, version resource, icon tự sinh
      `tools/make_icon.py`) + bộ cài Inno Setup → `installer\Output\PFVN_CheckWin_Setup_1.0.0.exe`
      (28.5 MB); build 1 lệnh `.\build.ps1`; còn lại: test cài trên máy thật không có Python
- [x] Sprint 6 — 4 nhóm tính năng chuyên sâu (2026-06-12):
  - Trang **Chẩn đoán sâu** 🩺: quét Event Log 7 ngày qua `Get-WinEvent` (lỗi disk/ntfs/storage,
    service crash 7000/7031/7034, tắt máy bất thường 6008/41, WHEA 18/19, app crash lặp ≥3 lần),
    BSOD (minidump + event 1001 BugCheck, map mã sang gợi ý), thiết bị lỗi Device Manager
    (WMI `Win32_PnPEntity` ConfigManagerErrorCode, lọc nhiễu code 22/45); lịch sử `diag_history`
  - Trang **Bảo mật** 🛡️: Defender/AV bên thứ 3 (SecurityCenter2 productState bitmask),
    Firewall 3 profile, BitLocker (Home → ℹ️ không phải 🔴), SMBv1, RDP+NLA, UAC,
    tài khoản nhóm Administrators so whitelist (`security_admin_whitelist` trong settings),
    Windows Update (bản vá cuối + pending reboot); 1 batch PowerShell duy nhất, mỗi section
    try/catch độc lập; lịch sử `security_history`
  - Trang **Khởi động & PM** 🚀: 2 tab — (1) startup items từ registry Run/RunOnce
    (HKLM 64+32bit, HKCU), thư mục Startup, task at-logon (read-only); tắt/bật qua key
    `StartupApproved` đúng cơ chế Task Manager (value gốc giữ nguyên, undo an toàn, có confirm,
    audit `startup_actions`); (2) inventory phần mềm từ registry Uninstall (lọc SystemComponent/
    bản vá, khử trùng lặp), search realtime, sort đúng theo size/ngày, export CSV utf-8-sig
  - Nâng cấp trang **Mạng** 🌐: đo chất lượng gateway (10 gói `Test-Connection` song song —
    loss/avg/max, không parse text ping vì bị localize), check hạ tầng PFVN (NAS 10.0.193.230
    +TCP 445, RADIUS .253, NTP .242 — đổi qua setting `pfvn_targets`), thông tin Wi-Fi
    (SSID/sóng/băng tần, cảnh báo sóng <40%); hạ tầng chết chỉ thêm ghi chú phụ,
    không đổi kết luận Internet
  - Hạ tầng mới: `app/core/ps.py` (PowerShell→JSON ép UTF-8) + 3 bảng SQLite mới
- [x] Bổ sung — quét bản quyền **Microsoft Office** (2026-06-12, section trong trang Bản quyền):
  - `office_service.py`: phát hiện cài đặt (C2R registry / MSI uninstall), key qua WMI
    `SoftwareLicensingProduct` ApplicationID Office (kênh đọc từ `ProductKeyChannel`,
    KHÔNG parse Description như Windows), license M365/vNext (thư mục
    `%LOCALAPPDATA%\Microsoft\Office\Licenses`), quét **Ohook** (sppc*.dll trong cây Office);
    không dùng ospp.vbs (chỉ là wrapper WMI, chậm)
  - Luật verdict THẬN TRỌNG (kênh Office PFVN đa dạng, khác Windows): VOLUME ≠ tự động lậu;
    PIRATED chỉ khi Ohook / KMS localhost-cracklist / SPP báo Non-Genuine; KMS client không
    xác minh được = 🟡 nghi vấn; verdict tổng = worst per-product; thêm verdict `not_installed`
  - `licensing_common.py` tách phần dùng chung Windows/Office (hằng số, mask key, quét
    task/service/folder KMS — `check_all` quét 1 lần dùng cho cả hai, progress 0-50/50-100)
  - UI: 1 nút kiểm tra chạy cả Windows + Office, bảng QTreeWidget per-product, lịch sử
    `office_history`; card Tổng quan hiện cả 2 verdict (`quick_verdict_all`)
  - Chưa test case M365 vNext trên máy thật (cần máy nhân viên có M365 đăng nhập)
- [x] Sprint 7 — trang **Quét domain** 🏢 (2026-06-12): kiểm kê OS + bản quyền Windows/Office
      MỌI máy trong Active Directory:
  - `domain_scan_service.py`: liệt kê computer qua `System.DirectoryServices` (KHÔNG cần RSAT;
    lọc disabled + stale theo `lastLogonTimestamp` ngay ở filter LDAP — ⚠ bind LDAP lazy, sai
    mật khẩu chỉ nổ ở `FindAll()` nên catch ở đó); quét theo batch 64 máy: ping song song →
    1 lệnh `Invoke-Command` (WinRM, ThrottleLimit 16) chạy scriptblock thu thập OS (registry
    CurrentVersion, tự sửa "Windows 10"→11 theo build ≥22000), key Windows/Office (SPP),
    trace crack (KMSpico/AutoKMS/vlmcsd + Ohook + vNext quét `C:\Users\*` vì phiên WinRM
    không phải user đang dùng máy); **phán định chạy phía Python bằng đúng luật bản local**
    (`decide_windows_verdict` / `decide_office_*` — refactor public từ license/office_service)
  - Credential domain nhập trên form, truyền qua **biến môi trường** (không lộ command line),
    KHÔNG lưu DB/đĩa; để trống = user hiện tại. `ps.stream_ps_ndjson` mới: -EncodedCommand,
    reader-thread + queue (cancel/timeout kill được process), parse NDJSON realtime
  - UI: bảng 9 cột sortable + tooltip lý do, summary 2 dòng Win/Office, export CSV utf-8-sig,
    lịch sử `domain_scan_history`; máy chưa bật WinRM hiện "⚪ Lỗi WinRM" (kiêm kiểm kê GPO),
    cột OS fallback thông tin từ AD
  - Đã test thật trên BESTPACIFIC.COM (5.353 máy active trong AD); deep-check xác nhận bằng
    scriptblock chạy local (khớp 100% verdict bản local). ⚠ Workstation hiện CHƯA bật WinRM —
    cần GPO bật WinRM (service + firewall 5985 + listener) thì mới check sâu được từ xa
  - Sprint sau: quét theo lịch (headless + Task Scheduler)
- [x] Bổ sung — **gói MSI cho GPO** (2026-06-12): `build_msi.ps1` + `installer/checkwin.wxs`
      (WiX 3.14: heat harvest dist → candle → light, suppress ICE38/43/57 cho shortcut
      per-machine) → `PFVN_CheckWin_1.2.0.msi` (31.3 MB, đã verify: properties + đủ 169 file
      + msiexec /a giải nén OK). Deploy domain: GPO Software installation (Assigned).
- [x] **1.3.0 — Quét domain theo Site/OU** (2026-06-12): mỗi site PFVN = 1 OU gốc trong AD
      (BPVN = `OU=BPVN超盈`, ZPVN = `OU=ZPVN质品`, BPTL, NHE…; tên máy KHÔNG theo site nên
      lọc tên không đủ). Thêm combo "Site / OU" (editable) + nút "↻ Tải danh sách OU"
      (`list_sites` — OneLevel từ domain root); `scan(search_base=...)` bind LDAP thẳng vào
      OU (`LDAP://domain/DN`) → chỉ enumerate máy site đó. DN tiếng Trung OK (UTF-16LE
      EncodedCommand). Đã test thật: 23 OU gốc, BPVN lọc đúng, ZPVN 210 máy active,
      OU sai → lỗi thân thiện, không search_base = hành vi cũ.

"""Quét toàn bộ máy trong Active Directory: phiên bản Windows + bản quyền Windows/Office — không Qt.

Cách hoạt động:
1. Liệt kê computer trong AD bằng System.DirectoryServices ([adsisearcher]) — KHÔNG cần RSAT;
   lọc máy disabled + máy không đăng nhập quá ``stale_days`` ngày ngay ở filter LDAP.
2. Chia batch, mỗi batch: ping song song (máy tắt báo offline ngay) rồi MỘT lệnh
   ``Invoke-Command`` (WinRM) fan-out tới các máy sống chạy scriptblock thu thập:
   OS (registry CurrentVersion), key Windows/Office (SoftwareLicensingProduct),
   dấu vết crack (KMSpico/AutoKMS/vlmcsd + Ohook sppc*.dll + vNext).
3. PHÁN ĐỊNH chạy phía Python bằng đúng luật của bản check local
   (licensing_common.decide_windows_verdict + office_service.decide_office_*) —
   luật chỉ ở một chỗ, scriptblock chỉ thu thập dữ liệu thô.

Bảo mật credential: user/pass đi vào child process QUA BIẾN MÔI TRƯỜNG
(CHECKWIN_DS_USER/CHECKWIN_DS_PASS) — không bao giờ nằm trong script hay command line,
không lưu DB/đĩa. Username trống → chạy bằng user hiện tại.

Máy không bật WinRM → đánh dấu "Lỗi WinRM" (cũng là cách kiểm kê máy chưa ăn GPO).

Chạy độc lập để smoke test: python -m app.services.domain_scan_service [host_filter]
"""
import csv
import fnmatch
import json
import math
from datetime import datetime, timedelta, timezone

from app.core import db, ps
from app.services import office_service
from app.services.licensing_common import (
    CRACK_DIRS,
    CRACK_SERVICE_KEYWORDS,
    CRACK_TASK_KEYWORDS,
    LICENSE_STATUS_TEXT,
    WINDOWS_APP_ID,
    classify_kms_host,
    decide_windows_verdict,
    parse_channel,
)

_BATCH_SIZE = 64       # mỗi batch 1 process PowerShell — giữ script < 32KB, timeout/cancel mịn
_ENV_USER = "CHECKWIN_DS_USER"
_ENV_PASS = "CHECKWIN_DS_PASS"

# Prolog dựng PSCredential từ biến môi trường (xoá env pass ngay sau khi đọc)
_CRED_PROLOG = f"""
$dsUser = $env:{_ENV_USER}; $dsPass = $env:{_ENV_PASS}
Remove-Item Env:{_ENV_PASS} -ErrorAction SilentlyContinue
$cred = $null
if ($dsUser) {{
  $sec = ConvertTo-SecureString $dsPass -AsPlainText -Force
  $cred = New-Object System.Management.Automation.PSCredential($dsUser, $sec)
}}
"""


def _ps_str_array(items: list[str]) -> str:
    """List Python -> mảng literal PowerShell @('a','b') (escape nháy đơn)."""
    quoted = ", ".join("'" + s.replace("'", "''") + "'" for s in items)
    return f"@({quoted})"


def _filetime(dt) -> int:
    """datetime UTC -> FILETIME (số 100ns từ 1601-01-01) cho filter lastLogonTimestamp."""
    epoch = datetime(1601, 1, 1, tzinfo=timezone.utc)
    return int((dt - epoch).total_seconds() * 10**7)


def _build_enum_script(domain: str, stale_days: int, search_base: str = "") -> str:
    """Script liệt kê computer trong AD — mỗi máy 1 dòng JSON (NDJSON).

    search_base: DN của OU (vd 'OU=BPVN超盈,DC=bestpacific,DC=com') — chỉ quét site đó;
    rỗng = cả domain. DN có thể chứa ký tự ngoài ASCII (tên OU tiếng Trung) — đi qua
    -EncodedCommand UTF-16LE nên không vỡ.
    """
    ldap_path = f"LDAP://{domain}"
    if search_base:
        ldap_path += "/" + search_base.replace("'", "''")
    clauses = "(objectCategory=computer)(!(userAccountControl:1.2.840.113556.1.4.803:=2))"
    if stale_days > 0:
        ft = _filetime(datetime.now(timezone.utc) - timedelta(days=stale_days))
        clauses += f"(lastLogonTimestamp>={ft})"
    return _CRED_PROLOG + f"""
try {{
  if ($cred) {{
    $root = New-Object System.DirectoryServices.DirectoryEntry('{ldap_path}', $dsUser, $dsPass)
  }} else {{
    $root = New-Object System.DirectoryServices.DirectoryEntry('{ldap_path}')
  }}
  $null = $root.NativeObject  # ép bind ngay để bắt lỗi sai domain/mật khẩu
}} catch {{
  @{{error='bind: ' + $_.Exception.Message}} | ConvertTo-Json -Compress
  exit
}}
try {{
  $s = New-Object System.DirectoryServices.DirectorySearcher($root, '(&{clauses})')
  $s.PageSize = 1000
  $null = $s.PropertiesToLoad.AddRange(@('name','dnshostname','operatingsystem','operatingsystemversion','lastlogontimestamp'))
  # bind LDAP là lazy — sai mật khẩu chỉ nổ ở FindAll(), nên phải catch ở đây
  foreach ($r in $s.FindAll()) {{
    $p = $r.Properties
    $llt = $null
    if ($p['lastlogontimestamp'].Count) {{
      $llt = [DateTime]::FromFileTimeUtc([int64]$p['lastlogontimestamp'][0]).ToString('s')
    }}
    @{{name=[string]($p['name'] | Select-Object -First 1)
       fqdn=[string]($p['dnshostname'] | Select-Object -First 1)
       os_ad=[string]($p['operatingsystem'] | Select-Object -First 1)
       last_logon=$llt}} | ConvertTo-Json -Compress
  }}
}} catch {{
  @{{error='search: ' + $_.Exception.Message}} | ConvertTo-Json -Compress
  exit
}}
'{{"done":true}}'
"""


def list_sites(domain: str, username: str = "", password: str = "", log_cb=None) -> list[dict]:
    """Liệt kê OU gốc của domain (mỗi site PFVN = 1 OU gốc, vd BPVN超盈 / ZPVN质品).

    Trả [{"name", "dn"}] sort theo tên — UI đổ vào dropdown Site/OU. Credential như scan():
    rỗng = user hiện tại.
    """
    script = _CRED_PROLOG + f"""
try {{
  if ($cred) {{
    $root = New-Object System.DirectoryServices.DirectoryEntry('LDAP://{domain}', $dsUser, $dsPass)
  }} else {{
    $root = New-Object System.DirectoryServices.DirectoryEntry('LDAP://{domain}')
  }}
  $s = New-Object System.DirectoryServices.DirectorySearcher($root, '(objectCategory=organizationalUnit)')
  $s.SearchScope = 'OneLevel'
  $s.PageSize = 1000
  $null = $s.PropertiesToLoad.AddRange(@('ou','distinguishedname'))
  foreach ($r in $s.FindAll()) {{
    @{{name=[string]($r.Properties['ou'] | Select-Object -First 1)
       dn=[string]$r.Properties['distinguishedname'][0]}} | ConvertTo-Json -Compress
  }}
}} catch {{
  @{{error=$_.Exception.Message}} | ConvertTo-Json -Compress
  exit
}}
'{{"done":true}}'
"""
    env = {_ENV_USER: username, _ENV_PASS: password} if username else None
    sites: list[dict] = []
    errors: list[str] = []

    def _on_obj(obj):
        if obj.get("error"):
            errors.append(obj["error"])
        elif obj.get("dn"):
            sites.append({"name": obj.get("name") or obj["dn"], "dn": obj["dn"]})

    rc, raw = ps.stream_ps_ndjson(script, _on_obj, env_extra=env, timeout=120)
    if errors:
        raise RuntimeError(f"Không liệt kê được OU: {errors[0]}")
    if rc != 0 and not sites:
        detail = "; ".join(raw[-3:]) if raw else f"PowerShell exit {rc}"
        raise RuntimeError(f"Không liệt kê được OU: {detail}")
    if log_cb:
        log_cb(f"Tìm thấy {len(sites)} OU gốc.")
    return sorted(sites, key=lambda s: s["name"].lower())


def _build_collect_block() -> str:
    """Scriptblock chạy TRÊN máy đích — chỉ thu thập dữ liệu thô, không phán định.

    Danh sách thư mục/keyword sinh từ hằng số licensing_common/office_service để luật
    phát hiện chỉ nằm một chỗ. Mỗi section try/catch riêng (quy ước ps.py).
    """
    crack_dirs = _ps_str_array(CRACK_DIRS)
    task_kw = _ps_str_array(CRACK_TASK_KEYWORDS)
    svc_kw = _ps_str_array(CRACK_SERVICE_KEYWORDS)
    ohook_subdirs = _ps_str_array(office_service.OHOOK_SUBDIRS)
    return f"""{{
  $r = @{{ hostname = $env:COMPUTERNAME }}
  try {{
    $cv = Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion'
    $r.product_name = $cv.ProductName
    $r.display_version = if ($cv.DisplayVersion) {{ $cv.DisplayVersion }} else {{ $cv.ReleaseId }}
    $r.build = [string]$cv.CurrentBuildNumber
    $r.ubr = [string]$cv.UBR
  }} catch {{ $r.os_error = $_.Exception.Message }}
  try {{
    $p = Get-CimInstance -Query "SELECT Name,Description,LicenseStatus,PartialProductKey,KeyManagementServiceMachine,DiscoveredKeyManagementServiceMachineName,GracePeriodRemaining FROM SoftwareLicensingProduct WHERE ApplicationID='{WINDOWS_APP_ID}' AND PartialProductKey IS NOT NULL"
    $p = @($p)
    if ($p.Count -gt 1) {{ $lic = @($p | Where-Object LicenseStatus -eq 1); if ($lic) {{ $p = $lic }} }}
    if ($p) {{
      $p = $p[0]
      $r.edition = $p.Name
      $r.license_status = [int]$p.LicenseStatus
      $r.description = $p.Description
      $r.partial_key = $p.PartialProductKey
      $r.grace_minutes = [int]$p.GracePeriodRemaining
      $r.kms_host = if ($p.KeyManagementServiceMachine) {{ $p.KeyManagementServiceMachine }} else {{ $p.DiscoveredKeyManagementServiceMachineName }}
    }}
    $svc = Get-CimInstance SoftwareLicensingService
    if (-not $r.kms_host -and $svc.KeyManagementServiceMachine) {{ $r.kms_host = $svc.KeyManagementServiceMachine }}
    $r.bios_oem_key_present = [bool]$svc.OA3xOriginalProductKey
  }} catch {{ $r.lic_error = $_.Exception.Message }}
  $traces = @()
  foreach ($d in {crack_dirs}) {{
    $x = [Environment]::ExpandEnvironmentVariables($d)
    if ($x -notmatch '%' -and (Test-Path $x)) {{ $traces += @{{kind='folder'; detail=$x}} }}
  }}
  try {{
    foreach ($t in Get-ScheduledTask -ErrorAction Stop) {{
      $n = $t.TaskName.ToLower()
      foreach ($k in {task_kw}) {{ if ($n.Contains($k)) {{ $traces += @{{kind='task'; detail=$t.TaskName}}; break }} }}
    }}
  }} catch {{}}
  try {{
    foreach ($s in Get-CimInstance Win32_Service) {{
      $txt = ("{{0}} {{1}} {{2}}" -f $s.Name, $s.DisplayName, $s.PathName).ToLower()
      foreach ($k in {svc_kw}) {{ if ($txt.Contains($k)) {{ $traces += @{{kind='service'; detail="$($s.Name) ($($s.PathName))"}}; break }} }}
    }}
  }} catch {{}}
  $r.traces = $traces
  # ---- Office ----
  $installs = @()
  try {{
    $c2r = Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Office\\ClickToRun\\Configuration' -ErrorAction Stop
    if ($c2r.ProductReleaseIds) {{
      $installs += @{{kind='C2R'; name='Microsoft Office (Click-to-Run)'
                      products=@($c2r.ProductReleaseIds -split ',' | Where-Object {{$_}})
                      version=[string]$c2r.VersionToReport}}
    }}
  }} catch {{}}
  if (-not $installs) {{
    try {{
      foreach ($u in @('HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',
                       'HKLM:\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*')) {{
        foreach ($e in Get-ItemProperty $u -ErrorAction SilentlyContinue) {{
          if ($e.DisplayName -match '^Microsoft (Office|Visio|Project|365)') {{
            $installs += @{{kind='MSI'; name=[string]$e.DisplayName; products=@(); version=[string]$e.DisplayVersion}}
          }}
        }}
      }}
    }} catch {{}}
  }}
  if (-not $installs) {{
    foreach ($base in @($env:ProgramFiles, ${{env:ProgramFiles(x86)}})) {{
      if (-not $base) {{ continue }}
      foreach ($sub in @('Office16','Office15','Office14')) {{
        $d = Join-Path $base "Microsoft Office\\$sub"
        if ((Test-Path (Join-Path $d 'WINWORD.EXE')) -or (Test-Path (Join-Path $d 'EXCEL.EXE'))) {{
          $installs += @{{kind='MSI'; name="Microsoft Office ($sub)"; products=@(); version=''}}
          break
        }}
      }}
    }}
  }}
  $r.office_installs = $installs
  try {{
    $r.office_spp = @(Get-CimInstance -Query "SELECT Name,Description,LicenseFamily,LicenseStatus,ProductKeyChannel,PartialProductKey,KeyManagementServiceMachine,DiscoveredKeyManagementServiceMachineName,GracePeriodRemaining FROM SoftwareLicensingProduct WHERE ApplicationID='{office_service.OFFICE_APP_ID}' AND PartialProductKey IS NOT NULL" |
      ForEach-Object {{
        @{{name=$_.Name; family=[string]$_.LicenseFamily; status=[int]$_.LicenseStatus
           channel=[string]$_.ProductKeyChannel; description=[string]$_.Description
           partial_key=$_.PartialProductKey
           kms_host=$(if ($_.KeyManagementServiceMachine) {{ $_.KeyManagementServiceMachine }} else {{ $_.DiscoveredKeyManagementServiceMachineName }})
           grace_minutes=[int]$_.GracePeriodRemaining}}
      }})
  }} catch {{ $r.office_spp_error = $_.Exception.Message }}
  $otr = @()
  foreach ($base in @($env:ProgramFiles, ${{env:ProgramFiles(x86)}})) {{
    if (-not $base) {{ continue }}
    foreach ($sub in {ohook_subdirs}) {{
      $d = Join-Path $base $sub
      if (Test-Path $d) {{
        foreach ($f in Get-ChildItem (Join-Path $d 'sppc*.dll') -ErrorAction SilentlyContinue) {{
          $otr += @{{kind='ohook'; detail="$($f.FullName) ($($f.Length) bytes — sppc*.dll không bao giờ nằm trong thư mục Office hợp lệ)"}}
        }}
      }}
    }}
  }}
  $r.office_traces = $otr
  # vNext: phiên WinRM chạy bằng tài khoản quét nên KHÔNG dùng %LOCALAPPDATA% — quét mọi profile
  $vfiles = 0; $vusers = @()
  try {{
    foreach ($prof in Get-ChildItem 'C:\\Users' -Directory -ErrorAction Stop) {{
      $licDir = Join-Path $prof.FullName 'AppData\\Local\\Microsoft\\Office\\Licenses'
      if (Test-Path $licDir) {{
        $n = @(Get-ChildItem $licDir -Recurse -File -ErrorAction SilentlyContinue).Count
        if ($n -gt 0) {{ $vfiles += $n; $vusers += $prof.Name }}
      }}
    }}
  }} catch {{}}
  $r.vnext_files = $vfiles
  $r.vnext_users = $vusers
  [pscustomobject]$r
}}"""


def _build_batch_script(hosts: list[str], throttle: int) -> str:
    """Script 1 batch: ping song song -> Invoke-Command fan-out, output NDJSON từng máy."""
    targets = _ps_str_array(hosts)
    block = _build_collect_block()
    return _CRED_PROLOG + f"""
$targets = {targets}
$jobs = foreach ($t in $targets) {{ Test-Connection $t -Count 1 -AsJob }}
$null = Wait-Job $jobs -Timeout 30
$alive = @()
for ($i = 0; $i -lt $targets.Count; $i++) {{
  $ok = @(Receive-Job $jobs[$i] -ErrorAction SilentlyContinue | Where-Object {{$_.StatusCode -eq 0}}).Count -gt 0
  if ($ok) {{ $alive += $targets[$i] }}
  else {{ @{{hostname=$targets[$i]; online=$false}} | ConvertTo-Json -Compress }}
}}
$block = {block}
if ($alive.Count -gt 0) {{
  $opt = New-PSSessionOption -OpenTimeout 15000 -OperationTimeout 120000 -CancelTimeout 5000
  $params = @{{ComputerName=$alive; ScriptBlock=$block; ThrottleLimit={throttle}
               SessionOption=$opt; ErrorAction='SilentlyContinue'; ErrorVariable='errs'}}
  if ($cred) {{ $params.Credential = $cred }}
  Invoke-Command @params | ForEach-Object {{
    $o = $_ | Select-Object * -ExcludeProperty RunspaceId, PSShowComputerName
    $o | ConvertTo-Json -Compress -Depth 6
  }}
  foreach ($e in $errs) {{
    $t = if ($e.TargetObject) {{ [string]$e.TargetObject }} else {{ '?' }}
    @{{hostname=$t; online=$true; winrm_error=$e.Exception.Message}} | ConvertTo-Json -Compress
  }}
}}
'{{"done":true}}'
"""


def _as_list(v) -> list:
    """ConvertTo-Json của PS biến mảng 1 phần tử thành object đơn — chuẩn hoá lại list."""
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _format_os(product_name: str, display_version: str, build: str,
               ubr: str | None) -> tuple[str, str]:
    """(os hiển thị, build) — registry ProductName vẫn ghi 'Windows 10' trên Win11."""
    name = product_name or "?"
    try:
        if int(build or 0) >= 22000:
            name = name.replace("Windows 10", "Windows 11")
    except ValueError:
        pass
    os_text = f"{name} {display_version}".strip() if display_version else name
    build_text = f"{build}.{ubr}" if build and ubr not in (None, "") else (build or "")
    return os_text, build_text


def _empty_row(ad: dict) -> dict:
    return {
        "hostname": ad.get("name") or "?", "fqdn": ad.get("fqdn") or "",
        "online": None, "winrm_ok": None,
        "os": ad.get("os_ad") or "", "os_version": "", "build": "",
        "edition": None, "license_status": None, "license_status_text": "?",
        "channel": "?", "partial_key": None, "kms_host": None,
        "verdict": None, "reasons": [], "traces": [],
        "office_name": None, "office_version": None, "office_products": [],
        "office_verdict": None, "office_reasons": [],
        "error": None, "last_logon": ad.get("last_logon"),
    }


def _analyze(raw: dict, ad: dict) -> dict:
    """1 object NDJSON từ batch -> row chuẩn; phán định bằng luật local."""
    row = _empty_row(ad)

    if raw.get("online") is False:
        row.update(online=False, winrm_ok=False, error="Không ping được (tắt máy?)")
        return row
    if raw.get("winrm_error"):
        row.update(online=True, winrm_ok=False, error=f"WinRM: {raw['winrm_error']}")
        return row

    row.update(online=True, winrm_ok=True)
    if raw.get("hostname"):
        row["hostname"] = raw["hostname"]

    # --- Windows ---
    os_text, build_text = _format_os(
        raw.get("product_name") or "", raw.get("display_version") or "",
        raw.get("build") or "", raw.get("ubr"),
    )
    row.update(os=os_text, os_version=raw.get("display_version") or "", build=build_text)

    status = raw.get("license_status")
    info = {
        "license_status": status,
        "license_status_text": LICENSE_STATUS_TEXT.get(status, f"Không rõ ({status})")
                               if status is not None else "?",
        "channel": parse_channel(raw.get("description") or ""),
        "kms_host": raw.get("kms_host") or None,
        "bios_oem_key_present": bool(raw.get("bios_oem_key_present")),
    }
    traces = [t for t in _as_list(raw.get("traces")) if isinstance(t, dict)]
    kms_trace = classify_kms_host(info["kms_host"])
    if kms_trace:
        traces.append(kms_trace)
    verdict, reasons = decide_windows_verdict(info, traces)
    row.update(
        edition=raw.get("edition"), license_status=status,
        license_status_text=info["license_status_text"], channel=info["channel"],
        partial_key=raw.get("partial_key"), kms_host=info["kms_host"],
        verdict=verdict, reasons=reasons, traces=traces,
    )
    if raw.get("lic_error"):
        row["reasons"].append(f"Không đọc được licensing: {raw['lic_error']}")

    # --- Office ---
    installs = [i for i in _as_list(raw.get("office_installs")) if isinstance(i, dict)]
    spp = [p for p in _as_list(raw.get("office_spp")) if isinstance(p, dict)]
    for p in spp:
        p_status = p.get("status")
        p.setdefault("status_text", LICENSE_STATUS_TEXT.get(p_status, f"Không rõ ({p_status})")
                     if p_status is not None else "?")
        if not p.get("channel"):
            p["channel"] = parse_channel(p.get("description") or "")
        p["verdict"], p["reasons"] = office_service.decide_office_product(p)
        p["partial_key"] = f"…-{p['partial_key']}" if p.get("partial_key") else ""
    office_traces = [t for t in _as_list(raw.get("office_traces")) if isinstance(t, dict)]
    vnext = {"present": (raw.get("vnext_files") or 0) > 0,
             "license_files": raw.get("vnext_files") or 0,
             "detail": f"License vNext: {raw.get('vnext_files') or 0} file "
                       f"(user: {', '.join(_as_list(raw.get('vnext_users'))) or '—'})"}
    o_verdict, o_reasons = office_service.decide_office_overall(installs, spp, office_traces, vnext)
    first = installs[0] if installs else {}
    row.update(
        office_name=first.get("name"), office_version=first.get("version"),
        office_products=spp, office_verdict=o_verdict, office_reasons=o_reasons,
    )
    return row


def summarize(computers: list[dict]) -> dict:
    """Đếm verdict Windows + Office cho summary/DB."""
    s = {"total": len(computers), "genuine": 0, "pirated": 0, "suspect": 0,
         "unactivated": 0, "offline": 0, "winrm_failed": 0,
         "office_genuine": 0, "office_pirated": 0, "office_suspect": 0,
         "office_unactivated": 0, "office_not_installed": 0}
    for c in computers:
        if c["online"] is False:
            s["offline"] += 1
        elif c["verdict"] is None:
            s["winrm_failed"] += 1
        else:
            s[c["verdict"]] += 1
        if c.get("office_verdict"):
            s[f"office_{c['office_verdict']}"] += 1
    return s


def scan(domain: str, username: str = "", password: str = "", stale_days: int = 60,
         host_filter: str = "", search_base: str = "", throttle: int = 16,
         progress_cb=None, log_cb=None, cancel_event=None) -> dict:
    """Quét domain: liệt kê AD -> WinRM từng máy -> phán định -> lưu DB.

    search_base: DN của OU site (rỗng = cả domain) — xem list_sites().
    Trả {"domain", "search_base", "computers": [row...], "summary", "partial"}.
    partial=True khi bị Dừng giữa chừng (kết quả chỉ gồm các máy đã quét xong).
    """
    def report(pct, msg):
        if progress_cb:
            progress_cb(pct)
        if log_cb:
            log_cb(msg)

    env = {_ENV_USER: username, _ENV_PASS: password} if username else None

    # --- 1. Liệt kê AD ---
    site_note = f", site {search_base.split(',')[0]}" if search_base else ""
    report(2, f"Đang liệt kê máy trong AD ({domain}{site_note})…")
    ad_rows: list[dict] = []
    enum_error: list[str] = []

    def _on_enum(obj):
        if obj.get("error"):
            enum_error.append(obj["error"])
        elif obj.get("name"):
            ad_rows.append(obj)

    rc, raw = ps.stream_ps_ndjson(
        _build_enum_script(domain, stale_days, search_base), _on_enum,
        env_extra=env, cancel_event=cancel_event, timeout=300,
    )
    if enum_error:
        raise RuntimeError(
            "Không truy cập được AD (sai domain, tài khoản/mật khẩu, hoặc OU không tồn tại?): "
            f"{enum_error[0]}"
        )
    if rc != 0 and not ad_rows:
        detail = "; ".join(raw[-3:]) if raw else f"PowerShell exit {rc}"
        raise RuntimeError(f"Liệt kê AD thất bại: {detail}")

    if host_filter:
        pat = host_filter.lower() if any(ch in host_filter for ch in "*?[") \
            else f"*{host_filter.lower()}*"
        ad_rows = [r for r in ad_rows
                   if fnmatch.fnmatch((r.get("name") or "").lower(), pat)
                   or fnmatch.fnmatch((r.get("fqdn") or "").lower(), pat)]
    report(12, f"AD trả về {len(ad_rows)} máy (sau lọc).")

    # --- 2. Quét từng batch ---
    by_host: dict[str, dict] = {}
    for r in ad_rows:
        for key in (r.get("name"), r.get("fqdn")):
            if key:
                by_host[key.lower()] = r
                by_host[key.split(".")[0].lower()] = r

    computers: list[dict] = []
    seen: set[str] = set()
    total = len(ad_rows)
    partial = False

    def _on_result(obj):
        if obj.get("done"):
            return
        key = (obj.get("PSComputerName") or obj.get("hostname") or "").lower()
        ad = by_host.get(key) or by_host.get(key.split(".")[0], {})
        row = _analyze(obj, ad)
        computers.append(row)
        seen.add((ad.get("name") or row["hostname"]).lower())
        if progress_cb and total:
            progress_cb(15 + int(82 * len(computers) / total))
        if log_cb:
            state = row["verdict"] or ("offline" if row["online"] is False else "lỗi WinRM")
            log_cb(f"{row['hostname']}: {state}")

    for i in range(0, total, _BATCH_SIZE):
        if cancel_event and cancel_event.is_set():
            partial = True
            break
        batch = ad_rows[i:i + _BATCH_SIZE]
        hosts = [r.get("fqdn") or r["name"] for r in batch]
        timeout = 60 + math.ceil(len(hosts) / max(throttle, 1)) * 150
        rc, raw = ps.stream_ps_ndjson(
            _build_batch_script(hosts, throttle), _on_result,
            env_extra=env, cancel_event=cancel_event, timeout=timeout,
        )
        if rc == -1:  # cancel hoặc timeout batch
            partial = True
            if cancel_event and cancel_event.is_set():
                break
            if log_cb:
                log_cb(f"Batch {i // _BATCH_SIZE + 1} quá thời gian — bỏ qua máy chưa trả lời.")
        elif rc != 0 and raw and log_cb:
            log_cb(f"PowerShell cảnh báo: {raw[-1]}")

    # Máy trong AD nhưng không có kết quả (batch timeout/cancel chưa tới lượt)
    if not partial:
        for r in ad_rows:
            if (r.get("name") or "").lower() not in seen:
                row = _empty_row(r)
                row["error"] = "Không nhận được kết quả (timeout?)"
                computers.append(row)

    computers.sort(key=lambda c: c["hostname"].lower())
    summary = summarize(computers)
    report(98, "Đang lưu lịch sử…")
    result = {"domain": domain, "search_base": search_base, "computers": computers,
              "summary": summary, "partial": partial}
    try:
        db.save_domain_scan(domain, summary, {"computers": computers, "partial": partial,
                                              "search_base": search_base})
    except Exception as exc:
        if log_cb:
            log_cb(f"Không lưu được lịch sử: {exc}")
    report(100, "Xong.")
    return result


_CSV_COLUMNS = [
    "hostname", "fqdn", "online", "winrm_ok", "os", "os_version", "build", "edition",
    "license_status_text", "channel", "partial_key", "kms_host", "verdict", "reasons",
    "office_name", "office_version", "office_verdict", "office_reasons",
    "error", "last_logon",
]


def export_csv(computers: list[dict], path: str) -> None:
    """Xuất kết quả ra CSV (utf-8-sig — Excel mở tiếng Việt không vỡ)."""
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(_CSV_COLUMNS)
        for c in computers:
            row = []
            for col in _CSV_COLUMNS:
                v = c.get(col)
                row.append("; ".join(str(x) for x in v) if isinstance(v, list) else v)
            w.writerow(row)


if __name__ == "__main__":
    import getpass
    import os
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    # python -m app.services.domain_scan_service [host_filter] [search_base_DN]
    flt = sys.argv[1] if len(sys.argv) > 1 else ""
    base = sys.argv[2] if len(sys.argv) > 2 else ""
    dom = os.environ.get("USERDNSDOMAIN", "")
    if not dom:
        dom = input("Domain: ").strip()
    user = input(f"Tài khoản (trống = {os.environ.get('USERNAME')} hiện tại): ").strip()
    pwd = getpass.getpass("Mật khẩu: ") if user else ""
    res = scan(dom, user, pwd, host_filter=flt, search_base=base, log_cb=print)
    print(json.dumps(res["summary"], indent=2, ensure_ascii=False))
    for c in res["computers"]:
        print(f"- {c['hostname']}: win={c['verdict']} office={c['office_verdict']}"
              f" os={c['os']} err={c['error']}")

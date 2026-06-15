# Build bo cai PFVN Check Win - 1 lenh: .\build.ps1
# Thu tu: clean -> (sinh icon neu thieu) -> PyInstaller (onedir) -> Inno Setup (ISCC).
# Yeu cau: .venv da cai requirements.txt + requirements-build.txt; Inno Setup 6.
# Luu y: file nay giu ASCII-only (PowerShell 5.1 doc UTF-8 khong BOM thanh ANSI).
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $py)) { throw "Khong thay .venv - chay: python -m venv .venv; .venv\Scripts\python -m pip install -r requirements.txt -r requirements-build.txt" }

# 1. Clean
foreach ($d in "build", "dist") {
    $p = Join-Path $root $d
    if (Test-Path $p) { Remove-Item $p -Recurse -Force }
}

# 2. Icon (commit san; chi sinh lai neu thieu)
if (-not (Test-Path (Join-Path $root "assets\checkwin.ico"))) {
    & $py (Join-Path $root "tools\make_icon.py")
    if ($LASTEXITCODE -ne 0) { throw "Sinh icon that bai" }
}

# 3. PyInstaller
& $py -m PyInstaller (Join-Path $root "pfvn_checkwin.spec") --noconfirm --distpath (Join-Path $root "dist") --workpath (Join-Path $root "build")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller that bai" }
$exe = Join-Path $root "dist\PFVN_CheckWin\PFVN_CheckWin.exe"
if (-not (Test-Path $exe)) { throw "Khong thay $exe sau khi build" }

# 4. Inno Setup (winget khong admin cai per-user vao LOCALAPPDATA)
$iscc = @(
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Khong thay ISCC.exe - cai: winget install -e JRSoftware.InnoSetup --source winget" }
& $iscc (Join-Path $root "installer\checkwin.iss")
if ($LASTEXITCODE -ne 0) { throw "ISCC that bai" }

# Output giu nhieu ban cu -> lay file moi nhat (vua build xong)
$setup = Get-Item (Join-Path $root "installer\Output\PFVN_CheckWin_Setup_*.exe") |
    Sort-Object LastWriteTime | Select-Object -Last 1
Write-Host ""
Write-Host ("==> Bo cai: {0} ({1:N1} MB)" -f $setup.FullName, ($setup.Length / 1MB))

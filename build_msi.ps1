# Build MSI PFVN Check Win - phuc vu deploy tu dong qua GPO: .\build_msi.ps1
# Yeu cau: (1) da chay .\build.ps1 (hoac it nhat buoc PyInstaller) de co dist\PFVN_CheckWin;
#          (2) WiX Toolset 3.14: winget install -e WiXToolset.WiXToolset --source winget
#              (KHONG dung WiX v5+ - doi phi OSMF cho to chuc)
# Thu tu: heat (harvest dist) -> candle (compile) -> light (link ra .msi).
# Version doc tu installer\checkwin.iss (MyAppVersion) - mot nguon duy nhat voi ban exe.
# Luu y: file nay giu ASCII-only (PowerShell 5.1 doc UTF-8 khong BOM thanh ANSI).
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

# 1. Dist tu PyInstaller phai co san (build.ps1 lo phan nay)
$dist = Join-Path $root "dist\PFVN_CheckWin"
if (-not (Test-Path (Join-Path $dist "PFVN_CheckWin.exe"))) { throw "Khong thay $dist\PFVN_CheckWin.exe - chay .\build.ps1 truoc" }

# 2. Doc version tu checkwin.iss de MSI luon khop bo cai exe
$issLine = Select-String -Path (Join-Path $root "installer\checkwin.iss") -Pattern '#define MyAppVersion "([0-9.]+)"'
if (-not $issLine) { throw "Khong doc duoc MyAppVersion tu installer\checkwin.iss" }
$ver = $issLine.Matches[0].Groups[1].Value

# 3. Tim WiX 3.x bin
$wixBin = @(
    (Join-Path ${env:ProgramFiles(x86)} "WiX Toolset v3.14\bin"),
    (Join-Path $env:ProgramFiles "WiX Toolset v3.14\bin")
) | Where-Object { Test-Path (Join-Path $_ "heat.exe") } | Select-Object -First 1
if (-not $wixBin) { throw "Khong thay WiX 3.14 - cai: winget install -e WiXToolset.WiXToolset --source winget" }

# 4. Thu muc lam viec rieng (khong dung chung build\ cua PyInstaller)
$work = Join-Path $root "build_msi_tmp"
if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory $work | Out-Null

# 5. heat: harvest toan bo dist thanh ComponentGroup "AppFiles"
#    -srd bo thu muc goc, -dr gan vao INSTALLFOLDER, -gg sinh GUID, -sfrag 1 fragment,
#    -var dung bien nguon de candle/light tu tim file
& (Join-Path $wixBin "heat.exe") dir $dist -cg AppFiles -dr INSTALLFOLDER `
    -srd -sreg -scom -gg -g1 -sfrag -var var.DistDir -nologo `
    -out (Join-Path $work "harvest.wxs")
if ($LASTEXITCODE -ne 0) { throw "heat that bai" }

# 6. candle: compile ca 2 wxs
& (Join-Path $wixBin "candle.exe") -nologo -arch x64 `
    "-dAppVersion=$ver" "-dDistDir=$dist" `
    (Join-Path $root "installer\checkwin.wxs") (Join-Path $work "harvest.wxs") `
    -out "$work\"
if ($LASTEXITCODE -ne 0) { throw "candle that bai" }

# 7. light: link ra MSI. Suppress ICE38/43/57: shortcut Start Menu per-machine voi
#    KeyPath HKLM la pattern chuan cho goi cai may cong ty (ICE viet cho app per-user).
$out = Join-Path $root ("installer\Output\PFVN_CheckWin_{0}.msi" -f $ver)
& (Join-Path $wixBin "light.exe") -nologo -spdb `
    -sice:ICE38 -sice:ICE43 -sice:ICE57 `
    (Join-Path $work "checkwin.wixobj") (Join-Path $work "harvest.wixobj") `
    -o $out
if ($LASTEXITCODE -ne 0) { throw "light that bai" }

Remove-Item $work -Recurse -Force

$msi = Get-Item $out
Write-Host ""
Write-Host ("==> MSI: {0} ({1:N1} MB)" -f $msi.FullName, ($msi.Length / 1MB))
Write-Host "    Cai im lang thu cong: msiexec /i `"$($msi.Name)`" /qn"
Write-Host "    GPO: Computer Config > Policies > Software Settings > Software installation > Assigned"

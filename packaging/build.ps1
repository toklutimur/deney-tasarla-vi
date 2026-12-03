# Build Deney Tasarla Vi: PyInstaller onedir -> frozen self-test -> Inno Setup installer.
#
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1 [-Version 2.0.0] [-SkipSelfTest]
#
# Output: dist\DeneyTasarlaVi-Setup-<version>.exe
# Needs:  python with PySide6, matplotlib, openpyxl, numpy, scipy, pyinstaller;
#         Inno Setup 6 (winget install --id JRSoftware.InnoSetup -e --scope user).
param(
    [string]$Version = "",
    [switch]$SkipSelfTest
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Invoke-Checked([string]$What, [scriptblock]$Block) {
    Write-Host "==> $What"
    & $Block
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)" }
}

if (-not $Version) {
    $Version = (& python -c "import doe_gui; print(doe_gui.__version__)").Trim()
    if ($LASTEXITCODE -ne 0 -or -not $Version) { throw "cannot read doe_gui.__version__" }
}
Write-Host "Deney Tasarla Vi $Version"

if (-not (Test-Path "packaging\deney_tasarla_vi.ico")) {
    Invoke-Checked "icon" { python packaging\make_icon.py }
}

$Dist = Join-Path $Root "build\pyinstaller\dist"
$Work = Join-Path $Root "build\pyinstaller\work"
Invoke-Checked "PyInstaller" {
    python -m PyInstaller --noconfirm --clean --log-level WARN --distpath $Dist --workpath $Work packaging\DeneyTasarlaVi.spec
}
$Exe = Join-Path $Dist "DeneyTasarlaVi\DeneyTasarlaVi.exe"
if (-not (Test-Path $Exe)) { throw "PyInstaller did not produce $Exe" }

if (-not $SkipSelfTest) {
    # the exe is windowed: Start-Process -Wait is the only way to get its exit code
    $Report = Join-Path $Root "build\selftest-frozen.json"
    Remove-Item $Report -ErrorAction SilentlyContinue
    Write-Host "==> frozen self-test"
    $p = Start-Process -FilePath $Exe -ArgumentList @("--selftest", "`"$Report`"") -Wait -PassThru
    if (-not (Test-Path $Report)) { throw "frozen self-test wrote no report (exit code $($p.ExitCode))" }
    $r = Get-Content $Report -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($p.ExitCode -ne 0 -or -not $r.ok) {
        Get-Content $Report -Encoding UTF8 | Write-Host
        throw "frozen self-test failed (exit code $($p.ExitCode))"
    }
    Write-Host "    self-test ok in $($r.seconds) s (frozen=$($r.frozen))"
}

$Candidates = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
)
$Iscc = $Candidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $Iscc) {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $Iscc = $cmd.Source }
}
if (-not $Iscc) { throw "Inno Setup 6 (ISCC.exe) not found: winget install --id JRSoftware.InnoSetup -e --scope user" }

# the installer's licence page: LICENSE with a UTF-8 BOM (see installer.iss)
New-Item -ItemType Directory -Force (Join-Path $Root "build") | Out-Null
$Lic = Get-Content (Join-Path $Root "LICENSE") -Raw -Encoding UTF8
[System.IO.File]::WriteAllText((Join-Path $Root "build\LICENSE.txt"), $Lic, (New-Object System.Text.UTF8Encoding($true)))
Invoke-Checked "Inno Setup" { & $Iscc /Q "/DMyAppVersion=$Version" packaging\installer.iss }
$Setup = Join-Path $Root "dist\DeneyTasarlaVi-Setup-$Version.exe"
if (-not (Test-Path $Setup)) { throw "installer not found: $Setup" }
$mb = [math]::Round((Get-Item $Setup).Length / 1MB, 1)
Write-Host "OK: $Setup ($mb MB)"

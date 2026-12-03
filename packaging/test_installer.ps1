# Silent install / start / self-test / uninstall check for the built installer.
#
#   powershell -ExecutionPolicy Bypass -File packaging\test_installer.ps1 [-Version 2.0.0]
#
# Installs per user, checks the exe, Start-menu shortcut and .doeproj association,
# starts the app and requires it to stay alive 5 s, runs the frozen --selftest from the
# installed copy (fit, optimise, PDF/HTML report), then uninstalls silently and checks that
# everything is gone. Exits non-zero on the first failed check. Writes build\installer-test.json.
# Default version: doe_gui.__version__ (same as build.ps1).
param([string]$Version = "")
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $Version) {
    Push-Location $Root
    $Version = (& python -c "import doe_gui; print(doe_gui.__version__)").Trim()
    Pop-Location
    if (-not $Version) { throw "cannot read doe_gui.__version__" }
}
$Setup = Join-Path $Root "dist\DeneyTasarlaVi-Setup-$Version.exe"
$App = Join-Path $env:LOCALAPPDATA "Programs\Deney Tasarla Vi"
$Exe = Join-Path $App "DeneyTasarlaVi.exe"
$Lnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Deney Tasarla Vi.lnk"
$Assoc = "HKCU:\Software\Classes\.doeproj"
$Out = [ordered]@{ setup = $Setup }

function Check([string]$Name, [bool]$Ok) {
    $Out[$Name] = $Ok
    Write-Host ("{0,-34} {1}" -f $Name, $(if ($Ok) { "OK" } else { "FAIL" }))
    if (-not $Ok) {
        $Out | ConvertTo-Json | Set-Content (Join-Path $Root "build\installer-test.json") -Encoding UTF8
        throw "check failed: $Name"
    }
}

if (-not (Test-Path $Setup)) { throw "installer not found: $Setup (run packaging\build.ps1)" }
New-Item -ItemType Directory -Force (Join-Path $Root "build") | Out-Null
$log = Join-Path $Root "build\install.log"
$p = Start-Process -FilePath $Setup -ArgumentList @("/VERYSILENT", "/CURRENTUSER", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$log`"") -Wait -PassThru
Check "installer_exit_0" ($p.ExitCode -eq 0)
Check "exe_installed" (Test-Path $Exe)
Check "start_menu_shortcut" (Test-Path $Lnk)
$cmd = (Get-ItemProperty "HKCU:\Software\Classes\DeneyTasarlaVi.Project\shell\open\command" -ErrorAction SilentlyContinue).'(default)'
Check "doeproj_association" (((Get-ItemProperty $Assoc -ErrorAction SilentlyContinue).'(default)' -eq "DeneyTasarlaVi.Project") -and ($cmd -like "*DeneyTasarlaVi.exe*%1*"))

# first start after install is slow (imports + on-access AV scan of fresh files): wait for the
# main window (title "<project> - Deney Tasarla Vi"; the splash screen is titled just "Deney Tasarla Vi"), then require the app to stay alive 5 s more
$proc = Start-Process -FilePath $Exe -PassThru
$t0 = Get-Date
while (((Get-Date) - $t0).TotalSeconds -lt 90 -and -not $proc.HasExited) {
    Start-Sleep -Milliseconds 250
    $proc.Refresh()
    if ($proc.MainWindowTitle -match '.+\s\S\s+Deney Tasarla Vi$') { break }
}
$Out["main_window_seconds"] = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
$Out["main_window_title"] = $proc.MainWindowTitle
Check "main_window_shown" ($proc.MainWindowTitle -match '.+\s\S\s+Deney Tasarla Vi$')
Start-Sleep -Seconds 5
$proc.Refresh()
Check "app_alive_5s_after_window" (-not $proc.HasExited)
$null = $proc.CloseMainWindow()
if (-not $proc.WaitForExit(10000)) { Stop-Process -Id $proc.Id -Force }

$report = Join-Path $Root "build\selftest-installed.json"
Remove-Item $report -ErrorAction SilentlyContinue
$st = Start-Process -FilePath $Exe -ArgumentList @("--selftest", "`"$report`"") -Wait -PassThru
$r = $null
if (Test-Path $report) { $r = Get-Content $report -Raw -Encoding UTF8 | ConvertFrom-Json }
$Out["selftest"] = $r
Check "installed_selftest_ok" (($st.ExitCode -eq 0) -and $r -and $r.ok -and $r.frozen)

$uninst = Join-Path $App "unins000.exe"
Check "uninstaller_present" (Test-Path $uninst)
$u = Start-Process -FilePath $uninst -ArgumentList @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART") -Wait -PassThru
# the uninstaller copies itself to %TEMP% and finishes there; wait for the folder to go
for ($i = 0; $i -lt 60 -and (Test-Path $Exe); $i++) { Start-Sleep -Milliseconds 500 }
Check "uninstaller_exit_0" ($u.ExitCode -eq 0)
Check "exe_removed" (-not (Test-Path $Exe))
Check "shortcut_removed" (-not (Test-Path $Lnk))
Check "association_removed" (-not (Test-Path "HKCU:\Software\Classes\DeneyTasarlaVi.Project"))
$Out | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $Root "build\installer-test.json") -Encoding UTF8
Write-Host ("main window after {0} s: '{1}'" -f $Out["main_window_seconds"], $Out["main_window_title"])
Write-Host "ALL INSTALLER CHECKS PASSED"

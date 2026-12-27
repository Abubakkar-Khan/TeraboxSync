# Install Terabox Sync for the current user:
#   copies dist\TeraboxSync.exe to %LOCALAPPDATA%\Programs\TeraboxSync and
#   creates Desktop + Start Menu shortcuts.
# Usage:  powershell -ExecutionPolicy Bypass -File tools\install.ps1

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root 'dist\TeraboxSync.exe'
if (-not (Test-Path $source)) {
    throw "dist\TeraboxSync.exe not found. Build it first: pyinstaller --noconfirm --clean TeraboxSync.spec"
}

$installDir = Join-Path $env:LOCALAPPDATA 'Programs\TeraboxSync'
New-Item -ItemType Directory -Force $installDir | Out-Null
$target = Join-Path $installDir 'TeraboxSync.exe'

# Stop a running copy so the file can be replaced.
Get-Process -Name TeraboxSync -ErrorAction SilentlyContinue | ForEach-Object {
    try { $_.CloseMainWindow() | Out-Null } catch {}
}
Start-Sleep -Milliseconds 700
Get-Process -Name TeraboxSync -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 500

Copy-Item $source $target -Force
Write-Host "Installed: $target"

$shell = New-Object -ComObject WScript.Shell
$shortcuts = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Terabox Sync.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'Terabox Sync.lnk')
)
foreach ($path in $shortcuts) {
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $target
    $lnk.WorkingDirectory = $installDir
    $lnk.IconLocation = "$target,0"
    $lnk.Description = 'Mirror a folder to Terabox'
    $lnk.Save()
    Write-Host "Shortcut:  $path"
}

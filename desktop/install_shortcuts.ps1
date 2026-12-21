# Make "Line" shortcuts on the Desktop and in the Start menu (Windows). Run once after setup:
#   powershell -ExecutionPolicy Bypass -File desktop\install_shortcuts.ps1
# The shortcut runs desktop\launch_line.pyw with no console: it starts the backend if needed and shows Line bar.
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $root 'desktop\.venv\Scripts\pythonw.exe'
$launcher = Join-Path $root 'desktop\launch_line.pyw'
$icon = Join-Path $root 'desktop\assets\line.ico'
if (-not (Test-Path $pythonw)) { throw "Missing $pythonw. Create desktop\.venv first (see AGENTS.md)." }

$shell = New-Object -ComObject WScript.Shell
$places = @([Environment]::GetFolderPath('Desktop'), (Join-Path ([Environment]::GetFolderPath('Programs')) ''))
foreach ($dir in $places) {
    $lnk = $shell.CreateShortcut((Join-Path $dir 'Jarvis.lnk'))
    $lnk.TargetPath = $pythonw
    $lnk.Arguments = '"' + $launcher + '"'
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation = "$icon,0"
    $lnk.Description = 'Jarvis: your private agent on every device'
    $lnk.Save()
    Write-Output "made $(Join-Path $dir 'Jarvis.lnk')"
}

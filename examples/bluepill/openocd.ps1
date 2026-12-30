# Starts OpenOCD for STM32CubeIDE and keeps it running; stop it with Ctrl+C.
# Uses the same paths as VS Code: .vscode\settings.json.
$ErrorActionPreference = "Stop"
$text = Get-Content "$PSScriptRoot\.vscode\settings.json" | Where-Object { $_ -notmatch '^\s*//' }
$set = $text -join "`n" | ConvertFrom-Json
$dir = $set.'ethProbe.openocd'
if (-not (Test-Path "$dir\bin\openocd.exe")) { throw "openocd.exe not found in $dir\bin" }
& "$dir\bin\openocd.exe" -s "$dir/share/openocd/scripts" -f "$PSScriptRoot\..\..\firmware\openocd-eth-probe.cfg" `
    -c "set CPUTAPID $($set.'ethProbe.idcode')" -f $set.'ethProbe.target'

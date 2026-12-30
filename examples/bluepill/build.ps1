# Builds build\firmware.elf and .hex with the compiler bundled in STM32CubeIDE.
param([string]$CubeIde = "C:\ST")
$ErrorActionPreference = "Stop"
$gcc = Get-ChildItem "$CubeIde\STM32CubeIDE_*\STM32CubeIDE\plugins\com.st.stm32cube.ide.mcu.externaltools.gnu-tools-for-stm32*win32*\tools\bin\arm-none-eabi-gcc.exe" |
    Sort-Object FullName | Select-Object -Last 1
if (-not $gcc) { throw "arm-none-eabi-gcc.exe not found under $CubeIde" }
Push-Location $PSScriptRoot
try {
    New-Item -ItemType Directory -Force build | Out-Null
    & $gcc.FullName -mcpu=cortex-m3 -mthumb -Og -g3 -ffreestanding -nostartfiles -Wall -Wextra `
        "-Wl,--no-warn-rwx-segments" -T stm32f103c8.ld main.c startup.c -o build/firmware.elf
    if ($LASTEXITCODE) { exit 1 }
    & "$($gcc.DirectoryName)\arm-none-eabi-objcopy.exe" -O ihex build/firmware.elf build/firmware.hex
    if ($LASTEXITCODE) { exit 1 }
    & "$($gcc.DirectoryName)\arm-none-eabi-size.exe" build/firmware.elf
} finally { Pop-Location }

# Builds the firmware with the tools bundled in STM32CubeIDE.
#   .\build.ps1          build
#   .\build.ps1 -StaticIp 192.168.1.50   fixed address instead of DHCP
#   .\build.ps1 -Flash   build, then write it to the board through ST-Link
param([switch]$Flash, [string]$StaticIp = "", [string]$CubeIde = "C:\ST")
$ErrorActionPreference = "Stop"
function Find-Tool($plugin, $exe) {
    $hit = Get-ChildItem "$CubeIde\STM32CubeIDE_*\STM32CubeIDE\plugins\com.st.stm32cube.ide.mcu.externaltools.$plugin*win32*\tools\bin\$exe" |
        Sort-Object FullName | Select-Object -Last 1
    if (-not $hit) { throw "$exe not found under $CubeIde" }
    $hit.DirectoryName
}
$env:PATH = (Find-Tool "gnu-tools-for-stm32" "arm-none-eabi-gcc.exe") + ";" +
            (Find-Tool "cmake" "cmake.exe") + ";" + (Find-Tool "ninja" "ninja.exe") + ";" + $env:PATH
$build = Join-Path $PSScriptRoot "build"
cmake -S $PSScriptRoot -B $build -G Ninja "-DCMAKE_TOOLCHAIN_FILE=$PSScriptRoot/cmake/arm-gcc.cmake" "-DPROBE_STATIC_IP=$StaticIp"
if ($LASTEXITCODE) { exit 1 }
cmake --build $build
if ($LASTEXITCODE) { exit 1 }
if ($Flash) {
    & "C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe" `
        -c port=SWD -w "$build\eth_probe.hex" -v -rst
    if ($LASTEXITCODE) { exit 1 }
}

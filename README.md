<p align="center"><img src="docs/banner.svg" alt="ETH Probe: a PC programs and debugs STM32 and STM8 chips over Ethernet" width="100%"></p>

<p align="center">
  <a href="https://github.com/gokhanpacal/eth-swd-swim-probe/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/gokhanpacal/eth-swd-swim-probe/tests.yml?branch=main&style=for-the-badge&label=Tests"></a>
  <img alt="MCU: STM32F407" src="https://img.shields.io/badge/MCU-STM32F407-38bdf8?style=for-the-badge">
  <img alt="Ethernet: 100 Mbit/s" src="https://img.shields.io/badge/Ethernet-100_Mbit%2Fs-34d399?style=for-the-badge">
  <img alt="CMSIS-DAP over TCP" src="https://img.shields.io/badge/CMSIS--DAP-over_TCP-fbbf24?style=for-the-badge">
  <img alt="Python 3 tools" src="https://img.shields.io/badge/Tools-Python_3-3776ab?style=for-the-badge">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-a78bfa?style=for-the-badge"></a>
</p>

<p align="center"><b>Program and debug STM32 (SWD) and program STM8 (SWIM) from anywhere on your network.</b></p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#wiring">Wiring</a> ·
  <a href="#the-window">Window</a> ·
  <a href="#debugging">Debugging</a> ·
  <a href="#command-line">Command line</a> ·
  <a href="#what-has-been-tested">Tested</a> ·
  <a href="#hardware-notes">Hardware notes</a>
</p>

<p align="center">
  <img src="docs/demo.gif" alt="The ETH Probe window: test the connection, choose a file, program and verify, switch to Turkish and to the light theme" width="560"><br>
  <sub>Test the connection, choose a file, program. Recorded with a simulated chip.</sub>
</p>

## Highlights

| Feature | What it means |
|---|---|
| 🌐 **Works over the network** | Gets its address by DHCP and answers to the name `ETH-PROBE` on Windows |
| 🐞 **Real debugging** | Breakpoints, stepping, watchpoints and variables with OpenOCD and GDB |
| 🧰 **Works in your IDE** | A ready example for VS Code and STM32CubeIDE |
| 🖱️ **One-click programming** | A window for STM8S and STM32F1, with backup and restore, in five languages |
| ⚡ **Writes only what changed** | The tools compare first, then write and verify |
| 📦 **No extra Python packages** | The window and the command line tools need only Python 3 |

## Which chips?

| Chip | Program | Debug | With |
|---|:---:|:---:|---|
| STM32F1 | ✅ | ✅ | Window, command line, OpenOCD |
| Other STM32 | 🔶 | 🔶 | OpenOCD; should work, not tested yet |
| STM8S 003, 005, 103, 105 and 903 | ✅ | ❌ | Window, command line |
| STM8L | ❌ | ❌ | Not supported |

## Quick start

You need an STM32F4DISCOVERY (MB997E) with a DM-STF4BB base board or a LAN8720 module, and on the PC
STM32CubeIDE, STM32CubeProgrammer and the STM32CubeF4 V1.28.3 package.

**1. Build the firmware and write it to the Discovery**

```powershell
.\firmware\build.ps1 -Flash
```

Add `-StaticIp 192.168.1.50` for a fixed address (/24) instead of DHCP.

**2. Connect the network cable and the target**, see [Wiring](#wiring).

**3. Open the window**, type `ETH-PROBE` or the address, and test the connection

```sh
python tools/gui.py
```

> [!WARNING]
> There is no authentication: anyone who can reach TCP port 4441 can control the target. Use a trusted network.

## Wiring

| Target | Probe pin | | LAN8720 module | Probe pin |
|---|---|---|---|---|
| SWCLK | PE8 | | nINT/REFCLK (50 MHz out) | PA1 |
| SWDIO | PE9 | | MDIO | PA2 |
| nRESET | PE10 | | MDC | PC1 |
| SWIM | PE11 | | CRS (CRS_DV) | PA7 |
| GND | GND | | RX0 / RX1 | PC4 / PC5 |
| | | | TX_EN | PB11 |
| | | | TX0 / TX1 | PB12 / PB13 |
| | | | VCC / GND | 3V / GND |

The DM-STF4BB (STM32F4DIS-BB) base board already connects its LAN8720 to these pins, plus nRST on PE2, so only the
target needs wires. PE8 to PE11 are also display data lines there: leave the display off.

> [!IMPORTANT]
> **R27 on the base board must be 22 ohm**, see [Hardware notes](#hardware-notes).

**STM32 targets**
- Connect only 3.3 V targets. The probe's I/O runs at the board's own supply (about 3 V) with no level shifting.
- The target needs its own power.

**STM8 targets** need SWIM, nRESET and GND.
- Fit a pull-up of **680 ohm to 1 kohm** from SWIM to the STM8's own supply. Without it the line needed 642 ns to rise
  on our board instead of the 100 ns ST allows, and SWIM did not work.
- A 5 V STM8 is fine, because both lines are open drain on 5 V tolerant pins. The probe must run firmware 0.2.0 or
  later (older versions have a pull-up to 3 V on nRESET), must be powered before the STM8 and must not be switched off
  while the STM8 has power.

**With a separate LAN8720 module** keep the wires short (10 cm or less) and add a second GND wire. Keep JP1 and CN3 fitted.
If frames arrive corrupted the probe resets the PHY and finally falls back to 10 Mbit/s.

### LEDs

| LED | Meaning |
|---|---|
| 🟢 Green, blinking | Running |
| 🟠 Orange | Blinking: link. On: has an IP address |
| 🔵 Blue | Debugger connected |
| 🔴 Red | LAN8720 not answering on MDIO; 100 Mbit/s full duplex is then assumed |

## The window

```sh
python tools/gui.py
```

Programs, backs up and resets STM8S and STM32F1 chips. It needs only Python 3 with Tkinter, not OpenOCD.
A backup is an Intel HEX file that can be programmed back.

It speaks English, Turkish, German, French and Spanish; choose the language at the top. To add one, add its texts to
[gui_texts.py](tools/gui_texts.py).

## Debugging

OpenOCD must have the `cmsis-dap backend tcp` option. The build shipped with STM32CubeIDE 1.17 does not have it, the
[development build](https://github.com/openocd-org/openocd/releases/tag/latest) of the OpenOCD project does.

The probe is found by the name `ETH-PROBE`; to use an address change
[openocd-eth-probe.cfg](firmware/openocd-eth-probe.cfg).

### OpenOCD and GDB

```sh
openocd -f firmware/openocd-eth-probe.cfg -f target/st/stm32f1x.cfg
arm-none-eabi-gdb -ex "target extended-remote localhost:3333" firmware.elf
```

For an STM32F103 clone with IDCODE 0x2BA01477 add `-c "set CPUTAPID 0x2ba01477"` before the target file.

### VS Code

[examples/bluepill](examples/bluepill) is a small STM32F103 project with a ready debug setup. It needs the C/C++
extension, OpenOCD as above and the compiler from STM32CubeIDE.

1. Open that folder in VS Code (the folder itself, not the whole repository).
2. Set the paths and the chip's IDCODE in its `.vscode/settings.json`.
3. Press **F5**: it builds, starts OpenOCD, loads the program and stops at `main`.

### STM32CubeIDE

The same example works in STM32CubeIDE. Its ST-LINK debug configurations cannot use this probe, "GDB Hardware
Debugging" can.

1. **File > Import > Existing Projects into Workspace**, choose [examples/bluepill](examples/bluepill).
2. **Project > Build All** (needed once before the first start).
3. Start OpenOCD in a terminal and leave it running. It uses the paths and IDCODE in `.vscode/settings.json`.

   ```powershell
   powershell -ExecutionPolicy Bypass -File examples\bluepill\openocd.ps1
   ```

4. **Run > Debug Configurations > GDB Hardware Debugging > bluepill over Ethernet > Debug**.

For your own project, duplicate that configuration and change the project and the .elf file on its Main tab. Another
STM32 family also needs its OpenOCD target file.

## Command line

Both tools need only Python 3. Add `--host 192.168.1.50` before the command to use an address. `flash` takes Intel HEX
or S-record files, writes only what differs, verifies it and starts the program.
`read` saves Intel HEX if the file name ends in `.hex` or `.ihx`, so `flash` can write it back, and plain binary otherwise.

### STM32F1

```sh
python tools/stm32.py info                                   # identify the chip, does not reset it
python tools/stm32.py read 0x08000000 0x10000 backup.hex
python tools/stm32.py flash firmware.hex
python tools/stm32.py verify firmware.hex                    # compare only, writes nothing
```

Up to 512 KB. Other STM32 families, option bytes and read-out protected chips are not supported.
There is no connect under reset: a program that turns SWD off must be stopped with BOOT0 first.

### STM8S

OpenOCD cannot use SWIM through a CMSIS-DAP probe, so STM8S chips have their own tool. Every command resets the chip.

```sh
python tools/stm8.py lines                                   # check the wiring
python tools/stm8.py info                                    # test the connection, writes nothing
python tools/stm8.py read 0x8000 0x2000 backup.hex
python tools/stm8.py --part stm8s103f3 flash firmware.hex
python tools/stm8.py verify firmware.hex                     # compare only, writes nothing
```

Option bytes, read-out protected chips, STM8L and debugging are not supported.

## What has been tested

✅ on real hardware · 🔶 partly

| | Part | Result |
|:---:|---|---|
| ✅ | Firmware | Boots at 168 MHz on STM32F4DISCOVERY (MB997E) |
| ✅ | Ethernet | 100 Mbit/s, ping and CMSIS-DAP over TCP on a DM-STF4BB V1.1 with R27 changed to 22 ohm |
| ✅ | SWD | Memory, flash, stepping, breakpoints and watchpoints on an STM32F103 clone (Blue Pill), memory up to 2 MHz |
| ✅ | OpenOCD and GDB | Loading, hardware breakpoints, stepping, watchpoints and variables with OpenOCD 0.12.0+dev-g3afb6b9 on the same Blue Pill; loading at 2 MHz needs firmware 0.3.3 |
| ✅ | STM32CubeIDE 1.17 | Build, load, stop at `main`, stepping, variables, run and pause on the Blue Pill |
| ✅ | SWIM | Reading, EEPROM and flash writing, loading and running a full program on an STM8S103F3 |
| ✅ | Window and command line tools | Reading, programming, backup and restore on the STM8S103F3 and the Blue Pill |
| 🔶 | VS Code | Same Blue Pill, with the extension's debug adapter driven by a script instead of the VS Code window |
| 🔶 | DHCP and name lookup | Address, renewal and name with a small test server on a direct cable; not yet with a router. The link-local address (169.254.x.x) is assigned, but not tested from a PC |

## Hardware notes

Changes and faults found on our boards (STM32F4DISCOVERY MB997E on DM-STF4BB V1.1):

<details>
<summary><b>R27 changed from 220 ohm to 22 ohm</b>: link comes up, but no ping</summary>

R27 is in series with the 50 MHz clock, from LAN8720 pin 14 to PA1. The V1.0 schematic says 22 ohm, but our V1.1 board
measured about 220 ohm. The clock then arrives late and RXD1 is misread: the link comes up at 100 Mbit/s, but there is
no ping.

| R27 | Good frames | CRC errors | Ping |
|---|---|---|---|
| 220 ohm | 0 | 60 | no reply |
| 22 ohm | 60 | 0 | 40/40 |

It still works after a USB power cycle. Measure the resistor, do not trust the marking: "220" means 22 ohm, "221" means
220 ohm.
</details>

<details>
<summary><b>PA2 (MDIO) header pin had a bad contact</b>: red LED on</summary>

The LAN8720 did not answer on MDIO until the pin was repaired.
</details>

<details>
<summary><b>SWD pins must not use the fastest drive setting</b>: SWD fails now and then</summary>

Up to firmware 0.3.2 SWD failed now and then while an Ethernet frame arrived, mostly during OpenOCD loads. Errors were
reported, never written as wrong data. With medium speed (0.3.3) there were no errors in 2 MB at 2 MHz under constant
traffic. 3 MHz also worked with our wires, 4 MHz did not.
</details>

<details>
<summary><b>JP1 (IDD) must be fitted</b>: ST-Link works, but the chip does not answer</summary>

Without JP1 the STM32F407 has no power and SWD fails.
</details>

## Inside the repository

| Folder | Content |
|---|---|
| [firmware](firmware) | Probe firmware: Ethernet, CMSIS-DAP over TCP, SWD and SWIM |
| [firmware/test](firmware/test) | Tests that run on a PC against simulated chips |
| [tools](tools) | The window and the command line tools |
| [examples/bluepill](examples/bluepill) | STM32F103 example for VS Code and STM32CubeIDE |

<details>
<summary><b>Run the tests</b></summary>

```sh
cd firmware && mkdir -p build
gcc -std=c11 -DHOST_TEST test/test_dap.c src/dap.c src/swd.c src/swim.c -o build/test_dap && ./build/test_dap
gcc -std=c11 -O2 -DHOST_TEST test/test_swim.c src/dap.c src/swd.c src/swim.c -o build/test_swim && ./build/test_swim
python test/test_stm8_tool.py build/test_swim
python test/test_stm32_tool.py
python test/test_gui.py build/test_swim
python test/dap_net.py <probe address>    # needs the probe
```
</details>

## License

[MIT](LICENSE)

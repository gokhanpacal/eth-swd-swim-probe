# eth-swd-swim-probe
Program and debug STM32 (SWD) and program STM8 (SWIM) over Ethernet. STM32F407 + LAN8720, OpenOCD compatible.

## Status
| Part | State |
|---|---|
| Firmware boots at 168 MHz on STM32F4DISCOVERY (MB997E) | verified on hardware |
| SWD and CMSIS-DAP logic | verified on a PC against a simulated target |
| Ethernet at 100 Mbit/s, ping, CMSIS-DAP over TCP | verified on hardware (DM-STF4BB V1.1 with R27 changed to 22 ohm) |
| DHCP, link-local address, name lookup | address, renewal and name lookup verified with a small test server on a direct cable; link-local address is assigned, but not tested from a PC; not yet tried with a router |
| SWD on real pins | memory, flash, stepping, breakpoints and watchpoints verified on an STM32F103 clone (Blue Pill), memory up to 2 MHz |
| OpenOCD and GDB | loading, hardware breakpoints, stepping, watchpoints and variables verified with OpenOCD 0.12.0+dev-g3afb6b9 on the same Blue Pill; loading at 2 MHz needs firmware 0.3.3 |
| SWIM (STM8S programming) | reading, EEPROM and flash writing, and loading and running a full program verified on a real STM8S103F3 |
| Window and command line tools for STM8S and STM32F1 | reading, programming, backup and restore verified on a real STM8S103F3 and an STM32F103 clone (Blue Pill) |

## Wiring (STM32F4DISCOVERY)
The DM-STF4BB (STM32F4DIS-BB) base board already connects its LAN8720 to these pins, plus nRST on PE2.
Only the target needs wires then. PE8 to PE11 are also display data lines there, so leave the display off.

**R27 on the base board must be 22 ohm**, see [Hardware notes](#hardware-notes).

| LAN8720 module | Board | | Target | Board |
|---|---|---|---|---|
| nINT/REFCLK (50 MHz out) | PA1 | | SWCLK | PE8 |
| MDIO | PA2 | | SWDIO | PE9 |
| MDC | PC1 | | nRESET | PE10 |
| CRS (CRS_DV) | PA7 | | SWIM | PE11 |
| RX0 / RX1 | PC4 / PC5 | | GND | GND |
| TX_EN | PB11 | | | |
| TX0 / TX1 | PB12 / PB13 | | | |
| VCC / GND | 3V / GND | | | |

The probe's I/O runs at the board's own supply (about 3 V) with no level shifting: only connect 3.3 V SWD targets.
The target needs its own power.

An STM8 needs SWIM, nRESET and GND. SWIM also needs a pull-up of 680 ohm to 1 kohm to the STM8's own supply.
Without it the line needed 642 ns to rise on our board instead of the 100 ns ST allows, and SWIM did not work.
Both lines are open drain on 5 V tolerant pins, so a 5 V STM8 is fine, with two conditions:
- the probe runs firmware 0.2.0 or later (older versions have a pull-up to 3 V on nRESET),
- the probe is powered before the STM8 and is not switched off while the STM8 has power.

LEDs: green blink = running, red = LAN8720 not answering on MDIO (100 Mbit/s full duplex is then assumed), orange blinking = link, orange on = has an IP address,
blue = debugger connected.

With a separate LAN8720 module keep the wires short (10 cm or less) and add a second GND wire.
Keep JP1 and CN3 fitted.
If frames arrive corrupted the probe resets the PHY and finally falls back to 10 Mbit/s.

## Hardware notes
Changes and faults found on our boards (STM32F4DISCOVERY MB997E on DM-STF4BB V1.1):

- **R27 changed from 220 ohm to 22 ohm.** R27 is in series with the 50 MHz clock, from LAN8720 pin 14 to PA1.
  The V1.0 schematic says 22 ohm, but our V1.1 board measured about 220 ohm. The clock then arrives late and RXD1 is misread:
  the link comes up at 100 Mbit/s, but there is no ping.

  | R27 | Good frames | CRC errors | Ping |
  |---|---|---|---|
  | 220 ohm | 0 | 60 | no reply |
  | 22 ohm | 60 | 0 | 40/40 |

  It still works after a USB power cycle. Measure the resistor, do not trust the marking: "220" means 22 ohm, "221" means 220 ohm.
- **PA2 (MDIO) header pin had a bad contact.** The LAN8720 did not answer on MDIO (red LED on) until it was repaired.
- **SWD pins must not use the fastest drive setting.** Up to firmware 0.3.2 SWD failed now and then while an Ethernet frame
  arrived, mostly during OpenOCD loads. Errors were reported, never written as wrong data. With medium speed (0.3.3) there
  were no errors in 2 MB at 2 MHz under constant traffic. 3 MHz also worked with our wires, 4 MHz did not.
- **JP1 (IDD) must be fitted.** Without it the ST-Link works, but the STM32F407 has no power and SWD fails.

## Build and flash
Needs STM32CubeIDE, STM32CubeProgrammer and the STM32CubeF4 V1.28.3 package.

```powershell
.\firmware\build.ps1 -Flash
```

Add `-StaticIp 192.168.1.50` for a fixed address (/24) instead of DHCP.

## Use
The probe gets its address by DHCP (or picks a 169.254.x.x one) and answers to the name `ETH-PROBE` on Windows.
See [openocd-eth-probe.cfg](firmware/openocd-eth-probe.cfg). OpenOCD must have the `cmsis-dap backend tcp`
option; the build shipped with STM32CubeIDE 1.17 does not. The
[development build](https://github.com/openocd-org/openocd/releases/tag/latest) of the OpenOCD project does:

```sh
openocd -f firmware/openocd-eth-probe.cfg -f target/st/stm32f1x.cfg
arm-none-eabi-gdb -ex "target extended-remote localhost:3333" firmware.elf
```

For an STM32F103 clone with IDCODE 0x2BA01477 add `-c "set CPUTAPID 0x2ba01477"` before the target file.

### VS Code
[examples/bluepill](examples/bluepill) is a small STM32F103 project with a ready debug setup. It needs the C/C++ extension,
OpenOCD as above and the compiler from STM32CubeIDE.

1. Open that folder in VS Code (the folder itself, not the whole repository).
2. Set the paths and the chip's IDCODE in its `.vscode/settings.json`.
3. Press F5: it builds, starts OpenOCD, loads the program and stops at `main`.

The probe is found by the name `ETH-PROBE`; to use an address change [openocd-eth-probe.cfg](firmware/openocd-eth-probe.cfg).
The setup was verified with the extension's debug adapter on a Blue Pill clone, driven by a script instead of the VS Code window.

### STM32CubeIDE
The same example works in STM32CubeIDE. Its ST-LINK debug configurations cannot use this probe; "GDB Hardware Debugging" can.

1. File > Import > Existing Projects into Workspace, choose [examples/bluepill](examples/bluepill).
2. Project > Build All (needed once before the first start).
3. Start OpenOCD in a terminal and leave it running: `powershell -ExecutionPolicy Bypass -File examples\bluepill\openocd.ps1`.
   It uses the paths and IDCODE in `.vscode/settings.json`.
4. Run > Debug Configurations > GDB Hardware Debugging > "bluepill over Ethernet" > Debug.

For your own project, duplicate that configuration and change the project and the .elf file on its Main tab; another
STM32 family also needs its OpenOCD target file. Verified with STM32CubeIDE 1.17 on a Blue Pill clone: build, load,
stop at `main`, stepping, variables, run and pause.

### Window
Programs, backs up and resets STM8S and STM32F1 chips. It needs only Python 3 with Tkinter, not OpenOCD:

```sh
python tools/gui.py
```

A backup is an Intel HEX file that can be programmed back. The window speaks English, Turkish, German, French and
Spanish; choose the language at the top. To add one, add its texts to [gui_texts.py](tools/gui_texts.py).

### STM32F1 on the command line
```sh
python tools/stm32.py info                                   # identify the chip, does not reset it
python tools/stm32.py read 0x08000000 0x10000 backup.bin
python tools/stm32.py flash firmware.hex                     # Intel HEX or S-record
```

`flash` erases and writes only the pages that differ, verifies them and starts the program. Up to 512 KB.
Other STM32 families, option bytes and read-out protected chips are not supported.
There is no connect under reset: a program that turns SWD off must be stopped with BOOT0 first.

### STM8 on the command line
OpenOCD cannot use SWIM through a CMSIS-DAP probe, so STM8S chips have their own tool. It needs only Python 3:

```sh
python tools/stm8.py lines                                   # check the wiring, resets the chip
python tools/stm8.py info                                    # test the connection, writes nothing
python tools/stm8.py read 0x8000 0x2000 backup.bin
python tools/stm8.py --part stm8s103f3 flash firmware.hex    # Intel HEX or S-record
```

Add `--host 192.168.1.50` before the command to use an address. Every command resets the chip.
`flash` writes only the blocks that differ, verifies them and starts the program.
Option bytes, read-out protected chips, STM8L and debugging are not supported.

There is no authentication: anyone who can reach TCP port 4441 can control the target. Use a trusted network.

## Test
```sh
cd firmware && mkdir -p build
gcc -std=c11 -DHOST_TEST test/test_dap.c src/dap.c src/swd.c src/swim.c -o build/test_dap && ./build/test_dap
gcc -std=c11 -O2 -DHOST_TEST test/test_swim.c src/dap.c src/swd.c src/swim.c -o build/test_swim && ./build/test_swim
python test/test_stm8_tool.py build/test_swim
python test/test_stm32_tool.py
python test/test_gui.py build/test_swim
python test/dap_net.py <probe address>
```

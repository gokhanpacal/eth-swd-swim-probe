"""Programs STM32F1 chips over the Ethernet probe (SWD).

    python stm32.py info
    python stm32.py flash firmware.hex
    python stm32.py read 0x08000000 0x10000 backup.hex
    python stm32.py reset

flash takes Intel HEX or S-record files. info does not disturb the running
program, the other commands reset the target.
"""
import argparse
import struct
import sys
import time

from stm8 import Error, TcpLink, compare, load, report, save_read

FLASH = 0x08000000
# DBGMCU device id: name, page bytes
DEVICES = {
    0x412: ("STM32F10x low density", 1024), 0x410: ("STM32F10x medium density", 1024),
    0x414: ("STM32F10x high density", 2048), 0x418: ("STM32F105/107", 2048),
    0x420: ("STM32F100 low/medium density", 1024), 0x428: ("STM32F100 high density", 2048),
}
CPUID, DBGMCU, FLASH_SIZE = 0xE000ED00, 0xE0042000, 0x1FFFF7E0
AIRCR, DFSR, DHCSR, DEMCR = 0xE000ED0C, 0xE000ED30, 0xE000EDF0, 0xE000EDFC
KEYR, SR, CR, AR, OBR = 0x40022004, 0x4002200C, 0x40022010, 0x40022014, 0x4002201C
BSY, PGERR, WRPRTERR, EOP = 0x01, 0x04, 0x10, 0x20
PG, PER, STRT, LOCK = 0x01, 0x02, 0x40, 0x80
CSW16, CSW32 = 0x23000051, 0x23000052  # auto-increment
BLOCK = 200  # words in one DAP packet


class Stm32:
    def __init__(self, link, khz=1000):
        self.link, self.khz = link, khz

    def _transfer(self, *ops):
        p = b"".join(bytes([r]) + (b"" if v is None else struct.pack("<I", v)) for r, v in ops)
        r = self.link.cmd(bytes([5, 0, len(ops)]) + p)
        if r[1] != len(ops) or r[2] != 1:
            raise Error("no response from the STM32 (check SWCLK, SWDIO, GND and the target's power)"
                        if r[2] == 7 else f"SWD access failed (ack {r[2]})")
        return struct.unpack(f"<{(len(r) - 3) // 4}I", r[3:])

    def connect(self):
        """Attaches without stopping the program and identifies the chip."""
        if self.link.cmd(b"\x02\x01") != b"\x02\x01":
            raise Error("the probe does not offer SWD")
        self.link.cmd(b"\x11" + struct.pack("<I", self.khz * 1000))
        self.link.cmd(b"\x04\x04\x64\x00\x00\x00")  # 4 idle clocks, 100 retries on WAIT
        reset = bytes([0x12, 56]) + b"\xFF" * 7
        for p in (reset, b"\x12\x10\x9e\xe7", reset, b"\x12\x08\x00"):  # JTAG to SWD
            self.link.cmd(p)
        self.idcode = self._transfer((2, None))[0]
        self._transfer((0, 0x1E), (8, 0), (4, 0x50000000))  # clear errors, power up
        end = time.monotonic() + 0.5
        while self._transfer((6, None))[0] >> 28 != 0xF:
            if time.monotonic() > end:
                raise Error("the STM32's debug port did not power up")
        self.dev = self.read32(DBGMCU) & 0xFFF
        if self.dev not in DEVICES:
            raise Error(f"unsupported chip (device id 0x{self.dev:03X}), this tool knows STM32F1 only")
        self.name, self.page = DEVICES[self.dev]
        self.size = min(self.read32(FLASH_SIZE) & 0xFFFF, 512) * 1024

    def disconnect(self):
        self.link.cmd(b"\x03")

    def _block(self, addr, n, csw, words=None):
        self._transfer((8, 0), (1, csw), (5, addr))
        data = b"" if words is None else struct.pack(f"<{n}I", *words)
        r = self.link.cmd(struct.pack("<BBHB", 6, 0, n, 0xF if words is None else 0xD) + data)
        if r[1] | r[2] << 8 != n or r[3] != 1:
            raise Error(f"SWD access failed near 0x{addr:08X} (ack {r[3]})")
        return r[4:]

    def read32(self, addr):
        return struct.unpack("<I", self._block(addr, 1, CSW32))[0]

    def write32(self, addr, v):
        self._block(addr, 1, CSW32, [v])
        self._transfer((0xE, None))  # RDBUFF: wait for the write and see its errors

    def read(self, addr, n):
        out, a, end = b"", addr & ~3, addr + n
        while a < end:
            # the address auto-increment wraps at 1 KB
            k = min(BLOCK, (end - a + 3) // 4, (1024 - a % 1024) // 4)
            out += self._block(a, k, CSW32)
            a += 4 * k
        return out[addr & 3:][:n]

    def _until(self, addr, mask, value, what, timeout=1.0):
        end = time.monotonic() + timeout
        while (v := self.read32(addr)) & mask != value:
            if time.monotonic() > end:
                raise Error(what)
        return v

    def halt(self):
        """Resets the chip and stops it before its first instruction."""
        self.write32(DHCSR, 0xA05F0003)
        self.write32(DEMCR, 1)  # stop at the reset vector
        self.write32(DFSR, 0x1F)
        self._transfer((8, 0), (1, CSW32), (5, AIRCR), (0xD, 0x05FA0004))
        time.sleep(0.02)
        self._until(DFSR, 8, 8, "the STM32 did not stop after a reset")
        self._until(DHCSR, 1 << 17, 1 << 17, "the STM32 did not stop after a reset")

    def run(self):
        """Resets the chip and lets its program run."""
        self.write32(DEMCR, 0)
        self.write32(DHCSR, 0xA05F0000)
        self._transfer((8, 0), (1, CSW32), (5, AIRCR), (0xD, 0x05FA0004))
        time.sleep(0.02)

    def protected(self):
        return bool(self.read32(OBR) & 2)

    def _wait_flash(self, addr):
        s = self._until(SR, BSY, 0, f"the flash stays busy at 0x{addr:08X}")
        if s & WRPRTERR:
            raise Error(f"page 0x{addr:08X} is write protected")
        if s & PGERR:
            raise Error(f"programming failed at 0x{addr:08X}")

    def _program_page(self, addr, old, new):
        if old.count(0xFF) != len(old):
            self.write32(SR, EOP | PGERR | WRPRTERR)
            self.write32(CR, PER)
            self.write32(AR, addr)
            self.write32(CR, PER | STRT)
            self._wait_flash(addr)
        self.write32(SR, EOP | PGERR | WRPRTERR)
        self.write32(CR, PG)
        half = struct.unpack(f"<{len(new) // 2}H", new)
        for i in range(0, len(half), 128):  # 16-bit writes, the value in both halves of the bus
            part = half[i:i + 128]
            if any(v != 0xFFFF for v in part):
                self._block(addr + 2 * i, len(part), CSW16, [v * 0x10001 for v in part])
        self._wait_flash(addr)
        self.write32(CR, 0)

    def program(self, image, progress=lambda done, total: None):
        """image: {address: byte}, chip halted. Returns (pages written, pages in the image)."""
        for a in (min(image), max(image)):
            if not FLASH <= a < FLASH + self.size:
                raise Error(f"address 0x{a:08X} is outside the {self.size // 1024} KB flash")
        if self.protected():
            raise Error("the chip is read-out protected; removing that erases it, so this tool does not do it")
        pages, todo = sorted({a - a % self.page for a in image}), []
        for p in pages:
            old = self.read(p, self.page)
            new = bytes(image.get(p + i, old[i]) for i in range(self.page))
            if new != old:
                todo.append((p, old, new))
        if todo:
            self.write32(KEYR, 0x45670123)
            self.write32(KEYR, 0xCDEF89AB)
            if self.read32(CR) & LOCK:
                raise Error("could not unlock the flash")
        try:
            for i, (p, old, new) in enumerate(todo):
                self._program_page(p, old, new)
                got = self.read(p, self.page)
                for j in range(self.page):
                    if got[j] != new[j]:
                        raise Error(f"verify failed at 0x{p + j:08X}: wrote {new[j]:02X}, read {got[j]:02X}")
                progress(i + 1, len(todo))
        finally:
            try:
                self.write32(CR, LOCK)
            except (Error, OSError):
                pass  # keep the first error
        return len(todo), len(pages)


def main(argv=None, link=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="ETH-PROBE", help="probe name or IP address (default: %(default)s)")
    p.add_argument("--khz", type=int, default=1000, help="SWD clock (default: %(default)s)")
    c = p.add_subparsers(dest="cmd", required=True)
    c.add_parser("info", help="identify the chip, writes nothing and does not reset it")
    r = c.add_parser("read", help="save memory to a file: Intel HEX if it ends in .hex or .ihx, else binary")
    r.add_argument("address", type=lambda s: int(s, 0))
    r.add_argument("length", type=lambda s: int(s, 0))
    r.add_argument("file")
    f = c.add_parser("flash", help="write a file to flash, verify and start it")
    f.add_argument("file")
    v = c.add_parser("verify", help="compare a file with the chip, writes nothing")
    v.add_argument("file")
    c.add_parser("reset", help="restart the program in the chip")
    a = p.parse_args(argv)
    try:
        image, rc = load(a.file) if a.cmd in ("flash", "verify") else None, 0
        t = Stm32(link or TcpLink(a.host), a.khz)
        t.connect()
        if a.cmd == "info":
            print(f"chip       {t.name} (device id 0x{t.dev:03X}, IDCODE 0x{t.idcode:08X})")
            print(f"flash      {t.size // 1024} KB, pages of {t.page} bytes")
            print(f"read-out   {'protected' if t.protected() else 'open'}")
            t.disconnect()
            return 0
        try:
            if a.cmd != "reset":
                t.halt()
            if a.cmd == "read":
                data = t.read(a.address, a.length)
                save_read(a.file, a.address, data)
                print(f"{len(data)} bytes from 0x{a.address:08X} saved to {a.file}")
            elif a.cmd == "verify":
                rc = report(compare(image, t.read), len(image))
            elif a.cmd == "flash":
                t0 = time.monotonic()
                n, total = t.program(image, lambda i, k: print(f"\rpage {i}/{k}", end="", flush=True))
                print(f"\r{n} of {total} pages changed, written and verified in {time.monotonic() - t0:.1f} s")
        except BaseException:
            try:
                t.run()  # do not leave the chip stopped
                t.disconnect()
            except (Error, OSError):
                pass
            raise
        t.run()
        t.disconnect()
    except (Error, OSError) as e:
        print(f"\nerror: {e}", file=sys.stderr)
        return 1
    return rc


if __name__ == "__main__":
    sys.exit(main())

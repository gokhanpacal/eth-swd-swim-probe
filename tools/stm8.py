"""Programs STM8S chips over the Ethernet probe (SWIM).

    python stm8.py lines
    python stm8.py info
    python stm8.py --part stm8s103f3 flash firmware.hex
    python stm8.py read 0x8000 0x2000 backup.hex
    python stm8.py reset

flash takes Intel HEX or S-record files. Every command resets the target.
"""
import argparse
import socket
import struct
import sys
import time

FLASH, EEPROM = 0x8000, 0x4000
# name: flash bytes, EEPROM bytes, block bytes
PARTS = {
    "stm8s003f3": (8192, 128, 64), "stm8s003k3": (8192, 128, 64),
    "stm8s103f2": (4096, 640, 64), "stm8s103f3": (8192, 640, 64), "stm8s103k3": (8192, 640, 64),
    "stm8s903f3": (8192, 640, 64), "stm8s903k3": (8192, 640, 64),
    "stm8s005k6": (32768, 128, 128), "stm8s005c6": (32768, 128, 128),
    "stm8s105k4": (16384, 1024, 128), "stm8s105s4": (16384, 1024, 128), "stm8s105c4": (16384, 1024, 128),
    "stm8s105k6": (32768, 1024, 128), "stm8s105s6": (32768, 1024, 128), "stm8s105c6": (32768, 1024, 128),
}
FLASH_CR2, FLASH_IAPSR, FLASH_PUKR, FLASH_DUKR = 0x505B, 0x505F, 0x5062, 0x5064
WR_PG_DIS, PUL, EOP, DUL = 0x01, 0x02, 0x04, 0x08
DM_CSR2, STALL = 0x7F99, 0x08
OPT0 = 0x4800
CHUNK = 512
STATUS = {
    1: "no response from the STM8 (check SWIM, NRST, GND and the target's power)",
    2: "the STM8 stayed busy",
    3: "corrupted data on SWIM (check the wire length and the pull-up)",
    4: "SWIM is not connected",
    5: "the SWIM line is always low (pull-up missing or a short)",
    6: "SWIM rises too slowly: fit 680 ohm to 1 kohm between SWIM and the STM8's supply",
}


class Error(Exception):
    pass


class TcpLink:
    def __init__(self, host, port=4441):
        self.s = socket.create_connection((host, port), timeout=5)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def _recv(self, n):
        b = b""
        while len(b) < n:
            d = self.s.recv(n - len(b))
            if not d:
                raise Error("the probe closed the connection (is another program using it?)")
            b += d
        return b

    def cmd(self, p):
        self.s.sendall(struct.pack("<IHBB", 0x00504144, len(p), 1, 0) + p)
        sig, n, typ, _ = struct.unpack("<IHBB", self._recv(8))
        if sig != 0x00504144 or typ != 2:
            raise Error("bad answer from the probe")
        return self._recv(n)

    def close(self):
        self.s.close()


class Stm8:
    def __init__(self, link):
        self.link = link

    def _cmd(self, p):
        r = self.link.cmd(p)
        if len(r) < 2 or r[0] != p[0]:
            raise Error("the probe does not know this command, update its firmware")
        if r[1]:
            raise Error(STATUS.get(r[1], f"SWIM error {r[1]}"))
        return r[2:]

    def connect(self, fast=True):
        """Resets the target and stalls its CPU."""
        self.csr, self.khz = struct.unpack("<BH", self._cmd(bytes([0x80, fast])))
        self.write(DM_CSR2, bytes([STALL]))

    def read(self, addr, n):
        out = b""
        while len(out) < n:
            k = min(CHUNK, n - len(out))
            out += self._cmd(struct.pack("<BIH", 0x81, addr + len(out), k))
        return out

    def write(self, addr, data):
        for i in range(0, len(data), CHUNK):
            d = data[i:i + CHUNK]
            self._cmd(struct.pack("<BIH", 0x82, addr + i, len(d)) + d)

    def run(self):
        self._cmd(b"\x83")

    def lines(self):
        """Rise times after a low pulse: SWIM in ns, NRST in us; None if it stays low."""
        return [None if v == 0xFFFFFFFF else v for v in struct.unpack("<II", self._cmd(b"\x84"))]

    def protected(self):
        return bool(self.csr & 0x40) or self.read(OPT0, 1) == b"\xAA"

    def _unlock(self, reg, keys, bit, name):
        for k in keys:
            self.write(reg, bytes([k]))
        if not self.read(FLASH_IAPSR, 1)[0] & bit:
            raise Error(f"could not unlock the {name}")

    def _program_block(self, addr, data):
        self.write(FLASH_CR2, b"\x01\xFE")  # CR2 and NCR2: standard block programming
        self.write(addr, data)
        end = time.monotonic() + 0.5
        while True:
            # Reading clears EOP and WR_PG_DIS, so look at both in one value.
            s = self.read(FLASH_IAPSR, 1)[0]
            if s & WR_PG_DIS:
                raise Error(f"block 0x{addr:04X} is write protected")
            if s & EOP:
                return
            if time.monotonic() > end:
                raise Error(f"programming block 0x{addr:04X} did not finish")

    def program(self, image, part, progress=lambda done, total: None):
        """image: {address: byte}. Returns (blocks written, blocks in the image)."""
        flash, eeprom, size = PARTS[part]
        for a in sorted(image):
            if not (FLASH <= a < FLASH + flash or EEPROM <= a < EEPROM + eeprom):
                raise Error(f"address 0x{a:04X} is outside the flash and EEPROM of {part}")
        if self.protected():
            raise Error("the chip is read-out protected; removing that erases it, so this tool does not do it")
        blocks = sorted({a - a % size for a in image})
        todo = []
        for b in blocks:
            old = self.read(b, size)
            new = bytes(image.get(b + i, old[i]) for i in range(size))
            if new != old:
                todo.append((b, new))
        try:
            if any(b >= FLASH for b, _ in todo):
                self._unlock(FLASH_PUKR, b"\x56\xAE", PUL, "flash")
            if any(b < FLASH for b, _ in todo):
                self._unlock(FLASH_DUKR, b"\xAE\x56", DUL, "EEPROM")
            for i, (b, new) in enumerate(todo):
                self._program_block(b, new)
                progress(i + 1, len(todo))
        finally:
            try:
                self.write(FLASH_IAPSR, b"\0")  # lock again
            except (Error, OSError):
                pass  # keep the first error
        for b, new in todo:
            got = self.read(b, size)
            for i in range(size):
                if got[i] != new[i]:
                    raise Error(f"verify failed at 0x{b + i:04X}: wrote {new[i]:02X}, read {got[i]:02X}")
        return len(todo), len(blocks)


def load(path):
    """Reads Intel HEX or S-records into {address: byte}."""
    image, base, ended = {}, 0, False
    with open(path, encoding="ascii", errors="replace") as f:
        lines = [l.strip() for l in f]
    for no, line in enumerate(lines, 1):
        if not line:
            continue
        try:
            if line[0] == ":":
                b = bytes.fromhex(line[1:])
                if len(b) != b[0] + 5 or sum(b) & 0xFF:
                    raise ValueError
                addr, typ, data = b[1] << 8 | b[2], b[3], b[4:-1]
                if typ == 0:
                    addr += base
                elif typ in (2, 4):
                    base = int.from_bytes(data, "big") << (4 if typ == 2 else 16)
                    continue
                else:
                    ended |= typ == 1
                    continue
            elif line[0] in "Ss":
                b = bytes.fromhex(line[2:])
                if len(b) != b[0] + 1 or sum(b) & 0xFF != 0xFF:
                    raise ValueError
                if line[1] not in "123":
                    ended |= line[1] in "789"
                    continue
                n = int(line[1]) + 1
                addr, data = int.from_bytes(b[1:1 + n], "big"), b[1 + n:-1]
            else:
                raise ValueError
        except (ValueError, IndexError):
            raise Error(f"{path}: line {no} is not a valid HEX or S-record line") from None
        for i, v in enumerate(data):
            image[addr + i] = v
    if not image:
        raise Error(f"{path}: no data")
    if not ended:
        raise Error(f"{path}: no end record, the file looks cut off")
    return image


def save(path, parts):
    """Writes [(address, bytes)] as Intel HEX, so that load() can read it back."""
    def rec(addr, typ, data):
        b = bytes([len(data), addr >> 8 & 0xFF, addr & 0xFF, typ]) + data
        return ":" + (b + bytes([-sum(b) & 0xFF])).hex().upper() + "\n"
    with open(path, "w", encoding="ascii", newline="\n") as f:
        high = 0
        for start, data in parts:
            for i in range(0, len(data), 16):
                a = start + i
                if a >> 16 != high:
                    high = a >> 16
                    f.write(rec(0, 4, high.to_bytes(2, "big")))
                f.write(rec(a, 0, data[i:i + 16]))
        f.write(rec(0, 1, b""))


def compare(image, read, step=1024):
    """Compares {address: byte} with the chip. Returns [(address, expected, found)]."""
    diff = []
    for b in sorted({a - a % step for a in image}):
        used = [a for a in range(b, b + step) if a in image]
        got = read(used[0], used[-1] - used[0] + 1)
        diff += [(a, image[a], got[a - used[0]]) for a in used if got[a - used[0]] != image[a]]
    return diff


def report(diff, total):
    """Prints the result of compare() and returns the exit code."""
    if not diff:
        print(f"{total} bytes match")
        return 0
    a, want, got = diff[0]
    print(f"{len(diff)} of {total} bytes differ, first at 0x{a:0{4 if a < 0x10000 else 8}X}: file {want:02X}, chip {got:02X}")
    return 1


def save_read(path, addr, data):
    """Saves memory as Intel HEX, which flash can write back, or as plain binary."""
    if path.lower().endswith((".hex", ".ihx")):
        save(path, [(addr, data)])
    else:
        with open(path, "wb") as f:
            f.write(data)


def main(argv=None, link=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="ETH-PROBE", help="probe name or IP address (default: %(default)s)")
    p.add_argument("--slow", action="store_true", help="stay in SWIM low speed")
    p.add_argument("--part", type=str.lower, choices=sorted(PARTS), metavar="PART",
                   help="needed for flash: " + ", ".join(sorted(PARTS)))
    c = p.add_subparsers(dest="cmd", required=True)
    c.add_parser("lines", help="check the wiring: how fast SWIM and NRST rise after a low pulse")
    c.add_parser("info", help="test the connection, writes nothing")
    r = c.add_parser("read", help="save memory to a file: Intel HEX if it ends in .hex or .ihx, else binary")
    r.add_argument("address", type=lambda s: int(s, 0))
    r.add_argument("length", type=lambda s: int(s, 0))
    r.add_argument("file")
    f = c.add_parser("flash", help="write a file to flash/EEPROM, verify and start it")
    f.add_argument("file")
    v = c.add_parser("verify", help="compare a file with the chip, writes nothing")
    v.add_argument("file")
    c.add_parser("reset", help="restart the program in the chip")
    a = p.parse_args(argv)
    if a.cmd == "flash" and not a.part:
        p.error("flash needs --part")
    try:
        image, rc = load(a.file) if a.cmd in ("flash", "verify") else None, 0
        t = Stm8(link or TcpLink(a.host))
        if a.cmd == "lines":
            for name, v, unit in zip(("SWIM", "NRST"), t.lines(), ("ns", "us")):
                print(f"{name}  {'stays low' if v is None else f'high after {v} {unit}'}")
            return 0
        t.connect(not a.slow)
        try:
            if a.cmd == "info":
                print(f"SWIM       connected, {'high' if t.csr & 0x10 else 'low'} speed, clock {t.khz} kHz")
                print(f"read-out   {'protected' if t.protected() else 'open'}")
                print(f"options    {t.read(OPT0, 11).hex(' ')}")
                print(f"vectors    {t.read(FLASH, 8).hex(' ')}")
            elif a.cmd == "read":
                data = t.read(a.address, a.length)
                save_read(a.file, a.address, data)
                print(f"{len(data)} bytes from 0x{a.address:04X} saved to {a.file}")
            elif a.cmd == "verify":
                rc = report(compare(image, t.read), len(image))
            elif a.cmd == "flash":
                t0 = time.monotonic()
                n, total = t.program(image, a.part, lambda i, k: print(f"\rblock {i}/{k}", end="", flush=True))
                print(f"\r{n} of {total} blocks changed, written and verified in {time.monotonic() - t0:.1f} s")
        except BaseException:
            try:
                t.run()  # do not leave the chip stalled
            except (Error, OSError):
                pass
            raise
        t.run()
    except (Error, OSError) as e:
        print(f"\nerror: {e}", file=sys.stderr)
        return 1
    return rc


if __name__ == "__main__":
    sys.exit(main())

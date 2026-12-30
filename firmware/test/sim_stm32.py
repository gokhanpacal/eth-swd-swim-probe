"""A simulated STM32F1 behind the probe, at the level of CMSIS-DAP commands."""
import struct

FLASH, RAM = 0x08000000, 0x20000000
ROM = {0xE0042000: 0x10010414, 0x1FFFF7E0: 0xFFFF0040, 0xE000ED00: 0x412FC230}  # 64 KB, 2 KB pages


class SimStm32:
    def __init__(self, absent=False, protected=False, wrp=None):
        self.absent, self.wrp = absent, wrp
        self.flash = bytearray(b"\xFF" * 65536)
        self.reg = {0x40022010: 0x80, 0x4002201C: 2 if protected else 0, 0xE000EDF0: 0}
        self.keys, self.csw, self.tar, self.ctrl = [], 0, 0, 0
        self.erased, self.running, self.resets = [], True, 0

    def close(self):
        pass

    def _load(self, a):
        if FLASH <= a < FLASH + len(self.flash):
            return struct.unpack_from("<I", self.flash, a - FLASH)[0]
        return ROM.get(a, self.reg.get(a, 0))

    def _store(self, a, v):
        cr = self.reg[0x40022010]
        if FLASH <= a < FLASH + len(self.flash):
            assert self.csw == 0x23000051, "flash needs 16-bit writes"
            assert not self.running, "programmed while the CPU runs"
            v, o = v >> (8 * (a & 2)) & 0xFFFF, a - FLASH
            if self.wrp == a - a % 2048:
                self.reg[0x4002200C] |= 0x10
            elif cr != 1 or (self.flash[o:o + 2] != b"\xFF\xFF" and v):
                self.reg[0x4002200C] |= 4
            else:
                self.flash[o:o + 2] = struct.pack("<H", v)
            return
        assert self.csw == 0x23000052
        if a == 0x40022004:
            self.keys.append(v)
            if self.keys[-2:] == [0x45670123, 0xCDEF89AB]:
                self.reg[0x40022010] = 0
        elif a == 0x40022010:
            if cr & 0x80:
                return
            self.reg[a] = v
            if v == 0x42:
                p = self.reg[0x40022014]
                assert p % 2048 == 0
                if self.wrp == p:
                    self.reg[0x4002200C] |= 0x10
                else:
                    self.erased.append(p)
                    self.flash[p - FLASH:p - FLASH + 2048] = b"\xFF" * 2048
        elif a == 0x4002200C:
            self.reg[a] = self.reg.get(a, 0) & ~v
        elif a == 0xE000ED30:
            self.reg[a] = self.reg.get(a, 0) & ~v
        elif a == 0xE000ED0C and v == 0x05FA0004:
            self.resets += 1
            self.reg[0x40022010] = 0x80
            self.running = not (self.reg.get(0xE000EDFC, 0) & 1 and self.reg[0xE000EDF0] & 1)
            self.reg[0xE000ED30] = 0 if self.running else 8
        elif a == 0xE000EDF0:
            assert v >> 16 == 0xA05F
            self.running = not v & 2
            self.reg[a] = v & 0xFFFF
        else:
            self.reg[a] = v
        self.reg[0xE000EDF0] = self.reg[0xE000EDF0] & 0xFFFF | (0 if self.running else 1 << 17)

    def _next(self):
        step = 2 if self.csw & 7 == 1 else 4
        self.tar = self.tar & ~0x3FF | self.tar + step & 0x3FF  # wraps at 1 KB like the real one

    def _access(self, req, v):
        if req == 2:
            return 0x2BA01477
        if req == 4:
            self.ctrl = v
        elif req == 6:
            return self.ctrl | 0xF0000000 if self.ctrl else 0
        elif req == 1:
            self.csw = v
        elif req == 5:
            self.tar = v
        elif req == 0xD:
            self._store(self.tar, v)
            self._next()
        elif req == 0xF:
            v = self._load(self.tar)
            self._next()
            return v
        elif req == 0xE:
            return 0
        return None

    def cmd(self, p):
        if p[0] == 0:  # DAP_Info
            return b"\x00\x06sim-1\x00"
        if p[0] == 2:
            return b"\x02\x01"
        if p[0] == 5:
            out, i = b"", 3
            if self.absent:
                return b"\x05\x00\x07"
            for _ in range(p[2]):
                req, v = p[i], None
                i += 1
                if not req & 2:
                    v = struct.unpack_from("<I", p, i)[0]
                    i += 4
                r = self._access(req, v)
                if req & 2:
                    out += struct.pack("<I", r)
            assert i == len(p)
            return bytes([5, p[2], 1]) + out
        if p[0] == 6:
            n, req = struct.unpack_from("<HB", p, 2)
            assert len(p) <= 1024
            if req & 2:
                return struct.pack("<BHB", 6, n, 1) + b"".join(struct.pack("<I", self._access(req, None)) for _ in range(n))
            for v in struct.unpack_from(f"<{n}I", p, 5):
                self._access(req, v)
            return struct.pack("<BHB", 6, n, 1)
        return bytes([p[0], 0])

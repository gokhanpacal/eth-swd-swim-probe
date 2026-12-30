"""Runs tools/stm32.py against the simulated STM32F1."""
import contextlib, io, os, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.join(here, "..", "..", "tools")]
import stm8, stm32
from sim_stm32 import SimStm32

tmp = tempfile.TemporaryDirectory()
path = lambda n: os.path.join(tmp.name, n)
B = 0x08000000


def run(sim, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = stm32.main(list(args), sim)
    return rc, out.getvalue() + err.getvalue()


def hexfile(name, *parts):
    stm8.save(path(name), parts)
    return path(name)


s = SimStm32()
rc, o = run(s, "info")
assert rc == 0 and "high density" in o and "64 KB" in o and "open" in o, o
assert s.running and s.resets == 0  # info leaves the program alone

# across a page border and an odd start; bytes around it must survive, a blank page needs no erase
s.flash[0:4096] = bytes(i * 7 & 0xFF for i in range(4096))
want = bytearray(s.flash)
code = bytes(i * 31 + 5 & 0xFF for i in range(301))
want[1901:2202] = code
want[0x8000:0x8004] = b"\x00\x01\x02\x03"
f = hexfile("a.hex", (B + 1901, code), (B + 0x8000, b"\x00\x01\x02\x03"))
rc, o = run(s, "flash", f)
assert rc == 0 and "3 of 3 pages" in o, o
assert s.flash == want and s.erased == [B, B + 2048]
assert s.running and s.reg[0x40022010] & 0x80  # started again, flash locked
rc, o = run(s, "flash", f)
assert rc == 0 and "0 of 3 pages" in o, o

# the whole flash, and reading it back
full = bytes(i * 13 + (i >> 8) & 0xFF for i in range(65536))
rc, o = run(s, "flash", hexfile("b.hex", (B, full)))
assert rc == 0 and s.flash == full, o
rc, o = run(s, "read", hex(B + 3), "5001", path("d.bin"))
assert rc == 0 and open(path("d.bin"), "rb").read() == full[3:5004], o
assert run(s, "reset")[0] == 0 and s.running

# verify compares without writing
rc, o = run(s, "verify", hexfile("b.hex", (B, full)))
assert rc == 0 and "65536 bytes match" in o and s.flash == full and s.running, o
rc, o = run(s, "verify", hexfile("v.hex", (B + 1020, full[1020:1027] + bytes([full[1027] ^ 1]))))
assert rc == 1 and "1 of 8 bytes differ, first at 0x08000403" in o and s.flash == full and s.running, o

# a backup saved as HEX can be written back
rc, o = run(s, "read", hex(B), "0x10000", path("backup.hex"))
assert rc == 0, o
s = SimStm32()
rc, o = run(s, "flash", path("backup.hex"))
assert rc == 0 and s.flash == full, o

# refused without touching the chip
for sim, name, msg in ((SimStm32(), hexfile("c.hex", (B + 65535, b"\1\2")), "outside"),
                       (SimStm32(), hexfile("d.hex", (0x8000, b"\1")), "outside"),
                       (SimStm32(protected=True), f, "read-out protected"),
                       (SimStm32(absent=True), f, "no response")):
    rc, o = run(sim, "flash", name)
    assert rc == 1 and msg in o and set(sim.flash) == {0xFF} and sim.running, (msg, o)
s = SimStm32(wrp=B)
rc, o = run(s, "flash", f)
assert rc == 1 and "write protected" in o and s.running and s.reg[0x40022010] & 0x80, o

# HEX files written by save() load back unchanged, also across 64 KB
parts = [(0x4000, bytes(20)), (0x0800FFF8, bytes(range(40)))]
assert stm8.load(hexfile("e.hex", *parts)) == {a + i: v for a, d in parts for i, v in enumerate(d)}
print("STM32 tool test passed")

"""Runs tools/stm8.py against the simulated STM8: python test_stm8_tool.py <test_swim program>"""
import contextlib, io, os, struct, subprocess, sys, tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import stm8


class PipeLink:
    def __init__(self, exe):
        self.p = subprocess.Popen([exe, "--pipe"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def cmd(self, p):
        self.p.stdin.write(struct.pack("<H", len(p)) + p)
        self.p.stdin.flush()
        return self.p.stdout.read(struct.unpack("<H", self.p.stdout.read(2))[0])


link = PipeLink(os.path.abspath(sys.argv[1]))
tmp = tempfile.TemporaryDirectory()
path = lambda n: os.path.join(tmp.name, n)


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = stm8.main(list(args), link)
    return rc, out.getvalue() + err.getvalue()


def ihex(recs):
    s = ""
    for a, d in recs:
        b = bytes([len(d), a >> 8, a & 0xFF, 0]) + d
        s += ":" + (b + bytes([-sum(b) & 0xFF])).hex().upper() + "\n"
    return s + ":00000001FF\n"


def srec(recs):
    s = "S00600004844521B\n"
    for a, d in recs:
        b = bytes([len(d) + 3, a >> 8, a & 0xFF]) + d
        s += "S1" + (b + bytes([~sum(b) & 0xFF])).hex().upper() + "\n"
    return s + "S9030000FC\n"


def dump(a, n):
    rc, o = run("read", hex(a), str(n), path("d.bin"))
    assert rc == 0, o
    return open(path("d.bin"), "rb").read()


def put(name, text):
    open(path(name), "w").write(text)
    return path(name)


rc, o = run("lines")
assert rc == 0 and o.count("high after") == 2, o
rc, o = run("info")
assert rc == 0 and "high speed" in o and "open" in o, o
before = dump(0x8000, 0x2000)

# part of two flash blocks plus EEPROM; the bytes around them must survive
code = bytes(range(200, 256)) + bytes(range(24))
f = put("a.hex", ihex([(0x8030 + i, code[i:i + 16]) for i in range(0, 80, 16)] + [(0x4000, b"\x11\x22")]))
rc, o = run("--part", "stm8s103f3", "flash", f)
assert rc == 0 and "3 of 3 blocks" in o, o
want = before[:0x30] + code + before[0x80:]
assert dump(0x8000, 0x2000) == want and dump(0x4000, 3) == b"\x11\x22\x00"
rc, o = run("--part", "stm8s103f3", "flash", f)
assert rc == 0 and "0 of 3 blocks" in o, o

# whole flash as S-records, low speed
full = bytes((i * 31 + (i >> 7)) & 0xFF for i in range(0x2000))
f = put("b.s19", srec([(0x8000 + i, full[i:i + 32]) for i in range(0, 0x2000, 32)]))
rc, o = run("--slow", "--part", "stm8s103f3", "flash", f)
assert rc == 0 and dump(0x8000, 0x2000) == full, o

# verify compares without writing
rc, o = run("verify", f)
assert rc == 0 and "8192 bytes match" in o, o
rc, o = run("verify", put("v.hex", ihex([(0x8000, full[:15] + bytes([full[15] ^ 1]))])))
assert rc == 1 and "1 of 16 bytes differ, first at 0x800F" in o, o
assert dump(0x8000, 0x2000) == full

# refused without touching the chip
for text, msg in ((ihex([(0x4800, b"\xAA")]), "outside"), (ihex([(0x9FFF, b"\1\2")]), "outside"),
                  (ihex([(0x8000, b"\1")])[:-13], "cut off"), (":0180000001FF\n", "line 1"), ("", "no data")):
    rc, o = run("--part", "stm8s103f3", "flash", put("bad.hex", text))
    assert rc == 1 and msg in o, (msg, o)
assert dump(0x8000, 0x2000) == full

# a backup saved as HEX can be written back
rc, o = run("read", "0x8000", "0x2000", path("backup.HEX"))
assert rc == 0, o
rc, o = run("--part", "stm8s103f3", "flash", put("a.hex", ihex([(0x8000, b"\x55" * 16)])))
assert rc == 0 and dump(0x8000, 0x2000) != full, o
rc, o = run("--part", "stm8s103f3", "flash", path("backup.HEX"))
assert rc == 0 and dump(0x8000, 0x2000) == full, o

link.p.stdin.close()
link.p.wait(5)
print("tool test passed")

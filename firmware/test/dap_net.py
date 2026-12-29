"""Talks CMSIS-DAP to the probe over the network: python dap_net.py <host>"""
import socket, struct, sys, time

host = sys.argv[1] if len(sys.argv) > 1 else "ETH-PROBE"
s = socket.create_connection((host, 4441), timeout=3)
s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

def recvn(n):
    b = b""
    while len(b) < n:
        d = s.recv(n - len(b))
        if not d:
            raise SystemExit("connection closed by the probe")
        b += d
    return b

def send(p):
    s.sendall(struct.pack("<IHBB", 0x00504144, len(p), 1, 0) + bytes(p))

def reply():
    sig, n, typ, _ = struct.unpack("<IHBB", recvn(8))
    assert sig == 0x00504144 and typ == 2, "bad header"
    return recvn(n)

def cmd(*p):
    send(p)
    return reply()

for i, name in ((1, "vendor"), (2, "product"), (3, "serial"), (4, "protocol"), (9, "firmware")):
    r = cmd(0, i)
    print(f"{name:9}", r[2:2 + r[1]].rstrip(b"\0").decode())

t = time.perf_counter()
for _ in range(500):
    assert cmd(0, 0xFF) == b"\x00\x02\x00\x04"
print(f"round trip {(time.perf_counter() - t) * 2:.2f} ms")

t = time.perf_counter()
for _ in range(200):  # eight full-size requests in flight, as OpenOCD does
    for _ in range(8):
        send(bytes([0x12, 0]) + bytes(1022))
    for _ in range(8):
        assert reply()[0] == 0x12
dt = time.perf_counter() - t
print(f"pipelined 1600 x 1024 bytes in {dt:.2f} s ({1600 / dt:.0f} kB/s)")

assert cmd(2, 1) == b"\x02\x01"
cmd(0x11, *struct.pack("<I", 1000000))
cmd(0x12, 56, *[255] * 7); cmd(0x12, 16, 0x9E, 0xE7); cmd(0x12, 56, *[255] * 7); cmd(0x12, 8, 0)
r = cmd(5, 0, 1, 2)
print("target    IDCODE 0x%08X" % struct.unpack("<I", r[3:7]) if r[2] == 1 else f"target    none (ack {r[2]})")
cmd(3)

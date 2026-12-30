/* Host test: the real swim.c and dap.c talk pulse by pulse to a simulated STM8S103.
 *   test_swim          runs the checks
 *   test_swim --pipe   serves DAP packets on stdin/stdout, for test_stm8_tool.py */
#include "../src/dap.h"
#include "../src/swd_port.h"
#include "../src/swim.h"
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

/* ---- simulated STM8, time in CPU cycles (168 per us) ---- */
#define US 168ull
static uint64_t now;
static double clk = 21.0; /* CPU cycles per SWIM clock; 21 = exactly 8 MHz */
static double trimmed_clk = 21.0;
static uint64_t rise, released;
static int host_low, rst = 1, absent, stuck, collisions;
static uint64_t edge, rst_high_at;
static uint8_t mem[0x10000], csr;
static int on, npulse, cmd, nargs, left, corrupt, runs;
static uint32_t pulse[8], args[4], addr;
static uint32_t shift, nbits, expect; /* expect: bits of the frame incl. header and parity */
static uint64_t tx_low[16], tx_high[16];
static int ntx, wait_ack, pul_step, dul_step, pul, dul, eop, wrpg, block_mode, block_n;
static uint32_t block_addr;
static uint8_t block[64];
static uint64_t busy_until;
static int programmed;

static int target_low(void)
{
    if (stuck)
        return 1;
    for (int i = 0; i < ntx; i++)
        if (now >= tx_low[i] && now < tx_high[i])
            return 1;
    return 0;
}

static int hs(void) { return csr >> 4 & 1; }
static uint64_t ticks(double n) { return (uint64_t)(n * clk); }

static void tx_bits(uint64_t t, uint32_t v, int n)
{
    int len = hs() ? 10 : 22;
    if (ntx && now >= tx_high[ntx - 1])
        ntx = 0; /* else append: the data follows our own ack bit */
    while (n--) {
        tx_low[ntx] = t;
        tx_high[ntx++] = t + ticks(v >> n & 1 ? 2 : len - 2);
        t += ticks(len);
    }
}

static void tx_sync(uint64_t t)
{
    ntx = 1;
    tx_low[0] = t;
    tx_high[0] = t + ticks(128);
}

static uint8_t mem_read(uint32_t a)
{
    a &= 0xFFFF;
    if (a == 0x7F80)
        return csr | (rst && now > rst_high_at + 500 * US ? 2 : 0);
    if (!(csr & 0x20))
        return 0;
    if (a == 0x505F) {
        uint8_t v = (uint8_t)(0x40 | dul << 3 | eop << 2 | pul << 1 | wrpg);
        eop = wrpg = 0;
        return v;
    }
    return mem[a];
}

static void mem_write(uint32_t a, uint8_t v)
{
    a &= 0xFFFF;
    if (a == 0x7F80) {
        csr = v & 0xBD;
        return;
    }
    if (!(csr & 0x20))
        return;
    int is_flash = a >= 0x8000 && a < 0xA000, is_ee = a >= 0x4000 && a < 0x4280;
    if (is_flash || is_ee) {
        if (!(is_flash ? pul : dul)) {
            wrpg = 1;
            return;
        }
        if (!(mem[0x7F99] & 8))
            return; /* the tool must stall the CPU first */
        if (block_mode) {
            if (!block_n)
                block_addr = a;
            block[block_n++ & 63] = v;
            if (block_n < 64)
                return;
            if (block_addr % 64 == 0)
                memcpy(mem + block_addr, block, 64);
            block_mode = 0;
        } else {
            mem[a] = v;
        }
        programmed++;
        eop = 1;
        busy_until = now + 6000 * US;
        return;
    }
    if (a == 0x5062) {
        pul = pul_step && v == 0xAE;
        pul_step = v == 0x56;
    } else if (a == 0x5064) {
        dul = dul_step && v == 0x56;
        dul_step = v == 0xAE;
    } else if (a == 0x505F) {
        pul &= v >> 1;
        dul &= v >> 3;
    } else if (a == 0x505C) {
        block_mode = mem[0x505B] == 0x01 && v == 0xFE;
        block_n = 0;
    } else if (a >= 0x4000 && a < 0x5000) {
        return; /* option bytes, unique ID */
    }
    mem[a] = v;
}

static void send_data(uint64_t t)
{
    uint32_t d = mem_read(addr);
    uint32_t p = (uint32_t)__builtin_parity(d);
    if (corrupt) {
        corrupt--;
        p ^= 1;
    }
    tx_bits(t, 1u << 9 | d << 1 | p, 10);
    wait_ack = 1;
}

static void frame_reset(void) { nbits = shift = 0; }

/* One complete frame: v without header, end = end of the parity bit. */
static void frame(uint32_t v, uint64_t end)
{
    int bits = (int)expect - 2;
    uint32_t d = v >> 1;
    int ok = !__builtin_parity(v) && end >= busy_until;
    int len = hs() ? 10 : 22;
    tx_bits(end, (uint32_t)ok, 1);
    uint64_t after = end + ticks(len);
    if (!ok)
        return;
    if (bits == 3) {
        cmd = (int)d;
        nargs = 0;
        if (cmd == 0) {
            if ((csr & 0x24) == 0x24) {
                on = 0;
                npulse = 0;
                csr = 0;
                runs++;
            }
            mem[0x7F99] = 0;
            pul = dul = 0;
            return;
        }
        expect = 10;
    } else if (nargs < 4) {
        args[nargs++] = d;
        if (nargs == 4) {
            left = (int)args[0];
            addr = args[1] << 16 | args[2] << 8 | args[3];
            if (cmd == 1)
                send_data(after);
        }
    } else {
        mem_write(addr++, (uint8_t)d);
        if (!--left)
            expect = 5;
    }
}

static void host_bit(uint32_t b, uint64_t start)
{
    uint64_t end = start + ticks(hs() ? 10 : 22);
    if (wait_ack) {
        wait_ack = 0;
        if (b) {
            addr++;
            left--;
        }
        if (left)
            send_data(end);
        else
            expect = 5;
        return;
    }
    if (!nbits && b)
        return; /* the host's header is 0 */
    shift = shift << 1 | b;
    if (++nbits == expect) {
        uint32_t v = shift;
        frame_reset();
        frame(v, end);
    }
}

static void host_edge(int low)
{
    if (low == host_low)
        return;
    host_low = low;
    if (low) {
        if (target_low())
            collisions++;
        edge = now;
        return;
    }
    released = now;
    if (absent)
        return;
    uint64_t d = now - edge;
    if (on) {
        if (d > ticks(64)) {
            csr &= (uint8_t)~0x10;
            frame_reset();
            wait_ack = 0;
            expect = 5;
            tx_sync(now + ticks(4));
        } else {
            host_bit(d <= ticks(hs() ? 4.5 : 8.5), edge);
        }
        return;
    }
    if (d < 15 * US)
        return;
    if (d < 100 * US) {
        npulse = 0;
        return;
    }
    pulse[npulse++ & 7] = (uint32_t)(d / US);
    if (npulse == 8) {
        int good = 1;
        for (int i = 0; i < 8; i++)
            good &= pulse[i] / 10 == (i < 4 ? 50u : 25u);
        npulse = 0;
        if (good) {
            on = 1;
            expect = 5;
            frame_reset();
            wait_ack = 0;
            tx_sync(now + 300 * US);
        }
    }
}

/* ---- pins and time ---- */
void port_init(void) {}
void port_connect(void) {}
void port_clk(uint32_t v) { (void)v; }
void port_dio(uint32_t v) { (void)v; }
uint32_t port_dio_in(void) { return 1; }
uint32_t port_clk_in(void) { return 1; }
void port_dio_dir(uint32_t o) { (void)o; }
void port_reset(uint32_t v)
{
    if (v && !rst) {
        rst_high_at = now;
        clk = trimmed_clk;
        mem[0x7F99] = 0;
        pul = dul = 0;
    }
    rst = !!v;
}
uint32_t port_reset_in(void) { return (uint32_t)rst; }
void port_disconnect(void) { host_edge(0); port_reset(1); }
void port_swim_connect(void) { host_edge(0); port_reset(0); }
void port_swim(uint32_t v) { now += 2; host_edge(!v); }
uint32_t port_swim_in(void) { now += 5; return !(host_low || target_low() || now - released < rise); }
uint32_t port_cycles(void) { return (uint32_t)(now += 3); }
uint32_t dap_micros(void) { return (uint32_t)(++now / US); }
void dap_delay_us(uint32_t us) { now += us * US; }

/* ---- helpers ---- */
static uint8_t R[DAP_PACKET_SIZE];
static size_t N;
#define CMD(...) do { uint8_t q_[] = {__VA_ARGS__}; memset(R, 0xEE, sizeof R); \
        N = dap_process(q_, sizeof q_, R, sizeof R); } while (0)
#define A(a) (uint8_t)(a), (uint8_t)((a) >> 8), 0, 0

static void power_on(void)
{
    on = npulse = csr = ntx = wait_ack = 0;
    busy_until = 0;
}

static int run_pipe(void)
{
    static uint8_t q[DAP_PACKET_SIZE];
    uint8_t h[2];
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    while (fread(h, 1, 2, stdin) == 2) {
        size_t n = h[0] | (size_t)h[1] << 8;
        if (n > sizeof q || fread(q, 1, n, stdin) != n)
            return 1;
        n = dap_process(q, n, R, sizeof R);
        h[0] = (uint8_t)n;
        h[1] = (uint8_t)(n >> 8);
        fwrite(h, 1, 2, stdout);
        fwrite(R, 1, n, stdout);
        fflush(stdout);
    }
    return 0;
}

int main(int argc, char **argv)
{
    for (int i = 0; i < 0x2000; i++)
        mem[0x8000 + i] = (uint8_t)(i * 7 + (i >> 8));
    dap_init("SER");
    if (argc > 1 && !strcmp(argv[1], "--pipe"))
        return run_pipe();

    /* target clock from 5 % slow to 5 % fast, untrimmed before reset */
    for (int fast = 0; fast < 2; fast++)
        for (int k = -5; k <= 5; k++) {
            power_on();
            clk = 21.0 * (1 - k * 0.02);
            trimmed_clk = 21.0 * (1 + k * 0.01);
            CMD(0x80, (uint8_t)fast);
            CHECK(N == 5 && R[1] == 0 && R[2] == (fast ? 0xB2 : 0xA2));
            int khz = R[3] | R[4] << 8, real = (int)(168000 / trimmed_clk);
            CHECK(khz > real - 100 && khz < real + 100);
            CMD(0x81, A(0x8000), 0xF4, 3); /* 1012 bytes */
            CHECK(N == 2 + 1012 && R[1] == 0 && !memcmp(R + 2, mem + 0x8000, 1012));
            CMD(0x82, A(0x0010), 4, 0, 1, 2, 0xFF, 0);
            CHECK(N == 4 && R[1] == 0 && R[2] == 4 && !memcmp(mem + 0x10, "\1\2\xFF\0", 4));
            CMD(0x83); CHECK(N == 2 && R[1] == 0 && !on);
        }
    CHECK(runs == 22 && collisions == 0);
    trimmed_clk = 21.0;

    /* connecting again while SWIM is still active in the target */
    CMD(0x80, 1); CHECK(R[1] == 0);
    dap_release();
    CHECK(on);
    CMD(0x81, A(0x8000), 1, 0); CHECK(N == 2 && R[1] == 4);
    CMD(0x80, 1); CHECK(R[1] == 0 && R[2] == 0xB2);

    /* a bad parity bit is refused and the byte comes again; too many are reported */
    corrupt = 2;
    CMD(0x81, A(0x8100), 4, 0); CHECK(R[1] == 0 && !memcmp(R + 2, mem + 0x8100, 4));
    corrupt = 4;
    CMD(0x81, A(0x8100), 4, 0); CHECK(N == 2 && R[1] == 3);
    corrupt = 0;
    CMD(0x81, A(0x8100), 4, 0); CHECK(R[1] == 0 && !memcmp(R + 2, mem + 0x8100, 4)); /* now at low speed */

    /* busy target: NACK is retried, then reported */
    busy_until = now + 20000 * US;
    CMD(0x81, A(0x8100), 1, 0); CHECK(N == 3 && R[1] == 0 && now > busy_until);
    busy_until = now + 90000 * US;
    CMD(0x81, A(0x8100), 1, 0); CHECK(N == 2 && R[1] == 2);
    busy_until = 0;

    /* limits */
    CMD(0x81, A(0x8000), 0xFF, 3); CHECK(N == 1 && R[0] == 0xFF); /* does not fit */
    CMD(0x82, A(0x10), 4, 0, 1, 2); CHECK(N == 1 && R[0] == 0xFF); /* truncated */
    CMD(0x81, 0xFF, 0xFF, 0xFF, 0, 2, 0); CHECK(N == 1 && R[0] == 0xFF); /* past 24 bits */
    CMD(0x81, A(0x8000), 0, 0); CHECK(N == 2 && R[1] == 0);

    /* reset pin, and SWD takes the port over */
    CMD(0x10, 0, 0x80, 0, 0, 0, 0); CHECK(!rst);
    CMD(0x10, 0x80, 0x80, 0, 0, 0, 0); CHECK(rst);
    CMD(0x02, 1); CHECK(R[1] == 1 && !swim_connected());

    /* target disappears, no target, shorted line */
    power_on();
    CMD(0x80, 0); CHECK(R[1] == 0);
    absent = 1;
    CMD(0x81, A(0x8000), 1, 0); CHECK(N == 2 && R[1] == 1);
    CMD(0x80, 1); CHECK(N == 5 && R[1] == 1 && !swim_connected());
    absent = 0;
    ntx = 0;
    stuck = 1;
    CMD(0x80, 1); CHECK(R[1] == 5);
    CMD(0x84); CHECK(N == 10 && R[1] == 0 && R[2] == 0xFF && R[5] == 0xFF); /* SWIM never rises */
    stuck = 0;
    rise = 108; /* 642 ns, measured on a board without the external pull-up */
    CMD(0x80, 1); CHECK(N == 5 && R[1] == 6 && !swim_connected());
    rise = 0;
    CMD(0x84); CHECK(N == 10 && !R[3] && !R[4] && !R[5] && !R[6] && !swim_connected() && rst);

    printf("%d checks, %d failed\n", checks, fails);
    return fails != 0;
}

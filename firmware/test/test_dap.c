/* Host test: the real swd.c and dap.c talk bit by bit to a simulated target. */
#include "../src/dap.h"
#include "../src/swd.h"
#include "../src/swd_port.h"
#include <stdio.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

/* ---- simulated target ---- */
#define IDCODE 0x2BA01477u
enum { LOCKED, IDLE, REQ, RUN };
static uint32_t h_clk = 1, h_dio = 1, h_out, t_out, t_dio, rst = 1, contention;
static int st, ones, bitn, waits, faults, bad_parity, absent, transfers;
static int ap_busy; /* idle clocks still needed after an AP write, as a real STM32F103 clone does */
static uint32_t req, ack, shift, sel, tar, rdbuff, ctrl, aborts, mem[256];

static uint32_t ap_read(uint32_t a)
{
    a |= sel & 0xF0;
    if (a == 0xC) {
        uint32_t v = mem[tar / 4 % 256];
        tar += 4;
        return v;
    }
    return a == 0x4 ? tar : a == 0xFC ? 0x24770011 : 0;
}

static uint32_t reg_read(uint32_t r)
{
    uint32_t a = r & 0xC;
    if (r & 1) {
        uint32_t prev = rdbuff;
        rdbuff = ap_read(a);
        return prev;
    }
    return a == 0 ? IDCODE : a == 4 ? ctrl : a == 0xC ? rdbuff : 0;
}

static void reg_write(uint32_t r, uint32_t v)
{
    uint32_t a = r & 0xC;
    if (r & 1) {
        if (a == 0xC) {
            mem[tar / 4 % 256] = v;
            tar += 4;
        } else if (a == 4) {
            tar = v;
        }
    } else if (a == 0) {
        aborts = v;
        faults = 0;
    } else if (a == 4) {
        ctrl = v;
    } else if (a == 8) {
        sel = v;
    }
}

/* The target samples and drives on the rising edge. */
static void rising(void)
{
    uint32_t d = h_out ? h_dio : t_out ? t_dio : 1;
    if (h_out && t_out)
        contention++;
    ones = h_out && d ? ones + 1 : 0;
    if (ones >= 50) { /* line reset; the next start bit counts after a low */
        st = LOCKED;
        t_out = 0;
        ap_busy = 0;
        bitn = -1;
        return;
    }
    if (absent)
        return;
    if (st == LOCKED) {
        if (bitn == -1 && !d)
            st = IDLE;
        return;
    }
    if (st == IDLE) {
        if (h_out && !d && ap_busy)
            ap_busy--;
        if (h_out && d) {
            if (ap_busy) {
                st = LOCKED;
                bitn = 0;
                return;
            }
            st = REQ;
            req = 1;
            bitn = 1;
        }
        return;
    }
    if (st == REQ) {
        req |= d << bitn++;
        if (bitn < 8)
            return;
        uint32_t r = req >> 1 & 0xF;
        bitn = 0;
        if ((req >> 5 & 1) != (uint32_t)__builtin_parity(r) || (req >> 6 & 1) || !(req >> 7)) {
            st = LOCKED;
            return;
        }
        req = r;
        st = RUN;
        transfers++;
        ack = waits ? (waits--, 2) : faults && r != 0 ? 4 : 1;
        return;
    }
    int n = bitn++; /* 0 is the turnaround clock */
    if (n < 3) {
        t_out = 1;
        t_dio = ack >> n & 1;
        if (n == 2 && ack == 1 && (req & 2))
            shift = reg_read(req);
    } else if (ack != 1) { /* 3: release, 4: turnaround */
        t_out = 0;
        if (n == 4)
            st = IDLE;
    } else if (req & 2) { /* 3..34 data, 35 parity, 36 release, 37 turnaround */
        if (n < 35)
            t_dio = shift >> (n - 3) & 1;
        else if (n == 35)
            t_dio = (uint32_t)(__builtin_parity(shift) ^ bad_parity);
        else
            t_out = 0;
        if (n == 37)
            st = IDLE;
    } else { /* 3 release, 4 turnaround, 5..36 data, 37 parity */
        t_out = 0;
        if (n == 3)
            shift = 0;
        else if (n > 4 && n < 37)
            shift |= d << (n - 5);
        else if (n == 37) {
            if (d == (uint32_t)__builtin_parity(shift))
                reg_write(req, shift);
            if (req & 1)
                ap_busy = 2;
            st = IDLE;
        }
    }
}

/* ---- pins and time ---- */
void port_init(void) {}
void port_connect(void) { h_out = h_clk = h_dio = 1; }
void port_disconnect(void) { h_out = 0; }
void port_clk(uint32_t v)
{
    uint32_t old = h_clk;
    h_clk = !!v;
    if (h_clk && !old)
        rising();
}
void port_dio(uint32_t v) { h_dio = v & 1; }
uint32_t port_dio_in(void) { return h_out ? h_dio : t_out ? t_dio : 1; }
uint32_t port_clk_in(void) { return h_clk; }
void port_dio_dir(uint32_t o) { h_out = o; }
void port_reset(uint32_t v) { rst = !!v; }
uint32_t port_reset_in(void) { return rst; }
static uint32_t now, cycles;
/* No STM8 here: the SWIM line just stays high. */
void port_swim_connect(void) { h_out = 0; }
void port_swim(uint32_t v) { (void)v; }
uint32_t port_swim_in(void) { return 1; }
uint32_t port_cycles(void) { return cycles += 50; }
uint32_t dap_micros(void) { return now += 1000; }
void dap_delay_us(uint32_t us) { now += us; }

/* ---- helpers ---- */
static uint8_t R[DAP_PACKET_SIZE + 16];
static size_t N;
#define CMD(...) do { uint8_t q_[] = {__VA_ARGS__}; memset(R, 0xEE, sizeof R); \
        N = dap_process(q_, sizeof q_, R, DAP_PACKET_SIZE); } while (0)
#define W32(v) (uint8_t)(v), (uint8_t)((uint32_t)(v) >> 8), (uint8_t)((uint32_t)(v) >> 16), (uint8_t)((uint32_t)(v) >> 24)
#define LINE_RESET() do { CMD(0x12, 56, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF); CMD(0x12, 8, 0); } while (0)
static uint32_t rd32(size_t o) { return R[o] | (uint32_t)R[o + 1] << 8 | (uint32_t)R[o + 2] << 16 | (uint32_t)R[o + 3] << 24; }

int main(void)
{
    static uint8_t q[DAP_PACKET_SIZE];

    dap_init("SER");
    CMD(0x00, 0xFF); CHECK(N == 4 && R[1] == 2 && R[2] == 0 && R[3] == 4);
    CMD(0x00, 0xF0); CHECK(N == 3 && R[1] == 1 && (R[2] & 3) == 1);
    CMD(0x00, 0x03); CHECK(N == 6 && !memcmp(R + 2, "SER", 4));
    CMD(0x05, 0, 1, 0x02); CHECK(N == 1 && R[0] == 0xFF); /* not connected */
    CMD(0x02, 2); CHECK(N == 2 && R[1] == 0);             /* JTAG refused */
    CMD(0x02, 1); CHECK(N == 2 && R[1] == 1);
    CMD(0x11, W32(4000000)); CHECK(N == 2 && R[1] == 0);
    CMD(0x04, 0, 5, 0, 3, 0); CHECK(R[1] == 0);
    LINE_RESET(); CHECK(N == 2 && R[1] == 0);

    /* DP registers */
    CMD(0x05, 0, 1, 0x02);
    CHECK(N == 7 && R[1] == 1 && R[2] == 1 && rd32(3) == IDCODE);
    CMD(0x05, 0, 2, 0x04, W32(0x50000000), 0x06);
    CHECK(N == 7 && R[1] == 2 && R[2] == 1 && rd32(3) == 0x50000000);

    /* memory writes, then chained posted reads mixed with a DP read */
    CMD(0x05, 0, 4, 0x05, W32(0), 0x0D, W32(0x11223344), 0x0D, W32(0xA5A5A5A5), 0x05, W32(0));
    CHECK(N == 3 && R[1] == 4 && R[2] == 1 && mem[0] == 0x11223344 && mem[1] == 0xA5A5A5A5);
    CMD(0x05, 0, 3, 0x0F, 0x0F, 0x02);
    CHECK(N == 15 && R[1] == 3 && rd32(3) == 0x11223344 && rd32(7) == 0xA5A5A5A5 && rd32(11) == IDCODE);

    /* largest blocks that fit a packet */
    uint32_t cnt = (DAP_PACKET_SIZE - 5) / 4;
    CMD(0x05, 0, 1, 0x05, W32(0));
    q[0] = 0x06;
    q[2] = (uint8_t)cnt;
    q[3] = (uint8_t)(cnt >> 8);
    q[4] = 0x0D;
    for (uint32_t i = 0; i < cnt; i++) {
        uint32_t v = i * 0x9E3779B9u;
        memcpy(q + 5 + i * 4, &v, 4);
    }
    N = dap_process(q, 5 + cnt * 4, R, DAP_PACKET_SIZE);
    CHECK(N == 4 && (R[1] | R[2] << 8) == (int)cnt && R[3] == 1);
    CMD(0x05, 0, 1, 0x05, W32(0));
    CMD(0x06, 0, (uint8_t)cnt, (uint8_t)(cnt >> 8), 0x0F);
    CHECK(N == 4 + cnt * 4 && R[3] == 1);
    int same = 1;
    for (uint32_t i = 0; i < cnt; i++)
        same &= rd32(4 + i * 4) == i * 0x9E3779B9u;
    CHECK(same);
    CMD(0x06, 0, 0, 2, 0x0F); CHECK(N == 1 && R[0] == 0xFF);          /* response too large */
    CMD(0x06, 0, 9, 0, 0x0D, 1, 2, 3); CHECK(N == 1 && R[0] == 0xFF); /* truncated */

    /* WAIT is retried, then reported */
    waits = 5;
    CMD(0x05, 0, 1, 0x02);
    CHECK(R[1] == 1 && R[2] == 1 && rd32(3) == IDCODE);
    waits = 99;
    transfers = 0;
    CMD(0x05, 0, 1, 0x02);
    CHECK(N == 3 && R[1] == 0 && R[2] == 2 && transfers == 6);
    waits = 0;

    /* FAULT stops the list, and the command after it still parses */
    faults = 1;
    CMD(0x7F, 2, 0x05, 0, 2, 0x05, W32(4), 0x0F, 0x00, 0x04);
    CHECK(R[0] == 0x7F && R[1] == 2 && R[2] == 5 && R[3] == 0 && R[4] == 4 && R[5] == 0 && !memcmp(R + 7, "2.1.0", 6));
    CMD(0x08, 0, W32(0x1E)); CHECK(R[1] == 0 && aborts == 0x1E && !faults);
    CMD(0x05, 0, 1, 0x02); CHECK(R[2] == 1);

    bad_parity = 1;
    CMD(0x05, 0, 1, 0x02); CHECK(N == 3 && R[1] == 0 && R[2] == 8);
    bad_parity = 0;

    /* value match */
    CMD(0x05, 0, 2, 0x20, W32(0xF0000000), 0x16, W32(0x50000000)); CHECK(N == 3 && R[1] == 2 && R[2] == 1);
    CMD(0x05, 0, 1, 0x16, W32(0x10000000)); CHECK(R[1] == 0 && R[2] == 0x11);

    /* raw sequence: IDCODE request, then ack and data */
    CMD(0x1D, 2, 8, 0xA5, 0x80 | 38);
    CHECK(N == 7 && R[1] == 0 && (R[2] >> 1 & 7) == 1 &&
          (uint32_t)((R[2] | (uint64_t)R[3] << 8 | (uint64_t)R[4] << 16 | (uint64_t)R[5] << 24 | (uint64_t)R[6] << 32) >> 4) == IDCODE);
    LINE_RESET();

    /* reset pin */
    CMD(0x10, 0x00, 0x80, W32(0)); CHECK(N == 2 && !(R[1] & 0x80) && rst == 0);
    CMD(0x10, 0x80, 0x80, W32(100)); CHECK((R[1] & 0x80) && rst == 1);

    /* no target, unknown commands */
    absent = 1;
    LINE_RESET();
    CMD(0x05, 0, 1, 0x02); CHECK(N == 3 && R[1] == 0 && R[2] == 7);
    absent = 0;
    CMD(0x07); CHECK(N == 0);
    CMD(0x81, W32(0x8000), 1, 0); CHECK(N == 2 && R[1] == 4); /* SWIM not connected */
    CMD(0x80, 1); CHECK(N == 5 && R[1] == 1);                 /* no STM8 */
    CMD(0x02, 1);
    CMD(0x55); CHECK(N == 1 && R[0] == 0xFF);
    CMD(0x7F, 1, 0x7F, 1, 0); CHECK(N == 1 && R[0] == 0xFF); /* a bad batch is refused as a whole */
    CHECK(contention == 0);

    /* random packets must never write past the response limit */
    uint32_t s = 1;
    int overrun = 0;
    CMD(0x02, 1);
    for (int i = 0; i < 20000; i++) {
        size_t n = 1 + (size_t)i % 40;
        for (size_t k = 0; k < n; k++) {
            s = s * 1664525u + 1013904223u;
            q[k] = (uint8_t)(s >> 24);
        }
        if (i & 1)
            q[0] %= 0x20;
        if (q[0] == 0x04 || q[0] == 0x7E || q[0] == 0x7F)
            q[0] = 0x05; /* would set 65535 retries and take forever */
        memset(R + 64, 0xEE, 16);
        size_t got = dap_process(q, n, R, 64);
        for (int k = 64; k < 80; k++)
            overrun |= R[k] != 0xEE;
        overrun |= got > 64;
    }
    CHECK(!overrun);

    /* and it still works afterwards */
    dap_release();
    t_out = 0;
    waits = faults = 0;
    contention = 0;
    CMD(0x02, 1);
    LINE_RESET();
    CMD(0x05, 0, 1, 0x02);
    CHECK(R[2] == 1 && rd32(3) == IDCODE);
    CHECK(contention == 0);

    printf("%d checks, %d failed\n", checks, fails);
    return fails != 0;
}

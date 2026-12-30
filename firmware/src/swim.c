/* Bit-banged STM8 SWIM host, see ST UM0470. The line is open drain. A bit is a
 * low pulse, short for 1 and long for 0. All times derive from the target's own
 * clock, measured on the synchronisation pulse it sends (128 SWIM clocks). */
#include "swim.h"
#include "dap.h"
#include "swd_port.h"

#define CYCLES_PER_US 168u
#define CLK128_NOMINAL (16u * CYCLES_PER_US) /* 128 clocks at 8 MHz */
#define ACK_TIMEOUT (100u * CYCLES_PER_US)
#define DATA_TIMEOUT (10000u * CYCLES_PER_US) /* a read may wait for the flash */
#define SYNC_TIMEOUT (5000u * CYCLES_PER_US)
#define MAX_RISE (300u * CYCLES_PER_US / 1000u) /* ST asks for 100 ns, the rest is margin */
#define BUSY_US 50000u /* longest time a frame is repeated after NACK */
#define READ_CHUNK 32u /* interrupts are off for one chunk, about 1 ms */
#define WRITE_CHUNK 128u

#define SWIM_CSR 0x7F80u
#define CSR_SAFE_MASK 0x80
#define CSR_SWIM_DM 0x20
#define CSR_HS 0x10
#define CSR_RST 0x04
#define CSR_HSIT 0x02

enum { CMD_SRST = 0, CMD_ROTF = 1, CMD_WOTF = 2 };

static bool active, fast_mode;
static uint32_t clk128 = CLK128_NOMINAL; /* CPU cycles per 128 SWIM clocks */
static uint32_t low0, low1, period, limit;
static uint32_t next; /* earliest start of the next bit */
static bool host_sent;

static uint32_t clocks_x2(uint32_t n) { return clk128 * n / 256u; } /* n half clocks */

static void set_speed(bool fast)
{
    uint32_t n = fast ? 10 : 22;
    fast_mode = fast;
    low1 = clocks_x2(2 * 2);
    low0 = clocks_x2((n - 2) * 2);
    period = clocks_x2(n * 2);
    limit = clocks_x2(fast ? 9 : 17); /* 1 up to 4 (8) clocks, 0 from 5 (9) */
}

static inline void wait_until(uint32_t t)
{
    while ((int32_t)(port_cycles() - t) < 0)
        ;
}

static void idle(void)
{
    next = port_cycles() + period;
    host_sent = false;
}

static void send_bit(uint32_t v)
{
    wait_until(next);
    uint32_t t = port_cycles();
    port_swim(0);
    wait_until(t + (v ? low1 : low0));
    port_swim(1);
    next = t + period;
    host_sent = true;
}

/* Returns the bit, or -1. */
static int recv_bit(uint32_t timeout)
{
    /* Our own bit has to end first; its last 2 clocks are high. */
    if (host_sent)
        wait_until(next - clocks_x2(2));
    host_sent = false;
    uint32_t s = port_cycles(), t, d;
    while (port_swim_in())
        if (port_cycles() - s > timeout)
            return -1;
    t = port_cycles();
    while (!port_swim_in())
        if (port_cycles() - t > 2 * period)
            return -1;
    d = port_cycles() - t;
    next = t + period;
    return d <= limit;
}

/* Sends header, n bits and parity. Repeats while the target answers NACK. */
static uint8_t send_frame(uint32_t v, uint32_t n)
{
    uint32_t start = dap_micros();
    do {
        uint32_t irq = port_irq_off();
        send_bit(0);
        for (uint32_t i = n; i--;)
            send_bit(v >> i & 1);
        send_bit((uint32_t)__builtin_parity(v));
        int ack = recv_bit(ACK_TIMEOUT);
        port_irq_restore(irq);
        if (ack < 0)
            return SWIM_NO_RESPONSE;
        if (ack)
            return SWIM_OK;
    } while (dap_micros() - start < BUSY_US);
    return SWIM_BUSY;
}

static uint8_t recv_byte(uint8_t *out, uint32_t timeout)
{
    for (int tries = 0; tries < 4; tries++) {
        int b = recv_bit(timeout);
        uint32_t v = 0;
        if (b < 0)
            return SWIM_NO_RESPONSE;
        if (!b)
            return SWIM_BAD_DATA; /* the target's header is 1 */
        for (int i = 0; i < 9; i++) {
            b = recv_bit(ACK_TIMEOUT);
            if (b < 0)
                return SWIM_BAD_DATA;
            v = v << 1 | (uint32_t)b;
        }
        bool ok = !__builtin_parity(v); /* data and parity bit together */
        send_bit(ok);
        if (ok) {
            *out = (uint8_t)(v >> 1);
            return SWIM_OK;
        }
    }
    return SWIM_BAD_DATA;
}

/* Waits for the synchronisation pulse and takes the bit times from it. */
static bool sync(void)
{
    uint32_t s = port_cycles(), t;
    wait_until(s + CYCLES_PER_US / 8); /* rise time */
    while (port_swim_in())
        if (port_cycles() - s > SYNC_TIMEOUT)
            return false;
    t = port_cycles();
    while (!port_swim_in())
        if (port_cycles() - t > 4 * CLK128_NOMINAL)
            return false;
    t = port_cycles() - t;
    if (t < CLK128_NOMINAL * 5 / 8 || t > CLK128_NOMINAL * 13 / 8)
        return false;
    clk128 = t;
    return true;
}

/* Ends whatever is going on. The target falls back to low speed. */
static bool comm_reset(void)
{
    uint32_t irq = port_irq_off(), t = port_cycles();
    port_swim(0);
    wait_until(t + CLK128_NOMINAL * 5 / 4);
    port_swim(1);
    bool ok = sync();
    port_irq_restore(irq);
    set_speed(false);
    idle();
    return ok;
}

static uint8_t send_header(uint32_t cmd, uint32_t addr, uint32_t n)
{
    uint8_t e = send_frame(cmd, 3);
    if (!e)
        e = send_frame(n, 8);
    if (!e)
        e = send_frame(addr >> 16 & 0xFF, 8);
    if (!e)
        e = send_frame(addr >> 8 & 0xFF, 8);
    return e;
}

uint8_t swim_read(uint32_t addr, uint8_t *data, size_t n)
{
    if (!active)
        return SWIM_NOT_CONNECTED;
    while (n) {
        uint32_t k = n > READ_CHUNK ? READ_CHUNK : (uint32_t)n;
        idle();
        uint8_t e = send_header(CMD_ROTF, addr, k);
        if (!e) {
            /* The target starts sending right after this frame. */
            uint32_t irq = port_irq_off();
            e = send_frame(addr & 0xFF, 8);
            for (uint32_t i = 0; i < k && !e; i++)
                e = recv_byte(data + i, DATA_TIMEOUT);
            port_irq_restore(irq);
        }
        if (e) {
            comm_reset();
            return e;
        }
        addr += k;
        data += k;
        n -= k;
    }
    return SWIM_OK;
}

uint8_t swim_write(uint32_t addr, const uint8_t *data, size_t n, size_t *done)
{
    *done = 0;
    if (!active)
        return SWIM_NOT_CONNECTED;
    while (*done < n) {
        uint32_t k = n - *done > WRITE_CHUNK ? WRITE_CHUNK : (uint32_t)(n - *done);
        idle();
        uint8_t e = send_header(CMD_WOTF, addr, k);
        if (!e)
            e = send_frame(addr & 0xFF, 8);
        for (uint32_t i = 0; i < k && !e; i++) {
            e = send_frame(data[*done], 8);
            if (!e)
                ++*done;
        }
        if (e) {
            comm_reset();
            return e;
        }
        addr += k;
    }
    return SWIM_OK;
}

static uint8_t write_csr(uint8_t v)
{
    size_t done;
    return swim_write(SWIM_CSR, &v, 1, &done);
}

/* CPU cycles SWIM needs to go high after a 20 us low pulse. */
static uint32_t rise_time(void)
{
    uint32_t irq = port_irq_off();
    port_swim(0);
    dap_delay_us(20);
    port_swim(1);
    uint32_t t = port_cycles(), d = 0;
    while (!port_swim_in() && d < 5000 * CYCLES_PER_US)
        d = port_cycles() - t;
    port_irq_restore(irq);
    return d;
}

static uint8_t start(bool fast, uint8_t *csr)
{
    dap_delay_us(1000);
    if (!port_swim_in())
        return SWIM_LINE_LOW;
    if (rise_time() > MAX_RISE)
        return SWIM_SLOW_RISE;
    dap_delay_us(1000);

    /* Entry sequence, with the target held in reset: 4 pulses at 1 kHz, 4 at 2 kHz. */
    port_swim(0);
    dap_delay_us(20);
    for (int i = 0; i < 8; i++) {
        uint32_t half = i < 4 ? 500 : 250;
        port_swim(1);
        dap_delay_us(half);
        port_swim(0);
        dap_delay_us(half);
    }
    uint32_t irq = port_irq_off();
    port_swim(1);
    bool ok = sync();
    port_irq_restore(irq);
    set_speed(false);
    idle();
    /* If SWIM was still active from before, only a communication reset gets an answer. */
    if (!ok && !comm_reset())
        return SWIM_NO_RESPONSE;

    active = true;
    uint8_t e = write_csr(CSR_SAFE_MASK | CSR_SWIM_DM);
    if (e)
        return e;
    port_reset(1);
    for (int i = 0; i < 50 && !port_reset_in(); i++)
        dap_delay_us(1000);
    dap_delay_us(10000); /* slow NRST edge, option byte loading */
    comm_reset();        /* the target's clock is trimmed now: measure it again */

    for (int i = 0;; i++) {
        e = swim_read(SWIM_CSR, csr, 1);
        if (e)
            return e;
        if (!fast || (*csr & CSR_HSIT) || i == 10)
            break;
        dap_delay_us(1000);
    }
    if (!(*csr & CSR_SWIM_DM))
        return SWIM_BAD_DATA;
    if (fast && (*csr & CSR_HSIT)) {
        e = write_csr(CSR_SAFE_MASK | CSR_SWIM_DM | CSR_HS);
        if (e)
            return e;
        set_speed(true);
        /* On failure the read has already gone back to low speed. */
        if (swim_read(SWIM_CSR, csr, 1) || !(*csr & CSR_HS)) {
            comm_reset();
            return swim_read(SWIM_CSR, csr, 1);
        }
    }
    return SWIM_OK;
}

uint8_t swim_connect(bool fast, uint8_t *csr)
{
    *csr = 0;
    active = false;
    clk128 = CLK128_NOMINAL;
    set_speed(false);
    port_swim_connect();
    uint8_t e = start(fast, csr);
    if (e)
        swim_disconnect();
    return e;
}

void swim_disconnect(void)
{
    active = false;
    port_disconnect();
}

void swim_lines(uint32_t *swim_ns, uint32_t *reset_us)
{
    active = false;
    port_swim_connect(); /* also pulls nRESET low */
    dap_delay_us(1000);
    uint32_t t, d = rise_time();
    *swim_ns = port_swim_in() ? d * 1000 / CYCLES_PER_US : SWIM_NEVER;

    port_reset(1);
    t = dap_micros();
    d = 0;
    while (!port_reset_in() && d < 100000)
        d = dap_micros() - t;
    *reset_us = port_reset_in() ? d : SWIM_NEVER;
    swim_disconnect();
}

bool swim_connected(void) { return active; }
uint32_t swim_clock_khz(void) { return 128u * CYCLES_PER_US * 1000u / clk128; }

uint8_t swim_reset_run(void)
{
    if (!active)
        return SWIM_NOT_CONNECTED;
    uint8_t e = write_csr((uint8_t)(CSR_SAFE_MASK | CSR_SWIM_DM | CSR_RST | (fast_mode ? CSR_HS : 0)));
    if (!e) {
        idle();
        e = send_frame(CMD_SRST, 3);
    }
    swim_disconnect();
    return e;
}

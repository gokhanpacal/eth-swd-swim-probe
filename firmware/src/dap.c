/* CMSIS-DAP command processor: SWD, plus vendor commands for STM8 SWIM. */
#include "dap.h"
#include "swd.h"
#include "swd_port.h"
#include "swim.h"
#include <stdbool.h>
#include <string.h>

enum {
    ID_INFO = 0x00, ID_HOST_STATUS = 0x01, ID_CONNECT = 0x02, ID_DISCONNECT = 0x03,
    ID_TRANSFER_CONFIGURE = 0x04, ID_TRANSFER = 0x05, ID_TRANSFER_BLOCK = 0x06,
    ID_TRANSFER_ABORT = 0x07, ID_WRITE_ABORT = 0x08, ID_DELAY = 0x09,
    ID_RESET_TARGET = 0x0A, ID_SWJ_PINS = 0x10, ID_SWJ_CLOCK = 0x11,
    ID_SWJ_SEQUENCE = 0x12, ID_SWD_CONFIGURE = 0x13, ID_SWD_SEQUENCE = 0x1D,
    /* Vendor commands. Each answers with a swim_status byte, then:
     *   CONNECT u8 flags (1 = high speed)  -> u8 SWIM_CSR, u16 SWIM clock in kHz
     *   READ    u32 address, u16 count     -> the data, only if the status is 0
     *   WRITE   u32 address, u16 count, data -> u16 bytes written
     *   RESET   (runs the program, ends the connection)
     *   LINES   (wiring check)             -> u32 SWIM rise in ns, u32 nRESET rise in us */
    ID_SWIM_CONNECT = 0x80, ID_SWIM_READ = 0x81, ID_SWIM_WRITE = 0x82, ID_SWIM_RESET = 0x83,
    ID_SWIM_LINES = 0x84,
    ID_QUEUE = 0x7E, ID_EXECUTE = 0x7F, ID_INVALID = 0xFF,
};
#define DAP_OK 0x00
#define DAP_ERR 0xFF
#define REQ_MATCH_VALUE 0x10
#define REQ_MATCH_MASK 0x20
#define ACK_MISMATCH 0x10

/* Bounds-checked cursors: reads past the end give 0 and set `bad`,
 * writes past the end are dropped and set `bad`. */
struct in { const uint8_t *p, *end; bool bad; };
struct out { uint8_t *base, *p, *end; bool bad; };

static uint8_t get8(struct in *i)
{
    if (i->p >= i->end) {
        i->bad = true;
        return 0;
    }
    return *i->p++;
}
static uint32_t get16(struct in *i) { uint32_t v = get8(i); return v | (uint32_t)get8(i) << 8; }
static uint32_t get32(struct in *i) { uint32_t v = get16(i); return v | get16(i) << 16; }
static void put8(struct out *o, uint32_t v)
{
    if (o->p >= o->end)
        o->bad = true;
    else
        *o->p++ = (uint8_t)v;
}
static void put32(struct out *o, uint32_t v)
{
    for (int k = 0; k < 4; k++, v >>= 8)
        put8(o, v);
}

static const char *serial_no = "";
static bool connected;
static uint32_t retry_count = 100, match_retry, match_mask;

void dap_init(const char *serial)
{
    serial_no = serial;
    swd_init();
}

void dap_release(void)
{
    swim_disconnect();
    swd_disconnect();
    connected = false;
    swd_cfg = (struct swd_config){.turnaround = 1};
    retry_count = 100;
    match_retry = 0;
    match_mask = 0;
}

static uint8_t transfer(uint32_t req, uint32_t *data)
{
    uint8_t ack;
    uint32_t retry = retry_count;
    do
        ack = swd_transfer((uint8_t)req, data);
    while (ack == SWD_WAIT && retry--);
    return ack;
}

static void info(struct in *in, struct out *out)
{
    const char *s = NULL;
    uint8_t id = get8(in);
    switch (id) {
    case 0x01: s = "eth-swd-swim-probe"; break;
    case 0x02: s = "Ethernet CMSIS-DAP"; break;
    case 0x03: s = serial_no; break;
    case 0x04: s = "2.1.0"; break;
    case 0x09: s = "0.3.2"; break;
    case 0xF0: put8(out, 1); put8(out, 0x01 | 0x10); return; /* SWD, atomic commands */
    case 0xFE: put8(out, 1); put8(out, DAP_PACKET_COUNT); return;
    case 0xFF:
        put8(out, 2);
        put8(out, DAP_PACKET_SIZE & 0xFF);
        put8(out, DAP_PACKET_SIZE >> 8);
        return;
    }
    if (!s) {
        put8(out, 0);
        return;
    }
    size_t n = strlen(s) + 1;
    put8(out, n);
    while (n--)
        put8(out, (uint8_t)*s++);
}

/* AP reads are posted: each returns the previous result, RDBUFF the last. */
static void do_transfer(struct in *in, struct out *out)
{
    get8(in); /* DAP index, unused with SWD */
    uint32_t count = get8(in), done = 0, i;
    uint8_t ack = 0;
    bool posted = false, check_write = false;
    uint8_t *hdr = out->p;
    put8(out, 0);
    put8(out, 0);

    for (i = 0; i < count && !in->bad && !out->bad; i++) {
        uint32_t v = 0, req = get8(in);
        bool rd = req & SWD_READ;
        if (!rd || (req & REQ_MATCH_VALUE))
            v = get32(in);
        if (in->bad)
            break;

        bool chain = posted && rd && (req & SWD_AP) && !(req & REQ_MATCH_VALUE);
        if (posted) {
            uint32_t prev = 0;
            ack = transfer(chain ? req : SWD_RDBUFF, &prev);
            posted = chain;
            if (ack != SWD_OK) {
                /* The read that was counted earlier never delivered its data. */
                done--;
                i++;
                break;
            }
            put32(out, prev);
        }
        if (rd) {
            check_write = false;
            if (req & REQ_MATCH_VALUE) {
                uint32_t got = 0, tries = match_retry;
                if (req & SWD_AP) {
                    ack = transfer(req, NULL);
                    if (ack != SWD_OK) {
                        i++;
                        break;
                    }
                }
                do
                    ack = transfer(req, &got);
                while (ack == SWD_OK && (got & match_mask) != v && tries--);
                if (ack == SWD_OK && (got & match_mask) != v)
                    ack |= ACK_MISMATCH;
            } else if (req & SWD_AP) {
                if (!chain)
                    ack = transfer(req, NULL);
                posted = ack == SWD_OK;
            } else {
                ack = transfer(req, &v);
                if (ack == SWD_OK)
                    put32(out, v);
            }
        } else if (req & REQ_MATCH_MASK) {
            match_mask = v;
            ack = SWD_OK;
        } else {
            ack = transfer(req, &v);
            check_write = true;
        }
        if (ack != SWD_OK) {
            i++;
            break;
        }
        done++;
    }
    /* Skip what was not executed so that a following command can be parsed. */
    for (; i < count && !in->bad; i++) {
        uint32_t req = get8(in);
        if (!(req & SWD_READ) || (req & REQ_MATCH_VALUE))
            get32(in);
    }
    if (ack == SWD_OK && posted) {
        uint32_t v = 0;
        ack = transfer(SWD_RDBUFF, &v);
        if (ack == SWD_OK)
            put32(out, v);
        else
            done--;
    } else if (ack == SWD_OK && check_write) {
        ack = transfer(SWD_RDBUFF, NULL); /* flushes the last write, reports its fault */
    }
    if (!out->bad) {
        hdr[0] = (uint8_t)done;
        hdr[1] = ack;
    }
}

static void do_transfer_block(struct in *in, struct out *out)
{
    get8(in);
    uint32_t count = get16(in), req = get8(in), done = 0, v;
    uint8_t ack = 0;
    uint8_t *hdr = out->p;
    put8(out, 0);
    put8(out, 0);
    put8(out, 0);
    if (in->bad || out->bad || !count)
        return;
    if (req & SWD_READ) {
        if (count * 4 > (size_t)(out->end - out->p)) {
            out->bad = true;
            return;
        }
        bool ap = req & SWD_AP;
        ack = ap ? transfer(req, NULL) : SWD_OK;
        while (ack == SWD_OK && done < count) {
            ack = transfer(ap && done == count - 1 ? SWD_RDBUFF : req, &v);
            if (ack == SWD_OK) {
                put32(out, v);
                done++;
            }
        }
    } else {
        if (count * 4 > (size_t)(in->end - in->p)) {
            in->bad = true;
            return;
        }
        const uint8_t *next = in->p + count * 4;
        do {
            v = get32(in);
            ack = transfer(req, &v);
        } while (ack == SWD_OK && ++done < count);
        in->p = next;
        if (ack == SWD_OK)
            ack = transfer(SWD_RDBUFF, NULL);
    }
    hdr[0] = (uint8_t)done;
    hdr[1] = (uint8_t)(done >> 8);
    hdr[2] = ack;
}

static void swj_pins(struct in *in, struct out *out)
{
    uint32_t val = get8(in), sel = get8(in), wait = get32(in);
    if (in->bad)
        return;
    if (connected) {
        if (sel & 0x01)
            port_clk(val & 0x01);
        if (sel & 0x02)
            port_dio((val >> 1) & 1);
    }
    if ((connected || swim_connected()) && (sel & 0x80))
        port_reset(val & 0x80);
    if (wait > 3000000)
        wait = 3000000;
    uint32_t start = dap_micros(), pins;
    do {
        pins = port_clk_in() | port_dio_in() << 1 | port_reset_in() << 7;
    } while (((pins ^ val) & sel & 0x83) && dap_micros() - start < wait);
    put8(out, pins);
}

static void swj_sequence(struct in *in)
{
    uint32_t n = get8(in);
    if (!n)
        n = 256;
    while (n && !in->bad) {
        uint32_t k = n > 8 ? 8 : n;
        uint32_t b = get8(in);
        if (!in->bad && connected)
            swd_write_bits(b, k);
        n -= k;
    }
}

static void swd_sequence(struct in *in, struct out *out)
{
    uint32_t cnt = get8(in);
    uint8_t *status = out->p;
    put8(out, connected ? DAP_OK : DAP_ERR);
    while (cnt-- && !in->bad && !out->bad) {
        uint32_t inf = get8(in), n = inf & 0x3F;
        if (!n)
            n = 64;
        if (connected)
            swd_drive(!(inf & 0x80));
        while (n) {
            uint32_t k = n > 8 ? 8 : n;
            if (inf & 0x80) {
                put8(out, connected ? swd_read_bits(k) : 0);
            } else {
                uint32_t b = get8(in);
                if (connected && !in->bad)
                    swd_write_bits(b, k);
            }
            n -= k;
        }
    }
    if (connected)
        swd_drive(1);
    if (in->bad && status < out->end)
        *status = DAP_ERR;
}

static void swim_cmd(uint8_t id, struct in *in, struct out *out)
{
    uint8_t *status = out->p;
    put8(out, 0);
    if (id == ID_SWIM_CONNECT) {
        uint32_t flags = get8(in);
        uint8_t csr;
        if (in->bad || out->end - out->p < 3) {
            in->bad = true;
            return;
        }
        dap_release();
        *status = swim_connect(flags & 1, &csr);
        uint32_t khz = swim_clock_khz();
        put8(out, csr);
        put8(out, khz);
        put8(out, khz >> 8);
        return;
    }
    if (id == ID_SWIM_RESET) {
        if (!out->bad)
            *status = swim_reset_run();
        return;
    }
    if (id == ID_SWIM_LINES) {
        uint32_t swim, reset;
        if (out->end - out->p < 8) {
            out->bad = true;
            return;
        }
        dap_release();
        swim_lines(&swim, &reset);
        put32(out, swim);
        put32(out, reset);
        return;
    }
    uint32_t addr = get32(in), n = get16(in);
    if (in->bad || out->bad || addr > 0xFFFFFF || n > 0x1000000 - addr) {
        in->bad = true;
    } else if (id == ID_SWIM_READ) {
        if (n > (size_t)(out->end - out->p)) {
            out->bad = true;
            return;
        }
        *status = swim_read(addr, out->p, n);
        if (*status == SWIM_OK)
            out->p += n;
    } else {
        size_t done;
        if (n > (size_t)(in->end - in->p) || out->end - out->p < 2) {
            in->bad = true;
            return;
        }
        *status = swim_write(addr, in->p, n, &done);
        in->p += n;
        put8(out, done);
        put8(out, done >> 8);
    }
}

static void run(struct in *in, struct out *out, bool nested)
{
    uint8_t id = get8(in);
    if (id == ID_TRANSFER_ABORT)
        return; /* transfers are synchronous, nothing to abort, no response */
    uint8_t *start = out->p;
    put8(out, id);

    switch (id) {
    case ID_INFO: info(in, out); break;
    case ID_HOST_STATUS: get16(in); put8(out, DAP_OK); break;
    case ID_CONNECT: {
        uint8_t port = get8(in);
        bool ok = !in->bad && port <= 1; /* default or SWD */
        if (ok) {
            if (swim_connected())
                swim_disconnect();
            swd_connect();
            connected = true;
        }
        put8(out, ok ? 1 : 0);
        break;
    }
    case ID_DISCONNECT: dap_release(); put8(out, DAP_OK); break;
    case ID_TRANSFER_CONFIGURE: {
        uint32_t idle = get8(in), retry = get16(in), match = get16(in);
        if (!in->bad) {
            swd_cfg.idle_cycles = (uint8_t)idle;
            retry_count = retry;
            match_retry = match;
        }
        put8(out, DAP_OK);
        break;
    }
    case ID_TRANSFER:
    case ID_TRANSFER_BLOCK:
        if (!connected) {
            in->bad = true;
            break;
        }
        if (id == ID_TRANSFER)
            do_transfer(in, out);
        else
            do_transfer_block(in, out);
        break;
    case ID_WRITE_ABORT: {
        get8(in);
        uint32_t v = get32(in);
        bool ok = !in->bad && connected && swd_transfer(0, &v) == SWD_OK;
        put8(out, ok ? DAP_OK : DAP_ERR);
        break;
    }
    case ID_DELAY: dap_delay_us(get16(in)); put8(out, DAP_OK); break;
    case ID_RESET_TARGET: put8(out, DAP_OK); put8(out, 0); break;
    case ID_SWJ_PINS: swj_pins(in, out); break;
    case ID_SWJ_CLOCK: {
        uint32_t hz = get32(in);
        if (hz && !in->bad)
            swd_set_clock(hz);
        put8(out, hz ? DAP_OK : DAP_ERR);
        break;
    }
    case ID_SWJ_SEQUENCE: swj_sequence(in); put8(out, connected ? DAP_OK : DAP_ERR); break;
    case ID_SWD_CONFIGURE: {
        uint32_t c = get8(in);
        if (!in->bad) {
            swd_cfg.turnaround = (uint8_t)((c & 3) + 1);
            swd_cfg.data_phase = (c >> 2) & 1;
        }
        put8(out, DAP_OK);
        break;
    }
    case ID_SWD_SEQUENCE: swd_sequence(in, out); break;
    case ID_SWIM_CONNECT:
    case ID_SWIM_READ:
    case ID_SWIM_WRITE:
    case ID_SWIM_RESET:
    case ID_SWIM_LINES: swim_cmd(id, in, out); break;
    case ID_QUEUE: /* the network already queues, so run it right away */
    case ID_EXECUTE:
        if (nested) {
            in->bad = true;
            break;
        }
        uint32_t n = get8(in);
        put8(out, n);
        while (n-- && !in->bad && !out->bad)
            run(in, out, true);
        break;
    default: in->bad = true; break;
    }
    if (in->bad || out->bad) { /* malformed or unsupported */
        out->p = start;
        out->bad = false;
        put8(out, ID_INVALID);
        in->bad = true;
    }
}

size_t dap_process(const uint8_t *req, size_t req_len, uint8_t *resp, size_t resp_max)
{
    struct in in = {req, req + req_len, false};
    struct out out = {resp, resp, resp + resp_max, false};
    run(&in, &out, false);
    return (size_t)(out.p - out.base);
}

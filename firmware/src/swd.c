/* Bit-banged SWD host. SWDIO changes while SWCLK is low and is sampled by the
 * target on the rising edge; we sample just before the next rising edge. */
#include "swd.h"
#include "swd_port.h"

#define CPU_HZ 168000000u
#define EDGE_OVERHEAD 14u /* approx. CPU cycles per half period without delay */
#define LOOP_CYCLES 4u
/* An STM32F103 clone (IDCODE 0x2BA01477) does not answer the next request when
 * it comes less than 2 clocks after an AP write. */
#define AP_WRITE_IDLE 4u

struct swd_config swd_cfg = {.turnaround = 1};
static uint32_t delay_loops;

static inline __attribute__((always_inline)) void half_period(void)
{
    uint32_t n = delay_loops;
    port_nops();
    while (n--)
        __asm volatile("nop");
}

void swd_set_clock(uint32_t hz)
{
    uint32_t half = hz ? CPU_HZ / 2u / hz : CPU_HZ;
    delay_loops = half > EDGE_OVERHEAD ? (half - EDGE_OVERHEAD + LOOP_CYCLES - 1) / LOOP_CYCLES : 0;
}

void swd_init(void)
{
    port_init();
    swd_set_clock(1000000);
}

void swd_connect(void) { port_connect(); }
void swd_disconnect(void) { port_disconnect(); }
void swd_drive(uint32_t out) { port_dio_dir(out); }

void swd_write_bits(uint32_t v, uint32_t n)
{
    while (n--) {
        port_clk(0);
        port_dio(v & 1);
        v >>= 1;
        half_period();
        port_clk(1);
        half_period();
    }
}

uint32_t swd_read_bits(uint32_t n)
{
    uint32_t v = 0;
    for (uint32_t i = 0; i < n; i++) {
        port_clk(0);
        half_period();
        v |= port_dio_in() << i;
        port_clk(1);
        half_period();
    }
    return v;
}

uint8_t swd_transfer(uint8_t req, uint32_t *data)
{
    uint32_t r = req & 0x0F;
    uint32_t trn = swd_cfg.turnaround;
    uint32_t is_read = req & SWD_READ;

    /* start, APnDP, RnW, A2, A3, parity, stop, park */
    swd_write_bits(0x81u | r << 1 | (uint32_t)__builtin_parity(r) << 5, 8);
    port_dio_dir(0);
    swd_read_bits(trn);
    uint8_t ack = (uint8_t)swd_read_bits(3);

    if (ack == SWD_OK) {
        if (is_read) {
            uint32_t v = swd_read_bits(32);
            uint32_t p = swd_read_bits(1);
            swd_read_bits(trn);
            port_dio_dir(1);
            if (p != (uint32_t)__builtin_parity(v))
                ack = SWD_ERROR;
            else if (data)
                *data = v;
        } else {
            swd_read_bits(trn);
            port_dio_dir(1);
            swd_write_bits(*data, 32);
            swd_write_bits((uint32_t)__builtin_parity(*data), 1);
        }
        uint32_t n = swd_cfg.idle_cycles;
        if ((req & SWD_AP) && !is_read && n < AP_WRITE_IDLE)
            n = AP_WRITE_IDLE;
        while (n) {
            uint32_t k = n > 32 ? 32 : n;
            swd_write_bits(0, k);
            n -= k;
        }
    } else if (ack == SWD_WAIT || ack == SWD_FAULT) {
        if (swd_cfg.data_phase && is_read) {
            swd_read_bits(32);
            swd_read_bits(1);
        }
        swd_read_bits(trn);
        port_dio_dir(1);
        if (swd_cfg.data_phase && !is_read) {
            swd_write_bits(0, 32);
            swd_write_bits(0, 1);
        }
    } else {
        /* Nobody answered: stay off the bus for a whole data phase. */
        swd_read_bits(32);
        swd_read_bits(1 + trn);
        port_dio_dir(1);
        ack = SWD_NO_ACK;
    }
    port_dio(1);
    return ack;
}

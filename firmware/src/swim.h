#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum swim_status {
    SWIM_OK = 0,
    SWIM_NO_RESPONSE = 1, /* nothing answered */
    SWIM_BUSY = 2,        /* the target kept refusing (NACK) */
    SWIM_BAD_DATA = 3,    /* parity or framing error */
    SWIM_NOT_CONNECTED = 4,
    SWIM_LINE_LOW = 5,    /* SWIM stays low: no pull-up or a short */
    SWIM_SLOW_RISE = 6,   /* the pull-up is missing or too weak */
};

/* Resets the target and leaves it with SWIM active. `csr` gets SWIM_CSR. */
uint8_t swim_connect(bool fast, uint8_t *csr);
void swim_disconnect(void);
bool swim_connected(void);
/* Measured SWIM clock in kHz, nominally 8000. */
uint32_t swim_clock_khz(void);
uint8_t swim_read(uint32_t addr, uint8_t *data, size_t n);
/* `done` gets the number of bytes the target accepted. */
uint8_t swim_write(uint32_t addr, const uint8_t *data, size_t n, size_t *done);
/* Resets the target, switches SWIM off and lets the program run. */
uint8_t swim_reset_run(void);

#define SWIM_NEVER 0xFFFFFFFFu
/* Wiring check without SWIM: pulls each line low, releases it and measures how
 * long it takes to go high. SWIM_NEVER after 5 ms (SWIM) or 100 ms (nRESET). */
void swim_lines(uint32_t *swim_ns, uint32_t *reset_us);

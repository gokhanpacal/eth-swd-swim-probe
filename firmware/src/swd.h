#pragma once
#include <stdint.h>

/* CMSIS-DAP request bits */
#define SWD_AP 0x01
#define SWD_READ 0x02
#define SWD_ADDR 0x0C
#define SWD_RDBUFF (SWD_READ | 0x0C)

#define SWD_OK 1
#define SWD_WAIT 2
#define SWD_FAULT 4
#define SWD_NO_ACK 7
#define SWD_ERROR 8 /* parity error on read */

struct swd_config {
    uint8_t turnaround; /* clocks, 1..4 */
    uint8_t data_phase; /* always clock the data phase, even on WAIT/FAULT */
    uint8_t idle_cycles;
};
extern struct swd_config swd_cfg;

void swd_init(void);
void swd_connect(void);
void swd_disconnect(void);
void swd_set_clock(uint32_t hz);
/* Bits go out / come in LSB first. */
void swd_write_bits(uint32_t v, uint32_t n);
uint32_t swd_read_bits(uint32_t n);
void swd_drive(uint32_t out);
/* One raw transfer, no retry. */
uint8_t swd_transfer(uint8_t req, uint32_t *data);

/* Target connector pins, all on port E:
 *   PE8 SWCLK, PE9 SWDIO, PE10 nRESET (open drain). PE11 is reserved for SWIM. */
#pragma once
#include <stdint.h>

#ifdef HOST_TEST
void port_init(void);
void port_connect(void);
void port_disconnect(void);
void port_clk(uint32_t v);
void port_dio(uint32_t v);
uint32_t port_dio_in(void);
uint32_t port_clk_in(void);
void port_dio_dir(uint32_t out);
void port_reset(uint32_t v);
uint32_t port_reset_in(void);
static inline void port_nops(void) {}
#else
#include "stm32f4xx_hal.h"
#define P_CLK 8
#define P_DIO 9
#define P_RST 10
#define P_MODER(pin, m) (GPIOE->MODER = (GPIOE->MODER & ~(3u << ((pin) * 2))) | ((uint32_t)(m) << ((pin) * 2)))

static inline void port_clk(uint32_t v) { GPIOE->BSRR = v ? 1u << P_CLK : 1u << (P_CLK + 16); }
static inline void port_dio(uint32_t v) { GPIOE->BSRR = (v & 1) ? 1u << P_DIO : 1u << (P_DIO + 16); }
static inline uint32_t port_dio_in(void) { return (GPIOE->IDR >> P_DIO) & 1; }
static inline uint32_t port_clk_in(void) { return (GPIOE->IDR >> P_CLK) & 1; }
static inline void port_dio_dir(uint32_t out) { P_MODER(P_DIO, out ? 1 : 0); }
static inline void port_reset(uint32_t v) { GPIOE->BSRR = v ? 1u << P_RST : 1u << (P_RST + 16); }
static inline uint32_t port_reset_in(void) { return (GPIOE->IDR >> P_RST) & 1; }
/* GPIO input synchroniser plus settling time at full speed. */
static inline void port_nops(void) { __asm volatile("nop\nnop\nnop\nnop\nnop\nnop"); }

static inline void port_disconnect(void)
{
    P_MODER(P_CLK, 0);
    P_MODER(P_DIO, 0);
    P_MODER(P_RST, 0);
}
static inline void port_init(void)
{
    __HAL_RCC_GPIOE_CLK_ENABLE();
    port_disconnect();
    GPIOE->OSPEEDR |= (3u << (P_CLK * 2)) | (3u << (P_DIO * 2));
    GPIOE->OTYPER |= 1u << P_RST;
    /* Weak pull-ups on SWDIO and nRESET. */
    GPIOE->PUPDR = (GPIOE->PUPDR & ~((3u << (P_DIO * 2)) | (3u << (P_RST * 2)))) |
                   (1u << (P_DIO * 2)) | (1u << (P_RST * 2));
}
static inline void port_connect(void)
{
    port_clk(1);
    port_dio(1);
    port_reset(1);
    P_MODER(P_CLK, 1);
    P_MODER(P_DIO, 1);
    P_MODER(P_RST, 1);
}
#endif

#include "dap.h"
#include "dap_tcp.h"
#include "eth_netif.h"
#include "status.h"
#include "stm32f4xx_hal.h"
#include "lwip/apps/netbiosns.h"
#include "lwip/init.h"
#include "lwip/timeouts.h"
#include <stdio.h>

#define HOSTNAME "eth-probe"

/* Discovery LEDs on port D */
#define LED_GREEN GPIO_PIN_12  /* heartbeat */
#define LED_ORANGE GPIO_PIN_13 /* on = has an address, blinking = link only, off = no link */
#define LED_RED GPIO_PIN_14    /* LAN8720 not found, or fatal error */
#define LED_BLUE GPIO_PIN_15   /* debugger connected */
#define LEDS (LED_GREEN | LED_ORANGE | LED_RED | LED_BLUE)

volatile struct probe_status g_status __attribute__((used)) = {.magic = STATUS_MAGIC};

void SysTick_Handler(void) { HAL_IncTick(); }

void board_panic(const char *msg)
{
    __disable_irq();
    g_status.panic = msg;
    GPIOD->BSRR = LED_RED | (uint32_t)(LED_GREEN | LED_ORANGE | LED_BLUE) << 16;
    for (;;)
        ;
}
void HardFault_Handler(void) { board_panic("HardFault"); }

uint32_t board_random(void)
{
    static uint32_t last;
    for (int i = 0; i < 1000; i++)
        if (RNG->SR & RNG_SR_DRDY)
            return last = RNG->DR;
    return last = last * 1664525u + DWT->CYCCNT;
}

uint32_t sys_now(void) { return HAL_GetTick(); }

uint32_t dap_micros(void)
{
    /* Extends the cycle counter, which wraps every 25 s. */
    static uint32_t last, frac, us;
    uint32_t now = DWT->CYCCNT, mhz = SystemCoreClock / 1000000u;
    frac += now - last;
    last = now;
    us += frac / mhz;
    frac %= mhz;
    return us;
}

void dap_delay_us(uint32_t t)
{
    uint32_t start = dap_micros();
    while (dap_micros() - start < t)
        ;
}

static void clock_init(void)
{
    __HAL_RCC_SYSCFG_CLK_ENABLE();
    __HAL_RCC_PWR_CLK_ENABLE();
    __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);
    RCC_OscInitTypeDef osc = {
        .OscillatorType = RCC_OSCILLATORTYPE_HSE,
        .HSEState = RCC_HSE_ON,
        .PLL = {.PLLState = RCC_PLL_ON, .PLLSource = RCC_PLLSOURCE_HSE,
                .PLLM = 8, .PLLN = 336, .PLLP = RCC_PLLP_DIV2, .PLLQ = 7},
    };
    RCC_ClkInitTypeDef clk = {
        .ClockType = RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2,
        .SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK,
        .AHBCLKDivider = RCC_SYSCLK_DIV1,
        .APB1CLKDivider = RCC_HCLK_DIV4,
        .APB2CLKDivider = RCC_HCLK_DIV2,
    };
    if (HAL_RCC_OscConfig(&osc) != HAL_OK || HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_5) != HAL_OK)
        board_panic("clock");
}

static void gpio_init(void)
{
    __HAL_RCC_GPIOD_CLK_ENABLE();
    __HAL_RCC_GPIOE_CLK_ENABLE();
    GPIO_InitTypeDef g = {.Pin = LEDS, .Mode = GPIO_MODE_OUTPUT_PP};
    HAL_GPIO_Init(GPIOD, &g);
    /* The accelerometer shares PA7 with CRS_DV: keep its chip select high. */
    HAL_GPIO_WritePin(GPIOE, GPIO_PIN_3, GPIO_PIN_SET);
    g.Pin = GPIO_PIN_3;
    HAL_GPIO_Init(GPIOE, &g);
}

static void leds(void)
{
    uint32_t t = HAL_GetTick(), on = 0;
    if (t % 1000 < 100)
        on |= LED_GREEN;
    if (!g_status.phy_id)
        on |= LED_RED;
    if (g_status.eth_state == ETH_ST_LINK_UP && (g_status.ip || t % 400 < 200))
        on |= LED_ORANGE;
    if (g_status.client)
        on |= LED_BLUE;
    GPIOD->BSRR = on | (LEDS & ~on) << 16;
}

int main(void)
{
    HAL_Init();
    gpio_init();
    clock_init();
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
    __HAL_RCC_RNG_CLK_ENABLE();
    RNG->CR = RNG_CR_RNGEN;
    g_status.sysclk_hz = SystemCoreClock;

    /* Locally administered MAC and serial number from the chip's unique ID. */
    uint32_t u0 = HAL_GetUIDw0(), u1 = HAL_GetUIDw1(), u2 = HAL_GetUIDw2();
    uint32_t h = (u0 ^ u1 * 31u ^ u2 * 131u) * 2654435761u;
    uint8_t mac[6] = {0x02, 0x80, (uint8_t)(h >> 24), (uint8_t)(h >> 16), (uint8_t)(h >> 8), (uint8_t)h};
    static char serial[25];
    snprintf(serial, sizeof serial, "%08lX%08lX%08lX", (unsigned long)u0, (unsigned long)u1, (unsigned long)u2);

    dap_init(serial);
    lwip_init();
    eth_start(mac, HOSTNAME);
    netbiosns_init(); /* lets Windows resolve the name without a DNS server */
    netbiosns_set_name("ETH-PROBE");
    dap_tcp_init();

    for (;;) {
        eth_poll();
        sys_check_timeouts();
        dap_tcp_poll();
        dap_micros();
        g_status.client = dap_tcp_has_client();
        g_status.uptime_ms = HAL_GetTick();
        leds();
    }
}

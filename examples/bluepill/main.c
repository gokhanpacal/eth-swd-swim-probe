/* Blinks the LED of a Blue Pill (PC13) on the internal 8 MHz clock. */
#include <stdint.h>

#define RCC_APB2ENR (*(volatile uint32_t *)0x40021018)
#define GPIOC_CRH   (*(volatile uint32_t *)0x40011004)
#define GPIOC_ODR   (*(volatile uint32_t *)0x4001100C)

volatile uint32_t blinks;
volatile uint32_t delay_loops = 200000;

static void wait(uint32_t n)
{
    while (n--)
        __asm volatile("nop");
}

static uint32_t next(uint32_t count)
{
    uint32_t result = count + 1;
    return result;
}

int main(void)
{
    RCC_APB2ENR |= 1u << 4;                                    /* port C clock */
    GPIOC_CRH = (GPIOC_CRH & ~(0xFu << 20)) | (2u << 20);      /* PC13: output, 2 MHz */
    while (1) {
        GPIOC_ODR ^= 1u << 13;
        blinks = next(blinks);
        wait(delay_loops);
    }
}

/* Vector table and C start-up for an STM32F103. Add interrupt handlers after the first 16 entries. */
#include <stdint.h>

extern uint32_t _stack, _data, _edata, _data_load, _bss, _ebss;
int main(void);

void Reset_Handler(void)
{
    uint32_t *from = &_data_load;
    for (uint32_t *to = &_data; to < &_edata;)
        *to++ = *from++;
    for (uint32_t *to = &_bss; to < &_ebss;)
        *to++ = 0;
    main();
    while (1) { }
}

void Default_Handler(void)
{
    while (1) { }
}

__attribute__((section(".vectors"), used)) void *const vectors[16] = {
    &_stack, Reset_Handler,
    Default_Handler, Default_Handler, Default_Handler, Default_Handler, Default_Handler, /* NMI and faults */
    0, 0, 0, 0,
    Default_Handler, Default_Handler, 0, Default_Handler, Default_Handler, /* SVC, debug, PendSV, SysTick */
};

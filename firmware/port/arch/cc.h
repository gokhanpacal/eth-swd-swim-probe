/* lwIP compiler/platform glue. */
#pragma once
#include <stdint.h>
uint32_t board_random(void);
void board_panic(const char *msg);
#define LWIP_RAND() board_random()
#define LWIP_PLATFORM_DIAG(x) ((void)0)
#define LWIP_PLATFORM_ASSERT(x) board_panic(x)

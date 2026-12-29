#pragma once
#include <stddef.h>
#include <stdint.h>

#define DAP_PACKET_SIZE 1024
#define DAP_PACKET_COUNT 8

void dap_init(const char *serial);
/* Runs one request, returns the response length (0: no response). */
size_t dap_process(const uint8_t *req, size_t req_len, uint8_t *resp, size_t resp_max);
/* Releases the target pins, e.g. when the client goes away. */
void dap_release(void);

/* Provided by the platform */
void dap_delay_us(uint32_t us);
uint32_t dap_micros(void);

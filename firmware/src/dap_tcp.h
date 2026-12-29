#pragma once
#include <stdbool.h>
#define DAP_TCP_PORT 4441
void dap_tcp_init(void);
void dap_tcp_poll(void);
bool dap_tcp_has_client(void);

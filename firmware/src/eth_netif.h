#pragma once
#include "lwip/netif.h"
void eth_start(const uint8_t mac[6], const char *hostname);
void eth_poll(void);
extern struct netif g_netif;

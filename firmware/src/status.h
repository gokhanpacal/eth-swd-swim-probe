#pragma once
#include <stdint.h>

enum eth_state {
    ETH_ST_NO_REFCLK = 0, /* MAC reset never finishes: no 50 MHz on PA1 */
    ETH_ST_NO_PHY,        /* clock present, no LAN8720 answering on MDIO */
    ETH_ST_LINK_DOWN,
    ETH_ST_LINK_UP,
};

#define STATUS_MAGIC 0x50425250u

/* Live state, readable over ST-Link while the firmware runs. */
struct probe_status {
    uint32_t magic;
    uint32_t uptime_ms;
    uint32_t sysclk_hz;
    uint32_t eth_state; /* enum eth_state */
    uint32_t phy_addr;
    uint32_t phy_id; /* 0: PHY not answering on MDIO */
    uint32_t ip; /* network byte order */
    uint32_t client;
    uint32_t dap_packets;
    const char *panic;
    uint32_t rx_frames;
    uint32_t tx_frames;
    uint32_t link_mbps;
};
extern volatile struct probe_status g_status;

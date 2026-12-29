/* lwIP netif on the STM32F407 MAC with a LAN8720 PHY over RMII.
 *   PA1 REF_CLK (50 MHz from the board)  PA2 MDIO   PA7 CRS_DV
 *   PC1 MDC   PC4 RXD0   PC5 RXD1   PB11 TX_EN   PB12 TXD0   PB13 TXD1
 *   PE2 nRST (wired on the DM-STF4BB base board) */
#include "eth_netif.h"
#include "status.h"
#include "stm32f4xx_hal.h"
#include "lwip/dhcp.h"
#include "lwip/etharp.h"
#include "lwip/memp.h"
#include <stdbool.h>
#include <stddef.h>
#include <string.h>

#define RX_BUF_SIZE 1536u
#define RX_BUF_COUNT 16u
#define TX_TIMEOUT_MS 20u

#define PHY_BCR 0u
#define PHY_BSR 1u
#define PHY_ID1 2u
#define PHY_ID2 3u
#define PHY_ANAR 4u
#define PHY_SCSR 31u
#define LAN8720_ID 0x0007C0F0u
#define PHY_SEARCH_TRIES 5u
#define BCR_RESET 0x8000u /* also restarts autonegotiation with the strapped defaults */
#define SIGNAL_TRIES 3u

struct rx_buf {
    struct pbuf_custom pc; /* must be first */
    uint8_t data[RX_BUF_SIZE] __attribute__((aligned(4)));
};
LWIP_MEMPOOL_DECLARE(RX_POOL, RX_BUF_COUNT, sizeof(struct rx_buf), "rx")

struct netif g_netif;
static ETH_HandleTypeDef heth;
static ETH_DMADescTypeDef rx_desc[ETH_RX_DESC_CNT], tx_desc[ETH_TX_DESC_CNT];
static uint8_t mac_addr[6];
static uint32_t phy;
static enum eth_state state = ETH_ST_NO_REFCLK;
static uint32_t signal_tries;
static uint32_t crc_base, rx_base;

void HAL_ETH_MspInit(ETH_HandleTypeDef *h)
{
    (void)h;
    GPIO_InitTypeDef g = {.Mode = GPIO_MODE_AF_PP, .Speed = GPIO_SPEED_FREQ_VERY_HIGH,
                          .Alternate = GPIO_AF11_ETH};
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();
    g.Pin = GPIO_PIN_1 | GPIO_PIN_2 | GPIO_PIN_7;
    HAL_GPIO_Init(GPIOA, &g);
    g.Pin = GPIO_PIN_11 | GPIO_PIN_12 | GPIO_PIN_13;
    HAL_GPIO_Init(GPIOB, &g);
    g.Pin = GPIO_PIN_1 | GPIO_PIN_4 | GPIO_PIN_5;
    HAL_GPIO_Init(GPIOC, &g);
    __HAL_RCC_ETH_CLK_ENABLE();
}

static void rx_free(struct pbuf *p) { LWIP_MEMPOOL_FREE(RX_POOL, p); }

void HAL_ETH_RxAllocateCallback(uint8_t **buff)
{
    struct rx_buf *b = LWIP_MEMPOOL_ALLOC(RX_POOL);
    *buff = b ? b->data : NULL; /* the HAL retries on the next poll */
    if (b) {
        b->pc.custom_free_function = rx_free;
        pbuf_alloced_custom(PBUF_RAW, 0, PBUF_REF, &b->pc, b->data, RX_BUF_SIZE);
    }
}

void HAL_ETH_RxLinkCallback(void **start, void **end, uint8_t *buff, uint16_t len)
{
    struct pbuf *p = &((struct rx_buf *)(void *)(buff - offsetof(struct rx_buf, data)))->pc.pbuf;
    p->next = NULL;
    p->len = p->tot_len = len;
    if (*start)
        pbuf_cat(*start, p);
    else
        *start = p;
    *end = p;
}

static err_t link_output(struct netif *n, struct pbuf *p)
{
    (void)n;
    ETH_BufferTypeDef buf[ETH_TX_DESC_CNT] = {0};
    ETH_TxPacketConfig cfg = {
        .Attributes = ETH_TX_PACKETS_FEATURES_CSUM | ETH_TX_PACKETS_FEATURES_CRCPAD,
        .ChecksumCtrl = ETH_CHECKSUM_IPHDR_PAYLOAD_INSERT_PHDR_CALC,
        .CRCPadCtrl = ETH_CRC_PAD_INSERT,
        .Length = p->tot_len,
        .TxBuffer = buf,
    };
    uint32_t i = 0;
    if (state != ETH_ST_LINK_UP)
        return ERR_IF;
    for (struct pbuf *q = p; q; q = q->next, i++) {
        if (i == ETH_TX_DESC_CNT)
            return ERR_IF;
        buf[i].buffer = q->payload;
        buf[i].len = q->len;
        if (i)
            buf[i - 1].next = &buf[i];
    }
    /* Blocks until the frame has left, so the pbuf needs no extra reference. */
    if (HAL_ETH_Transmit(&heth, &cfg, TX_TIMEOUT_MS) != HAL_OK)
        return ERR_IF;
    g_status.tx_frames++;
    return ERR_OK;
}

static err_t netif_setup(struct netif *n)
{
    n->name[0] = 'e';
    n->name[1] = 'n';
    n->output = etharp_output;
    n->linkoutput = link_output;
    n->mtu = 1500;
    n->hwaddr_len = 6;
    memcpy(n->hwaddr, mac_addr, 6);
    n->flags |= NETIF_FLAG_BROADCAST | NETIF_FLAG_ETHARP | NETIF_FLAG_ETHERNET;
    return ERR_OK;
}

static uint32_t phy_read(uint32_t reg)
{
    uint32_t v = 0;
    return HAL_ETH_ReadPHYRegister(&heth, phy, reg, &v) == HAL_OK ? v : 0xFFFFu;
}

static bool phy_find(void)
{
    for (phy = 0; phy < 32; phy++) {
        uint32_t id = phy_read(PHY_ID1) << 16 | phy_read(PHY_ID2);
        if ((id & 0xFFFFFFF0u) == LAN8720_ID) {
            g_status.phy_addr = phy;
            g_status.phy_id = id;
            HAL_ETH_WritePHYRegister(&heth, phy, PHY_BCR, BCR_RESET);
            return true;
        }
    }
    return false;
}

static void link_up(uint32_t speed, uint32_t duplex)
{
    ETH_MACConfigTypeDef c;
    HAL_ETH_GetMACConfig(&heth, &c);
    c.Speed = speed;
    c.DuplexMode = duplex;
    HAL_ETH_SetMACConfig(&heth, &c);
    if (HAL_ETH_Start(&heth) == HAL_OK) {
        state = ETH_ST_LINK_UP;
        crc_base = ETH->MMCRFCECR;
        rx_base = g_status.rx_frames;
        g_status.link_mbps = speed == ETH_SPEED_100M ? 100 : 10;
        netif_set_link_up(&g_netif);
    }
}

static void link_down(void)
{
    state = ETH_ST_LINK_DOWN;
    g_status.link_mbps = 0;
    netif_set_link_down(&g_netif);
    HAL_ETH_Stop(&heth);
}

/* RMII leaves only a few ns of margin at 100 Mbit/s. If frames arrive broken, reset the
 * PHY, and if that does not help go to 10 Mbit/s, where symbols last ten clocks. */
static void check_signal(void)
{
    uint32_t bad = ETH->MMCRFCECR - crc_base, good = g_status.rx_frames - rx_base;
    if (signal_tries > SIGNAL_TRIES || bad < 8 || bad < good)
        return;
    if (signal_tries++ < SIGNAL_TRIES) {
        HAL_ETH_WritePHYRegister(&heth, phy, PHY_BCR, BCR_RESET);
    } else {
        HAL_ETH_WritePHYRegister(&heth, phy, PHY_ANAR, 0x0061); /* 10BASE-T only */
        HAL_ETH_WritePHYRegister(&heth, phy, PHY_BCR, 0x1200);
    }
    link_down();
}

static void link_check(void)
{
    uint32_t bsr = phy_read(PHY_BSR), sc = phy_read(PHY_SCSR);
    if (phy_read(PHY_ID1) != LAN8720_ID >> 16)
        return; /* MDIO glitch: the values mean nothing, keep the link as it is */
    bool up = (bsr & 0x24) == 0x24 && (sc & (1u << 12)); /* link, negotiation done */

    if (up && state == ETH_ST_LINK_DOWN)
        link_up((sc >> 2 & 3) == 2 ? ETH_SPEED_100M : ETH_SPEED_10M,
                sc & 0x10 ? ETH_FULLDUPLEX_MODE : ETH_HALFDUPLEX_MODE);
    else if (!up && state == ETH_ST_LINK_UP)
        link_down();
    else if (up)
        check_signal();
}

/* The PHY negotiates on its own after power-up. If MDIO stays silent, assume the
 * usual result (100 Mbit/s full duplex) and keep looking for the PHY. */
static void phy_search(void)
{
    static uint32_t tries;
    if (phy_find()) {
        if (state == ETH_ST_LINK_UP)
            link_down();
        state = ETH_ST_LINK_DOWN;
    } else if (state == ETH_ST_NO_PHY && ++tries >= PHY_SEARCH_TRIES) {
        link_up(ETH_SPEED_100M, ETH_FULLDUPLEX_MODE);
    }
}

static void phy_hw_reset(void)
{
    GPIO_InitTypeDef g = {.Pin = GPIO_PIN_2, .Mode = GPIO_MODE_OUTPUT_PP};
    __HAL_RCC_GPIOE_CLK_ENABLE();
    HAL_GPIO_WritePin(GPIOE, GPIO_PIN_2, GPIO_PIN_RESET);
    HAL_GPIO_Init(GPIOE, &g);
    HAL_Delay(50);
    HAL_GPIO_WritePin(GPIOE, GPIO_PIN_2, GPIO_PIN_SET);
    HAL_Delay(5);
}

void eth_start(const uint8_t mac[6], const char *hostname)
{
    phy_hw_reset();
    memcpy(mac_addr, mac, 6);
    LWIP_MEMPOOL_INIT(RX_POOL);
    netif_add(&g_netif, NULL, NULL, NULL, NULL, netif_setup, netif_input);
    netif_set_hostname(&g_netif, hostname);
    netif_set_default(&g_netif);
    netif_set_up(&g_netif);
#ifdef PROBE_STATIC_IP
    ip4_addr_t ip, mask, gw = {0};
    ip4addr_aton(PROBE_STATIC_IP, &ip);
    IP4_ADDR(&mask, 255, 255, 255, 0);
    netif_set_addr(&g_netif, &ip, &mask, &gw);
#else
    dhcp_start(&g_netif); /* waits for the link by itself */
#endif

    heth.Instance = ETH;
    heth.Init.MACAddr = mac_addr;
    heth.Init.MediaInterface = HAL_ETH_RMII_MODE;
    heth.Init.RxDesc = rx_desc;
    heth.Init.TxDesc = tx_desc;
    heth.Init.RxBuffLen = RX_BUF_SIZE;
}

void eth_poll(void)
{
    static uint32_t last = (uint32_t)-1000;
    void *p;

    if (state == ETH_ST_LINK_UP)
        while (HAL_ETH_ReadData(&heth, &p) == HAL_OK) {
            g_status.rx_frames++;
            if (g_netif.input(p, &g_netif) != ERR_OK)
                pbuf_free(p);
        }

    uint32_t period = g_status.phy_id ? 200 : 1000;
    if (HAL_GetTick() - last >= period) {
        last = HAL_GetTick();
        /* Without the module the init times out; keep trying so it can be plugged in late. */
        if (state == ETH_ST_NO_REFCLK && HAL_ETH_Init(&heth) == HAL_OK)
            state = ETH_ST_NO_PHY;
        if (state != ETH_ST_NO_REFCLK && !g_status.phy_id)
            phy_search();
        if (g_status.phy_id)
            link_check();
    }
    g_status.eth_state = state;
    g_status.ip = netif_ip4_addr(&g_netif)->addr;
}

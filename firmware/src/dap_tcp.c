/* OpenOCD "cmsis-dap backend tcp" server: every request and response carries an
 * 8 byte little-endian header { "DAP\0", u16 length, u8 type, u8 reserved }.
 * One client at a time. */
#include "dap_tcp.h"
#include "dap.h"
#include "status.h"
#include "lwip/tcp.h"
#include <string.h>

#define HDR 8u
#define SIGNATURE 0x00504144u
#define TYPE_REQUEST 1
#define TYPE_RESPONSE 2

static struct tcp_pcb *client;
static struct pbuf *rxq;
static uint8_t req[DAP_PACKET_SIZE], resp[HDR + DAP_PACKET_SIZE];

static void drop_state(void)
{
    if (rxq)
        pbuf_free(rxq);
    rxq = NULL;
    client = NULL;
    dap_release();
}

static void on_err(void *arg, err_t err)
{
    (void)arg;
    (void)err;
    drop_state(); /* the pcb is already gone */
}

static err_t on_recv(void *arg, struct tcp_pcb *pcb, struct pbuf *p, err_t err)
{
    (void)arg;
    (void)err;
    if (!p) { /* closed by the client */
        tcp_recv(pcb, NULL);
        tcp_err(pcb, NULL);
        drop_state();
        if (tcp_close(pcb) != ERR_OK) {
            tcp_abort(pcb);
            return ERR_ABRT;
        }
        return ERR_OK;
    }
    if (rxq)
        pbuf_cat(rxq, p);
    else
        rxq = p;
    return ERR_OK;
}

static err_t on_accept(void *arg, struct tcp_pcb *pcb, err_t err)
{
    (void)arg;
    if (err != ERR_OK || !pcb)
        return ERR_VAL;
    if (client) {
        tcp_abort(pcb);
        return ERR_ABRT;
    }
    client = pcb;
    tcp_nagle_disable(pcb);
    /* Notice a vanished PC within about 20 s and free the probe. */
    ip_set_option(pcb, SOF_KEEPALIVE);
    pcb->keep_idle = 10000;
    pcb->keep_intvl = 2000;
    pcb->keep_cnt = 5;
    tcp_recv(pcb, on_recv);
    tcp_err(pcb, on_err);
    return ERR_OK;
}

void dap_tcp_init(void)
{
    struct tcp_pcb *l = tcp_new();
    if (l && tcp_bind(l, IP_ADDR_ANY, DAP_TCP_PORT) == ERR_OK && (l = tcp_listen(l)) != NULL)
        tcp_accept(l, on_accept);
}

bool dap_tcp_has_client(void) { return client != NULL; }

void dap_tcp_poll(void)
{
    uint8_t h[HDR];
    if (!client || !rxq || pbuf_copy_partial(rxq, h, HDR, 0) != HDR)
        return;

    uint32_t sig = h[0] | (uint32_t)h[1] << 8 | (uint32_t)h[2] << 16 | (uint32_t)h[3] << 24;
    uint32_t len = h[4] | (uint32_t)h[5] << 8;
    if (sig != SIGNATURE || h[6] != TYPE_REQUEST || !len || len > DAP_PACKET_SIZE) {
        tcp_abort(client); /* out of sync, on_err cleans up */
        return;
    }
    if (rxq->tot_len < HDR + len)
        return;
    /* Do not run a command whose answer could not be queued. */
    if (tcp_sndbuf(client) < sizeof resp || tcp_sndqueuelen(client) + 4 > TCP_SND_QUEUELEN)
        return;

    pbuf_copy_partial(rxq, req, (u16_t)len, HDR);
    rxq = pbuf_free_header(rxq, (u16_t)(HDR + len));
    tcp_recved(client, (u16_t)(HDR + len));

    size_t n = dap_process(req, len, resp + HDR, DAP_PACKET_SIZE);
    g_status.dap_packets++;
    if (!n)
        return;
    memcpy(resp, h, 4);
    resp[4] = (uint8_t)n;
    resp[5] = (uint8_t)(n >> 8);
    resp[6] = TYPE_RESPONSE;
    resp[7] = 0;
    if (tcp_write(client, resp, (u16_t)(HDR + n), TCP_WRITE_FLAG_COPY) != ERR_OK) {
        tcp_abort(client); /* a lost response would desynchronise the client */
        return;
    }
    tcp_output(client);
}

#ifndef _LWIPOPTS_H
#define _LWIPOPTS_H

// threadsafe_background variant: lwIP runs from a timer IRQ so the network
// stack stays responsive even while the main loop blocks on camera DMA/vsync.
#define NO_SYS                      1
#define LWIP_SOCKET                 0
#define LWIP_COMPAT_SOCKETS         0
#define LWIP_NETCONN                0
#define LWIP_DNS                    1
#define LWIP_TCP                    1
#define LWIP_IGMP                   1
#define LWIP_UDP                    1
#define LWIP_ICMP                   1
#define LWIP_DHCP                   1
#define LWIP_IPV4                   1
#define LWIP_TCP_KEEPALIVE          1
#define LWIP_NETIF_TX_SINGLE_PBUF   1
#define LWIP_DHCP_DOES_ARP_CHECK    0

// Memory sizing — bumped to host an HTTP server that streams BMP frames.
#define MEM_ALIGNMENT               4
#define MEM_SIZE                    16000
#define MEMP_NUM_TCP_SEG            64
#define MEMP_NUM_ARP_QUEUE          10
#define MEMP_NUM_PBUF               64
#define MEMP_NUM_TCP_PCB            8
#define MEMP_NUM_TCP_PCB_LISTEN     2
#define PBUF_POOL_SIZE              48
#define TCP_MSS                     1460
#define TCP_WND                     (8 * TCP_MSS)
#define TCP_SND_BUF                 (8 * TCP_MSS)
#define TCP_SND_QUEUELEN            ((4 * TCP_SND_BUF) / TCP_MSS)
#define LWIP_ARP                    1
#define LWIP_ETHERNET               1
#define LWIP_NETIF_STATUS_CALLBACK  1
#define LWIP_NETIF_LINK_CALLBACK    1
#define LWIP_NETIF_HOSTNAME         1
#define LWIP_NETIF_API              0
#define HW_CHECKSUM                 1
#define LWIP_CHECKSUM_CTRL_PER_NETIF 1

// Required by pico_cyw43_arch_lwip_threadsafe_background
#define CYW43_LWIP                  1

#endif

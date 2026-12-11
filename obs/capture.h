#pragma once
#include <stdint.h>
#define LAN_CAPTURE_BLOCK 1024u
#define LAN_CAPTURE_PLANES 8u
#define LAN_CAPTURE_SLOTS 8u

struct lan_block {
    uint32_t frames;
    uint32_t channels;
    uint32_t rate;
    uint64_t timestamp;
    float pcm[LAN_CAPTURE_PLANES][LAN_CAPTURE_BLOCK];
};

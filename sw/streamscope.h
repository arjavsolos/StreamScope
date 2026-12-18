#ifndef STREAMSCOPE_H
#define STREAMSCOPE_H
#include <stdint.h>
#include <stdbool.h>

/* Callbacks take byte offsets and return true only after a successful bus response. */
typedef struct {
    void *ctx;
    bool (*read32)(void *, uint32_t, uint32_t *);
    bool (*write32)(void *, uint32_t, uint32_t);
} ss_bus;

typedef struct {
    uint32_t cycles, bytes, packets, stalls, longest_stall, first_cycle, beats;
    uint8_t fault, frame_error;
    bool saturated, timed_out;
} ss_sample;

enum { SS_VALID_DROPPED=1, SS_CONTROL_CHANGED=2, SS_DATA_CHANGED=4 };

/* Caller serializes all access. A failed read can follow an effective clear.
   The last snapshot stays readable until another capture or hardware reset. */
static inline bool ss_read_snapshot(const ss_bus *bus, ss_sample *out) {
    uint32_t status;
    ss_sample s;
    if (!bus->read32(bus->ctx, 4, &status) || !(status & 16u)) return false;
    s.fault = (uint8_t)(status & 7u);
    s.frame_error = (uint8_t)((status >> 6) & 3u);
    s.timed_out = (status & 32u) != 0;
    s.saturated = (status & 8u) != 0;
    if (!bus->read32(bus->ctx, 0x08, &s.cycles) ||
        !bus->read32(bus->ctx, 0x0c, &s.bytes) ||
        !bus->read32(bus->ctx, 0x10, &s.packets) ||
        !bus->read32(bus->ctx, 0x14, &s.stalls) ||
        !bus->read32(bus->ctx, 0x18, &s.longest_stall) ||
        !bus->read32(bus->ctx, 0x20, &s.first_cycle) ||
        !bus->read32(bus->ctx, 0x24, &s.beats)) return false;
    *out = s;
    return true;
}

static inline bool ss_set_stall_limit(const ss_bus *bus, uint16_t cycles) {
    return bus->write32(bus->ctx, 0x2c, cycles);
}

static inline bool ss_set_packet_length(const ss_bus *bus, uint16_t beats) {
    return bus->write32(bus->ctx, 0x30, beats);
}

static inline bool ss_capture(const ss_bus *bus, bool clear_live, ss_sample *out) {
    return bus->write32(bus->ctx, 0, clear_live ? 3u : 1u) &&
           ss_read_snapshot(bus, out);
}
#endif

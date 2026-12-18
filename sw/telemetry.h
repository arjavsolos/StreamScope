#ifndef STREAMSCOPE_TELEMETRY_H
#define STREAMSCOPE_TELEMETRY_H
#include "streamscope.h"
#include <stdio.h>
#include <inttypes.h>

/* Serialize one successful snapshot. Caller owns stream and flushing. */
static inline bool ss_emit(FILE *stream, const ss_sample *s) {
    return fprintf(stream,
        "{\"cycles\":%" PRIu32 ",\"bytes\":%" PRIu32 ",\"beats\":%" PRIu32
        ",\"packets\":%" PRIu32 ",\"stalls\":%" PRIu32 ",\"longest_stall\":%" PRIu32
        ",\"first_cycle\":%" PRIu32 ",\"fault\":%u,\"frame_error\":%u,"
        "\"timed_out\":%u,\"saturated\":%u}\n",
        s->cycles, s->bytes, s->beats, s->packets, s->stalls, s->longest_stall,
        s->first_cycle, (unsigned)s->fault, (unsigned)s->frame_error,
        (unsigned)s->timed_out, (unsigned)s->saturated) >= 0;
}
#endif

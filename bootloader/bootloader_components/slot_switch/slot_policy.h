#pragma once
#include <stdbool.h>
#include <stdint.h>

static inline uint32_t ss_next_count(uint32_t previous, bool counted_reset)
{
    if (!counted_reset)
        return 0;
    return (previous < 3 ? previous : 0) + 1;
}

static inline bool ss_next_selection(uint32_t maximum_sequence, uint32_t *slot, uint32_t *sequence)
{
    // Reserve the erased value and refuse arithmetic rollover.
    if (maximum_sequence >= UINT32_MAX - 1)
        return false;
    uint32_t current = maximum_sequence ? (maximum_sequence - 1) % 2 : 0;
    *slot = 1 - current;
    *sequence = maximum_sequence + 1;
    if ((*sequence - 1) % 2 != *slot)
        ++*sequence;
    return *sequence != UINT32_MAX;
}

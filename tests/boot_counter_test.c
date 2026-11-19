#include <assert.h>
#include <stdint.h>
#include "slot_policy.h"

int main(void) {
    assert(ss_next_count(UINT32_MAX, true) == 1);
    assert(ss_next_count(0, true) == 1);
    assert(ss_next_count(1, true) == 2);
    assert(ss_next_count(2, true) == 3);
    assert(ss_next_count(3, true) == 1);  // Corrupt/out-of-range count.
    assert(ss_next_count(42, true) == 1);
    assert(ss_next_count(2, false) == 0); // SW reset/crash must break sequence.
    uint32_t slot, sequence;
    assert(ss_next_selection(0, &slot, &sequence));
    assert(slot == 1 && sequence == 2); // Erased otadata defaults to app0.
    assert(ss_next_selection(1, &slot, &sequence));
    assert(slot == 1 && sequence == 2);
    assert(ss_next_selection(2, &slot, &sequence));
    assert(slot == 0 && sequence == 3);
    assert(ss_next_selection(99, &slot, &sequence));
    assert(slot == 1 && sequence == 100);
    assert(!ss_next_selection(UINT32_MAX, &slot, &sequence));
    assert(!ss_next_selection(UINT32_MAX - 1, &slot, &sequence));
    return 0;
}

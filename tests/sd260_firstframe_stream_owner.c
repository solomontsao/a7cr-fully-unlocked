/* Storage for desktop tests. No placement in a camera application. */
#include "firstframe_stream_copy.h"
#include <stdlib.h>

struct stream_copy *owner_fixture(uint32_t epoch, uint32_t counter)
{
    struct stream_copy *slot = malloc(sizeof *slot);
    if (!slot)
        return 0;
    slot->epoch = epoch;
    atomic_init(&slot->owner, counter);
    return slot;
}

void owner_drop(struct stream_copy *slot)
{
    free(slot);
}

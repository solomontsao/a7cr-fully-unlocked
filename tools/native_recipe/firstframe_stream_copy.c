/* No per-device calls, thread creation, timeouts or busy-wait loop. */
#include "firstframe_stream_copy.h"

uint64_t stream_try_copy(struct stream_copy *slot, uint32_t role)
{
    if (!slot || !slot->epoch || (role != STREAM_READER && role != STREAM_WRITER))
        return 0;
    uint32_t previous = atomic_load_explicit(&slot->owner, memory_order_relaxed);
    if ((previous & 3u) || previous >= UINT32_MAX-3u)
        return 0;
    uint32_t token = (previous + 4u) | role;
    if (!atomic_compare_exchange_strong_explicit(&slot->owner, &previous, token,
                                                 memory_order_acquire, memory_order_relaxed))
        return 0;
    return ((uint64_t)slot->epoch << 32) | token;
}

int stream_end_copy(struct stream_copy *slot, uint64_t ticket, uint32_t verified)
{
    uint32_t token = (uint32_t)ticket, role = token & 3u;
    if (!slot || !slot->epoch || slot->epoch != ticket >> 32 || token < 4u ||
            (role != STREAM_READER && role != STREAM_WRITER))
        return 0;
    uint32_t next = (token & ~3u) | (verified == 1 ? 0u : STREAM_QUARANTINE);
    if (!atomic_compare_exchange_strong_explicit(&slot->owner, &token, next,
                                                 memory_order_release, memory_order_relaxed))
        return 0;
    return verified == 1 ? 1 : -1;
}

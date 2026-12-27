/* R2 laboratory only. One worker owns the I/O stamp. The independent
 * deadline controller owns the monotonic stop decision via sd260_guard_cancel.
 * A provider must correlate both the full session identity and this exact
 * stamp. A cancelled read still owns its buffer until the provider returns. */
#if !defined(COLOUR_EMULATION) || !defined(A7CR_SD260)
#error "Only for the R2 application laboratory"
#endif

enum { IO_NONE=0, IO_OPEN=1, IO_READ=2, IO_CLOSE=3 };
_Static_assert(__builtin_offsetof(GuardState,io)==32, "I/O stamp position");
_Static_assert((26ull*MAX_ATTEMPTS+MAX_BIN_SIZE+2) < (1ull<<30), "I/O stamp range");

static __attribute__((noinline)) void io_mark(GuardWord kind) {
    GuardWord previous=__atomic_load_n(&sd260_guard_cell.io,__ATOMIC_RELAXED);
    GuardWord stamp=(previous & ~3u) + (kind ? 4u+kind : 0u);
    __atomic_store_n(&sd260_guard_cell.io,stamp,__ATOMIC_RELEASE);
}

/* The published I/O stamp is visible before the final decision check.
 * An independent provider that supports interruption must repeat that
 * check after registration. The original provider may still block. */
static __attribute__((noinline)) int io_read(void *handle,void *dst,u64 n,u64 *got) {
    io_mark(IO_READ);
    int r=guard_reading()?a7cr_sd_read(handle,dst,n,got):GUARD_EXPIRED;
    io_mark(IO_NONE);
    return r;
}

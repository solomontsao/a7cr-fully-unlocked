"""Compose the current bounded offline AP worker with per-call I/O ownership.

The extended guard needs 36 bytes, initialized once to the same identity and
zero remaining words. The camera SDK and detached thread are never inferred
to have interruption or join support from their names.
"""
from .sd260_guard import SOURCE
from .sd260_size import worker_source as previous_worker


GUARD_BYTES = 36
IO_OFFSET = 32
IO_NONE, IO_OPEN, IO_READ, IO_CLOSE = range(4)


def worker_source(source=None):
    text = previous_worker() if source is None else source

    def change(s, old, new, count=1):
        if s.count(old) != count:
            raise ValueError('Unknown SDK composition boundary: ' + old)
        return s.replace(old, new)

    header = (SOURCE/'sd260_guard.h').read_text(encoding='utf-8')
    header = change(header, 'int status, bin_close;', 'int status, bin_close; GuardWord io;')
    text = change(text, '#include "sd260_guard.h"', header)
    text = change(text, 'sizeof(GuardState)==32', 'sizeof(GuardState)==36')
    # The same five local file wrappers are called from multiple transaction
    # and recovery paths. Keep one copy per wrapper, including in LTO builds.
    for name in ('open_file', 'close_file', 'remove_file', 'rename_file', 'fsync_file'):
        text = change(text, 'static i64 '+name+'(',
                      'static __attribute__((noinline)) i64 '+name+'(')
    # Bracket the original synchronous calls. No disk mutation, transaction
    # step or mandatory recovery step is made cancellable by this change.
    text = change(text, 'int r=a7cr_sd_read(handle,', 'int r=io_read(handle,', 3)
    text = change(text, 'int r=a7cr_sd_open(path,1,&handle);',
                  'io_mark(IO_OPEN);int r=guard_reading()?a7cr_sd_open(path,1,&handle):'
                  'GUARD_EXPIRED;io_mark(IO_NONE);')
    text = change(text, 'sd260_guard_cell.bin_close=a7cr_sd_close(handle);',
                  'io_mark(IO_CLOSE);sd260_guard_cell.bin_close=a7cr_sd_close(handle);'
                  'io_mark(IO_NONE);')
    return change(text, 'static int get_bin(struct Context*c){',
                  '#include "continuity_sdk.c"\nstatic int get_bin(struct Context*c){')

"""Small equivalent composition of the frozen R2 colour application.

The two shared routines keep their complete original bodies and all call
sites. Preventing their repeated inlining saves instruction bytes; neither
their memory ordering nor the transaction/recovery policy changes. The
separately generated transport retains all six AP entries.
"""
from hashlib import sha256

from .sd260_compact import worker_source as compact_source
from .sd260_guard import SOURCE


GUARD_SHA = '30093ab4a9c7ff41d6f811b2b34eebd8b5ec1e7531603f32c13d661a969a45c1'


def worker_source():
    text = compact_source()
    guard = (SOURCE/'sd260_guard.c').read_text(encoding='utf-8')
    if sha256(guard.encode()).hexdigest() != GUARD_SHA:
        raise ValueError('Unreviewed sd260_guard.c')

    def replace(source, old, new):
        if source.count(old) != 1:
            raise ValueError('Unexpected size composition boundary: '+old)
        return source.replace(old, new)

    guard = replace(guard, 'static int guard_reading(',
                    'static __attribute__((noinline)) int guard_reading(')
    text = replace(text, '#include "sd260_guard.c"', guard)
    return replace(text, 'static void compact_append(',
                   'static __attribute__((noinline)) void compact_append(')

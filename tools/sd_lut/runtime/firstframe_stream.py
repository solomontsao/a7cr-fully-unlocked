"""Bounded R2 worker for the desktop AP interpreter.

Authorizing a single mounted medium is a separate platform obligation.
Unknown, absent and stale inputs all yield zero, never a fallback drive.
"""
from dataclasses import dataclass
from .continuity_sdk import SOURCE, worker_source as prior

MEDIA_OFFSET=36
GUARD_BYTES=40
NO_ROUTE, UNCERTAIN, OPEN_FAILED, READ_LIMIT=range(-204,-208,-1)


@dataclass(frozen=True)
class Media:
    identity: tuple
    generation: int
    drive: str
    enumerated: bool
    mounted: bool
    scanned: bool
    capture_idle: bool


def identity(value):
    return type(value) is tuple and len(value)==3 and all(
        type(word) is int and 0<word<2**32 for word in value)


def media_word(key, media):
    """Single slot. The mounting generation is a 24-bit, non-repeating ticket."""
    if (type(media) is not Media or not identity(key) or not identity(media.identity)
            or media.identity!=key or type(media.generation) is not int
            or not 0<media.generation<2**24 or type(media.drive) is not str
            or len(media.drive)!=1 or not 'A'<=media.drive<='Z'
            or not all(value is True for value in (
                media.enumerated,media.mounted,media.scanned,media.capture_idle))):
        return 0
    return media.generation<<8 | ord(media.drive)


def worker_source():
    text=prior()

    def replace(a,b):
        nonlocal text
        if text.count(a)!=1:
            raise ValueError('Previous worker source changed at '+a)
        text=text.replace(a,b)

    replace('GuardWord io;', 'GuardWord io, media;')
    replace('sizeof(GuardState)==36', 'sizeof(GuardState)==40')
    replace('#define MAX_ATTEMPTS 31', '#define MAX_ATTEMPTS 3')
    start=text.index('static int get_bin(struct Context*c){')
    end=text.index('static int run(struct Context*c){',start)
    previous=text[start:end]
    if previous.count('io_read(')!=3 or previous.count('a7cr_sd_close(')!=1:
        raise ValueError('Unrecognized previous read loop')
    replace(previous,'#include "firstframe_stream_read.c"\n')
    # Re-enter mount/recovery before retry, only after an unambiguous failed
    # open, never after read, close, exhaustion, or media uncertainty.
    replace('if(status!=-130||r32(out+216)>=MAX_ATTEMPTS)break;',
            'if(status!=SD_OPEN_FAILED||r32(out+216)>=MAX_ATTEMPTS)break;')
    return text

"""Equivalent byte stores for the frozen application framing implementation.

The four assignments are the four iterations of put()'s original loop.
The destination remains an unsigned-char pointer: no alignment, aliasing or
word-sized-buffer requirement is introduced, on either AP or CP.
"""
from hashlib import sha256
from pathlib import Path


TRANSPORT_SHA = 'd151c441dfad6cc098faef6e3f213ae0b65cb6ba9f2f6785395d52f871a26a0c'


def transport_source():
    text = (Path(__file__).parent/'colour_transport.c').read_text(encoding='utf-8')
    if sha256(text.encode()).hexdigest() != TRANSPORT_SHA:
        raise ValueError('Unreviewed colour_transport.c')
    old = '    for (Word i=0;i<4;i++) p[i]=(unsigned char)(x>>(8*i));'
    new = '''    p[0]=(unsigned char)x;
    p[1]=(unsigned char)(x>>8);
    p[2]=(unsigned char)(x>>16);
    p[3]=(unsigned char)(x>>24);'''
    if text.count(old) != 1:
        raise ValueError('Unexpected transport put() boundary')
    return text.replace(old, new)

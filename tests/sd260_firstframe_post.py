"""One pending offer. All OS and loader services are explicit host models."""
from functools import lru_cache
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch

from elftools.elf.elffile import ELFFile
from unicorn import arm_const as A

import sd260_size_support as size
from sd260_session import sha
from tools.native_recipe.colour_handoff import TEST_BASE, Image
from tools.sd_lut.runtime import firstframe_stream as stream

NATIVE = Path(__file__).resolve().parents[1] / 'tools/native_recipe'
WAIT, READY, OFFER, CHOSEN, SELECTED, SOFTWARE, CLOSED, UNCERTAIN, SENT = range(9)
R2READY, R2DONE = 0x32594452, 0x32474D49
MAIL, CALL, BODY, FILES, NOTE, STOP = (TEST_BASE + i*4096 for i in range(1, 7))
STACK = TEST_BASE + 0xFFF0


def build(folder, lto=False, *, both=False, progress=False):
    class Worker:
        @staticmethod
        def worker_source():
            source = stream.worker_source() + '\n#include "firstframe_post.c"\n'
            return source+'#include "firstframe_progress.c"\n' if progress else source

    # Reference build retains the old segmented protocol for the size contrast.
    extra = [name for name in size.ENTRIES if both or not name.startswith('ct_')]
    entries = (*extra, 'ff_poll') + (('ff_read_progress',) if progress else ())
    with patch.object(size, 'ENTRIES', entries), patch.object(size, 'sd260_size', Worker):
        elf, info = size.build(folder, lto=lto)
    info['external_guard_bytes'] = stream.GUARD_BYTES
    for src in [*(stream.SOURCE / item for item in (
            'continuity_sdk.py', 'continuity_sdk.c', 'firstframe_stream_read.c',
            'firstframe_stream.py')), NATIVE / 'firstframe_post.h', NATIVE / 'firstframe_post.c']:
        info['sources'][str(src.relative_to(NATIVE.parents[1]))] = sha(src.read_bytes())
    if progress:
        for src in (NATIVE/'firstframe_progress.h', NATIVE/'firstframe_progress.c'):
            info['sources'][str(src.relative_to(NATIVE.parents[1]))] = sha(src.read_bytes())
    return elf, info


@lru_cache(maxsize=1)
def listener():
    """Link the independent CP receiver for one private interpreter page."""
    zig = [sys.executable, '-m', 'ziglang']
    assert subprocess.check_output(zig+['version'], text=True).strip() == '0.13.0'
    with tempfile.TemporaryDirectory() as tmp:
        script, elf = Path(tmp)/'listener.ld', Path(tmp)/'listener.elf'
        script.write_text(f'SECTIONS {{ . = {TEST_BASE}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        target = 'thumb-freestanding-eabi'
        subprocess.run([*zig, 'cc', '-target', target, '-mcpu=cortex_a9', '-mthumb',
                        '-mfloat-abi=soft', '-mfpu=none', '-Oz', '-g', '-ffreestanding',
                        '-std=c11', '-Wall', '-Wextra', '-Werror', '-flto', '-fno-builtin',
                        '-fno-pic', '-fno-pie', '-fno-stack-protector', '-fno-vectorize',
                        '-fno-slp-vectorize', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
                        '-nostdlib', '-Wl,--script='+str(script), '-Wl,--entry=ff_step',
                        '-Wl,--no-undefined', '-Wl,--build-id=none', '-o', str(elf),
                        str(NATIVE/'colour_handoff.c'), str(NATIVE/'firstframe_post.c')], check=True)
        with elf.open('rb') as file:
            obj = ELFFile(file)
            section = obj.get_section_by_name('.code')
            assert obj['e_machine'] == 'EM_ARM' and obj.little_endian
            assert section['sh_addr'] == TEST_BASE and 0 < section['sh_size'] <= 4096
            assert all(s.name == '.code' or not s['sh_size'] or not (
                s['sh_type'] in ('SHT_REL','SHT_RELA') or s['sh_flags'] & 2)
                for s in obj.iter_sections())
            assert TEST_BASE < obj['e_entry'] < TEST_BASE + section['sh_size'] and obj['e_entry'] & 1
            return Image(target, section.data(), {'ff_step': obj['e_entry']})


def key_of(identity, slot, serial, ticket):
    assert 0 <= slot < 6
    return identity.packed() + struct.pack('<3I', ticket, serial, 249+slot)


class Receiver:
    """Local receiver with an independently supplied, already loaded manifest."""
    def __init__(self, cpu, key, deadline=64):
        img = listener()
        self.key, self.u = key, cpu
        self.steps = []
        assert len(key) == 24
        cpu.mem_map(TEST_BASE, 0x10000)
        cpu.mem_write(TEST_BASE, img.code)
        cpu.mem_write(MAIL, key)
        cpu.mem_write(MAIL+32, key[:12])
        cpu.mem_write(MAIL+2736, struct.pack('<I', deadline))
        cpu.mem_write(MAIL+2740, b'END!')
        self.calls = 0

    def phase(self):
        return struct.unpack('<I', self.u.mem_read(MAIL+24, 4))[0]

    def step(self, op, now, *, body=b'', loaded=None, value=0, observed=0, key=None):
        u = self.u
        assert len(body) <= 4096 and (loaded is None or len(loaded)==2676)
        cmd = (key or self.key) + struct.pack('<5I', now, op, len(body), value, observed)
        assert len(cmd) == 44
        saved = u.context_save()
        try:
            u.mem_write(CALL, cmd)
            u.mem_write(NOTE, bytes(40))
            if body:
                u.mem_write(BODY, body)
            if loaded is not None:
                u.mem_write(FILES, loaded)
            args = (MAIL, CALL, BODY if body else 0, FILES if loaded else 0)
            for i, word in enumerate(args):
                u.reg_write(A.UC_ARM_REG_R0+i, word)
            u.mem_write(STACK, struct.pack('<I', NOTE))
            u.reg_write(A.UC_ARM_REG_SP, STACK)
            u.reg_write(A.UC_ARM_REG_LR, STOP | 1)
            u.emu_start(listener().entries['ff_step'], STOP, count=800000)
            assert u.reg_read(A.UC_ARM_REG_PC) == STOP and u.reg_read(A.UC_ARM_REG_SP) == STACK
            assert u.mem_read(MAIL+2740, 4) == b'END!'
            result = u.reg_read(A.UC_ARM_REG_R0)
            note = bytes(u.mem_read(NOTE,40))
            if result in (READY,SOFTWARE):
                assert note[:24] == self.key
            else:
                assert not any(note)
            self.steps.append((now,op,result,self.phase()))
            self.calls += 1
            return result, note if any(note) else None
        finally:
            u.context_restore(saved)


class Publisher:
    """Run the linked C entry through the actual user-space library.

    Separate, fictional laboratory endpoints are used only by this exchange.
    The stock selector dispatcher has no knowledge of either endpoint.
    """
    def __init__(self, api, entry, key, deadline=64):
        from sd260_firstframe_osal import LAB_RX, LAB_TX, RAM
        self.api = api
        self.u = api.u
        self.entry = entry
        self.area = RAM+0x2000
        self.box = RAM+0x2100
        self.offer = RAM+0x3000
        self.now = RAM+0x1C0
        self.times = []
        self.steps = []
        funcs = ['osal_valloc_msg_wait', 'osal_set_msg_src', 'osal_snd_msg', 'osal_free_msg',
                 'osal_rcv_msg_tmo', 'osal_get_msg_src', 'osal_msg_size']
        api.tap(self.now, self.clock)
        api.put('2I8Q', self.box, LAB_TX, LAB_RX, *(api.fn[name] for name in funcs), self.now)
        self.u.mem_write(self.area, key + struct.pack('<4I',0,0,0,deadline) + b'END!')

    def clock(self, u, pc, size, arg):
        self.api.reply(self.times.pop(0) if len(self.times) > 1 else self.times[0])

    def poll(self, note, when, *, offer=None, expected=0, source=None):
        from sd260_firstframe_osal import LAB_TX
        self.times = [when] if isinstance(when,int) else list(when)
        if note:
            self.api.inbound.append((source if source is not None else LAB_TX,note))
        if offer is not None:
            assert len(offer) == 2688
            self.u.mem_write(self.offer, offer)
        ctx = self.u.context_save()
        try:
            value = self.api.run(self.entry,self.area,self.box,self.offer if offer else 0,expected)
            assert self.u.mem_read(self.area+40, 4) == b'END!'
            self.steps.append((when,expected,value,self.api.get('I',self.area+24)[0]))
            return value
        finally:
            self.u.context_restore(ctx)

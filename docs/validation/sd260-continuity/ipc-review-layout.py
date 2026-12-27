"""Independent R2 review of compiled ranges and the original empty-pack decision.

Requires the pinned local CP input, Zig and Unicorn. No application image is
written to disk. Only this report is intended for publication.
"""
import hashlib
import inspect
import json
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_MEM_READ
from unicorn import arm_const as arm
from elftools.elf.elffile import ELFFile

from sd260_continuity_joint import bridge
from sd260_continuity_isp_support import STATE, DeferredSink, SAMPLE_SIZE
from sd260_proof_support import IMAGE, STATE as PAGE, PORT, DONE, DATA, ASK, END, READ
from tools.native_recipe import cp_publication_ack as cpu
from tools.native_recipe.cp_frame_pool import STATE_VA as NF
from tools.native_recipe.cp_publication import STATE_VA as NP
from tools.native_recipe.cp_lifecycle import STATE_VA as LIFE
from tools.native_recipe.cp_pack import CP_BASE, CP_SHA256, PACK_BYTES, PROPOSED_VA
from tools.native_recipe.cp_route1 import build_route1_bundle, build_publication
from tools.native_recipe.colour_handoff import TEST_BASE


def sha(data):
    return hashlib.sha256(data).hexdigest()


def disjoint(rows):
    end = 0
    for start, length in sorted(rows):
        assert start >= end and length > 0
        end = start + length
    return end


def app_pages(folder, code, entries):
    with (folder / 'deferred.elf').open('rb') as f:
        obj = ELFFile(f)
        assert obj.header['e_machine'] == 'EM_ARM' and obj.little_endian
        allocated = [s for s in obj.iter_sections() if s['sh_size'] and s['sh_flags'] & 2]
        assert len(allocated) == 1 and allocated[0].data() == code
        assert allocated[0]['sh_addr'] == IMAGE and len(code) <= 4096
        assert not any(s['sh_size'] and s['sh_type'] in ('SHT_REL', 'SHT_RELA')
                       for s in obj.iter_sections())
    assert len(set(entries.values())) == len(entries) == 7
    assert all(v & 1 and IMAGE <= (v & ~1) < IMAGE + len(code) for v in entries.values())
    assert IMAGE + 4096 == PAGE and PAGE + 4096 == ASK and END == ASK + 4 and READ == END + 4
    assert disjoint([(PORT, 32), (DONE, 32), (STATE, 1784)]) <= PAGE + 4096
    assert PAGE <= PORT and STATE == DATA == PAGE + 1024 and SAMPLE_SIZE == 1652
    # The retired eager provider's DATA slot is reused. Its READ writer
    # cannot own the same storage concurrently. The deferred service calls
    # the old provider only for ASK and END, and owns the READ implementation.
    service = inspect.getsource(DeferredSink.service)
    assert service.count('super().service(') == 2
    read_handler = service.split('assert pc == READ', 1)[1]
    assert 'super().service(' not in read_handler and 'u.mem_write(self.out,' in read_handler
    return dict(code_bytes=len(code), code_margin=4096-len(code), code_sha256=sha(code),
                named_entry_count=len(entries), state_page_bytes=4096, state_bytes=1784,
                state_margin=PAGE+4096-(STATE+1784), service_entry_bytes=12,
                state_overlays_inactive_eager_data=True, deferred_read_calls_eager_provider=False,
                hardware_provider=False)


def classify(ack, reverse):
    """Use only the original na_begin decision with a zero destination.

    The whole zero-pack scan returns the legacy *CPU transfer* sentinel.
    A nonempty or already-managed case then rejects the unknown destination.
    No backend, real transfer, or legacy BIN decoder runs.
    """
    assert PACK_BYTES == 0x11280 and PROPOSED_VA == 0x112000
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(0x111000, 0x13000)
    u.mem_map(ack.base & ~4095, 4096)
    u.mem_write(ack.base, ack.code)
    scratch = TEST_BASE + 0x20000
    u.mem_map(scratch, 0x10000)
    reads = []
    def mark(cpu_, op, address, size, value, data):
        reads.append((address - PROPOSED_VA, size))
    u.hook_add(UC_HOOK_MEM_READ, mark, begin=PROPOSED_VA, end=PROPOSED_VA + PACK_BYTES - 1)

    def call():
        reads.clear()
        for i, value in enumerate((scratch, scratch + 16, 0)):
            u.reg_write(arm.UC_ARM_REG_R0 + i, value)
        u.reg_write(arm.UC_ARM_REG_SP, scratch + 0xfff0)
        u.reg_write(arm.UC_ARM_REG_LR, scratch + 0x1001)
        u.emu_start(ack.entries['na_begin'] | 1, scratch + 0x1000, count=500000)
        assert u.reg_read(arm.UC_ARM_REG_PC) == scratch + 0x1000
        return u.reg_read(arm.UC_ARM_REG_R0)

    expected = [(at, 4) for at in range(0, PACK_BYTES, 4)]
    if reverse:
        expected.reverse()
    assert call() == 0xffffffff and reads == expected
    # Read the precise traversal of the entire interval, then disturb each
    # byte position of the first, middle and last aligned words separately.
    for base in (0, PACK_BYTES//2, PACK_BYTES-4):
        for lane in range(4):
            src = PROPOSED_VA + base + lane
            u.mem_write(src, b'\x80')
            assert call() == 0 and reads == expected[:expected.index((base, 4)) + 1]
            u.mem_write(src, b'\0')
    for loc, value, result in ((NP+52, 1, 0), (LIFE+4, 1, 0), (NF, 1, 0), (NF, 2, 0xffffffff)):
        u.mem_write(loc, struct.pack('<I', value))
        assert call() == result and not reads
        u.mem_write(loc, bytes(4))
    return dict(bytes_scanned=PACK_BYTES, words=PACK_BYTES//4, direction='reverse' if reverse else 'forward',
                exact_whole_range=True, nonzero_byte_probes=12, managed_or_classified_probes=4,
                empty_path_cpu_only=True)


def inspect_layout(folder):
    frozen = ElementTree.parse(HERE / 'ipc-tests.xml')
    before = json.loads(frozen.find('.//property[@name="route1_bundle"]').get('value'))
    original = Path(cpu.__file__).with_suffix('.c').read_bytes()
    assert sha(original) == 'a46db13a748b819115c53058b0686ff18ef393c656edb73b49f5f7b9deae208c'
    code, source, entries = bridge(folder)
    service = app_pages(folder, code, entries)
    # Independently reconstitute the original file embedded into the adapter.
    # Changes outside the helper inlining decision and traversal order fail.
    generated = source.read_text()
    embedded = generated.split('#define na_finish cpu_finish\n', 1)[1].split('\n#undef na_reuse', 1)[0]
    restored = embedded.replace('static __attribute__((noinline)) volatile struct receipt *channel(',
                                'static volatile struct receipt *channel(')
    restored = restored.replace('for (u32 i=0x11280u/4;i;i--) if (p[i-1]) return 0;',
                                'for (u32 i=0;i<0x11280u/4;i++) if (p[i]) return 0;')
    assert restored.encode() == original and restored != embedded
    assert '#define LAB_REUSE %du' % entries['lab_reuse'] in generated
    assert '#define LAB_FINISH %du' % entries['lab_finish'] in generated
    old = cpu.build_ack(sd260=True)
    assert sha(old.code) == next(r['sha256'] for r in before['code'] if r['name'] == 'ack')
    cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
    assert sha(cp) == CP_SHA256
    with patch.object(cpu, '__file__', str(source.with_suffix('.py'))):
        new = cpu.build_ack(sd260=True)
        assert new.base == old.base == 0x125900 and len(old.code) == 1052 and len(new.code) == 1056
        assert new.entries.keys() == old.entries.keys()
        assert all(new.base <= addr < new.base+len(new.code) for addr in new.entries.values())
        classification = [classify(old, False), classify(new, True)]
        bundle = build_route1_bundle(cp)
    assert not bundle.report['installable'] and not bundle.report['hardware_latch_confirmed']
    assert bundle.report['upload_policy']['hardware_ack_source'] is None
    assert bundle.images['ack'].code == new.code
    assert new.base + len(new.code) == bundle.images['route1_adapters'].base
    assert not any(cp[new.base-CP_BASE:new.base-CP_BASE+len(new.code)])
    assert set(bundle.fragments) == {int(r['file'], 16) for r in before['fragments']}
    spans = [(CP_BASE + at, len(raw)) for at, raw in bundle.fragments.items()]
    assert disjoint(spans) <= CP_BASE + len(cp)
    disjoint(spans + [(IMAGE, 3*4096), (TEST_BASE, 0x10000)])
    old_by_name = {r['name']: r for r in before['code']}
    assert set(bundle.images) == set(old_by_name)
    changed = []
    for name, obj in bundle.images.items():
        base = old_by_name[name]
        assert obj.base == int(base['va'], 16)
        assert bundle.fragments[obj.base-CP_BASE] == obj.code
        if name != 'ack':
            assert len(obj.code) == base['bytes']
        if sha(obj.code) != base['sha256']:
            changed.append(name)
    assert set(changed) == {'ack', 'publication'}
    # Relink with the exact same source-adapter returns and the original ACK.
    # Then change only the reuse address. This must reproduce the new
    # publication component without touching its caller or collector logic.
    bindings = bundle.images['source'].entries
    options = dict(collector_return=bindings['ns_collector_return'],
                   post_return=bindings.get('ns_post_return'), frame_pool=bundle.images['frame_pool'])
    old_pub = build_publication(**options)
    assert sha(old_pub.code) == old_by_name['publication']['sha256']
    assert old.entries['na_reuse'] != new.entries['na_reuse']
    address_only = cpu.AcknowledgementImage(old.base, old.code,
        old.entries | {'na_reuse': new.entries['na_reuse']}, old.source_sha256)
    with patch.object(cpu, 'build_ack', return_value=address_only):
        rebound = build_publication(**options)
    assert rebound.code == bundle.images['publication'].code
    assert old_pub.entries.keys() == rebound.entries.keys()
    publication_delta = sum(a != b for a, b in zip(old_pub.code, rebound.code, strict=True))
    assert publication_delta
    assert bundle.report['sd_input']['format'] == 8
    assert bundle.report['sd_input']['native_contract'] == 2
    assert bundle.report['sd_input']['accepts_legacy'] is False
    return dict(frozen_cpu_receipt_sha256=sha(original), cp_source_sha256=sha(cp),
                joint_bridge_sha256=sha(inspect.getsource(bridge).encode()),
                publication_reproduced_by_reuse_binding_only=True,
                publication_changed_bytes=publication_delta,
                reviewed_sources={str(path.relative_to(ROOT)): sha(path.read_bytes()) for path in
                    [*(ROOT/'tests'/('sd260_continuity_' + p)
                       for p in ('start.py', 'cpu.c', 'judge.c', 'isp_client.c', 'isp_support.py')),
                     ROOT/'tools/native_recipe/continuity_isp.c', ROOT/'tools/native_recipe/continuity_isp.h']},
                old_ack_bytes=len(old.code), ack_bytes=len(new.code), ack_budget=1056,
                ack_sha256=sha(new.code), ack_margin=0, fragment_count=len(spans),
                component_count=len(bundle.images), changed_code_components=sorted(changed),
                repeated_or_overlapping_ranges=False, experiment_pages=service, classification=classification,
                format=8, revision=2, legacy_bin=False, camera_io=False, provider_verified=False,
                hardware_completion=False, full_cpu_replay=False, installable=False)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Review requires active assertions')
    with TemporaryDirectory() as tmp:
        print(json.dumps(inspect_layout(Path(tmp)), indent=2, sort_keys=True))

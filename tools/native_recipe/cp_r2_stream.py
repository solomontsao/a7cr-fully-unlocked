"""In-memory A/B candidate for the R2 residual colour copy.

The ordinary controller remains the reference. No code runs on a camera.
An issued transfer still sends every word. We optimize only CPU dispatch for
the eight fixed spans, never peripheral retention. No generic memcpy changes.
"""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from .cp_pack import CP_BASE, CP_SHA256
from .cp_publication_ack import BASE, LIMIT, STATE, LOCK_RETURN, ack_patches

REFERENCE = '7e4a24b91495c8862120613631007dd566334f59bb74f60bf8f58477621166c2'
# (bytes of gap before span, number of four-word groups, trailing words)
ROWS = ((0,18,3), (212,15,0), (16,15,0), (16,12,0),
        (64,12,2), (56,10,0), (96,10,0), (96,8,0))


def digest(raw):
    return sha256(raw).hexdigest()


def require(condition):
    if not condition:
        raise ValueError('This comparison requires the pinned, strict 2.60 R2 reference')


def _stream(image):
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    from tools.video_lut.clang_thumb import asm
    require(image.base == BASE and digest(image.code) == REFERENCE)
    start = image.entries['na_transfer']
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    calls = [i.address+5 for i in md.disasm(image.code[start-BASE:], start)
             if i.mnemonic == 'bl' and int(i.op_str.lstrip('#'),0)==0x78AC38]
    require(len(calls) == 1)
    caller, = calls
    pending = STATE + 52
    addr = BASE + len(image.code)
    require(addr % 4 == 0)
    # The pinned service saves its caller's LR at SP+20 and R4 (the
    # just-issued ticket) at SP+4. A lock rejection, native call, no
    # credit, withdrawn ticket, or changed descriptor takes the ordinary
    # checked route. Never skip a call to the release or finish routine.
    lines = [
        'cmp r0,#0', 'bne original',
        'ldr r1,[sp,#20]', f'movw r2,#{caller & 65535}', f'movt r2,#{caller >> 16}',
        'cmp r1,r2', 'bne original',
        'ldr r2,[sp,#4]', 'cmp r2,#0', 'beq original',
        f'movw r3,#{pending & 65535}', f'movt r3,#{pending >> 16}',
        'ldr r1,[r3]', 'cmp r1,r2', 'bne original', 'dmb ish',
        'ldr r1,[r3,#8]', 'ldr r2,[r5,#4]', 'cmp r1,r2', 'bne original',
        'ldr r1,[r3,#12]', 'ldr r2,[r4,#4]', 'cmp r1,r2', 'bne original',
        'b copy', 'original:', f'b.w {image.entries["na_lock_return"]}',
        'copy:', 'push {r4-r6,lr}', 'ldr r1,[r5,#4]', 'ldr r0,[r4,#4]',
        'add.w r0,r0,#0xd000',
    ]
    # The original aligned copy issues groups of 4 words, followed by 3 or 2
    # words where required. Branch into a shared straight-line suffix. Do not
    # combine, widen, pad, read back, or reorder the destination transactions.
    for gap, groups, tail in ROWS:
        if gap:
            lines.append(f'adds r0,#{gap}')
        lines.append(f'bl group{groups}')
        if tail:
            regs = '{r3-r5}' if tail == 3 else '{r3,r4}'
            lines.extend([f'ldmia r1!,{regs}', f'stmia r0!,{regs}'])
    lines += ['subs r0,#128','movs r2,#0','pop {r4-r6,lr}','b.w 0x78ace0']
    for n in range(18, 0, -1):
        lines.extend([f'group{n}:','ldmia r1!,{r3-r6}', 'stmia r0!,{r3-r6}'])
    lines.append('bx lr')
    extra = asm('\n'.join(lines), addr)
    code = image.code + extra
    require(BASE+len(code) <= LIMIT)
    return replace(image, code=code, entries=dict(image.entries, na_lock_return=addr))


def specialise(cp, bundle):
    """Return a distinct in-memory component bundle, preserving the reference."""
    require(digest(cp)==CP_SHA256 and bundle.report['cp_sha256']==CP_SHA256)
    require(bundle.report['sd_input']==dict(target='2.60',format=8,native_contract=2,
                                           accepts_legacy=False,parameter21=False))
    require(bundle.report.get('runtime_policy',{}).get('eligible_parameters') == [0,21])
    require(bundle.report['upload_policy'] == dict(
        refresh='each_eligible_receiver', cpu_receipt_reuse=False, cpu_completion_recorded=True,
        hardware_ack_source=None, hardware_timing_validated=False, autonomous_reset_detection=False))
    require(all(bundle.report[k] is False for k in (
        'camera_io','installable','cp_file_written','capability_descriptor_issued',
        'hardware_latch_confirmed','joint_runtime_accepted')))
    reference = bundle.images['ack']
    require(bundle.images['publication'].ack == reference)
    stream = _stream(reference)
    old = ack_patches(cp,reference)
    new = ack_patches(cp,stream)
    changed = {i for i in new if old[i]!=new[i]}
    require(changed == {LOCK_RETURN-CP_BASE, BASE-CP_BASE})
    fragments = dict(bundle.fragments)
    require(all(fragments[i]==raw for i,raw in old.items()))
    fragments.update(new)
    images = dict(bundle.images, ack=stream, publication=replace(bundle.images['publication'],ack=stream))
    report = deepcopy(bundle.report)
    end = 0
    for fragment in report['fragments']:
        off = int(fragment['file'],16)
        raw = fragments[off]
        require(off>=end and off+len(raw)<=len(cp))
        end = off+len(raw)
        if off in changed:
            fragment.update(bytes=len(raw), before_sha256=digest(cp[off:end]),after_sha256=digest(raw))
        require(fragment['bytes']==len(raw) and fragment['before_sha256']==digest(cp[off:end])
                and fragment['after_sha256']==digest(raw))
    require(len(report['fragments'])==len(fragments))
    item, = [row for row in report['code'] if row['name']=='ack']
    require(item['sha256']==REFERENCE)
    item.update(bytes=len(stream.code),sha256=digest(stream.code),end=hex(BASE+len(stream.code)))
    report['total_component_code_bytes']=sum(r['bytes'] for r in report['code'])
    report['source_sha256'][Path(__file__).name]=digest(Path(__file__).read_bytes())
    report['stream_comparison']=dict(reference_ack=REFERENCE,
        copy_mode='full_8_spans', lut_words=405, transfer_elision=False,
        altered_components=['ack'], deployment=False, hardware_acceptance=False)
    return replace(bundle,fragments=fragments,images=images,report=report)

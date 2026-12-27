"""Independent SC interleaving review of the 48-byte SPSC snapshots.

One serialized producer, one serialized consumer and fresh aligned coherent
storage. No operations on retired sessions. A lease is usable only after a
successful begin, and never after end. Input bytes are stable and disjoint.
Only the consumer uses pending. Event delivery, payload meaning, hardware
coherence and progress under continuous interference are outside the model.

The writer's own latest cannot change during a publish. Its previous and
pin loads therefore reduce to one selection step at the pin load. The serial
check is separate. All 48 byte stores are separate steps. After the last
store, publication alone changes latest. No other action can change seen.
Fresh compares the entire saved stamp with latest, even if its slot repeats.
Pending represents latest != seen. Terminal serial and version are allowed
early, conservatively including any real counter exhaustion. Once terminal,
neither may wrap. States are explored to a fixed point, without a depth cap.
"""
import argparse
from collections import Counter, deque
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from typing import NamedTuple

NATIVE = Path(__file__).resolve().parents[3]/'tools/native_recipe'
IDLE, CHOSEN, TENTATIVE, FAILED, VERIFIED, READING, COMMIT = range(7)
FREE, CHECK = -2, -1


class Box(NamedTuple):
    latest: int = 0           # slot of latest stamp, 0 means no message
    pending: bool = False
    writer: int = FREE        # FREE, CHECK, then count of bytes already copied
    dest: int = 0
    reader: int = IDLE
    source: int = 0
    fresh: bool = False       # full candidate tag == current publication
    serial_full: bool = False
    version_full: bool = False


def edges(b, fault):
    if b.writer == FREE:
        if b.version_full:
            yield 'rotate-version', b
        else:
            blocked = {b.latest} if fault != 'ignore-current' else set()
            if b.reader >= TENTATIVE and fault != 'ignore-pin':
                blocked.add(b.source)
            i = min({1, 2, 3} - blocked)
            yield 'select', b._replace(dest=i, writer=CHECK)
    elif b.writer == CHECK:
        if b.serial_full:
            yield 'rotate-writer', b._replace(writer=FREE, dest=0)
        else:
            yield 'admit-copy', b._replace(writer=0)
    elif b.writer < 48:
        yield 'write-byte', b._replace(writer=b.writer+1)
    else:
        # Full publication stamps strictly increase even if a slot repeats.
        for last in (False, True):
            yield ('publish-final' if last else 'publish'), b._replace(
                latest=b.dest, pending=True, writer=FREE, dest=0,
                fresh=False, version_full=last)

    # Begin samples serial before latest. Only this same serialized consumer
    # can change serial or seen, so no behavior is lost by combining the two.
    if b.reader == IDLE:
        if b.serial_full:
            yield 'rotate-reader', b
        elif b.pending:
            yield 'choose', b._replace(reader=CHOSEN, source=b.latest, fresh=True)
        else:
            yield 'idle', b
    elif b.reader == CHOSEN:
        yield 'pin', b._replace(reader=TENTATIVE)
    elif b.reader == TENTATIVE:
        if b.fresh or fault == 'skip-validation' or (fault == 'slot-only' and b.source == b.latest):
            yield 'validate', b._replace(reader=VERIFIED)
        else:
            yield 'stale', b._replace(reader=FAILED)
    elif b.reader == FAILED:
        yield 'retry', b._replace(reader=IDLE, source=0, fresh=False)
    elif b.reader == VERIFIED:
        for last in (False, True):
            yield ('issue-final' if last else 'issue'), b._replace(reader=READING, serial_full=last)
    elif b.reader == READING:
        # Arbitrary byte loads during the lease have no shared side effects.
        yield 'read', b
        yield 'cancel', b._replace(reader=IDLE, source=0, fresh=False,
                                   pending=b.pending and fault != 'forget-cancel')
        yield 'mark-seen', b._replace(reader=COMMIT, pending=not b.fresh and fault != 'forget-newer')
    else:
        yield 'unpin', b._replace(reader=IDLE, source=0, fresh=False)


def violation(b, action, n):
    if action == 'write-byte':
        if b.dest == b.latest:
            return 'writing-current-publication'
        if b.reader >= VERIFIED and b.dest == b.source:
            return 'writing-validated-view'
    if action == 'validate' and not b.fresh:
        return 'stale-stamp-accepted'
    if action in ('retry', 'cancel') and not n.pending:
        return 'pending-lost'
    if action == 'mark-seen' and n.pending == b.fresh:
        return 'wrong-version-consumed'
    if action == 'read' and b.writer >= 0 and b.dest == b.source:
        return 'reader-overlaps-copy'
    if action.startswith('publish') and (b.version_full or not n.pending):
        return 'publication-wrapped-or-lost'
    if action.startswith('issue') and b.serial_full:
        return 'serial-wrapped'
    if action.startswith('rotate') and (n.latest, n.pending, n.reader) != (b.latest, b.pending, b.reader):
        return 'rotate-changed-data'
    return None


def walk(fault=None):
    initial = Box()
    parents, todo = {initial: None}, deque([initial])
    counts, examples = Counter(), {}

    def path(b, action):
        steps = [action]
        while parents[b] is not None:
            b, label = parents[b]
            steps.append(label)
        return [[label, len(list(group))] for label, group in groupby(reversed(steps))]

    while todo:
        b = todo.popleft()
        assert not b.fresh or b.latest == b.source
        assert b.reader == IDLE or b.source
        assert b.latest or not b.pending
        for action, n in edges(b, fault):
            reason = violation(b, action, n)
            if reason:
                assert fault, (reason, path(b, action))
                return dict(violation=reason, example=path(b, action))
            counts[action] += 1
            if n not in parents:
                parents[n] = b, action
                todo.append(n)
            if fault:
                continue
            for key, matched in (
                ('tentative_overlap', action == 'write-byte' and b.reader == TENTATIVE and b.source == b.dest),
                ('tag_differs_same_slot', action == 'stale' and b.latest == b.source),
                ('newer_after_seen', action == 'mark-seen' and n.pending),
                ('in_flight_at_last_serial', action == 'publish' and b.serial_full),
                ('cancel_requires_rotation', action == 'cancel' and n.serial_full and n.pending),
                ('version_full_still_readable', action == 'issue' and b.version_full)):
                if matched and key not in examples:
                    examples[key] = path(b, action)
    assert not fault and len(examples) == 6
    # An available non-final serial, a quiesced writer and a cooperative
    # reader choosing consume suffice to settle any pending delivery.
    checks = maximum = 0
    for start in parents:
        if start.writer != FREE or not start.pending or start.serial_full:
            continue
        b = start
        for length in range(17):
            if b.reader == IDLE and not b.pending:
                break
            b, = (n for a, n in edges(b, None)
                  if a in ('choose', 'pin', 'validate', 'stale', 'retry', 'issue', 'mark-seen', 'unpin'))
        else:
            raise AssertionError('could not drain quiesced writer')
        maximum = max(length, maximum)
        checks += 1
    return dict(states=len(parents), transitions=sum(counts.values()), edges=counts,
                examples=examples, quiescent_pending=checks, longest_consumer_steps=maximum)

# Boundary seeds deliberately skip the billions of earlier publications.
# Compile the actual unmodified implementation for the local host only.
PROBE = r"""
#include "continuity_snapshot.h"
#include <assert.h>
#include <string.h>

static SnapBody body(unsigned n) {
    SnapBody b;
    for (unsigned i=0; i<48; ++i) b.bytes[i]=(unsigned char)(i+n);
    return b;
}

static void last_version(unsigned latest, unsigned held, unsigned keep) {
    SnapBox s={0};
    SnapLease first={0}, last={0};
    SnapBody a=body(2), b=body(169);
    assert(snap_start(&s,1,8,2)==SNAP_OK);
    if (held) {
        s.latest=(held==latest ? 0xfffffff4u : 0xfffffff0u)+held;
        s.slot[held-1]=a;
        assert(snap_begin(&s,1,&first)==SNAP_OK);
    }
    s.latest=0xfffffff4u+latest;
    assert(snap_publish(&s,1,&b)==SNAP_OK);
    unsigned expected=1;
    while (expected==latest || expected==held) ++expected;
    assert(s.latest==0xfffffff8u+expected);
    SnapBox saved=s;
    assert(snap_publish(&s,1,&a)==SNAP_ROTATE && memcmp(&saved,&s,sizeof s)==0);
    if (held) {
        assert(memcmp(first.view,&a,48)==0);
        assert(snap_end(&s,&first,keep)==SNAP_OK);
    }
    assert(snap_pending(&s,1)==1 && snap_begin(&s,1,&last)==SNAP_OK);
    assert(last.stamp==saved.latest && memcmp(last.view,&b,48)==0);
    assert(snap_end(&s,&last,1)==SNAP_OK && snap_pending(&s,1)==0);
}

static void last_serial(unsigned consumed) {
    SnapBox old={0}, fresh={0};
    SnapLease last={0}, replacement={0};
    SnapBody a=body(33), b=body(142);
    assert(snap_start(&old,2,8,2)==SNAP_OK);
    old.serial=0xfffffffdu;
    assert(snap_publish(&old,2,&a)==SNAP_OK);
    assert(snap_begin(&old,2,&last)==SNAP_OK && last.serial==0xfffffffeu);
    assert(snap_publish(&old,2,&b)==SNAP_ROTATE);
    assert(memcmp(last.view,&a,48)==0 && snap_end(&old,&last,consumed)==SNAP_OK);
    assert(snap_pending(&old,2)==(int)!consumed);
    SnapBox saved=old;
    assert(snap_begin(&old,2,&replacement)==SNAP_ROTATE && !replacement.view);
    assert(snap_publish(&old,2,&b)==SNAP_ROTATE && !memcmp(&saved,&old,sizeof old));
    assert(snap_start(&fresh,3,8,2)==SNAP_OK);
    assert(snap_publish(&fresh,3,&b)==SNAP_OK);
    assert(snap_begin(&fresh,3,&replacement)==SNAP_OK);
    assert(snap_end(&fresh,&last,1)==SNAP_ERROR);
    assert(snap_end(&fresh,&replacement,1)==SNAP_OK);
}

int main(void) {
    SnapBox s={0};
    SnapLease a={0}, b={0}, c={0};
    SnapBody old=body(1), update=body(0);
    assert(sizeof(SnapBox)==164 && sizeof(SnapBody)==48);
    assert(snap_start(&s,0,8,2)==SNAP_ERROR && snap_start(&s,~0u,8,2)==SNAP_ERROR);
    assert(snap_start(&s,1,7,2)==SNAP_ERROR && snap_start(&s,1,9,2)==SNAP_ERROR);
    assert(snap_start(&s,1,8,1)==SNAP_ERROR && snap_start(&s,1,8,3)==SNAP_ERROR);
    assert(snap_start(&s,1,8,2)==SNAP_OK && snap_start(&s,1,8,2)==SNAP_ERROR);
    assert(snap_begin(&s,1,&a)==SNAP_IDLE && snap_pending(&s,1)==0);
    assert(snap_publish(&s,1,&old)==SNAP_OK && snap_begin(&s,1,&a)==SNAP_OK);
    assert(snap_pending(&s,1)==1 && snap_end(&s,&a,0)==SNAP_OK);
    assert(snap_begin(&s,1,&b)==SNAP_OK && a.stamp==b.stamp && a.serial!=b.serial);
    assert(snap_end(&s,&a,1)==SNAP_ERROR && snap_end(&s,&b,2)==SNAP_ERROR);
    assert(snap_begin(&s,1,&c)==SNAP_ERROR);
    for (unsigned i=0; i<256; i++) {
        update=body(i);
        assert(snap_publish(&s,1,&update)==SNAP_OK && !memcmp(b.view,&old,48));
    }
    assert(snap_end(&s,&b,1)==SNAP_OK && snap_pending(&s,1)==1);
    assert(snap_begin(&s,1,&c)==SNAP_OK && !memcmp(c.view,&update,48));
    assert(snap_end(&s,&c,1)==SNAP_OK && snap_pending(&s,1)==0);
    for (unsigned keep=0; keep<=1; ++keep) {
        last_serial(keep);
        for (unsigned i=1; i<=3; ++i)
            for (unsigned k=0; k<=3; ++k) last_version(i,k,keep);
    }
    return 0;
}
"""


def run(host_cc):
    # Hash for provenance, not an automatic equivalence proof of C and model.
    names = ('continuity_snapshot.c', 'continuity_snapshot.h')
    bindings = {k: sha256((NATIVE/k).read_bytes()).hexdigest() for k in names}
    if tuple(bindings.values()) != (
        '9cf0f17d2a7c8982aec4b685d7544cf108ff243021f89d6edc814238edebaf6f',
        '121af68ba0ed4840bd11bec2e36b562c370aef28a33e5e927b6c39dd5b6290df',
    ):
        raise ValueError('Source changed. Review the transition model before reusing results.')
    info = dict(sources=bindings, model=walk(), body_bytes=48, slots=3, box_bytes=164,
                producer_count=1, consumer_count=1, seq_cst_word_bits=32,
                terminal_flags_overapproximate=True, pending_is_consumer_only=True,
                latest_only=True, tentative_pin_guarantees_stability=False,
                latest_generation_max=0x3ffffffe, lease_serial_max=0xfffffffe,
                device_io=False, physical_concurrency_proven=False,
                platform_notification_bound=False, input_stability_verified=False)
    controls = ('ignore-pin', 'ignore-current', 'slot-only', 'skip-validation',
                'forget-cancel', 'forget-newer')
    info['rejected_models'] = {key: walk(key) for key in controls}
    if host_cc:
        with TemporaryDirectory(prefix='snapshot-review-') as tmp:
            driver, exe = Path(tmp)/'probe.c', Path(tmp)/'probe'
            driver.write_text(PROBE, encoding='ascii')
            subprocess.run([host_cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2', '-UNDEBUG',
                            '-I', str(NATIVE), str(driver), str(NATIVE/names[0]), '-o', str(exe)],
                           check=True)
            subprocess.run([str(exe)], check=True)
        info['serial_host_probe'] = dict(last_version_cases=24, last_serial_cases=2,
                                         overwrites_during_hold=256, thumb=False)
    return info


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Enabled assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host-cc', metavar='CC', help='Also run C11 boundary probes locally')
    print(json.dumps(run(parser.parse_args().host_cc), indent=2, sort_keys=True))

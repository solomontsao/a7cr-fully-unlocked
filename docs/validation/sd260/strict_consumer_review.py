"""Replay the strict A7CR SD 2.60 revision 2 consumer controls entirely in RAM.

Run from the repository root with the offline CP fixture available locally.
    python -B docs/validation/sd260/strict_consumer_review.py --output review.json --layout layout.json

Set A7CR_NATIVE_CP_SOURCE or pass --cp. The normal CP test dependencies,
including pytest, Unicorn and a supported Thumb assembler, are required.
The default BIN is the pinned public six-slot Studio RC3 example. No CP
image, compiled components or cache data are exported. The JSON contains
only hashes, observations and limitations. No camera or ISP is contacted.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
from unittest.mock import patch

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, arm_const as a

ROOT = Path.cwd()
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from test_native_cp_publication_ack import Receiver
from tools.native_recipe import cp_joint_frames_probe as jfp
from tools.native_recipe import cp_publication_ack_probe as video
from tools.native_recipe.cp_absolute_profile_probe import install_profile21, profile_inputs
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_commit import STATE_VA as COMMIT
from tools.native_recipe.cp_commit_collector_probe import CollectorMachine
from tools.native_recipe.cp_commit_probe import CommitMachine
from tools.native_recipe.cp_expanded_probe import install_legacy_grids, compact_expansion_oracle
from tools.native_recipe.cp_frame_pool import MAIN_POOL_BYTES, SHARED_BYTES
from tools.native_recipe.cp_frame_pool_probe import FramePoolProbe, BoundedColourService
from tools.native_recipe.cp_joint_frames_probe import (
    JointFrames,
    MASTER,
    SNAPSHOT,
    DST,
    MODE,
    OWNER,
)
from tools.native_recipe.cp_pack import CP_BASE, CP_SHA256, compile_pack
from tools.native_recipe.cp_publication import STATE_VA as PUB
from tools.native_recipe.cp_publication_ack import STATE as ACK, BYTES
from tools.native_recipe.cp_publication_ack_probe import TransferObserver, TARGETS, HANDLE
from tools.native_recipe.cp_publication_frame_probe import PRIVATE
from tools.native_recipe.cp_publication_mutex import PAIRS, STATE as NX
from tools.native_recipe.cp_residual import LEGACY_VERIFY
from tools.native_recipe.cp_workers_parent_probe import ParentMachine, run_parent
from tools.native_recipe.cp_workers_probe import COLOUR_BANK, COLOUR_BYTES, ColourWorkerMachine
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler
from tools.native_recipe.cp_workers_services import BUFFER_VIRTUAL
from tools.sd_lut.native_bin import NativeBIN

SAMPLE_SHA = "c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3"
BASELINE_COMMIT = "54a8dc4807b90de6f465db12f32a321d96f77925"
SLOTS = (4, 0, 1, 2, 3, 5)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def code_hashes(bundle):
    result = {r["name"]: r["sha256"] for r in bundle.report["code"]}
    assert len(result) == 16
    assert all(sha(bundle.images[k].code) == v for k, v in result.items())
    return result


@dataclass
class Fixture:
    cp: bytes
    raw: bytes
    recipes: list
    grids: list[bytes]
    pack: bytes
    bundle: object

    def joint(self, machine_factory, *, reverse_mirror=False):
        """Substitute input data only. No worker result or return is patched."""

        def mirror(machine, grids):
            install_legacy_grids(machine, list(reversed(grids)) if reverse_mirror else grids)

        with (
            patch.object(jfp, "authored_recipe", self.recipes.__getitem__),
            patch.object(jfp, "authored_grids", lambda: list(self.grids)),
            patch.object(jfp, "install_legacy_grids", mirror),
        ):
            j = JointFrames(
                self.cp, self.bundle, contract=2, all_authored=True, machine_factory=machine_factory
            )
        assert j.pack == self.pack
        return j


def replay_parent(fx, parameter, slot):
    """Run one independent parent request, completion and possible recovery."""
    cp = fx.cp
    bundle = fx.bundle
    j = fx.joint(ParentMachine)
    m = j.machine
    if parameter == 21:
        install_profile21(m)
        profile_inputs(m, SNAPSHOT, MASTER)

    m.fixture["slot"] = slot
    for off in (0x14, 0x18):
        m.write32(0x1A694F8 + off, 12)
    start = run_parent(
        m, SimpleNamespace(**bundle.images), {}, isolate_recipe=True, domain_match=True
    )
    assert start["complete_parent_returned"] and not start["error"]
    jobs = [item for item in m.records[-start["queue_records"] :] if item[0] in (1, 2)]
    assert [i[0] for i in jobs] == [1, 2]
    for item in jobs:
        assert not m.receive(item)
    first = list(struct.unpack("<5I", m.u.mem_read(COMMIT + 92, 20)))
    failure = m.read32(COMMIT + 20)
    domain = m.read32(COMMIT + 68)
    assert m.parameters[-16:] == [parameter] * 16
    eligible = m.call(j.commit["nc_generation_ready"], 1, 0)

    row = dict(
        slot=slot + 1,
        parameter=parameter,
        gamma_domain=domain,
        first_stages=first,
        first_error=failure,
        first_eligible=bool(eligible),
    )
    if parameter == 21:
        assert not eligible and failure == 14 and not m.read32(PUB + 52)
        m.call(0x4D6CB4, 0x1358, count=400000)
        assert m.records[-1][0] == 10
        receive_scheduler(m, m.records[-1], 0x1A69478)
        assert [r[0] for r in m.records[-2:]] == [1, 2]
        assert m.state()["native_only"] == 1 and m.state()["epoch"] == 2
        for job in m.records[-2:]:
            assert not m.receive(job)
        second = list(struct.unpack("<5I", m.u.mem_read(COMMIT + 92, 20)))
        assert second == [6, 6, 0, 6, 6] and not m.read32(COMMIT + 20)
        row["replacement_stages"] = second
        assert m.parameters[-16:] == [21] * 16 and m.read32(PUB + 52) == 0
    else:
        assert eligible == 1 and failure == 0 and first == [1, 1, 0, 1, 1]
    assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
    m.call(0x4D6CB4, 0x1359, count=400000)

    assert m.records[-1][0] == 12
    receive_scheduler(m, m.records[-1], 0x1A694F8)
    assert not m.state()["epoch"] and not m.state()["source_lease"]
    assert m.read32(COMMIT + 228) == 3 and m.selector() == m.gamma_selector() == 1
    m.kernel.call(0x749C94, j.first_frame + DST, OWNER, MODE, 0)
    assert (
        m.read32(PUB + 52)
        == j.pool.call("nf_frame_epoch", j.first_frame + DST)
        == (2 if parameter == 21 else 1)
    )
    natural = jfp.compact_expansion_oracle(cp, j.native)
    authored = jfp.compact_expansion_oracle(cp, j.grids[slot])
    assert natural != authored
    data = j.pool.payload(j.first_frame)
    assert data == (natural if parameter == 21 else authored)
    row.update(
        published_epoch=m.read32(PUB + 52),
        apply_mask=m.read32(COMMIT + 228),
        frame_payload_sha256=sha(data),
        authored_payload=data == authored,
    )
    return row


def observe_mirror(m):
    reads = []
    calls = []
    m.u.hook_add(
        UC_HOOK_CODE,
        lambda u, at, size, _: calls.append(at),
        begin=LEGACY_VERIFY,
        end=LEGACY_VERIFY,
    )
    m.u.hook_add(
        UC_HOOK_MEM_READ,
        lambda u, _, at, sz, val, ctx: reads.append(at),
        begin=0x110000,
        end=0x110000 + 7322 - 1,
    )
    return reads, calls


def alternate(j, o, legacy):
    """Five original alternate builder and upload slices, with native frame inputs."""
    m = j.machine
    k = m.kernel
    u = m.u
    m.call(0x86D6BC, 0x164EB20)
    output = []
    for pc, (builder, _, raw0, _) in PAIRS.items():
        f = j.pool.factory()
        k.call(0x749C94, f + DST, OWNER, MODE, 0)
        assert bool(j.pool.call("nf_frame_epoch", f + DST)) != legacy
        k.put(f + 0x120, 249)
        k.put(f + 0x5A28, 0x303C0000)
        k.put(f + 0x5A2C, 0x303C1000)
        for n in range(4):
            k.put(f + 0xBF8 + n * 4, HANDLE + n * 0x1000)
        for n, target in enumerate(TARGETS[:2]):
            k.put(HANDLE + 0x184 + n * 0x2000, target)
        before_alternate = bytes(u.mem_read(f, 0x67B8))
        for reg in (4, 5, 8, 9, 10):
            u.reg_write(getattr(a, "UC_ARM_REG_R" + str(reg)), f + 0x20)
        u.reg_write(a.UC_ARM_REG_R0, f + DST)
        u.reg_write(a.UC_ARM_REG_R1, f + 0x20)
        u.reg_write(a.UC_ARM_REG_R2, 0)
        u.reg_write(a.UC_ARM_REG_R3, int(pc == 0x486880))
        u.reg_write(a.UC_ARM_REG_SP, k.stack)
        end = pc + len(bytes.fromhex(raw0))
        o.consumers.clear()
        o.transfers.clear()
        u.emu_start(pc | 1, end, count=1000000)
        assert u.reg_read(a.UC_ARM_REG_PC) == end and u.reg_read(a.UC_ARM_REG_SP) == k.stack
        assert not k.read32(NX + 12) and not k.read32(NX + 24) and not k.read32(PUB + 8)
        domain = {0x74A6D6: 3, 0x74A9D4: 2, 0x74B364: 1}[builder]
        payload = 0 if domain == 3 else BUFFER_VIRTUAL + domain * 1620

        assert o.consumers == [(0xADAE8A, payload), (0xADAF42, payload)]
        assert len(o.transfers) == (2 if payload else 0)
        for n, row in enumerate(o.transfers):
            assert row["payload"] == payload and row["ticket"] == 0
            o.assert_success(bytes(u.mem_read(payload, 1620)), TARGETS[n], index=n)
            assert not k.read32(ACK + 12 * n)
        if not legacy:
            # The alternate builder has consumed this managed frame. A
            # matching pointer or even a full byte-for-byte restoration
            # must not requalify it for the main video path. The second
            # negative control repeats the original frame copy as well.
            assert not j.pool.call("nf_frame_epoch", f + DST)
            counts = len(o.consumers), len(o.transfers)
            u.mem_write(f, before_alternate)
            for recopy in (False, True):
                if recopy:
                    k.call(0x749C94, f + DST, OWNER, MODE, 0)
                assert not j.pool.call("nf_frame_epoch", f + DST)
                u.mem_write(f + 0x14AF, b"\1" + bytes(72))
                video.direct_calls(j, f, refuse=True)
                assert (len(o.consumers), len(o.transfers)) == counts
        output.append(
            dict(
                pair=hex(pc),
                domain=domain,
                pointer="native_shared" if payload else "null",
                cpu_transfers=len(o.transfers),
                main_receipt=False,
            )
        )
    return output


def probe_old(fx, b, case):
    """Trace the original residual producer with a zero CP window and a valid mirror."""
    cp = fx.cp
    grids = fx.grids
    images = SimpleNamespace(
        **b.images, patch_cache={"publication": {}, "commit": b.fragments, "residual": {}}
    )
    old = []
    for slot in range(6):
        m = CommitMachine(cp, images, mode=1, slot=slot, gamma=False)
        install_legacy_grids(m, grids)
        assert not any(m.u.mem_read(0x112000, 0x11280))
        assert m.u.mem_read(0x110000, 4) == b"A7L6"
        reads, calls = observe_mirror(m)
        result = m.residual()
        native = (m.native_grid, 0x101)
        mirror = (0x110020 + slot * 1215, 0x201)

        if case == "strict":
            assert result == native and not reads and not calls
        else:
            assert result == mirror and reads and calls
        old.append(
            dict(
                slot=slot + 1,
                read_mirror_count=len(reads),
                verify_calls=len(calls),
                native=result == native,
                mirror=result == mirror,
            )
        )
    return old


def empty_pack(fx, slot=4):
    """Exercise the zero-pack native path with the unmodified valid mirror."""
    b = fx.bundle
    cp = fx.cp
    grids = fx.grids
    m = ColourWorkerMachine(cp, b.images["lifecycle"], slot=slot, kernel=True)
    u = m.u
    k = m.kernel
    for at, r in b.fragments.items():
        u.mem_write(CP_BASE + at, r)
        u.ctl_remove_cache(CP_BASE + at, CP_BASE + at + len(r))
    x = FramePoolProbe(
        cp, MAIN_POOL_BYTES, want=None, image=b.images["frame_pool"], patched=False, machine=m
    )
    u.mem_write(0x112000, bytes(0x11280))
    install_legacy_grids(m, grids)
    reads, calls = observe_mirror(m)
    m.call(0x86D6BC, 0x164EB20)
    m.warmup()
    service = BoundedColourService(m, SHARED_BYTES)
    assert service.initialize_native() == BUFFER_VIRTUAL
    u.mem_write(MASTER, bytes(u.mem_read(SNAPSHOT, 0x5088)))
    m.call(0xB2E73E, MASTER, OWNER)
    m.write32(m.read32(OWNER + 4), 0x1357)
    u.mem_map(PRIVATE, 0x20000)
    frame = x.factory()
    assert frame and not x.ready() and not x.tail_writes
    for entry in (0x8D0F84, 0x8CEF7A, 0xA15A46):
        m.call(entry)
    x.call(0xADB6A2)
    m.write32(SNAPSHOT + 0x964, 249 + slot)
    native = bytes((((i * 19 + 73) % 128) - 64) & 255 for i in range(1215))
    u.mem_write(jfp.NATIVE_INPUT, native)
    result = m.run_colour()
    bank = COLOUR_BANK + result["output_bank"] * COLOUR_BYTES

    assert m.read32(bank + 0x7E8) == jfp.NATIVE_INPUT
    expected = compact_expansion_oracle(cp, native)
    expanded = m.read32(bank + 0x684)
    assert expanded in (0, BUFFER_VIRTUAL)
    if expanded:
        assert u.mem_read(expanded, 1620) == expected and expected != compact_expansion_oracle(
            cp, grids[slot]
        )
    u.reg_write(a.UC_ARM_REG_R5, OWNER)
    u.reg_write(a.UC_ARM_REG_R11, MASTER)
    u.emu_start(0x4DD0D5, 0x4DD0F2, count=100)
    assert not x.call("nf_frame_epoch", frame + DST)
    j = SimpleNamespace(machine=m, pool=x)
    o = TransferObserver(k, b.images["ack"])
    o.mode = "legacy"
    k.call(0x749C94, frame + DST, OWNER, MODE, 0)

    m.u.mem_write(0x1A52758, bytes(72 * 64))
    m.u.mem_write(0x1A52758 + 5, b"\1")
    m.u.mem_write(frame + 0x14AF, b"\1" + bytes(72))
    for i, off in enumerate((0x930, 0x934, 0xB84, 0xB88)):
        m.write32(frame + off, HANDLE + 0x2000 * i)
    m.write32(frame + 0x18C0, 6)
    m.write32(HANDLE + 0x184, TARGETS[0])
    callbacks = video.queue_callbacks(j, frame)
    video._dispatch(j, callbacks)
    video.direct_calls(j, frame)

    assert len(o.consumers) == 13
    assert all(p == expanded for p0, p in o.consumers)
    assert bool(o.transfers) == bool(expanded)
    for n, t in enumerate(o.transfers):
        o.assert_success(expected, TARGETS[0], index=n)
    main_n = len(o.transfers)
    alt = alternate(j, o, True)
    assert not reads and not calls
    return dict(
        slot=slot + 1,
        mirror_reads=len(reads),
        legacy_verifier_calls=len(calls),
        native_payload_sha256=sha(expected) if expanded else None,
        direct_sites=15,
        queued_sites=10,
        primary_consumers=13,
        primary_cpu_transfers=main_n,
        empty_pack_uses_original_scheduler=True,
        alternates=alt,
    )


def active_pack(fx):
    """Disambiguate the two sources by reversing only the valid old mirror."""
    b = fx.bundle
    cp = fx.cp
    grids = fx.grids
    pack = fx.pack
    watchers = []

    def observed(cp, image):
        m = CollectorMachine(cp, image)
        watchers.extend(observe_mirror(m))
        return m

    j = fx.joint(observed, reverse_mirror=True)
    assert j.pack == pack and all(g != r for g, r in zip(grids, reversed(grids)))
    m = j.machine
    k = m.kernel
    j.pool.call(0xADB6A2)
    o = TransferObserver(k, b.images["ack"])
    records = []
    first = None
    callbacks = []
    for slot in SLOTS:
        j.generation(slot, drain=not records)
        frame, epoch, expected, snapshot = video.configure(j)
        if records:
            assert first and len(callbacks) == 10
            before = len(o.consumers)
            video._dispatch(j, callbacks, refuse=True)
            video.direct_calls(j, first, refuse=True)
            assert len(o.consumers) == before
        for n, target in enumerate(TARGETS):
            m.write32(HANDLE + 0x184, target)
            before = len(o.transfers)
            k.call(video.PRIMARY, frame, 6)
            row = o.assert_success(expected, target)
            assert row["payload"] == snapshot and len(o.transfers) == before + 1
            assert row["ticket"] and m.read32(ACK + n * 12) == epoch
            k.call(video.PRIMARY, frame, 6)
            assert len(o.transfers) == before + 1
        if not records:
            first = frame
            callbacks = video.queue_callbacks(j, frame)
            before = len(o.consumers)
            video._dispatch(j, callbacks)
            video.direct_calls(j, frame)
            assert len(o.consumers) == before + 13
            assert len(o.transfers) == 4
        assert expected == compact_expansion_oracle(cp, grids[slot])
        assert expected != compact_expansion_oracle(cp, grids[5 - slot])
        records.append(dict(slot=slot + 1, epoch=epoch, frame_payload_sha256=sha(expected)))

    assert len(o.transfers) == 24
    j.verify_retained()
    alt = alternate(j, o, False)
    assert all(len(w) == 0 for w in watchers)
    return dict(
        mode="strict_pack_with_valid_reversed_mirror",
        slots=records,
        mirror_reads=len(watchers[0]),
        legacy_verifier_calls=len(watchers[1]),
        direct_sites=15,
        queued_sites=10,
        stale_reads_refused=125,
        primary_cpu_transfers=24,
        primary_target_images=4,
        primary_cpu_copies=192,
        primary_same_epoch_reuse=24,
        alternates=alt,
    )


def check_preexisting_ack(fx):
    """Synthetic preexisting descriptors only. This never simulates persistence."""
    cp, pack, grids, bundle = fx.cp, fx.pack, fx.grids, fx.bundle
    observations = []
    for payload in (bytes(len(pack)), pack):
        r = Receiver((cp, bundle), legacy=True)
        r.u.mem_write(0x112000, payload)
        install_legacy_grids(r.m, grids)
        r.u.mem_write(COLOUR_BANK + 0x688, b"\x83")
        if any(payload):
            r.observer.mode = "success"
        r.transfer()
        observed = len(r.observer.transfers)
        assert observed == int(any(payload))
        assert not any(r.u.mem_read(ACK, BYTES))
        if observed:
            r.observer.assert_success(r.pattern, r.target)
        observations.append(
            dict(
                pack="strict" if any(payload) else "zero",
                supplied_preexisting_native_ack=True,
                emulated_cpu_copies=8 * observed,
                private_ack=False,
                reused_old_pointer=not observed,
            )
        )
    return observations


def make_report(fx, prior, rows, old, active, empty, ack):
    cp, raw, grids, bundle = fx.cp, fx.raw, fx.grids, fx.bundle
    oldcodes = code_hashes(prior)
    codes = code_hashes(bundle)
    parent = {"rows": rows}
    assert bundle.report["passed"] and "nf_frame_alternate" in bundle.images["frame_pool"].entries
    assert all(
        not bundle.report[k]
        for k in (
            "cp_file_written",
            "installable",
            "joint_runtime_accepted",
            "hardware_latch_confirmed",
            "camera_io",
            "capability_descriptor_issued",
            "all_reader_entries_covered",
        )
    )
    assert len(parent["rows"]) == 12
    native_payload = sha(
        jfp.compact_expansion_oracle(
            cp, bytes((((i * 19 + 73) % 128) - 64) & 255 for i in range(1215))
        )
    )
    by_slot = sorted(active["slots"], key=lambda r: r["slot"])
    assert [r["slot"] for r in by_slot] == list(range(1, 7))
    for slot, row in enumerate(by_slot, 1):
        want = sha(jfp.compact_expansion_oracle(cp, grids[slot - 1]))
        assert row["frame_payload_sha256"] == want != native_payload
        one, two = sorted(
            (r for r in parent["rows"] if r["slot"] == slot), key=lambda r: r["parameter"]
        )
        assert one == dict(
            slot=slot,
            parameter=0,
            gamma_domain=0,
            first_stages=[1, 1, 0, 1, 1],
            first_error=0,
            first_eligible=True,
            published_epoch=1,
            apply_mask=3,
            frame_payload_sha256=want,
            authored_payload=True,
        )
        assert two == dict(
            slot=slot,
            parameter=21,
            gamma_domain=1,
            first_stages=[0, 0, 0, 1, 0],
            first_error=14,
            first_eligible=False,
            replacement_stages=[6, 6, 0, 6, 6],
            published_epoch=2,
            apply_mask=3,
            frame_payload_sha256=native_payload,
            authored_payload=False,
        )
    assert len(old["strict"]) == len(old["prior"]) == 6
    assert all(
        r["native"] and not (r["mirror"] or r["read_mirror_count"] or r["verify_calls"])
        for r in old["strict"]
    )
    assert all(
        not r["native"] and r["mirror"] and r["read_mirror_count"] and r["verify_calls"] == 1
        for r in old["prior"]
    )
    assert active["alternates"] == empty["alternates"] and len(active["alternates"]) == 5
    assert all(r["mirror_reads"] == r["legacy_verifier_calls"] == 0 for r in [empty, active])
    assert (
        ack[0]["reused_old_pointer"]
        and not ack[1]["reused_old_pointer"]
        and not any(x["private_ack"] for x in ack)
    )

    def digest(obj):
        return sha(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode())

    stages = {}
    for p in (0, 21):
        matched = [r for r in parent["rows"] if r["parameter"] == p]
        keys = [
            "gamma_domain",
            "first_stages",
            "first_error",
            "first_eligible",
            "published_epoch",
            "apply_mask",
            "authored_payload",
        ]
        if p == 21:
            keys += ["replacement_stages", "frame_payload_sha256"]
        stages[str(p)] = dict(
            tested_slots=sorted(r["slot"] for r in matched), **{k: matched[0][k] for k in keys}
        )
    review = dict(
        schema="a7cr-sd260-strict-consumer-review/1",
        scope="offline ARM software replay, RC3 v8 revision 2 six-slot sample",
        reviewer="strict-consumer-review",
        observations_verified=True,
        deployment_ready=False,
        cp_sha256=CP_SHA256,
        cp_file_written=False,
        camera_io=False,
        dat_built=False,
        capability_descriptor_issued=False,
        installable=False,
        hardware_latch_confirmed=False,
        hardware_acceptance="pending",
        binary=dict(
            sha256=sha(raw),
            native_contract=2,
            format=8,
            active_mask=63,
            pack_sha256=sha(fx.pack),
            nonzero_grid_bytes=[sum(map(bool, g)) for g in grids],
            authoring_provenance_enforced_by_cp=False,
        ),
        components=dict(
            build_options=dict(frames=True, sd260=True),
            linked_count=len(codes),
            baseline_commit=BASELINE_COMMIT,
            changed_components=sorted(k for k in codes if codes[k] != oldcodes[k]),
            code_bytes=bundle.report["total_component_code_bytes"],
            inputs_digest=digest(bundle.report["source_sha256"]),
            inputs_digest_format="SHA-256 of key-sorted compact JSON source_sha256 map",
            code_sha256=codes,
            sd_input=bundle.report["sd_input"],
        ),
        scheduled_generation=dict(
            stage_order=["matrix", "primary_CC1", "secondary_CC1", "Gamma", "residual"],
            stage_codes={"0": "not applied in this attempt", "1": "recipe", "6": "native"},
            parameters=stages,
            first_attempts=12,
            custom_publications=6,
            complete_native_replacements=6,
            custom_parameter21=False,
            details="Two independent contexts per slot. Gamma domain 0 paired with parameter 0, domain 1 paired with parameter 21. No partial first publication in rejected cases.",
        ),
        zero_pack_valid_mirror=dict(
            tested_slots=[1, 2, 3, 4, 5, 6],
            strict_native_fallbacks=6,
            strict_mirror_reads=0,
            strict_verifier_calls=0,
            baseline_mirror_results=6,
            baseline_verifier_calls=6,
            path="original residual producer with a complete zero pack and six valid A7L6 grids",
        ),
        video=dict(
            active=active,
            empty_pack_valid_mirror=empty,
            alternate_scope="all five observed pairs once per scenario",
            managed_alternate_alias_controls=dict(
                pairs=5,
                restored_frame_direct_calls_refused=75,
                recopied_frame_direct_calls_refused=75,
                extra_primary_uploads=0,
            ),
            primary_scope="15 direct call sites and 10 queued callbacks on first frame. 13 calls enter the uploader. Other sites cover preparation or conditional paths.",
            stale_scope="25 original call sites against the initial retained frame across five later publications",
            alternate_mode_mapping_known=False,
            exhaustive_indirect_readers=False,
        ),
        stale_supplied_descriptor_control=ack,
        interpretation=[
            "Strict ingress prevented the six old grids being selected by the exercised producer or read during the video runs.",
            "The empty pack still selects original scheduling and ACK rules. Reusing a supplied same-pointer ACK does not demonstrate a stale descriptor surviving a real warm restart.",
            "The alternate pairs used native shared domains 1/2 or a null domain 3. No equivalence to the main uploaded payload or recording mode is established.",
            "Removing older contracts does not extend revision 2 to parameter 21. The observed native replacement preserves that boundary.",
        ],
        supplied_boundaries=[
            "Preloaded pinned CP code with linked fragments in RAM, compiled CP data window from six native recipes and grids. No AP deployment or boot chain.",
            "Original scheduler parent and workers with unrelated transports isolated, supplied scheduling events, two parameter contexts and modeled resources.",
            "Video replay separately uses explicit worker admission, registration, frame kind and queue selection. A deliberately reversed valid mirror disambiguates old and new grids.",
            "Simulated peer responses and RAM target registers. No optical, recorded video, sensor, real resource-allocation or hardware ISP evidence.",
        ],
        unresolved=bundle.report["unresolved"],
    )
    return review


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so validation assertions remain enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cp", type=Path, default=os.environ.get("A7CR_NATIVE_CP_SOURCE"))
    parser.add_argument("--bin", type=Path, default=ROOT / "docs/examples/sd260/A7CR6.BIN")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--layout", type=Path, help="Optional CP layout JSON from this same build")
    parser.add_argument("--jobs", type=int, default=1, help="Independent parent replays in parallel")
    args = parser.parse_args()
    if not args.cp:
        parser.error("Specify --cp or A7CR_NATIVE_CP_SOURCE.")
    if args.output.exists():
        parser.error("Choose a new output file.")
    if args.layout and (args.layout.exists() or args.layout.resolve() == args.output.resolve()):
        parser.error("Choose a separate new layout file.")
    if args.jobs < 1:
        parser.error("Use at least one replay worker.")
    cp = args.cp.read_bytes()
    raw = args.bin.read_bytes()
    if sha(cp) != CP_SHA256 or sha(raw) != SAMPLE_SHA:
        raise ValueError("The CP and BIN inputs must match the pinned fixtures.")
    doc = NativeBIN.parse(raw)
    assert doc.active_mask == 63 and doc.native_contract == 2
    recipes = list(doc.native_recipes)
    grids = [entry[0] for entry in doc.legacy.tables]
    pack, _ = compile_pack(cp, recipes, grids, contract=2)
    print("Building in-memory strict components", flush=True)
    bundle = build_bundle(cp, frames=True, sd260=True)
    assert bundle.report["sd_input"] == dict(
        target="2.60", format=8, native_contract=2, accepts_legacy=False, parameter21=False
    )
    if args.layout:
        args.layout.parent.mkdir(parents=True, exist_ok=True)
        with args.layout.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(bundle.report, stream, indent=2)
            stream.write("\n")
        print("Layout SHA-256", sha(args.layout.read_bytes()), flush=True)
    fx = Fixture(cp, raw, recipes, grids, pack, bundle)
    print("Building in-memory comparison components", flush=True)
    prior = build_bundle(cp, frames=True)
    ci = json.loads((ROOT / "docs/validation/native-runtime-r3/final-ci.json").read_bytes())[
        "common"
    ]
    prior_hashes = code_hashes(prior)
    assert prior_hashes == ci["component_code_sha256"]
    changed = {k for k, v in code_hashes(bundle).items() if v != prior_hashes[k]}
    assert changed >= {"runtime", "policy", "frame_pool", "workspace"}
    old = {key: probe_old(fx, b, key) for key, b in [("strict", bundle), ("prior", prior)]}
    print("Checking old ACK and video reads", flush=True)
    ack = check_preexisting_ack(fx)
    empty = empty_pack(fx)
    active = active_pack(fx)
    cases = [(p, slot) for p in (21, 0) for slot in SLOTS]
    if args.jobs == 1:
        rows = [replay_parent(fx, p, slot) for p, slot in cases]
    else:
        with ProcessPoolExecutor(max_workers=min(args.jobs, len(cases))) as pool:
            tasks = [pool.submit(replay_parent, fx, p, slot) for p, slot in cases]
            rows = [task.result() for task in tasks]
    result = make_report(fx, prior, rows, old, active, empty, ack)
    out = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(out)
    assert json.loads(args.output.read_bytes()) == result
    print("Review SHA-256", sha(args.output.read_bytes()))


if __name__ == "__main__":
    main()

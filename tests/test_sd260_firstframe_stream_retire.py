"""Withhold all SDK close replies, then exercise explicit retirement.

The only real blocking I/O in these cases is a private OS pipe. All AP
files, SDK calls, cold restarts and time inputs use laboratory fixtures.
"""
from copy import deepcopy
from dataclasses import replace
import json
from threading import Event, current_thread

import pytest

from sd260_boot_support import baseline
from sd260_firstframe_stream import SingleDrive, build, sample
from sd260_guard_support import KEY, STOP_NEW, EXPIRED
from sd260_handoff import DECLINED, SUCCESS
from test_sd260_boot_recovery import changed, torn, recovered_before_card
from test_sd260_integrated import inputs, session
from test_sd_native_transaction import CP_BACK, JOURNAL, durable, transaction_events
from tools.sd_lut.runtime import firstframe_stream as reader
from tools.sd_lut.runtime import firstframe_stream_lease as lease
from tools.sd_lut.runtime.continuity_sdk import IO_CLOSE
from tools.sd_lut.runtime.continuity_sdk_provider import InterruptibleCall


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build(tmp_path_factory.mktemp("lease"))


@pytest.fixture(scope="module")
def ap_factory(built, baseline):
    def create(files, raw, **kw):
        return SingleDrive(built, deepcopy(files), raw, durable(baseline),
                           media=sample(KEY), **kw)
    return create


def emit(record, kind, m, case, **more):
    record(kind, json.dumps(dict(
        case=case, ap_sha256=m.code["sha256"], format=8, revision=2,
        camera_io=False, hardware_receipt=False, installable=False,
        device_timeout_bound=False, sdk_interruption_on_camera=False,
        **more), sort_keys=True))


def observed(m, medium, expected):
    assert m.key == m.guard[:3] == medium.identity
    assert m.media_word == reader.media_word(m.key, medium) != 0
    return lease.Exit(
        medium, m.guard.status, m.guard.bin_close, m.guard.returned == 1,
        m.guard.decision == STOP_NEW, m.stamp & 3 == 0,
        not m.sd_handles and not m.fds and m.usr_ro and m.usr_flags == m.initial_usr_flags
        and not any(lo <= m.heap <= hi for lo, hi, _ in m.uc.mem_regions()),
        durable(m.files) == expected and JOURNAL not in m.files)


@pytest.mark.parametrize("case,status,raw_close,final", [
    ("timeout", EXPIRED, 0, lease.RETIRED),
    ("removed", EXPIRED, 0, lease.RETIRED),
    ("same-letter-reused", EXPIRED, 0, lease.RETIRED),
    ("clock-back", EXPIRED, 0, lease.RETIRED),
    ("failed-close", -133, -5, lease.QUARANTINED),
    ("masked-close", -131, -5, lease.QUARANTINED),
    ("exit-lost", EXPIRED, 0, lease.QUARANTINED),
])
def test_unanswered_close(built, baseline, inputs, record_property, case, status, raw_close, final):
    entered, api_return, leave = (Event() for _ in range(3))
    worker, errors = {}, []
    lane = lease.ReadLease()
    old = sample(KEY)
    fresh = sample((*KEY[:2], KEY[2]+1), generation=old.generation+1)
    expected = durable(baseline)

    def wait(m, e):
        if e["op"] == "sd_read" and case == "masked-close":
            return -5
        if e["op"] != "sd_close":
            return
        assert "call" not in worker and m.stamp & 3 == IO_CLOSE
        call = InterruptibleCall(KEY, m.stamp, lambda: m.guard.decision == STOP_NEW)
        worker.update(call=call, token=m.stamp)
        entered.set()
        assert call.wait() is False
        return raw_close

    m = SingleDrive(built, deepcopy(baseline), inputs[0], expected, media=old, fault=wait)
    m.launch()

    def run():
        try:
            worker["thread"] = current_thread()
            worker["result"] = m.run_created_worker()
            proof = observed(m, old, expected)
            api_return.set()
            assert leave.wait(30)
        except BaseException as error:
            errors.append(error)
            raise
        if case == "exit-lost":
            raise RuntimeError("lost worker finalization")
        return proof

    # The controller never waits on the SDK and never closes a worker handle.
    assert lane.start(old, 10, 20, run)
    polls = 10000
    try:
        assert entered.wait(20)
        call, token = worker["call"], worker["token"]
        assert call.armed.wait(5) and not call.done.is_set()
        assert lane.poll(11, old) == lease.READING and not lane.stop_requested
        now, medium = {
            "clock-back": (10, old), "removed": (12, None),
            "same-letter-reused": (12, replace(old, generation=2)),
        }.get(case, (20, old))
        assert lane.poll(now, medium) == lease.DRAINING and lane.stop_requested
        assert m.control("cancel", fresh.identity) == 0
        assert m.control("cancel", old.identity) == STOP_NEW
        assert not call.interrupt(KEY, token) and not m.control("claim")
        for tick in range(21, 21+polls):
            assert lane.poll(tick, old) == lease.DRAINING and lane.stop_requested
            assert not lane.start(fresh, tick, tick+1, run)
        assert len(m.sd_handles) == 1 and len(m.created) == 1
        assert m.stamp == token and not m.guard.returned and not call.done.is_set()
        assert worker["thread"].is_alive() and not transaction_events(m)
        assert any(lo <= m.heap <= hi for lo, hi, _ in m.uc.mem_regions())
        assert not api_return.is_set()
        # Only the test fixture can end this wait. The controller cannot.
        assert call.complete() and api_return.wait(20)
        assert not call.complete() and call.done.is_set()
        assert worker["thread"].is_alive() and m.guard.returned and not m.sd_handles
        assert lane.poll(21+polls, old) == lease.DRAINING
        assert not lane.start(fresh, 22+polls, 23+polls, run)
    finally:
        leave.set()
        if "call" in worker:
            worker["call"].complete()
        if "thread" in worker:
            worker["thread"].join(30)
    assert not errors and not worker["thread"].is_alive()
    assert lane.poll(22+polls, old) == final
    assert not lane.start(old, 22+polls, 23+polls, run)
    assert worker["result"]["status"] == m.guard.status == status
    assert m.guard.bin_close == raw_close and not m.control("claim")
    assert m.publish_result() == (DECLINED, None) and "ho_publish" not in m.trace
    assert not transaction_events(m) and durable(m.files) == expected
    assert m.stamp == token & ~3 and sum(e["op"] == "sd_close" for e in m.events) == 1
    m.no_log()
    published = False
    if final == lease.RETIRED:
        next_worker = SingleDrive(built, deepcopy(baseline), inputs[0], expected,
                                  media=fresh, key=fresh.identity)
        def retry():
            try:
                worker["next"] = current_thread()
                next_worker.launch()
                assert not next_worker.run_created_worker()["status"]
                return observed(next_worker, fresh, expected)
            except BaseException as error:
                errors.append(error)
                raise
            finally:
                retry_done.set()
        retry_done = Event()
        assert lane.start(fresh, 23+polls, 26+polls, retry)
        assert retry_done.wait(30)
        worker["next"].join(30)
        assert not errors and lane.poll(24+polls, fresh) == lease.RETIRED
        decision, packet = next_worker.publish_result()
        assert decision == SUCCESS and len(packet) == 2688
        published = True
    else:
        assert not lane.start(fresh, 23+polls, 26+polls, run)
    emit(record_property, "firstframe_stream_retire", m, case, polls_held=polls,
         late_provider_return=True, post_stop_offers=0, active_restarts=0, close_calls=1,
         status=status, raw_close=raw_close, final=final, fresh_offer=published,
         guard_alone_released=False, host_pipe=True, host_thread_joined=True,
         forced_close=False, observations_lost=case == "exit-lost")


@pytest.mark.parametrize("case", ["no-snapshot", "bad-close", "clean-read", "backup-damage"])
def test_prior_journal(built, torn, baseline, inputs, record_property, case):
    def fault(m, e):
        if case == "bad-close" and e["op"] == "sd_close":
            return -5
    medium = None if case == "no-snapshot" else sample(KEY)
    m = SingleDrive(built, deepcopy(torn), inputs[0], durable(baseline),
                    media=medium, fault=fault)
    if case == "backup-damage":
        raw = m.files[CP_BACK].data
        m.files[CP_BACK].data = raw[:-1]+bytes([raw[-1]^1])
    before = durable(m.files)
    status = {"no-snapshot": reader.NO_ROUTE, "bad-close": -133,
              "backup-damage": -124, "clean-read": 0}[case]
    launched = []
    if case == "no-snapshot":
        # Use the actual application-init observation from the other fixture.
        # The continuation is local host code. No scan or mount is inferred.
        from sd260_firstframe_launch import run_launch

        def startup(event):
            assert event["provider"] == "host" and event["media_ready"] is False
            assert not event["natural_worker"] and not event["camera_io"]
            assert event["application_thread_entered"] and m.media_word == 0
            launched.append(event["request"])
            m.boot(status)
            return m.guard.status

        final, report = run_launch(startup)
        assert final == status and launched == [report["application"]["request"]]
    else:
        m.boot(status)
    opened = case in ("bad-close", "clean-read")
    if opened:
        recovered_before_card(m)
    else:
        assert not any(e["op"].startswith("sd_") for e in m.events)
    kept = case == "backup-damage"
    assert (JOURNAL in m.files) == kept
    assert durable(m.files) == (before if kept else durable(baseline))
    assert not m.sd_handles and not m.fds and m.usr_ro
    assert m.usr_flags == m.initial_usr_flags and len(baseline) == 71
    assert m.publish_result()[0] == (SUCCESS if not status else DECLINED)
    m.no_log()
    emit(record_property, "firstframe_stream_recovery", m, case, status=status,
         opened=opened, journal_retained=kept, restored_targets=0 if kept else len(baseline),
         recovered_before_card=opened, offered=not status, files_checked=len(baseline),
         partial_cp_write=40000, mount_restored=True, physical_recovery=False,
         host_application_continuations=len(launched), natural_worker=False,
         media_readiness_observed=False)

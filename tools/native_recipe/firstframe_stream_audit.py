"""Public, standard-library checks for the desktop SD and notification tests.

Pass an optional local pytest JUnit file to compare a complete fresh run with
the checked-in, normalized observations. Hostnames, raw traces, clocks and
filesystem paths are never needed.
"""
import json
from pathlib import Path
import sys
from xml.etree import ElementTree

from tools.sd_lut.runtime import firstframe_stream_services as services
from tools.native_recipe import continuity_video_queue34 as reference

ROOT = services.ROOT
RESULTS = services.ARCHIVE.with_name("stream-tests.json")
GROUPS = ("builds", "reader", "retire", "recovery", "video", "copy", "owners")
COUNTS = (1, 24, 7, 4, 4, 3, 1)
PIN = "08d9a14df4d9ee97d6be1f93efcbe315f46a5a79efaa2eb3be2e5980f94c4cd4"
require = services.require
canonical = services.canonical


def parse(data):
    def unique(pairs):
        out = dict(pairs)
        require(len(out) == len(pairs), "Duplicate property")
        return out
    return json.loads(data, object_pairs_hook=unique)


def from_junit(path):
    """Only selected test properties. Reject any skip, error or missing row."""
    doc = ElementTree.parse(path).getroot()
    require(doc.tag == "testsuites" and len(doc) == 1, "Single suite required")
    suite = doc[0]
    total = sum(COUNTS)
    require(suite.tag == "testsuite" and all(suite.get(k) == "0"
            for k in ("errors", "skipped", "failures")) and suite.get("tests") == str(total)
            and len(suite.findall("testcase")) == total, "Incomplete or failed run")
    fixtures = {e.get("name"): e.get("value") for e in suite.findall("properties/property")}
    require(fixtures.get("synthetic_cp_descriptor") == "True", "CP fixture declaration missing")
    rows = {key: {} for key in GROUPS}
    tests = set()
    for case in suite.findall("testcase"):
        props = case.findall("properties/property")
        require(len(case) == len(props) == 1 and len(case[0]) == 1, "One observation required")
        k = props[0].get("name", "").removeprefix("firstframe_stream_")
        require(k in GROUPS and props[0].get("name") == "firstframe_stream_"+k,
                "Unrecognized observation group")
        source = {"builds": "reader", "recovery": "retire", "owners": "copy"}.get(k, k)
        require(case.get("classname","").split(".")[-1] == "test_sd260_firstframe_stream_"+source,
                "Mismatched test source")
        name = case.get("name")
        require(name and name not in tests, "Duplicate test")
        tests.add(name)
        value = parse(props[0].get("value"))
        key = "layout" if k == "builds" else value["case"]
        require(key not in rows[k], "Duplicate observation")
        rows[k][key] = value
    return dict(schema="sd260-firstframe-stream-1", synthetic_cp_descriptor=True, rows=rows)


def compare(row, **values):
    for k, v in values.items():
        require(k in row and canonical(row[k]) == canonical(v), "Unexpected "+k)


def _reader(cases):
    # status, opens, reads, closes, bytes returned. Requested byte counts
    # include retries of short reads and the final one-byte EOF request.
    rules = {
        "reset-A": (0,1,26,1,191452), "reset-Y": (0,3,26,1,191452),
        "reset-Z": (0,2,26,1,191452), "empty": (-206,3,0,0,0),
        "failed": (-206,3,0,0,0), "null-success": (-205,1,0,0,0),
        "uncertain-error": (-205,1,0,0,0), "expired": (-203,1,0,1,0),
        "failed-close": (-133,1,26,1,191452), "truncated": (-131,1,26,1,191451),
        "excess": (-132,1,26,1,191453),
    }
    for k in ("unconfirmed", "bad-drive", "missing-epoch"):
        rules[k] = (-204,0,0,0,0)
    for k in ("short","short-close"):
        rules[k] = (-207,1,192,1,192)
    for v,r in ((6,2),(7,2),(8,0),(8,1),(8,3)):
        k = "header-%d-%d" % (v,r)
        rules[k] = (-90,1,1,1,64)
        compare(cases[k], input_version=v, input_revision=r)
    for cap, n, code in ((1024,189,0),(1008,192,0),(1007,192,-207)):
        k = "cap-"+str(cap)
        rules[k] = (code,1,n,1,191452)
        compare(cases[k], cap=cap, eof_checked=code==0)
    require(set(cases) == set(rules), "Reader matrix incomplete")
    for name, (status, op, rd, cl, count) in rules.items():
        close = -5 if name in ("failed-close","short-close") else 0 if cl else 0x7fffffff
        compare(cases[name], status=status, opens=op, attempts=op, reads=rd, closes=cl,
                raw_close=close, files=71, offered=not status, bytes_observed=count,
                host_media_snapshot=True, call_stamp=4*(op+rd+cl),
                request_sleep_ns=max(0,op-1)*1_000_000_000)
        require(cases[name]["requested_bytes"] >= count, "Short read accounting")


def _exit(cases, journal):
    safe = {"timeout", "removed", "same-letter-reused", "clock-back"}
    require(set(cases) == safe | {"failed-close", "masked-close", "exit-lost"},
            "Retirement matrix incomplete")
    for k, row in cases.items():
        compare(row, polls_held=10000, host_pipe=True, host_thread_joined=True,
                late_provider_return=True, active_restarts=0, close_calls=1,
                post_stop_offers=0, forced_close=False, guard_alone_released=False,
                status={"failed-close": -133, "masked-close": -131}.get(k,-203),
                raw_close=-5 if k in ("failed-close","masked-close") else 0,
                observations_lost=k == "exit-lost", fresh_offer=k in safe,
                final="retired" if k in safe else "quarantined")
    for k, status in {"no-snapshot": -204, "bad-close": -133,
                      "clean-read": 0, "backup-damage": -124}.items():
        opened = k in ("bad-close", "clean-read")
        keep = k == "backup-damage"
        compare(journal[k], status=status, opened=opened, files_checked=71,
                restored_targets=0 if keep else 71, partial_cp_write=40000,
                journal_retained=keep, offered=not status, mount_restored=True,
                physical_recovery=False, recovered_before_card=opened,
                host_application_continuations=int(k=="no-snapshot"),
                natural_worker=False, media_readiness_observed=False)
    for row in (*cases.values(), *journal.values()):
        compare(row, device_timeout_bound=False, sdk_interruption_on_camera=False)


def _video(cases):
    events = {
        "pending": ["wait", "kernel-wait"],
        "refused": ["signal", "wait", "kernel-wait"],
        "early-callback": ["callback", "signal", "wait", "kernel-wait"],
        "late-callback": ["wait", "kernel-wait", "callback", "signal"],
    }
    require(len({x["cp_sha256"] for x in cases.values()}) == 1, "Multiple CP variants")
    for name, order in events.items():
        compare(cases[name], events=order, caller_input=-1 if name == "refused" else 0,
                logical_sender=195, logical_cpu=3, cross_cpu_callback=False,
                first_dequeued=1, remaining=7, body_accesses=0,
                body_sizes=[20]*5+[208,208,20], descriptor_bytes=96,
                segment_bytes=[32,4,4], local_owners=8,
                parked=name in ("pending","late-callback"),
                software_wait_returned=name != "pending", callback_from_host="callback" in name,
                software_fixture=True, platform_service_executed=False,
                peer_consumed=False, buffers_returned=False)


def _copies(owners, cases):
    sample = owners["concurrent"]
    compare(sample, case="concurrent", rounds=256, admissions=256, stale_denied=1280,
            no_wrap=True, poison_terminal=True, host_threads=2, camera_io=False,
            hardware_receipt=False, installable=False)
    require({row["cp_sha256"] for row in cases.values()} == {reference.SAMPLES["joint-260"][1]},
            "Different task application from the reference comparison")
    orders = {
        "overlap-control": (["mixed"], "r"*6+"w"*15+"r"*6, []),
        "read-first": (["old","new"], "r"*12+"w"*15+"r"*12, ["write"]),
        "write-first": (["new"], "w"*15+"r"*12, ["read"]),
    }
    for case, (copies, sequence, denied) in orders.items():
        compare(cases[case], copies=copies, sequence=sequence, denied=denied,
                stores=15, loads=12*len(copies), returned=len(copies), pending=0,
                changed=[0,8,36], consumer=99, producer=147, queue=34, slot=5,
                route=1, parameter=21, message_size=28, snapshot_size=48,
                flag_after=0, host_arbitration=bool(denied), host_schedule=True,
                post_executed=False, physical_overlap=False)


def validate(doc):
    compare(doc, schema="sd260-firstframe-stream-1", synthetic_cp_descriptor=True)
    rows = doc["rows"]
    require(set(rows) == set(GROUPS) and tuple(len(rows[k]) for k in GROUPS) == COUNTS,
            "Unexpected test counts")
    layout = rows["builds"]["layout"]
    require(len(layout) == 2, "Both worker builds required")
    for item in layout:
        compare(item, entries=15, external_guard_bytes=40, camera_bindings_verified=False)
        require(item["code_bytes"] + item["margin"] == 32768 and item["margin"] > 0,
                "Application fixture exceeds budget")
    for group in GROUPS[1:-1]:
        for case, outcome in rows[group].items():
            compare(outcome, case=case, format=8, revision=2, camera_io=False,
                    hardware_receipt=False, installable=False,
                    ap_sha256=layout[int(case == "reset-Z")]["sha256"])
    _reader(rows["reader"])
    _exit(rows["retire"], rows["recovery"])
    _video(rows["video"])
    _copies(rows["owners"],rows["copy"])
    require(services.digest(canonical(doc)) == PIN, "Unexpected result fingerprint")
    service_results = services.validate(parse(services.ARCHIVE.read_bytes()))
    previous = reference.validate_drive(ROOT/"docs/validation/sd260-continuity")
    compare(previous, identical_sections=6, read_bytes=48, written_bytes=45,
            mixed_snapshot_in_interleaving=True, physical_overlap_proven=False)
    return dict(passed=sum(COUNTS), groups=dict(zip(GROUPS,COUNTS)),
                services=service_results, margins=[x["margin"] for x in layout],
                unconfirmed_opens=rows["reader"]["unconfirmed"]["opens"],
                no_file_opens=rows["reader"]["empty"]["opens"],
                normal_reads=rows["reader"]["reset-A"]["reads"],
                max_reads=max(x["reads"] for x in rows["reader"].values()),
                blocked_polls=sum(r["polls_held"] for r in rows["retire"].values()),
                reference_sections=previous["identical_sections"],
                descriptor_bytes=rows["video"]["pending"]["descriptor_bytes"],
                queue34_callbacks=sum(v["returned"] for v in rows["copy"].values()),
                protected_mixed=sum(row["copies"].count("mixed") for row in rows["copy"].values()
                                    if row["host_arbitration"]),
                submission_error_woke_sender=rows["video"]["refused"]["software_wait_returned"],
                verified_body_consumers=0, physical_io=False, hardware_timeout_bound=False,
                installable=False)


if __name__ == "__main__":
    if len(sys.argv)>2:
        raise SystemExit("Expected at most one private --junitxml output path")
    saved = parse(RESULTS.read_bytes())
    summary = validate(saved)
    if len(sys.argv) == 2:
        require(canonical(from_junit(Path(sys.argv[1]))) == canonical(saved),
                "Fresh execution differs from public evidence")
        summary["fresh_run_matches"] = True
    print(json.dumps(summary, sort_keys=True, indent=2))

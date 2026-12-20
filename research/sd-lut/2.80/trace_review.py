"""Read-only postmortem of the pinned, extracted P0ABC global-timer archive.

Run python3 -B trace_review.py PATH_TO_EXTRACTED_ARCHIVE.
Only aggregate counts are printed. No emulator, camera or firmware image needed.
A successful exit means the records were decoded, never that hardware passed.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

MANIFEST_SHA = "c41ea1f08cb055aa7a65410a04049b5b27fef45897c9e6c821e6883ab1b76a9e"
VERSIONS = ("253", "270")
POST = "0x4dd5f8"
POOL = {"0x473c3c", "0x479684", "0x479798"}
SELECT = "0x127b50"
COLLECT = "0x4dd01c"
COLLECTION_SITES = ("0x4ddc3a", "0x4ddc3e", COLLECT, "0x4dd020")
APPLY = "0xadb18c"
RETURN = "0x4dd660"
STATUS = ("matrix", "cc1_primary", "cc1_secondary", "gamma", "residual")


def receipts(words):
    # cp_commit.c struct generation, 23 u32 before status[5]. The recorder
    # unpacks five little-endian words at 0x111D80 + 92 = 0x111DDC.
    # 7 indicates a conflict. Never credit a publication from such a run.
    check(len(words) == len(STATUS) and all(type(x) is int and 0 <= x <= 6 for x in words))
    return dict(zip(STATUS, words))


def selector_samples(events, mode):
    """Only classify a predicate return tied to this caller, never other calls."""
    gamma = Counter()
    skipped = secondary_unused = 0
    for i, sample in enumerate(events):
        if sample["pc"] != SELECT:
            continue
        check(0 < i and i + 2 < len(events))
        predicate = events[i - 1]
        check(predicate["pc"] == "0xa96c0c" and predicate["lr"] == "0x127b51")
        check(predicate["k"] == sample["k"] and events[i + 1]["pc"] == "0x127b52")
        check(int(predicate["r"][0], 16) == int(sample["r"][0], 16) == mode)
        check((events[i + 2]["pc"] == "0x127b76") == (mode == 1))
        # The receipt records the producer. The getter is governed separately
        # by nc_generation_ready(). Neither is an ISP latch observation.
        stage = receipts(sample["commit"])
        gamma[str(stage["gamma"])] += 1
        secondary_unused += int(stage["cc1_secondary"] == 0)
        skipped += int(mode == 1)
    return dict(selector_samples=sum(gamma.values()), gamma_receipt_histogram=dict(gamma),
                secondary_cc1_zero_samples=secondary_unused,
                getter_skip_predicate_samples=skipped)


def check(condition):
    if not condition:
        raise ValueError("Missing, inconsistent or unsupported offline evidence")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class Archive:
    """Pin the inventory before opening any of its listed members."""
    def __init__(self, root):
        self.root = root.resolve(strict=True)
        raw = self.read_local("SHA256SUMS.txt")
        check(digest(raw) == MANIFEST_SHA)
        self.inventory = {path: sha for sha, path in
                          (line.split("  ", 1) for line in raw.decode().splitlines())}
        self.used = set()

    def read_local(self, name):
        path = (self.root / name).resolve(strict=True)
        check(self.root in path.parents and path.is_file())
        return path.read_bytes()

    def read(self, name):
        check(name in self.inventory)
        raw = self.read_local(name)
        check(digest(raw) == self.inventory[name])
        self.used.add(name)
        return raw

    def data(self, name):
        return json.loads(self.read(name))


def continuous_windows(route, version):
    """Pair only matching collector samples from this single boot recording."""
    end = "0x4dd020"
    check({COLLECT, end}.issubset(route["pcs"]))
    points = [e for e in route["events"] if e["pc"] in (COLLECT, end)]
    check(len(points) % 2 == 0)
    hist = Counter()
    for before, after in zip(points[::2], points[1::2], strict=True):
        check((before["pc"], after["pc"]) == (COLLECT, end))
        check(all(before[k] == after[k] for k in ("task", "core", "frame", "sp")))
        check(before["i"] < after["i"] and before["mode"][0] == after["mode"][0])
        mode = int(before["mode"][0], 16)
        local, final = (int(point["g"][0], 16) for point in (before, after))
        hist["collector_pairs"] += 1
        hist[f"mode_{mode}_r0_{local}_to_{final}"] += 1
        shared_in, shared_out = (int(point["busy"][0], 16) for point in (before, after))
        hist[f"shared_mask_{shared_in}_to_{shared_out}"] += 1
        if version == "270":
            check(len(before["life"]) >= 3 and len(before["stages"]) == 5)
            check(int(before["life"][0], 16) == 0x314c524e)
            if all(int(x, 16) == 0 for x in before["life"][1:3]):
                hist["zero_serial_and_epoch_at_entry"] += 1
            if all(int(x, 16) == 0 for x in before["stages"]):
                hist["zero_stage_words_at_entry"] += 1
    return hist


def continuous(route, version):
    """A positive word alone is not proof of a fresh generation or a frame."""
    check({POST, SELECT, *POOL}.issubset(route["pcs"]))
    counts = Counter(traces=1)
    for event in route["events"]:
        pc = event["pc"]
        if pc in POOL:
            counts["pool_site_hits"] += 1
        if pc == SELECT:
            counts["selector_hits"] += 1
        if pc != POST:
            continue
        pub = event["pub"]
        check(isinstance(pub, list) and len(pub) == 1)
        word = int(pub[0], 16)
        check(0 <= word <= 0xffffffff)
        counts["post"] += 1
        if version == "253":
            counts["legacy_post"] += 1
        elif word:
            counts["nonzero_pub_unverified"] += 1
        else:
            counts["zero_pub"] += 1
    counts["traces_with_post"] = int(counts["post"] > 0)
    return counts


def collection_windows(events, sources):
    """Four samples per source. No inference about busy bits between samples."""
    windows = [e for e in events if e["pc"] in COLLECTION_SITES]
    check(sources > 0 and len(windows) == 4 * sources)
    aux, main, shared = Counter(), Counter(), Counter()
    zero_pairs = 0
    last = 0
    for i in range(0, len(windows), 4):
        group = windows[i:i + 4]
        check(tuple(e["pc"] for e in group) == COLLECTION_SITES)
        before, after, entry, returned = group
        check(last < entry["k"] and all(e["k"] == entry["k"] for e in group))
        last = entry["k"]
        check(all(len(e["raw"]) == 13 for e in group))
        zero_pairs += int(all(e["raw"][2:4] == [0, 0] for e in group))
        local = int(entry["r"][0], 16)
        check(int(returned["r"][0], 16) == returned["mask"])
        aux[f"{before['mask']}->{after['mask']}"] += 1
        shared[f"{entry['mask']}->{returned['mask']}"] += 1
        main[f"{local}->{returned['mask']}"] += 1
    return dict(aux_shared_mask=dict(aux), main_shared_mask=dict(shared),
                main_local_r0_to_returned_mask=dict(main),
                sources_raw_2_3_zero_at_all_four_sites=zero_pairs,
                first_collect_round=windows[2]["k"],
                first_selector_round=next((e["k"] for e in events if e["pc"] == SELECT), None))


def segment(data, version, mode):
    """Correlate one segmented experiment. Never append this to a boot trace."""
    trace = data["trace"]
    rows = trace["rows"]
    check(data["after_mode"] == mode and not trace["error"] and not trace["faults"])
    check(trace["hardware_acceptance"] == "pending" and trace["archive_sha256"] == data["cp"])
    check(rows and len(rows) == data["iterations"])
    events = data["events"]
    if version == "270":
        for event in events:
            receipts(event["commit"])
    collects = [e for e in events if e["pc"] == COLLECT]
    check(collects and len(collects) == rows[-1]["source"])
    copies = [c for c in trace["census"] if c["why"] == "copied"]
    path = [e for e in events if e["pc"] in {APPLY, POST, RETURN}]
    frame = None
    posted = released = verified = 0
    for irq, row in enumerate(rows, 1):
        check(irq == row["irq"])
        queue_count = sum(q[0] == 65 for q in row["queues"])
        check(queue_count == len(row["frames"]) <= 1)
        if not queue_count:
            check(not row["released"] and row["publication"] == verified)
            continue
        chain = path[3 * posted:3 * posted + 3]
        check([(e["pc"], e["k"]) for e in chain] ==
              [(APPLY, irq), (POST, irq), (RETURN, irq)])
        check(row["released"] == ([] if frame is None else [frame]))
        released += len(row["released"])
        frame = row["frames"][0][0]
        check(int(frame, 16) > 0)
        posted += 1
        if version == "270":
            # A stale nonzero word is insufficient. Require the matching apply,
            # publication at both POST sites, frame copy, live slot and reference.
            pub = row["publication"]
            check(pub == verified + 1 == chain[0]["epoch"] == chain[1]["pub"] == chain[2]["pub"])
            copy = copies[verified]
            check((copy["irq"], copy["publication"], copy["source"]) ==
                  (irq, pub, row["source"]))
            active = [s[0] for s in copy["slots"] if s[2] == pub and s[1] > 0]
            check(len(active) == 1 and any(link[1] == active[0] for link in copy["links"]))
            verified += 1
    check(len(path) == 3 * posted)
    result = dict(sources=len(collects), rounds=len(rows), post=posted,
                  frames=posted, released=released, held_at_end=posted - released)
    result.update(collection_windows(events, len(collects)))
    if version == "270":
        check(len(copies) == verified)
        check(all(len(r["slots"]) == 56 for r in rows))
        first = collects[0]
        # Count samples, not distinct attempts or proven causes.
        result.update(selector_samples(events, mode))
        result.update(verified_generation_posts=verified,
                      first_receipts=receipts(first["commit"]), first_mask=first["mask"],
                      first_r0=int(first["r"][0], 16),
                      later_collects_mask_12=sum(e["mask"] == 12 for e in collects[1:]),
                      min_free_slots=min(r["slots"].count(0) for r in rows))
    return result


def review(root):
    archive = Archive(root)
    check(b"mem_read(0x111ddc,20)" in archive.read("previous/test.py"))
    pins = archive.data("services/sources.json")["versions"]
    cases = archive.data("measure.json")
    check(len(cases) == 29)
    summary = {"evidence": "offline_recordings", "hardware_acceptance": "pending",
               "freeze_cause": "unconfirmed", "release_ready": False,
               "continuous": {}, "segmented": {},
               "unresolved": ["continuous_pool_and_frame_lifetime",
                              "ap_cp_common_timeline", "hardware_effect_and_recovery"]}
    for version in VERSIONS:
        counts = Counter(post=0, selector_hits=0, pool_site_hits=0)
        if version == "270":
            counts.update(zero_pub=0, nonzero_pub_unverified=0)
        start = Counter()
        for case in cases:
            stem = f"{case}/spaced-{version}-0123-trace"
            data = archive.data(stem + ".json")
            check(data["ver"] == version and data["hardware_acceptance"] == "pending")
            check(data["sha256"] == pins[version]["cp"])
            state = archive.read(stem + "-state.bin")
            check(len(state) == 768 and digest(state) == data["state_sha256"])
            if version == "270":
                start[str(int.from_bytes(state[752:756], "little"))] += 1
            counts.update(continuous(data["route"], version))
            counts.update(continuous_windows(data["route"], version))
            del data
        summary["continuous"][version] = dict(counts)
        if version == "270":
            summary["continuous"][version]["end_start_histogram"] = dict(start)
        for mode, path in ((1, "long/load_read"), (3, "control/load")):
            data = archive.data(f"previous/flow_timer_idle_sys_{path}-{version}.json")
            check(data["ver"] == version and data["hardware_acceptance"] == "pending")
            check(data["cp"] == pins[version]["cp"])
            check(data["trace"]["rows"][-1]["source"] == 60)
            summary["segmented"].setdefault(str(mode), {})[version] = segment(data, version, mode)
            del data
    summary["verified_inputs"] = len(archive.used)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Extracted archive with SHA256SUMS.txt")
    args = parser.parse_args()
    try:
        result = review(args.directory)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError):
        parser.error("Cannot verify the pinned offline inputs. No result issued.")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

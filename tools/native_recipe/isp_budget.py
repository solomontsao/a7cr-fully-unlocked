"""Estimate a hypothetical R2 receiver's payload bytes on a computer.

Use --demo for six independent 17-use sessions, or use
--manifest plan.json --cpu cpu.json --samples samples.json with
the adjacent isp_capture.py checker. A repeat
is only an opportunity, conditional on the receiver retaining the same
verified immutable bank through consumption. --losses N assumes a
nonnegative number of missed opportunities, default zero. A successful
replacement starts fresh.

All uses pay 24 request and 28 response bytes. Each new upload costs
1,620 bytes to write and 1,620 bytes for a modeled full readback.
Timing, arbitration, setup and physical bus overhead are unknown.
The actual R2 path still refreshes every eligible receiver.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re


FORMAT = 'sd260-r2-budget-1'
LUT_BYTES = 1620
QUERY_BYTES = 6 * 4
REPLY_BYTES = 7 * 4
ROLES = ('manifest', 'cpu', 'samples')
CAPTURE_FLAGS = dict(offline_only=True, camera_io=False, installable=False,
                     provenance_verified=False, completeness_verified=False,
                     hardware_acceptance=False, hardware_latch_confirmed=False,
                     hardware_timing_validated=False, autonomous_reset_detection=False,
                     cpu_receipt_reuse=False)
LIMITS = dict(**CAPTURE_FLAGS, physical_bandwidth_measured=False,
              hardware_ack_source=None, skip_authorized=False,
              runtime_refresh='each_eligible_receiver', hypothetical_only=True)


def _checker():
    """Use the sibling checker even in an isolated interpreter or another cwd."""
    path = Path(__file__).resolve().with_name('isp_capture.py')
    spec = importlib.util.spec_from_file_location('_sd260_capture', path)
    if spec is None or spec.loader is None:
        raise ValueError('The adjacent isp_capture.py is required')
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (OSError, ImportError, SyntaxError) as exc:
        raise ValueError('Cannot load the adjacent isp_capture.py') from exc
    if (getattr(module, 'FORMAT', None) != 'sd260-r2-capture-1'
            or getattr(module, 'LUT_BYTES', None) != LUT_BYTES
            or not all(callable(getattr(module, fn, None)) for fn in ('load', 'compare'))):
        raise ValueError('Incompatible isp_capture.py')
    return module


def _budget(uses_by_channel, required_by_channel, losses):
    uses = sum(uses_by_channel.values())
    required = sum(required_by_channel.values())
    repeats = uses - required
    if type(losses) is not int or not 0 <= losses <= repeats:
        raise ValueError(f'Expected losses between 0 and {repeats} inclusive')
    uploads = required + losses
    baseline = uses * LUT_BYTES
    written = uploads * LUT_BYTES
    readback = written
    requests, replies = uses * QUERY_BYTES, uses * REPLY_BYTES
    protocol = requests + replies
    total = written + readback + protocol
    # Integer thresholds. Exact equality is not a saving.
    available = baseline - protocol
    per_upload = 2 * LUT_BYTES
    limit = (available - 1) // per_upload
    equal, remainder = divmod(available, per_upload)
    return dict(
        format=FORMAT, ok=True, **LIMITS,
        lut_bytes=LUT_BYTES, protocol_bytes_per_use=QUERY_BYTES + REPLY_BYTES,
        uses=uses, required_uploads=required, repeat_opportunities=repeats,
        assumed_losses=losses, estimated_uploads=uploads, estimated_holds=repeats-losses,
        baseline_bytes=baseline, write_bytes=written, readback_bytes=readback,
        query_bytes=requests, reply_bytes=replies, protocol_bytes=protocol,
        modeled_total_bytes=total, bytes_saved=baseline-total, saves_bytes=total < baseline,
        savings_possible=limit >= required,
        max_losses_for_savings=limit-required if limit >= required else None,
        min_holds_for_savings=uses-limit,
        break_even_losses=equal-required if not remainder and required <= equal <= uses else None,
        per_channel=[dict(channel=ch, uses=n, required_uploads=required_by_channel[ch],
                          repeat_opportunities=n-required_by_channel[ch])
                     for ch, n in sorted(uses_by_channel.items())],
    )


def demo(losses=0):
    """Four targets per slot, then thirteen more uses of the last target."""
    slots = 6
    uses = {ch: slots * (14 if ch == 3 else 1) for ch in range(4)}
    required = {ch: slots for ch in uses}
    return dict(_budget(uses, required, losses), mode='demo', source='synthetic_workload',
                independent_sessions=slots, capture_checked=False)


def read(manifest, cpu, samples, losses=0):
    """Estimate only after strict three-file validation of the full window."""
    capture = _checker()
    plan, requests, observed = (capture.load(Path(path), role) for path, role in
                                zip((manifest, cpu, samples), ROLES, strict=True))
    result = capture.compare(plan, requests, observed)
    if (result.get('consistent') is not True
            or any(result.get(k) is not v for k, v in CAPTURE_FLAGS.items())):
        raise ValueError('Expected an offline-only capture comparison')
    # Each channel retains at most its most recent bank. A different
    # publication or reset forces a write even when all bytes are equal.
    used = dict.fromkeys(result['channels'], 0)
    required = used.copy()
    last = {}
    for entry in plan['entries']:
        ch = entry['channel']
        identity = entry['generation'], entry['epoch'], entry['expected_hex']
        used[ch] += 1
        if last.get(ch) != identity:
            required[ch] += 1
        last[ch] = identity
    return dict(_budget(used, required, losses), mode='records', source=result['source'],
                capture_checked=True, frames=result['frames'], resets=result['resets'],
                channels=result['channels'])


class _Arguments(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def _arguments(argv):
    parser = _Arguments(description=__doc__, add_help=False, allow_abbrev=False)
    parser.add_argument('-h', '--help', action='store_true')
    parser.add_argument('--demo', action='count', default=0)
    for name in (*ROLES, 'losses'):
        parser.add_argument('--'+name, action='append', default=[])
    args = parser.parse_args(argv)
    if args.help:
        return None
    if args.demo > 1 or any(len(getattr(args, k)) > 1 for k in (*ROLES, 'losses')):
        parser.error('Supply each option only once')
    paths = [p for key in ROLES for p in getattr(args, key)]
    if (args.demo and paths) or (not args.demo and len(paths) != len(ROLES)):
        parser.error('Choose --demo or supply --manifest, --cpu and --samples together')
    losses = args.losses[0] if args.losses else '0'
    if not re.fullmatch('[0-9]+', losses):
        parser.error('--losses requires a nonnegative integer')
    return paths, int(losses)


def main(argv=None):
    try:
        args = _arguments(argv)
    except ValueError as exc:
        print(json.dumps(dict(format=FORMAT, ok=False, error=str(exc), **LIMITS)))
        return 2
    if args is None:
        print(json.dumps(dict(format=FORMAT, ok=True, help=__doc__, **LIMITS)))
        return 0
    paths, losses = args
    try:
        result = read(*paths, losses=losses) if paths else demo(losses)
    except (ValueError, OSError) as exc:
        print(json.dumps(dict(format=FORMAT, ok=False, error=str(exc), **LIMITS)))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

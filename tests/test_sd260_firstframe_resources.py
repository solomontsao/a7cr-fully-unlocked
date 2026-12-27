"""Independent portable checks for desktop-only first-frame resource accounting."""
import ctypes as ct
import json
import unittest
from unittest.mock import patch

from tools.native_recipe import firstframe_resources as resource


def abi(pointer):
    """Use a second layout engine with explicit-width pointer stand-ins."""
    w = ct.c_uint32
    p = {4: ct.c_uint32, 8: ct.c_uint64}[pointer]
    sizes = {}

    def record(name, *fields):
        members = [(f'field_{i}', t) for i, t in enumerate(fields)]
        kind = type(name, (ct.Structure,), {'_fields_': members})
        sizes[name] = ct.sizeof(kind)
        return kind

    identity = w * 3
    key = record('FfKey', identity, w, w, w)
    item = w * 9
    manifest = record('Manifest', identity, w, w * 16, w, item * 72)
    proof = record('Evidence', w * 4, w * 16, w * 8, w * 64, manifest)
    offer = record('Offer', w, w, manifest, w)
    reader = record('Reader', identity, w * 3, manifest)
    record('struct CompactContext', w * 6, identity, proof, manifest, offer, w)
    state = record('FfState', key, w, w)
    ap = record('FfAp', state, w, w)
    record('FfMailbox', w, w, p, p, p, p, p, p, p, p)
    record('FfNote', key, w * 4)
    record('FfEvent', key, w * 5)
    record('FfReceiver', state, reader, w, w)
    record('FfProgress', key, w * 6)
    table = ct.c_uint8 * 1620
    record('FfCapture', w * 192, w * 192, w * 7, table, table, table)
    query = record('CRQuery', w * 6, w)
    sample = record('CISPSample', query, w, w * 405)
    low = record('CISPPort', w * 4, p, p, p, w)
    client = record('CISPState', w * 7, w * 6, p, p, p, p, (w * 4) * 4, sample)
    port = record('FFCPort', low, p, p, w)
    image = record('FFCImage', w * 4, p, w)
    ffc = record('FFC', client, p, port, image, p, w * 7, w * 4, w * 4, w * 4, w * 4)
    record('FFBudget', ffc, ffc, p, w * 4, w * 5)
    record('CSink', w * 6, w * 4, query, (w * 4) * 4, p, p)
    return sizes


class TestApplicationResources(unittest.TestCase):
    def test_distinct_links_and_signed_margins(self):
        result = resource.report()['links']
        self.assertEqual(result['ap_code_limit'], 32768)
        variants = {
            'segmented': (15, 32000, 32204),
            'single_poll': (10, 31928, 32124),
            'single_poll_progress': (11, 32584, 32748),
            'segmented_and_poll': (16, 33296, 33500),
        }
        for i, key in enumerate(('regular', 'lto'), 1):
            group = result['ap'][key]
            self.assertEqual(set(group['variants']), set(variants))
            for kind, v in variants.items():
                self.assertEqual(group['variants'][kind], dict(
                    entries=v[0], code=v[i], margin=32768-v[i], external_guard=40))
            self.assertEqual(group['added_progress'], (656, 624)[i-1])
        self.assertEqual(result['cp_separate'], dict(receiver=1096, observer=938, colour_lab=4096))
        self.assertIsNone(result['cp_joint_link'])

    def test_ctypes_agrees_for_both_abis_and_compiled_lp64(self):
        for width in (4, 8):
            model = resource.layout(width)
            for name, size in abi(width).items():
                self.assertEqual(model[name], size, (width, name))
        archive = json.loads(resource.RECORD.read_bytes())['desktop']
        self.assertEqual(resource.layout(8), archive['sizes'])
        self.assertEqual(archive['sizes']['FFC'], 2024)
        self.assertEqual(archive['sizes']['FFBudget'], 4096)
        for width in (0, 3, 16):
            with self.assertRaises(ValueError):
                resource.layout(width)

    def test_worker_request_and_separate_external_state(self):
        ap = resource.workspace()['ap']
        self.assertEqual(ap['file_buffer'], 1 << 25)
        self.assertEqual(ap['worker_context'], 258480)
        self.assertEqual(ap['worker_request'], 33812912)
        self.assertEqual(ap['if_4096_granularity'], 8256 * 4096)
        self.assertEqual(ap['thread_stack_requested'], 1 << 18)
        self.assertEqual(ap['guard'], 40)
        self.assertEqual(ap['startup'], 256)
        self.assertEqual(ap['publish_context'], 8448)
        self.assertEqual(ap['primary_wire_total'], 2768)
        self.assertEqual(ap['largest_primary_message'], 2688)
        self.assertEqual(ap['diagnostic_message'], 48)
        self.assertEqual(ap['poll_progress_with_two_mailboxes'], 232)

    def test_no_double_counting_of_nested_receipts(self):
        values = resource.workspace()
        cp = values['cp']
        self.assertEqual(cp['observer_arguments'], 9212)
        self.assertEqual(cp['offer_arguments'], 8148)
        self.assertEqual(cp['completion_arguments'], 5500)
        self.assertEqual(cp['sample_inside_controller'], 1652)
        self.assertEqual(cp['controller'], 1952)
        self.assertEqual(cp['optional_policy'], 3944)
        self.assertEqual(cp['colour_publish_with_port'], 3656)
        self.assertEqual(cp['optional_publish_with_port'], 5648)
        self.assertEqual(values['desktop_fixture_only'], dict(
            receiver=7000, banks_in_receiver=6480, table_corpus=77760, separate_read_input=1652))

    def test_host_sections_static_chains_and_unknown_bounds(self):
        result = resource.report()
        self.assertEqual(result['host_only']['text'], dict(
            ap_poll=1288, ap_progress=1936, ap_scheduler=2900, ap_scheduler_progress=3548,
            cp_receiver=1700, cp_observer=1112, cp_pair=2812, cp_colour=5340,
            cp_colour_policy=7404, cp_pair_colour=8152, receiver_gate_only=3440))
        self.assertEqual(result['host_only']['selected_frame_sums'], dict(
            poll_deliver=144, notified_poll_clock=336, progress=128, offer_check=160,
            observer=16, read_held=288, completion=320, policy_read_held=336, policy_completion=368))
        for name in ('measured_stack_peak', 'sdk_frame_limit', 'queue_capacity', 'total_device_ram'):
            self.assertIsNone(result['workspace'][name])
        for flag in ('camera_io', 'real_sdk_bound', 'installable'):
            self.assertIs(result[flag], False)

    def test_refuse_source_or_measurement_drift(self):
        with patch.object(resource, 'source_hashes', return_value={}):
            with self.assertRaisesRegex(ValueError, 'source drift'):
                resource.report()
        for field, value in (('guard_bytes', 36), ('entries', 10), ('regular', 33000)):
            candidate = json.loads(resource.RECORD.read_bytes())
            candidate['ap_retained']['single_poll_progress'][field] = value
            with self.assertRaises(ValueError):
                resource._links(candidate)


if __name__ == '__main__':
    unittest.main()

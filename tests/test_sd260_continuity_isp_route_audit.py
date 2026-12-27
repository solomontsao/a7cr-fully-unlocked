"""Run with unittest or pytest. No firmware, emulator or external library."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from tools.native_recipe.continuity_isp_route_audit import validate_route

RECORD = Path(__file__).resolve().parents[1] / 'docs/validation/sd260-continuity/isp-route-pressure.json'


class RouteAudit(unittest.TestCase):
    def setUp(self):
        self.report = json.loads(RECORD.read_text(encoding='utf-8'))

    def test_corrected_build_reproduces_base_and_three_loss_profiles(self):
        result = validate_route(self.report)
        self.assertEqual((result['slot_count'], result['samples']), (6, 36))
        rows = result['cases']
        for kind, writes, service, total in [
            ('absent', 102, 0, 165240), ('stable', 24, 16800, 55680),
            ('once', 30, 26904, 75504), ('reset', 30, 26904, 75504),
            ('every-loss', 102, 3312, 168552), ('reset-edge', 78, 13920, 140280),
        ]:
            row = rows[kind]
            self.assertEqual((row['uploads'], row['holds']), (writes, 102 - writes))
            self.assertEqual((row['service_bytes'], row['total_bytes']), (service, total))
            self.assertEqual(row['saved_bytes'], 165240 - total)
        for flag in ('hardware', 'device_enabled', 'camera_io', 'physical_bandwidth',
                     'independent_isp_ack', 'installable', 'skip_authorized'):
            self.assertIs(result[flag], False)

    def test_exact_artifact_bindings(self):
        for key, value in self.report.items():
            if key in ('slots', 'per_slot', 'totals'):
                continue
            row = deepcopy(self.report)
            if isinstance(value, dict):
                for subkey in value:
                    changed = deepcopy(self.report)
                    changed[key][subkey] = 'a'*64
                    with self.assertRaises(ValueError):
                        validate_route(changed)
                row[key]['extra'] = '0'*64
            elif type(value) is int:
                row[key] += 1
            elif type(value) is bool:
                row[key] = not value
            else:
                row[key] = '0'*64
            with self.assertRaises(ValueError):
                validate_route(row)

    def test_absent_extra_or_repeated_entries(self):
        for key in self.report:
            row = deepcopy(self.report)
            del row[key]
            with self.assertRaises(ValueError):
                validate_route(row)
        self.report['slots'][0] = self.report['slots'][1]
        with self.assertRaises(ValueError):
            validate_route(self.report)

    def test_publication_and_slot_mixup(self):
        for key in ('payload_sha256', 'slot', 'code', 'consumers', 'transfers'):
            row = deepcopy(self.report)
            row['slots'][0][key] = 0 if type(row['slots'][0][key]) is int else row['slots'][1][key]
            with self.assertRaises(ValueError):
                validate_route(row)

    def test_no_implicit_numeric_types(self):
        for key, value in (('route', True), ('revision', 2.0), ('hardware', 0)):
            with self.assertRaises(ValueError):
                validate_route(dict(self.report, **{key: value}))
        self.report['per_slot']['stable']['write_at'][0] = True
        with self.assertRaises(ValueError):
            validate_route(self.report)

    def test_no_reuse_after_edge_reset(self):
        self.report['per_slot']['reset-edge'] = self.report['per_slot']['reset']
        self.report['totals']['reset-edge'] = self.report['totals']['reset']
        with self.assertRaises(ValueError):
            validate_route(self.report)

    def test_cannot_shift_fault_by_one_call(self):
        self.report['per_slot']['once']['write_at'][-1] = 10
        with self.assertRaises(ValueError):
            validate_route(self.report)

    def test_missing_sample_metadata_cannot_be_hidden_in_consistent_totals(self):
        for section, count in (('per_slot', 1), ('totals', 6)):
            trial = self.report[section]['stable']
            trial['service_bytes'] -= count * 32
            trial['total_bytes'] -= count * 32
        with self.assertRaises(ValueError):
            validate_route(self.report)

    def test_unknown_cases_and_foreign_fields(self):
        for section in ('per_slot', 'totals'):
            row = deepcopy(self.report)
            row[section]['other'] = row[section]['stable']
            with self.assertRaises(ValueError):
                validate_route(row)
        with self.assertRaises(ValueError):
            validate_route(dict(self.report, skip_authorized=True))

    def test_every_measured_counter_checked(self):
        for case, values in self.report['totals'].items():
            for field in values:
                altered = deepcopy(self.report)
                altered['totals'][case][field] += 6
                altered['per_slot'][case][field] += 1
                with self.assertRaises(ValueError):
                    validate_route(altered)


if __name__ == '__main__':
    unittest.main()

"""Isolated desktop authoring tests. Use the public revision 2 example only."""
import base64
import copy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bin_studio.native import read_native_file, write_native_file
from bin_studio.project import Project
from scripts.check_sd_260 import inspect_bin
from scripts.prepare_sd_260_r2 import BIN, FILES, PROJECT, RECORD, SLOTS, prepare, verify
from tools.native_recipe.continuity_review import compare, review
from tools.native_recipe.schema import neutral_recipe
from tools.sd_lut.a7cr6 import TABLE_BYTES, VIEW_KEYS
from tools.sd_lut.native_bin import NativeBIN

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / 'docs/examples/sd260'
SOURCE = SAMPLE / 'six-slot-r2.a7crproject'


def repack(obj):
    raw = json.dumps(obj['payload'], ensure_ascii=False,
                     sort_keys=True, separators=(',', ':')).encode()
    obj['sha256'] = sha256(raw).hexdigest()
    return json.dumps(obj).encode()


def varied_recipe():
    target = neutral_recipe(contract=2)
    target['gamma'][0]['y'][10] += 8
    target['cc1'][0][0] -= 4
    target['matrix'][0][0][0] += 12
    return target


class PrepareTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='sd260-')
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.out = self.root / '输出结果 = 1'

    def cli(self, *args, code=0):
        proc = subprocess.run([sys.executable, '-I', '-B', '-S', '-X', 'utf8',
                               ROOT / 'scripts/prepare_sd_260_r2.py', *args],
                              cwd=self.root, capture_output=True, text=True, encoding='utf-8',
                              timeout=90)
        self.assertEqual(proc.returncode, code, proc.stderr)
        self.assertNotIn('Traceback', proc.stderr)
        return proc.stderr if code else json.loads(proc.stdout)

    def test_reproduce_then_reset_and_recover_without_external_sources(self):
        original = (SAMPLE / BIN).read_bytes()
        result = self.cli('--project', SOURCE, '--output', self.out)
        self.assertTrue(result['checks_passed'])
        self.assertEqual(result['sha256'], sha256(original).hexdigest())
        self.assertEqual((self.out / BIN).read_bytes(), original)
        self.assertEqual(self.cli('--verify', self.out), result)
        record = json.loads((self.out / RECORD).read_bytes())
        self.assertEqual(record, verify(self.out))
        self.assertEqual(record['views'], 24)
        self.assertFalse(any(record[k] for k in ('camera_io', 'native_joint_fit',
                                                'physical_isp_ack', 'install_authorized')))
        self.assertNotIn(str(self.root), (self.out / RECORD).read_text(encoding='utf-8'))
        reset = self.root / 'reset'
        self.assertTrue(prepare(self.out / PROJECT, reset, reset_all=True)['full_reset'])
        self.assertEqual((reset / BIN).read_bytes(), (SAMPLE / 'six-reset-r2.BIN').read_bytes())
        # Only the reset project travels to the next invocation. No source SLOT file needed.
        standalone = self.root / 'detached.a7crproject'
        standalone.write_bytes((reset / PROJECT).read_bytes())
        restored = self.root / 'restored'
        prepare(standalone, restored, full_strength=True)
        self.assertEqual((restored / BIN).read_bytes(), original)
        self.assertEqual(Project.load(restored / PROJECT).slots, Project.load(SOURCE).slots)

    def test_replace_four_stages_preserving_all_labels_and_bases(self):
        before = Project.load(SOURCE).slots
        recipe = varied_recipe()
        table = bytes([36, 256-28]) + bytes(TABLE_BYTES - 2)
        source = self.root / '替换 = 测试.json'
        write_native_file(source, recipe, table, strength=0.75)
        report = self.cli('--project', SOURCE, '--output', self.out,
                          '--slot', f'5={source}', '--strength', '5=25')
        self.assertEqual(report['changed_from_basis_slots'], list(range(1, 7)))
        after = Project.load(self.out / PROJECT).slots
        for i, (old, new) in enumerate(zip(before, after, strict=True)):
            if i != 4:
                self.assertEqual(old, new)
            for k in ('name', 'code', 'icon_origin', *VIEW_KEYS):
                self.assertEqual(old[k], new[k])
        self.assertEqual(after[4]['base_native_recipe'], recipe)
        self.assertEqual(after[4]['base_table'], table)
        saved = read_native_file(self.out / SLOTS / FILES[4])
        self.assertEqual((saved['recipe'], saved['residual_table'], saved['strength']),
                         (recipe, table, 0.25))
        raw = (self.out / BIN).read_bytes()
        doc = NativeBIN.parse(raw)
        reference = neutral_recipe(contract=2)
        reference['gamma'][0]['y'][10] += 2
        reference['cc1'][0][0] -= 1
        reference['matrix'][0][0][0] += 3
        self.assertEqual(doc.native_recipes[4], reference)
        self.assertEqual(doc.legacy.to_slots()[4]['table'],
                         bytes([9, 256-7]) + bytes(TABLE_BYTES - 2))
        changes = compare(review((SAMPLE / BIN).read_bytes()), review(raw))
        self.assertEqual(changes['changed_slots'], [5])
        self.assertEqual(set(changes['slots'][4]['changed']), {'gamma', 'cc1', 'matrix', 'residual'})
        self.assertTrue(all(not row['nonvisual_only'] for row in changes['slots']))
        rebuilt = self.root / 'rebuilt'
        prepare(SOURCE, rebuilt, slots=[f'5={self.out / SLOTS / FILES[4]}'])
        self.assertEqual((rebuilt / BIN).read_bytes(), raw)

    def test_valid_native_delta_without_residual_and_zero_strength_import(self):
        slot = self.root / 'off.json'
        write_native_file(slot, varied_recipe(), bytes(TABLE_BYTES), 0)
        state = prepare(SOURCE, self.out, slots=[f'3={slot}'])
        self.assertEqual(state['active_mask'], 63 ^ 4)
        self.assertEqual(state['rounded_to_zero_slots'], [])
        self.assertEqual(state['slots'][2]['mode'], 'reset')
        restored = prepare(self.out / PROJECT, self.root / 'active', full_strength=True)
        self.assertEqual(restored['native_only_slots'], [3])
        self.assertEqual(restored['empty_authored_slots'], [])
        self.assertTrue(restored['slots'][2]['native_delta_vs_basis'])

    def test_half_percent_six_active_headers_cannot_hide_six_zero_corrections(self):
        baseline = Project.load(SOURCE)
        for i in range(6):
            baseline.set_strength(i, 0.005)
        raw = baseline.to_bin()
        self.assertEqual(inspect_bin(raw)['active_mask'], 63)
        self.assertFalse(inspect_bin(raw)['full_reset'])
        self.assertTrue(all(s['native_recipe'] == neutral_recipe(contract=2)
                            and not any(s['table']) for s in baseline.slots))
        with self.assertRaisesRegex(ValueError, '六槽均无'):
            prepare(SOURCE, self.out, strengths=[f'{i}=0.5' for i in range(1, 7)])
        self.assertFalse(self.out.exists())
        partial = self.cli('--project', SOURCE, '--output', self.out,
                           '--strength', '1=0.5', '--strength', '5=0.50')
        self.assertEqual(partial['empty_authored_slots'], [1, 5])
        self.assertEqual(partial['rounded_to_zero_slots'], [1, 5])
        self.assertTrue(partial['warnings'])
        self.assertEqual(partial['changed_from_basis_slots'], [2, 3, 4, 6])
        restored = self.root / 'restored'
        prepare(self.out / PROJECT, restored, full_strength=True)
        self.assertEqual((restored / BIN).read_bytes(), (SAMPLE / BIN).read_bytes())

    def test_reject_other_projects_and_incomplete_basis(self):
        for version, contract in ((7, 1), (8, 1), (8, 3)):
            with self.subTest(version=version, contract=contract):
                path = self.root / f'v{version}-r{contract}.a7crproject'
                Project(Project.new_neutral().slots, format_version=version,
                        native_contract=contract).save(path)
                with self.assertRaises(ValueError):
                    prepare(path, self.out)
        path = self.root / 'incomplete.a7crproject'
        doc = json.loads(SOURCE.read_bytes())
        fields = doc['payload']['slots'][0]
        fields['base_native_recipe'] = fields['native_recipe'] = None
        path.write_bytes(repack(doc))
        with self.assertRaisesRegex(ValueError, '六槽'):
            prepare(path, self.out)
        del fields['base_table']
        path.write_bytes(repack(doc))
        with self.assertRaises(ValueError):
            prepare(path, self.out)
        with self.assertRaises(ValueError):
            prepare(SAMPLE / BIN, self.out)
        self.assertFalse(self.out.exists())

    def test_reject_bare_wrong_revision_bad_digest_and_incomplete_or_invalid_tables(self):
        path = self.root / 'original.json'
        write_native_file(path, varied_recipe(), bytes(TABLE_BYTES))
        original = json.loads(path.read_bytes())
        bad = [json.dumps(varied_recipe()).encode(),
               json.dumps(dict(original, sha256='0' * 64)).encode(),
               b'{"schema":1,' + path.read_bytes()[1:]]
        for key, replacement in (
                ('native_recipe', neutral_recipe(contract=1)),
                ('native_recipe', neutral_recipe(contract=3)),
                ('native_recipe', None), ('strength', True), ('strength', 1.5),
                ('residual_table_base64', base64.b64encode(bytes(TABLE_BYTES - 1)).decode()),
                ('residual_table_base64', base64.b64encode(bytes([128]) * TABLE_BYTES).decode())):
            obj = copy.deepcopy(original)
            obj['payload'][key] = replacement
            bad.append(repack(obj))
        del original['payload']['residual_table_base64']
        bad.append(repack(original))
        for i, data in enumerate(bad):
            with self.subTest(case=i):
                invalid = self.root / f'invalid-{i}.json'
                invalid.write_bytes(data)
                with self.assertRaises(ValueError):
                    prepare(SOURCE, self.out, slots=[f'5={invalid}'])
                self.assertFalse(self.out.exists())

    def test_reject_ambiguous_flags_and_bad_slot_numbers(self):
        for args in (dict(strengths=['1=0', '1=1']), dict(slots=['6=foo', '6=foo']),
                     dict(strengths=['1=NaN']), dict(strengths=['2=-0.5']),
                     dict(strengths=['0=1']), dict(strengths=['7=0']),
                     dict(strengths=['6=100.1']), dict(strengths=['1=1'], reset_all=True),
                     dict(reset_all=True, full_strength=True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                prepare(SOURCE, self.out, **args)
        self.cli('--verify', self.out, '--strength', '1=1', code=2)
        self.cli('--project', SOURCE, '--output', self.out, '--output', self.out, code=2)
        self.assertFalse(self.out.exists())

    def test_recheck_rejects_substitution_corruption_missing_files_and_extras(self):
        prepare(SOURCE, self.out)
        for target, replacement in ((self.out / BIN, SAMPLE / 'six-reset-r2.BIN'),
                                    (self.out / SLOTS / FILES[0], self.out / SLOTS / FILES[1]),
                                    (self.out / PROJECT, None), (self.out / RECORD, None)):
            with self.subTest(target=target):
                backup = target.read_bytes()
                target.write_bytes(replacement.read_bytes() if replacement else backup[:-10])
                with self.assertRaises((OSError, ValueError)):
                    verify(self.out)
                target.write_bytes(backup)
        moved = self.out / SLOTS / FILES[2]
        moved.rename(self.root / 'held')
        with self.assertRaisesRegex(ValueError, '缺少'):
            verify(self.out)
        (self.root / 'held').rename(moved)
        extra = self.out / 'A7CR6 (1).BIN'
        extra.touch()
        with self.assertRaisesRegex(ValueError, '多出'):
            verify(self.out)

    def test_only_known_regular_metadata_is_reported_outside_verification(self):
        prepare(SOURCE, self.out)
        original = (self.out / RECORD).read_bytes()
        ignored = ['.DS_Store', 'Thumbs.db', 'Slots/desktop.ini']
        for name in ignored:
            (self.out / name).write_bytes(b'outside verification')
        result = self.cli('--verify', self.out)
        self.assertEqual(result['unverified_metadata'], ignored)
        self.assertIn('unverified_metadata', result['warnings'][-1])
        self.assertEqual((self.out / RECORD).read_bytes(), original)
        disguised = self.out / 'desktop.ini.BIN'
        disguised.touch()
        with self.assertRaisesRegex(ValueError, '多出'):
            verify(self.out)
        disguised.rename(self.root / 'extra')
        (self.out / 'desktop.ini').mkdir()
        with self.assertRaisesRegex(ValueError, '普通文件'):
            verify(self.out)

    def test_rejects_existing_directories_remote_paths_and_links(self):
        self.out.mkdir()
        keep = self.out / PROJECT
        keep.write_bytes(b'preserve')
        with self.assertRaises(FileExistsError):
            prepare(SOURCE, self.out)
        self.assertEqual(keep.read_bytes(), b'preserve')
        for bad in ('https://example.invalid/test', r'\\server\share\output'):
            with self.assertRaises(ValueError):
                prepare(SOURCE, bad)
        link = self.root / 'linked'
        try:
            link.symlink_to(self.out, target_is_directory=True)
        except OSError:
            self.skipTest('Symlink creation unavailable on this host')
        with self.assertRaises(ValueError):
            prepare(SOURCE, link / 'new')
        valid = self.root / 'valid'
        prepare(SOURCE, valid)
        (valid / '.DS_Store').symlink_to(valid / BIN)
        with self.assertRaisesRegex(ValueError, '链接'):
            verify(valid)
        (valid / '.DS_Store').rename(self.root / 'ignored-link')
        (valid / BIN).rename(self.root / BIN)
        (valid / BIN).symlink_to(self.root / BIN)
        with self.assertRaisesRegex(ValueError, '链接'):
            verify(valid)


if __name__ == '__main__':
    unittest.main()

"""Public R2 project, Studio RC3 and the shipped review tool. Standard library only."""
import base64
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bin_studio import native
from bin_studio.project import Project, ProjectError
from scripts.check_sd_260 import inspect_bin
from tools.native_recipe.schema import neutral_recipe
from tools.sd_lut import a7cr6, native_bin


SAMPLES = ROOT / 'docs/examples/sd260'
KIT = SAMPLES / 'A7CR-2.60-R2-continuity.zip'
KIT_SHA = 'f3339c1cfb705b4cddc56f505e81eba43d0846db97bc0aef6f2ec17d56858476'
PROJECT, PAIR, EMPTY = 'six-slot-r2.a7crproject', 'A7CR6.BIN', 'six-reset-r2.BIN'
REVIEW = 'R2-review.pyz'
VIEWS = dict(normal='icon_unsel', selected='icon_sel', compact='icon_compact',
             portrait='icon_portrait')
STAGES = ('gamma', 'cc1', 'matrix', 'basis')


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Pairing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory(prefix='r2-')
        cls.addClassCleanup(scratch.cleanup)
        cls.work = Path(scratch.name) / '六槽 R2'
        cls.work.mkdir()
        if sha(KIT.read_bytes()) != KIT_SHA:
            raise ValueError('Unexpected continuity ZIP')
        with ZipFile(KIT) as archive:
            for name in (PROJECT, PAIR, EMPTY, REVIEW):
                data = archive.read(f'{KIT.stem}/{name}')
                if name != REVIEW and data != (SAMPLES / name).read_bytes():
                    raise ValueError(f'ZIP and checkout differ for {name}')
                (cls.work / name).write_bytes(data)
        cls.original = (cls.work / PAIR).read_bytes()
        cls.reset = (cls.work / EMPTY).read_bytes()
        cls.project = cls.work / PROJECT

    def review(self, path, rule='valid', *, status=0, reference=PAIR):
        command = [sys.executable, '-I', '-B', '-S', '-X', 'utf8', REVIEW,
                   'check', str(path), '--json', '--expect', rule, '--compare', reference]
        p = subprocess.run(command, cwd=self.work, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, status, (p.stderr[:256], p.stdout[:256]))
        self.assertEqual(p.stderr, b'')
        report = json.loads(p.stdout)
        self.assertIs(report['ok'], status == 0)
        for key in ('camera_io', 'installable', 'physical_isp_ack'):
            self.assertIs(report[key], False)
        self.assertEqual(report['hardware_acceptance'], 'pending')
        return report

    def test_all_64_slot_masks_against_the_project_and_zip(self):
        # Derive the expected identities directly from the distributed project,
        # not the BIN decoder or the checker being tested.
        source = json.loads(self.project.read_bytes())['payload']['slots']
        recipe = json.loads((SAMPLES.parent / 'recipe-v8-r2.json').read_bytes())
        stages = {k: sha(json.dumps(recipe[k], sort_keys=True, separators=(',', ':')).encode())
                  for k in STAGES}
        self.assertEqual([s['code'] for s in source], ['X1D', '5207', 'TEL', 'M9', 'NC', 'RN'])
        grids = [base64.b64decode(s['base_table'], validate=True) for s in source]
        self.assertEqual(len(set(grids)), 6)
        self.assertTrue(all(any(g) and len(g) == 1215 for g in grids))
        images = [{view: sha(base64.b64decode(s[key], validate=True))
                   for view, key in VIEWS.items()} for s in source]
        for s in source:
            self.assertEqual(s['base_native_recipe'], recipe)
            self.assertEqual(s['native_recipe'], recipe)
        project = Project.load(self.project)
        previous, seen = 63, set()
        # Gray code changes exactly one authoring control between exports.
        for step in range(64):
            mask = 63 ^ step ^ (step >> 1)
            with self.subTest(mask=mask):
                if step:
                    diff = mask ^ previous
                    self.assertEqual(diff.bit_count(), 1)
                    project.set_strength(diff.bit_length() - 1, int(bool(mask & diff)))
                previous = mask
                path = self.work / f'组合 {mask:02d}.BIN'
                export = project.export_bin(path)
                data = path.read_bytes()
                self.assertEqual(len(data), 191452)
                self.assertEqual(struct.unpack_from('<II', data, 48), (2, mask))
                self.assertEqual(export['sha256'], sha(data))
                self.assertEqual(export['native_contract'], 2)
                report = self.review(path, {0: 'empty', 63: 'pair'}.get(mask, 'valid'))
                info = report['bin']
                self.assertEqual(info['sha256'], export['sha256'])
                self.assertEqual(info['active_mask'], mask)
                self.assertEqual(info['views'], 24)
                self.assertIs(info['full_reset'], mask == 0)
                self.assertIs(info['all_native'], mask == 63)
                self.assertIs(info['displayed_text_verified'], False)
                self.assertIs(info['authored_parameter21'], False)
                self.assertEqual(report['changes']['reference'], sha(self.original))
                self.assertEqual(report['changes']['candidate'], sha(data))
                inactive = [i+1 for i in range(6) if not mask & (1 << i)]
                self.assertEqual(report['changes']['changed_slots'], inactive)
                current = inspect_bin(data)
                self.assertEqual(current['native_recipe_slots'], [n for n in range(1, 7) if n not in inactive])
                for i, (row, changes, original) in enumerate(zip(
                        info['slots'], report['changes']['slots'], source, strict=True)):
                    active = bool(mask & (1 << i))
                    self.assertEqual((row['slot'], row['code'], row['name']),
                                     (i+1, original['code'], original['name']))
                    self.assertEqual(row['mode'], 'native+residual' if active else 'reset')
                    self.assertEqual(row['raster_sha256'], images[i])
                    self.assertEqual(row['content']['residual'], sha(grids[i] if active else bytes(1215)))
                    for key in STAGES:
                        self.assertEqual(row['content'][key], stages[key] if active else None)
                    self.assertEqual(changes['changed'], [] if active else ['mode', 'residual', *STAGES])
                if mask in (63, 0):
                    self.assertEqual(data, self.original if mask else self.reset)
                seen.add(mask)
        self.assertEqual(seen, set(range(64)))

    def test_zero_project_retains_authored_values_but_reset_bin_does_not(self):
        project = Project.load(self.project)
        for i in range(6):
            project.set_strength(i, 0)
        saved = self.work / '归零 工程.a7crproject'
        project.save(saved)
        retained = Project.load(saved)
        flattened = Project.from_bin(self.work / EMPTY)
        for item in (retained, flattened):
            self.assertEqual(item.to_bin(), self.reset)
            for i in range(6):
                item.set_strength(i, 1)
        self.assertEqual(retained.to_bin(), self.original)
        self.assertEqual(flattened.to_bin(), self.reset)
        self.assertEqual(self.project.read_bytes(), (SAMPLES / PROJECT).read_bytes())

    def test_positive_strength_can_round_all_six_grids_to_zero(self):
        project = Project.load(self.project)
        # 0.5% of a signed seven-bit coefficient has magnitude at most 0.32.
        # The example's native part is the same neutral R2 template in every slot.
        self.assertEqual(json.loads((SAMPLES.parent / 'recipe-v8-r2.json').read_bytes()),
                         neutral_recipe(contract=2))
        for i in range(6):
            project.set_strength(i, 0.005)
        saved, binary = self.work / '半个百分点.a7crproject', self.work / '半个百分点.BIN'
        project.save(saved)
        reopened = Project.load(saved)
        reopened.export_bin(binary)
        result = self.review(binary, 'pair', status=1)
        self.assertEqual(result['bin']['active_mask'], 63)
        self.assertFalse(result['bin']['full_reset'])
        for row, change in zip(result['bin']['slots'], result['changes']['slots'], strict=True):
            self.assertEqual(row['mode'], 'native-only')
            self.assertEqual(row['content']['residual'], sha(bytes(1215)))
            self.assertEqual(change['changed'], ['mode', 'residual'])
        # Increasing strength must use the retained base, not the rounded output.
        for i in range(6):
            reopened.set_strength(i, 0.01)
        larger = self.work / '一个百分点.BIN'
        reopened.export_bin(larger)
        self.assertEqual(self.review(larger, 'pair')['bin']['active_mask'], 63)
        with self.assertRaises(FileExistsError):
            reopened.export_bin(binary)
        self.assertEqual(sha(binary.read_bytes()), result['bin']['sha256'])

    def test_stale_or_inconsistent_projects_do_not_replace_the_sample(self):
        raw = self.project.read_bytes()
        file = self.work / '错误工程.a7crproject'
        for variant in ('stale-strength', 'wrong-schema', 'truncated'):
            with self.subTest(variant=variant):
                doc = json.loads(raw)
                if variant == 'stale-strength':
                    doc['payload']['slots'][0]['strength'] = 0.5
                if variant == 'wrong-schema':
                    doc['schema'] = 'a7cr-bin-studio-project/4'
                damaged = raw[:-2] if variant == 'truncated' else json.dumps(doc).encode()
                file.write_bytes(damaged)
                with self.assertRaises(ProjectError):
                    Project.load(file)
                self.assertEqual(file.read_bytes(), damaged)
        project = Project.load(self.project)
        for i in range(6):
            project.set_strength(i, 0)
        for contract in (1, 3):
            with self.subTest(contract=contract), self.assertRaises(ValueError):
                project.apply_native_recipe(4, neutral_recipe(contract=contract), strength=0)
        self.assertEqual(project.to_bin(), self.reset)
        for i in range(6):
            project.set_strength(i, 1)
        self.assertEqual(project.to_bin(), self.original)
        self.assertEqual(self.project.read_bytes(), raw)

    def test_wrong_residuals_still_meet_pair_shape_but_fail_identity(self):
        slots = Project.load(self.project).slots
        for key in ('base_table', 'table'):
            slots[0][key], slots[5][key] = slots[5][key], slots[0][key]
        path = self.work / '残差互换.BIN'
        Project(slots, format_version=8, native_contract=2).export_bin(path)
        report = self.review(path, 'pair')
        self.assertNotEqual(report['bin']['sha256'], sha(self.original))
        self.assertEqual(report['changes']['changed_slots'], [1, 6])
        self.assertEqual([row['changed'] for row in report['changes']['slots']],
                         [['residual'], [], [], [], [], ['residual']])

    def test_clear_native_and_bare_recipe_are_not_complete_pair_or_reset(self):
        project = Project.load(self.project)
        for i in range(6):
            project.clear_native_recipe(i)
        path = self.work / '仅残差.BIN'
        project.export_bin(path)
        for goal in ('empty', 'pair', 'native'):
            info = self.review(path, goal, status=1)['bin']
            self.assertEqual(info['active_mask'], 0)
            self.assertEqual([s['mode'] for s in info['slots']], ['residual-only']*6)
        recipe = native.read_native_file(SAMPLES.parent / 'recipe-v8-r2.json')
        for i in range(6):
            project.apply_native_recipe(i, **recipe)
        path = self.work / '仅原生.BIN'
        project.export_bin(path)
        self.assertEqual(self.review(path, 'native')['bin']['active_mask'], 63)
        for goal in ('pair', 'empty'):
            rows = self.review(path, goal, status=1)['bin']['slots']
            self.assertEqual([s['mode'] for s in rows], ['native-only']*6)

    def test_observe_rc3_slot_reimport_redraws_every_view(self):
        project = Project.load(self.project)
        for i, slot in enumerate(project.slots):
            file = self.work / f'原槽 {i+1}.json'
            native.write_native_file(file, slot['base_native_recipe'], slot['base_table'], slot['strength'])
            project.apply_native_recipe(i, **native.read_native_file(file))
        path = self.work / '原槽导回.BIN'
        project.export_bin(path)
        rows = self.review(path, 'pair')['changes']['slots']
        self.assertEqual([row['changed'] for row in rows], [list(VIEWS)]*6)
        self.assertTrue(all(not row['nonvisual_only'] for row in rows))

    def test_reject_incompatible_candidates_and_references(self):
        v7 = native_bin.NativeBIN.parse(self.original).legacy
        cases = {
            'v6': a7cr6.build(v7.to_slots(), format_version=6),
            'v7': v7.raw,
            'r1-pair': native_bin.build(v7.raw, [neutral_recipe(contract=1)]*6, native_contract=1),
            'r1-empty': Project.new_neutral().to_bin(8),
            'r3-pair': native_bin.enable_profile21(self.original)[0],
            'r3-empty': native_bin.enable_profile21(self.reset)[0],
            'project': self.project.read_bytes(),
            'incomplete': self.original[:-1],
            'extra': self.reset + b'\0',
        }
        for i, region in ((52, 'mask'), (192, 'residual'), (190000, 'recipe')):
            damaged = bytearray(self.original)
            damaged[i] ^= 1
            cases[region] = bytes(damaged)
        for key, data in cases.items():
            with self.subTest(key=key):
                path = self.work / f'{key}.BIN'
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    inspect_bin(data)
                for report in (self.review(path, status=1),
                               self.review(PAIR, 'pair', status=1, reference=path.name)):
                    self.assertIn('error', report)
                    self.assertNotIn('bin', report)
                    self.assertNotIn('changes', report)
                self.assertEqual(path.read_bytes(), data)
        with self.assertRaises(ProjectError):
            Project.load(self.work / PAIR)
        self.assertEqual((self.work / PAIR).read_bytes(), self.original)


if __name__ == '__main__':
    unittest.main()

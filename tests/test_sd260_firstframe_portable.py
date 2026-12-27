"""Run the ZIP payload from isolated temporary copies. No checkout imports."""
import argparse
from base64 import b64decode
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

NAME = 'A7CR-2.60-R2-firstframe'
KIT = Path(__file__).resolve().parents[1] / 'docs/examples/sd260' / (NAME + '.zip')
PROJECT = 'input/six-slot-r2.a7crproject'
BIN = 'A7CR6.BIN'
PREP = 'prepare-r2.pyz'
REVIEW = 'R2-review.pyz'
ORIGINAL = 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3'
TRANSFER = '2e61d877841510a21856e12ad9cb864beee3f2bfeda1133e52fdc3e128d2600c'
RESET = '30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e'
PINS = {
    PREP: '81eee12a4cfe0a8be5171babd087117a756ca6dc74bd2721165369797bb1ef6d',
    REVIEW: 'e6b44f61145b72a4cb6d51d9a1fca27f1de7a8a6321290e5a3adcf7b96a422bd',
    PROJECT: '78867557a8b62797f0bb206bef1c254072d4e722bcf29c4e2f177cc413a3ec8a',
    'input/A7CR6.BIN': ORIGINAL,
    'input/six-reset-r2.BIN': RESET,
}
MEMBERS = {*PINS, 'SHA256SUMS.txt', 'Start-R2.html', 'A7CR-2.60-check.html',
           'prepare.zh-CN.md', 'evidence.html', 'README.md'}
FLAGS = ['-I', '-B', '-S', '-X', 'utf8']
ALL = (1, 2, 3, 4, 5, 6)
SWITCHED = (1, 2, 3, 4, 3, 6)
FULL = (100,)*6
ZERO = (0,)*6


def digest(raw):
    return sha256(raw).hexdigest()


def unpack(kit, root):
    with ZipFile(kit) as z:
        if sorted(z.namelist()) != sorted(f'{NAME}/{n}' for n in MEMBERS):
            raise ValueError('Missing, duplicate or unexpected ZIP member')
        if any(row.file_size > 2**20 for row in z.infolist()):
            raise ValueError('Unexpected ZIP member size')
        members = {name: z.read(f'{NAME}/{name}') for name in MEMBERS}
    listing = ''.join(f'{digest(members[name])}  {name}\n'
                      for name in sorted(MEMBERS - {'SHA256SUMS.txt'}))
    if members['SHA256SUMS.txt'] != listing.encode('ascii'):
        raise ValueError('ZIP digest list differs')
    for name, expected in PINS.items():
        if digest(members[name]) != expected:
            raise ValueError('Unexpected kit member ' + name)
    for name, raw in members.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


def snapshot(folder):
    return {p.relative_to(folder).as_posix(): digest(p.read_bytes())
            for p in folder.rglob('*') if p.is_file()}


def quantized(grid, percent):
    # Independent projection of signed seven-bit residuals, including ties to even.
    scale = Fraction(str(percent)) / 100
    return struct.pack('<1215b', *(round(value * scale) for value in struct.unpack('<1215b', grid)))


class Portable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = TemporaryDirectory(prefix='R2 kit ')
        cls.addClassCleanup(scratch.cleanup)
        cls.folder = Path(scratch.name)
        cls.package = cls.folder / 'original'
        unpack(KIT, cls.package)
        cls.seed = (cls.package / 'input' / BIN).read_bytes()
        cls.sources = json.loads((cls.package / PROJECT).read_bytes())['payload']['slots']

    def setUp(self):
        temp = TemporaryDirectory(dir=self.folder, prefix='六槽 = ')
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        shutil.copytree(self.package, self.work, dirs_exist_ok=True)
        self.before = snapshot(self.work)

    def tearDown(self):
        for name, expected in self.before.items():
            self.assertEqual(digest((self.work / name).read_bytes()), expected, name)

    def call(self, *args, tool=PREP, code=0, cwd=None):
        p = subprocess.run([sys.executable, *FLAGS, tool, *args], cwd=cwd or self.work,
                           timeout=90, capture_output=True)
        self.assertEqual(p.returncode, code, (args, p.stdout[:160], p.stderr[:240]))
        if code:
            self.assertNotIn(b'Traceback', p.stderr)
            self.assertTrue(p.stderr)
            self.assertEqual(p.stdout, b'')
            return
        self.assertEqual(p.stderr, b'')
        output = json.loads(p.stdout)
        self.assertIs(output['camera_io'], False)
        if tool == REVIEW:
            self.assertIs(output['ok'], True)
            self.assertIs(output['physical_isp_ack'], False)
            self.assertIs(output['installable'], False)
        else:
            self.assertIs(output['checks_passed'], True)
            self.assertIs(output['install_authorized'], False)
            self.assertEqual((output['target'], output['format_version'], output['native_contract'],
                              output['views']), ('2.60', 8, 2, 24))
        return output

    def prepare(self, name, *options, project=PROJECT):
        report = self.call('--project', project, *options, '--output', name)
        folder = self.work / name
        before = snapshot(folder)
        self.assertEqual(report, self.call('--verify', name))
        self.assertEqual(before, snapshot(folder))
        self.assertEqual(digest((folder/BIN).read_bytes()), report['sha256'])
        return report

    def check_projection(self, folder, sources, strengths):
        # No application parser. Read published R2 offsets directly, then check
        # the detached project, native slot envelopes and all 24 raw images.
        raw = (folder / BIN).read_bytes()
        report = json.loads((folder / 'verification.json').read_bytes())
        project = json.loads((folder / 'Project.a7crproject').read_bytes())['payload']
        self.assertEqual(len(raw), 191452)
        self.assertEqual(struct.unpack_from('<8s4I', raw), (b'A7CR6\0\0\0', 8, 6, 1215, len(raw)))
        mask = sum(1 << i for i, level in enumerate(strengths) if level)
        self.assertEqual(struct.unpack_from('<7I', raw, 28), (128, 128, 136026, 136156, 55296, 2, mask))
        self.assertEqual(raw[192+1215*6:136154], self.seed[192+1215*6:136154])
        self.assertEqual(report['active_mask'], mask)
        self.assertIs(report['full_reset'], mask == 0)
        self.assertEqual(len(project['slots']), 6)
        for i, (n, percent) in enumerate(zip(sources, strengths, strict=True)):
            source, dest = self.sources[n-1], self.sources[i]
            base = b64decode(source['base_table'], validate=True)
            grid = quantized(base, percent)
            slot = project['slots'][i]
            file = folder / 'Slots' / f'slot-{i+1:02d}.json'
            saved = json.loads(file.read_bytes())['payload']
            strength = float(Fraction(str(percent)) / 100)
            self.assertEqual(saved['strength'], strength)
            self.assertEqual(slot['strength'], strength)
            self.assertEqual(saved['native_recipe'], source['base_native_recipe'])
            self.assertEqual(slot['base_native_recipe'], source['base_native_recipe'])
            self.assertEqual(saved['residual_table_base64'], source['base_table'])
            self.assertEqual(slot['base_table'], source['base_table'])
            self.assertEqual(b64decode(slot['table'], validate=True), grid)
            self.assertEqual(raw[192+i*1215:192+(i+1)*1215], grid)
            # All six included recipes are neutral; native coefficients are
            # identical at any positive strength, but zero clears the record.
            offset, src = 136156+i*9216, 136156+(n-1)*9216
            self.assertEqual(raw[offset:offset+9216],
                             self.seed[src:src+9216] if percent else bytes(9216))
            for field in ('name', 'code', 'icon_unsel', 'icon_sel', 'icon_compact', 'icon_portrait'):
                self.assertEqual(slot[field], dest[field])
            self.assertEqual(report['slot_files'][file.name], digest(file.read_bytes()))

    def test_documented_sequence_with_independent_projection(self):
        guide = (self.work / 'prepare.zh-CN.md').read_text(encoding='utf-8')
        home = (self.work / 'Start-R2.html').read_text(encoding='utf-8')
        for file in ('prepare.zh-CN.md', 'A7CR-2.60-check.html', 'evidence.html'):
            self.assertIn(f'href="{file}"', home)
        cases = [
            ('set-01', PROJECT, [], ORIGINAL, ALL, FULL, []),
            ('set-02', 'set-01/Project.a7crproject', ['--slot', '5=set-01/Slots/slot-03.json',
             '--strength', '5=75'], TRANSFER, SWITCHED, (100, 100, 100, 100, 75, 100), [5]),
            ('set-reset', 'set-01/Project.a7crproject', ['--reset-all'], RESET, ALL, ZERO, list(ALL)),
            ('set-restored', 'set-reset/Project.a7crproject', ['--full-strength'], ORIGINAL, ALL, FULL, []),
        ]
        for name, project, args, expected, sources, strengths, diff in cases:
            with self.subTest(name=name):
                self.assertIn(expected, guide)
                report = self.prepare(name, *args, project=project)
                self.assertEqual(report['sha256'], expected)
                self.check_projection(self.work / name, sources, strengths)
                old = self.call('check', name+'/'+BIN, '--expect', 'empty' if expected == RESET else 'pair',
                                '--compare', 'input/'+BIN, '--json', tool=REVIEW)
                self.assertEqual(old['changes']['changed_slots'], diff)
                if name == 'set-02':
                    self.assertEqual(old['changes']['slots'][4]['changed'], ['residual'])
                    self.assertEqual(old['bin']['slots'][4]['code'], 'NC')

    def test_all_slots_remapped_with_mixed_precision(self):
        self.prepare('set-01')
        sources = (6, 5, 4, 3, 2, 1)
        levels = ('0.793651', '0.78125', '62.5', 0, '99.999999', 100)
        args = []
        for i, (source, level) in enumerate(zip(sources, levels, strict=True), 1):
            args += ['--slot', f'{i}=set-01/Slots/slot-{source:02d}.json', '--strength', f'{i}={level}']
        report = self.prepare('mixed', *args, project='set-01/Project.a7crproject')
        self.assertEqual(report['rounded_to_zero_slots'], [2])
        self.assertEqual(report['active_mask'], 55)
        self.check_projection(self.work/'mixed', sources, levels)

    def test_equal_empty_bins_cannot_exchange_hidden_bases(self):
        self.prepare('one')
        self.prepare('two', '--slot', '5=one/Slots/slot-03.json', '--strength', '5=75')
        for source in ('one', 'two'):
            report = self.prepare(source+'-zero', '--reset-all', project=source+'/Project.a7crproject')
            self.assertEqual(report['sha256'], RESET)
        first = self.work/'one-zero'
        second = self.work/'two-zero'
        self.assertEqual((first/BIN).read_bytes(), (second/BIN).read_bytes())
        for path in ('Slots/slot-05.json', 'Project.a7crproject', 'verification.json'):
            with self.subTest(file=path):
                target = self.work / path.split('/')[-1].split('.')[0]
                shutil.copytree(second, target)
                self.assertNotEqual((target/path).read_bytes(), (first/path).read_bytes())
                (target/path).write_bytes((first/path).read_bytes())
                before = snapshot(target)
                self.call('--verify', target.name, code=1)
                self.assertEqual(before, snapshot(target))
        # A clean folder has only the preparer and the detached project.
        detached = self.work/'detached'
        detached.mkdir()
        shutil.copyfile(self.work/PREP, detached/PREP)
        shutil.copyfile(second/'Project.a7crproject', detached/'source.a7crproject')
        for name, args, levels in [('only5', ['--strength', '5=75'], (0, 0, 0, 0, 75, 0)),
                                   ('all', ['--full-strength'], FULL)]:
            self.call('--project', 'source.a7crproject', *args, '--output', name, cwd=detached)
            self.call('--verify', name, cwd=detached)
            self.check_projection(detached/name, SWITCHED, levels)

    def test_metadata_and_rejected_operations_are_read_only(self):
        self.prepare('baseline')
        root = self.work/'baseline'
        metadata = ['.DS_Store', 'Thumbs.db', 'desktop.ini']
        metadata += ['Slots/'+name for name in metadata]
        for name in metadata:
            (root/name).write_bytes(b'offline control')
        before = snapshot(root)
        self.assertEqual(self.call('--verify', 'baseline')['unverified_metadata'], metadata)
        self.call('--project', PROJECT, '--output', 'baseline', code=1)
        self.call('--verify', 'baseline', '--reset-all', code=2)
        self.assertEqual(before, snapshot(root))
        for options in [['--reset-all', '--strength', '1=0'], ['--strength', '1=0.0000001'],
                        ['--slot', '3=baseline/Slots/slot-02.json', '--slot', '3=baseline/Slots/slot-01.json'],
                        ['--strength', '3=0', '--strength', '3=100'],
                        [token for n in ALL for token in ('--strength', f'{n}=0.5')]]:
            with self.subTest(options=options):
                self.call('--project', PROJECT, *options, '--output', 'invalid', code=1)
                self.assertFalse((self.work/'invalid').exists())
        (root/'extra.BIN').write_bytes(self.seed)
        before = snapshot(root)
        self.call('--verify', 'baseline', code=1)
        self.assertEqual(before, snapshot(root))

    def test_wrong_kit_rejected_before_any_member_is_copied(self):
        # These three synthetic ZIPs never reach the subprocess runner. A
        # self-consistent inventory alone does not identify the reviewed tools.
        for change in ('missing-guide', 'stale-inventory', 'swapped-tools'):
            with self.subTest(change=change):
                files = {name: (self.work/name).read_bytes() for name in MEMBERS}
                if change == 'missing-guide':
                    del files['prepare.zh-CN.md']
                elif change == 'stale-inventory':
                    files['README.md'] += b'\n'
                else:
                    files[PREP], files[REVIEW] = files[REVIEW], files[PREP]
                    files['SHA256SUMS.txt'] = ''.join(
                        f'{digest(files[n])}  {n}\n' for n in sorted(MEMBERS-{'SHA256SUMS.txt'})
                    ).encode('ascii')
                sample = self.work/(change+'.zip')
                with ZipFile(sample, 'w') as z:
                    for name, data in files.items():
                        z.writestr(NAME+'/'+name, data)
                target = self.work/change
                with self.assertRaises(ValueError):
                    unpack(sample, target)
                self.assertFalse(target.exists())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument('--kit', type=Path, default=KIT)
    options, remaining = parser.parse_known_args()
    KIT = options.kit.resolve()
    unittest.main(argv=[sys.argv[0], *remaining])

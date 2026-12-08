"""Exercise the actual Swift Terminal-script generator with fake sudo/engine.

This is a shell-protocol simulation. It never launches real sudo, Terminal,
camera code or a device worker; real GUI/engine checks are separate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(directory):
    return {p.relative_to(directory).as_posix(): {'sha256': sha(p.read_bytes()),
                'mode': stat.S_IMODE(p.stat().st_mode), 'owner': p.stat().st_uid}
            for p in directory.rglob('*') if p.is_file()}


def verify(output):
    if sys.platform != 'darwin':
        raise RuntimeError('The Swift/zsh protocol check requires macOS.')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {'schema': 'a7cr-studio/macos-terminal-protocol/2', 'ok': False,
        'camera_io': False, 'real_sudo_executed': False, 'real_terminal_executed': False,
        'checks': []}
    try:
        source = (ROOT / 'ui/App.swift').read_text(encoding='utf-8')
        report['source_sha256'] = sha(source.encode())
        quote_start = source.index('private func shellQuote(')
        quote_end = source.index('\n}\n', quote_start) + 2
        quote_function = source[quote_start:quote_end]
        start = source.index('            let commandLine =', source.index('private func runTerminal('))
        end = source.index('            let launcher =', start)
        generator = source[start:end]
        report['generator_sha256'] = sha(generator.encode())
        fixture = '''import Foundation
''' + quote_function + '''
struct Job { let directory: URL }
func displayName(_ command: String) -> String { command }
let command = "pin"
let root = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let job = Job(directory: root.appendingPathComponent("job space quote' dollar$ backtick` 中文", isDirectory: true))
let engine = root.appendingPathComponent("mock engine ' ; $ nope ` 中文")
let argv = ["pin", "--file", "firmware ' quote $dollar `tick` and\\nnewline.DAT", "--authorize", "A7CR_INTERNAL_SERVICE", "--workdir", job.directory.path, "--expected-serial-sha", String(repeating: "a", count: 64)]
''' + generator + '''
try FileManager.default.createDirectory(at: job.directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
try Data(script.utf8).write(to: root.appendingPathComponent("production-launch.command"))
try JSONSerialization.data(withJSONObject: argv).write(to: root.appendingPathComponent("expected-argv.json"))
try JSONSerialization.data(withJSONObject: ["job":job.directory.path, "engine":engine.path]).write(to: root.appendingPathComponent("fixture-paths.json"))
'''
        (output / 'generator-fixture.swift').write_text(fixture, encoding='utf-8')
        with tempfile.TemporaryDirectory(prefix='a7cr-terminal-protocol-') as temporary:
            scratch = Path(temporary)
            binary = scratch / 'generator'
            compiled = subprocess.run(['/usr/bin/xcrun', 'swiftc', str(output / 'generator-fixture.swift'), '-o', str(binary)], capture_output=True, timeout=180)
            (output / 'compile.stdout').write_bytes(compiled.stdout)
            (output / 'compile.stderr').write_bytes(compiled.stderr)
            if compiled.returncode:
                raise RuntimeError('Swift production-generator fixture failed to compile.')
            fake_sudo = scratch / 'fake-sudo'
            fake_caffeinate = scratch / 'fake-caffeinate'
            fake_sudo.write_text('#!' + sys.executable + '''
import os, subprocess, sys
if sys.argv[1:] == ['-v']:
    raise SystemExit(int(os.environ['A7CR_MOCK_AUTH']))
if len(sys.argv)>2 and sys.argv[1]=='-n':
    raise SystemExit(subprocess.call(sys.argv[2:]))
raise SystemExit(98)
''', encoding='utf-8')
            fake_caffeinate.write_text('#!' + sys.executable + '''
import subprocess, sys
assert sys.argv[1]=='-i'
raise SystemExit(subprocess.call(sys.argv[2:]))
''', encoding='utf-8')
            fake_sudo.chmod(0o700)
            fake_caffeinate.chmod(0o700)
            for name, engine_exit, auth_exit in [('success', 0, 0), ('engine-failure', 7, 0), ('authorization-cancel', 0, 1)]:
                root = scratch / name
                root.mkdir(mode=0o700)
                subprocess.run([str(binary), str(root)], check=True, capture_output=True, timeout=30)
                paths = json.loads((root / 'fixture-paths.json').read_text())
                job, engine = Path(paths['job']), Path(paths['engine'])
                old = root / 'old completed task'
                old.mkdir(mode=0o700)
                (old / 'backup.bin').write_bytes(b'SYNTHETIC OLD BACKUP - NO CAMERA DATA')
                (old / 'engine.log').write_text('Previous task evidence.\n')
                old_before = snapshot(old)
                capture = root / 'captured-argv.json'
                engine.write_text('#!' + sys.executable + '''
import json, os, pathlib, sys
pathlib.Path(os.environ['A7CR_MOCK_CAPTURE']).write_text(json.dumps(sys.argv[1:]))
print(json.dumps({'ok': int(os.environ['A7CR_MOCK_EXIT']) == 0, 'camera_io': False}))
raise SystemExit(int(os.environ['A7CR_MOCK_EXIT']))
''', encoding='utf-8')
                engine.chmod(0o700)
                original = (root / 'production-launch.command').read_text()
                if original.count("'/usr/bin/sudo'") != 1 or original.count('/usr/bin/sudo -v') != 1 or original.count("'/usr/bin/caffeinate'") != 1:
                    raise ValueError('Production privilege command shape changed; inspect the simulator before executing.')
                simulated = original.replace("'/usr/bin/sudo'", shlex.quote(str(fake_sudo)))
                simulated = simulated.replace('/usr/bin/sudo -v', shlex.quote(str(fake_sudo)) + ' -v')
                simulated = simulated.replace("'/usr/bin/caffeinate'", shlex.quote(str(fake_caffeinate)))
                if '/usr/bin/sudo' in simulated or '/usr/bin/caffeinate' in simulated:
                    raise ValueError('Real privilege command remains in simulated launcher.')
                launcher = root / 'simulated-launch.command'
                launcher.write_text(simulated, encoding='utf-8')
                expected = auth_exit or engine_exit
                env = dict(os.environ, A7CR_MOCK_AUTH=str(auth_exit), A7CR_MOCK_EXIT=str(engine_exit), A7CR_MOCK_CAPTURE=str(capture))
                result = subprocess.run(['/bin/zsh', str(launcher)], env=env, capture_output=True, timeout=30)
                case_output = output / name
                case_output.mkdir()
                (case_output / 'stdout').write_bytes(result.stdout)
                (case_output / 'stderr').write_bytes(result.stderr)
                actual = int((job / 'exit-code.txt').read_text().strip())
                if result.returncode != expected or actual != expected:
                    raise AssertionError(name + ': launcher/receipt exit code mismatch')
                report['checks'].append({'name': name + '-exit-and-receipt', 'passed': True, 'exit_code': actual})
                receipt = json.loads((job / 'result.json').read_text())
                if receipt['ok'] is not (expected == 0):
                    raise AssertionError(name + ': result JSON disagrees with exit code')
                if auth_exit:
                    if capture.exists():
                        raise AssertionError('Engine ran after simulated authorization failure.')
                elif json.loads(capture.read_text()) != json.loads((root / 'expected-argv.json').read_text()):
                    raise AssertionError(name + ': shell argument round trip differs')
                report['checks'].append({'name': name + ('-no-engine-after-cancel' if auth_exit else '-argv-roundtrip'), 'passed': True})
                before = snapshot(job)
                replay = subprocess.run(['/bin/zsh', str(launcher)], env=env, capture_output=True, timeout=30)
                if replay.returncode != 64 or snapshot(job) != before:
                    raise AssertionError(name + ': task replay modified original receipts')
                report['checks'].append({'name': name + '-replay-rejected-without-mutation', 'passed': True})
                if any(row['mode'] != 0o600 or row['owner'] != os.getuid() for row in before.values()):
                    raise AssertionError(name + ': private user-owned receipt permissions differ')
                if stat.S_IMODE(job.stat().st_mode) != 0o700 or job.stat().st_uid != os.getuid():
                    raise AssertionError(name + ': private job directory ownership differs')
                report['checks'].append({'name': name + '-private-user-owned-receipts', 'passed': True})
                new_job = root / 'next ordinary task'
                new_job.mkdir(mode=0o700)
                (new_job / 'request.json').write_text('{}\n')
                if snapshot(old) != old_before:
                    raise AssertionError(name + ': previous task evidence changed')
                report['checks'].append({'name': name + '-old-evidence-preserved-and-next-job-writable', 'passed': True})
        report['ok'] = len(report['checks']) == 15 and all(row['passed'] for row in report['checks'])
    except Exception as error:
        report['error'] = str(error)
        raise
    finally:
        (output / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.output), ensure_ascii=False))

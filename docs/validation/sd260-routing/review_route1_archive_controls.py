"""Standard-library-only route-one archive verification and mutation controls."""
import argparse
import copy
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(path):
    raw = path.read_bytes()
    return ET.fromstring(gzip.decompress(raw) if path.suffix == '.gz' else raw)


def cli(python, checker, snapshot, paths=None):
    # -I ignores PYTHONUTF8. Select the same pipe encoding at both ends,
    # including tracebacks that contain a non-ASCII checkout path.
    args = [python, '-I', '-B', '-S', '-X', 'utf8', str(checker)]
    if paths:
        args += ['--junit', *map(str, paths)]
    done = subprocess.run(args, cwd=snapshot, env={**os.environ,
        'PYTHONDONTWRITEBYTECODE': '1'}, capture_output=True, encoding='utf-8')
    return dict(returncode=done.returncode, stdout=done.stdout, stderr=done.stderr)


def mutate(root, name):
    group = root.find('testsuite')
    case = group.find('testcase')
    if name == 'duplicate-testcase':
        group.append(copy.deepcopy(case))
        group.set('tests', str(int(group.get('tests')) + 1))
    elif name == 'missing-testcase':
        group.remove(case)
        group.set('tests', str(int(group.get('tests')) - 1))
    elif name in ('case-failure', 'case-error', 'case-skipped'):
        ET.SubElement(case, name.removeprefix('case-'), {'message': 'independent archive negative control'})
    elif name == 'suite-failure-count':
        group.set('failures', '1')
    elif name == 'test-count-mismatch':
        group.set('tests', str(int(group.get('tests')) + 1))
    elif name == 'duplicate-case-property':
        props = case.find('properties')
        props.append(copy.deepcopy(props.find('property')))
    elif name == 'duplicate-suite-property':
        props = group.find('properties')
        props.append(copy.deepcopy(props.find('property')))
    elif name == 'changed-suite-cp-sha':
        prop = next(p for p in group.findall('properties/property')
                    if p.get('name') == 'route1_source_cp_sha256')
        prop.set('value', '0' * 64)
    elif name == 'changed-case-evidence':
        prop = case.find('properties/property')
        data = json.loads(prop.get('value'))
        data['hardware_completion'] = True
        prop.set('value', json.dumps(data, sort_keys=True))
    elif name == 'renamed-testcase':
        case.set('name', case.get('name') + '-mutated')
    elif name == 'nested-failure-node':
        ET.SubElement(case.find('properties'), 'failure', {'message': 'hidden failure negative control'})
    elif name == 'root-error-node':
        ET.SubElement(root, 'error', {'message': 'root error negative control'})
    elif name == 'root-failure-count':
        root.set('failures', '1')
    else:
        raise ValueError(name)


def main():
    if not __debug__:
        raise RuntimeError('Assertions must be enabled for archive controls')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--main-junit', type=Path, required=True)
    parser.add_argument('--link-junit', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    snapshot = args.snapshot.resolve()
    here = snapshot / 'docs/validation/sd260-routing'
    checker = here / 'check_route1.py'
    report = dict(schema='sd260-route1-independent-archive-review/1', passed=False,
        snapshot=str(snapshot), checker_sha256=digest(checker),
        runner_sha256=digest(Path(__file__)), cpu_replay_executed=False,
        standard_library_only=True, camera_io=False, hardware_completion=False,
        xml_controls=[], semantic_controls=[], independent_binding_controls=[])
    inputs = [args.main_junit.resolve(), args.link_junit.resolve()]
    report['fresh_junit_inputs'] = {str(path): digest(path) for path in inputs}
    meta = json.loads((here / 'route1-manifest.json').read_bytes())
    bound = set(meta['files']) | {'docs/validation/sd260-routing/route1-manifest.json'}
    before = {str(name): digest(snapshot / name) for name in sorted(bound)}
    report['snapshot_files_sha256_before'] = before
    try:
        for label, paths in (('archive', None), ('fresh-junit', inputs)):
            result = cli(sys.executable, checker, snapshot, paths)
            report[label] = result
            assert result['returncode'] == 0, (label, result['stderr'])
            parsed = json.loads(result['stdout'])
            assert parsed['current_route_cases'] == 22
            assert parsed['independent_cpu_reports'] == 5
            assert parsed['total_recorded_component_cases'] == 112
            assert parsed['latest_fresh_cpu_cases'] == 22
            assert parsed['application_suite_rerun'] is False
        with tempfile.TemporaryDirectory(prefix='route1-archive-negative-') as temporary:
            directory = Path(temporary)
            raw_roots = [tree(path) for path in inputs]
            copies = [directory / 'main.xml', directory / 'link.xml']
            def write(roots):
                for root, path in zip(roots, copies):
                    ET.ElementTree(root).write(path, encoding='utf-8', xml_declaration=True)
            write(raw_roots)
            control = cli(sys.executable, checker, snapshot, copies)
            report['xml_roundtrip_positive_control'] = control
            assert control['returncode'] == 0, control['stderr']
            for name in ('duplicate-testcase', 'missing-testcase', 'case-failure',
                    'case-error', 'case-skipped', 'suite-failure-count',
                    'test-count-mismatch', 'duplicate-case-property',
                    'duplicate-suite-property', 'changed-suite-cp-sha',
                    'changed-case-evidence', 'renamed-testcase',
                    'nested-failure-node', 'root-error-node', 'root-failure-count'):
                roots = copy.deepcopy(raw_roots)
                mutate(roots[0], name)
                write(roots)
                result = cli(sys.executable, checker, snapshot, copies)
                # A codec error, missing file or crashed process is not a rejection.
                last_line = result['stderr'].rstrip().split('\n')[-1]
                rejected = (result['returncode'] == 1 and
                            last_line.partition(':')[0] == 'AssertionError')
                report['xml_controls'].append(dict(name=name, rejected=rejected,
                    returncode=result['returncode'], stderr_tail=result['stderr'][-2400:],
                    main_xml_sha256=digest(copies[0]), link_xml_sha256=digest(copies[1])))
                assert rejected, ('Expected a checker assertion', name, result)
                print(json.dumps(dict(xml_control=name, rejected=True)), flush=True)
        sys.path.insert(0, str(here))
        spec = importlib.util.spec_from_file_location('independent_route1_archive_checker', checker)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        rows = module.results(inputs)
        assert module.summarize(rows) == module.read('route1-summary.json')
        terminal_key, = [key for key, value in rows.items() if 'route1_terminal_original_wait' in value]
        controls = {
            'first-wait-mask': lambda t: t['actual_waits'][0].update(mask=0x100),
            'first-wait-mode': lambda t: t['actual_waits'][0].update(mode=1),
            'first-wait-timeout': lambda t: t['actual_waits'][0].update(timeout=0),
            'second-wait-mask': lambda t: t['actual_waits'][1].update(mask=0x200),
            'second-wait-mode': lambda t: t['actual_waits'][1].update(mode=1),
            'second-wait-timeout': lambda t: t['actual_waits'][1].update(timeout=0),
            'native-tick-count': lambda t: t['native_calls'].update({'0x5f0950': 4}),
            'native-expiry-count': lambda t: t['native_calls'].update({'0x5f462c': 0}),
            'native-ready-count': lambda t: t['native_calls'].update({'0x5e8f10': 0}),
            'missing-native-setter': lambda t: t['original_set_flag_calls'].pop(),
            'wrong-800-caller': lambda t: t['original_set_flag_calls'][1].update(caller=0),
            'authored-wait-return': lambda t: t.update(wait_return_authored=True),
        }
        for name, change in controls.items():
            altered = copy.deepcopy(rows)
            terminal = json.loads(altered[terminal_key]['route1_terminal_original_wait'])
            change(terminal['report']['native_wait_timeout'])
            altered[terminal_key]['route1_terminal_original_wait'] = json.dumps(terminal, sort_keys=True)
            error = None
            try:
                module.summarize(altered)
            except (AssertionError, KeyError, ValueError, TypeError) as exception:
                error = dict(type=type(exception).__name__, message=str(exception))
            report['semantic_controls'].append(dict(name=name, rejected=error is not None, error=error))
            assert error is not None, 'Checker accepted semantic negative control: ' + name
        metadata = module.read('route1-metadata.json')
        reports = ('review-route1-pending.json', 'review-route1-active.json',
            'review-route1-terminal.json', 'review-route1-recovery-readers.json',
            'review-route1-terminal-ownership.json')
        scripts = ('review_route1_pending.py', 'review_route1_active.py',
            'review_route1_terminal.py', 'review_route1_recovery_readers.py',
            'review_route1_terminal_ownership.py')
        original_read = module.read
        for name, script in zip(reports, scripts):
            original = original_read(name)
            for control in ('wrong-schema', 'wrong-bin', 'missing-required-source', 'wrong-review-script'):
                altered = copy.deepcopy(original)
                if control == 'wrong-schema':
                    altered['schema'] = 'unbound-schema'
                elif control == 'wrong-bin':
                    altered['bin_sha256'] = '0' * 64
                elif control == 'missing-required-source':
                    for key in ('source_sha256', 'source_sha256_after'):
                        del altered[key]['tests/sd260_route1_support.py']
                else:
                    key = 'docs/validation/sd260-routing/' + script
                    if key in altered['source_sha256']:
                        altered['source_sha256'][key] = altered['source_sha256_after'][key] = '0' * 64
                    else:
                        altered['review_script_sha256'] = '0' * 64
                module.read = lambda path: altered if path == name else original_read(path)
                error = None
                try:
                    module.verify_reviews(metadata)
                except (AssertionError, KeyError, ValueError, TypeError) as exception:
                    error = dict(type=type(exception).__name__, message=str(exception))
                finally:
                    module.read = original_read
                report['independent_binding_controls'].append(dict(report=name,
                    name=control, rejected=error is not None, error=error))
                assert error is not None, 'Checker accepted independent binding control: ' + name + '/' + control
        report['snapshot_files_sha256_after'] = {name: digest(snapshot / name) for name in sorted(bound)}
        assert report['snapshot_files_sha256_after'] == before, 'Snapshot changed during review'
        assert {str(path): digest(path) for path in inputs} == report['fresh_junit_inputs']
        final = cli(sys.executable, checker, snapshot, inputs)
        report['final_fresh_junit_positive_control'] = final
        assert final['returncode'] == 0, final['stderr']
        report.update(passed=True, source_unchanged_during_execution=True)
    except Exception as error:
        report.update(error=dict(type=type(error).__name__, message=str(error)))
        raise
    finally:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                               encoding='utf-8', newline='\n')
    assert json.loads(args.output.read_bytes().decode('utf-8')) == report
    print(json.dumps(dict(passed=True, xml_negative_controls=len(report['xml_controls']),
        semantic_negative_controls=len(report['semantic_controls']),
        independent_binding_controls=len(report['independent_binding_controls']),
        report_sha256=digest(args.output)), sort_keys=True))


if __name__ == '__main__':
    main()

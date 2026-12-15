"""Optional offline cross-check of the standalone local HTML reader with Playwright."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import zlib

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from scripts.check_sd_260 import inspect_bin
from tools.sd_lut.native_bin import NativeBIN, NATIVE_OFFSET, build, enable_profile21
from tools.sd_lut.a7cr6 import build as build_assets

PAGE = ROOT/'docs/tools/A7CR-2.60-check.html'
EXAMPLES = ROOT/'docs/examples/sd260'


def cases():
    raw = (EXAMPLES/'A7CR6.BIN').read_bytes()
    doc = NativeBIN.parse(raw)
    slots = doc.legacy.to_slots()
    slots[1]['table'] = slots[2]['table'] = bytes(1215)
    mixed = build(build_assets(slots, format_version=7), [doc.native_recipes[0]]*2+[None]*4,
                  native_contract=2)
    yield 'six', raw
    yield 'reset', (EXAMPLES/'six-reset-r2.BIN').read_bytes()
    yield 'mixed', mixed
    yield 'all-residual', build(doc.legacy.raw, [None]*6, native_contract=2)
    yield 'old-six', (ROOT/'research/sd-lut/2.47/sd/A7CR6.BIN').read_bytes()
    yield 'old-seven', doc.legacy.raw
    yield 'project', (EXAMPLES/'six-slot-r2.a7crproject').read_bytes()
    yield 'revision-one', build(doc.legacy.raw, [None]*6, native_contract=1)
    yield 'revision-three', enable_profile21(raw)[0]
    yield 'short', raw[:-1]
    yield 'trailing', raw+b'X'
    yield 'empty', b''
    yield 'digest', raw[:64]+bytes(32)+raw[96:]
    # Recalculate the transport digest so the embedded checks are exercised.
    for name, offset, bad in (
        ('mixed-revisions', NATIVE_OFFSET+7, ord('3')),
        ('unknown-revision', 48, 255), ('flags', 52, 62), ('reserved', 99, 7),
        ('padding', 136154, 1), ('template', NATIVE_OFFSET+768, 1),
        ('basis', NATIVE_OFFSET+704, raw[NATIVE_OFFSET+704]^1),
        ('gamma', NATIVE_OFFSET+832, 9), ('cc1', NATIVE_OFFSET+8632+9, 12),
        ('record-tail', NATIVE_OFFSET+9215, 1), ('residual', 128+64, 64),
        ('image', 128+0x1e46+1000, raw[128+0x1e46+1000]^1),
        ('name', 128+0x1cba+8, 0), ('record-abi', NATIVE_OFFSET+32, 255),
        ('matrix-delta', NATIVE_OFFSET+8057, 128),
        ('icon-code', 128+0x1e56+20, 65), ('compressed-icon', 128+0x1e56+24*28, 0)
    ):
        b = bytearray(raw)
        b[offset] = bad
        if name == 'matrix-delta':
            struct.pack_into('<2h', b, NATIVE_OFFSET+8056, -32768, -32768)
        if name in ('icon-code','compressed-icon'):
            entry = 128+0x1e56
            first = entry+24*28
            struct.pack_into('<I',b,entry+8,zlib.crc32(b[first:first+6308]))
            end = 128+136026-4
            struct.pack_into('<I',b,end,zlib.crc32(b[128+0x1e46:end]))
        b[64:96] = sha256(b[:24]+bytes(4)+b[28:64]+bytes(32)+b[96:]).digest()
        yield name, bytes(b)


def run(browser):
    network, errors, results = [], [], []
    page = browser.new_page(offline=True, viewport={'width':1180,'height':980})
    page.on('request', lambda req: network.append(req.url) if not req.url.startswith('file:') else None)
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(PAGE.as_uri())
    for name, data in cases():
        try:
            expected = inspect_bin(data)
        except ValueError:
            expected = None
        assert bool(expected) == (name in ('six','mixed','reset','all-residual')), name
        page.locator('#file').set_input_files(dict(name=name+'.BIN', mimeType='application/octet-stream',
                                                  buffer=data))
        page.wait_for_selector('#panel:not([hidden]), #status.error',timeout=6000)
        ok = page.locator('#panel').is_visible()
        assert ok == bool(expected), (name, page.locator('#status').inner_text())
        if ok:
            assert page.locator('#hash').inner_text() == expected['sha256']
            assert page.locator('canvas').count() == 24 and page.locator('#rows tr').count() == 6
            labels = {'native+residual':'原生配方 + 残差','native-only':'仅原生配方',
                      'residual-only':'仅残差','reset':'复位'}
            assert page.locator('.tag').all_text_contents() == [labels[s['mode']] for s in expected['slots']]
            assert page.locator('.code').all_text_contents() == [s['code'] for s in expected['slots']]
            assert page.locator('.name').all_text_contents() == [s['name'] for s in expected['slots']]
        else:
            assert page.locator('#status').inner_text() and not page.locator('#rows tr').count()
        results.append(dict(case=name, accepted=ok))
    page.locator('#clear').click()
    assert not page.locator('#panel').is_visible() and not page.locator('#status').inner_text()
    page.set_viewport_size(dict(width=390, height=844))
    page.locator('#file').set_input_files(EXAMPLES/'A7CR6.BIN')
    page.wait_for_selector('#panel:not([hidden])')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert not network and not errors
    return dict(scope='offline file reader', browser=browser.version, cases=results,
                matches_python=True, network_requests=0, camera_io=False,
                page_sha256=sha256(PAGE.read_bytes()).hexdigest(), installable=False)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions are required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chrome', help='Local Chromium or Chrome executable')
    parser.add_argument('--output', type=Path, required=True)
    options = parser.parse_args()
    with sync_playwright() as lib:
        browser = lib.chromium.launch(executable_path=options.chrome, headless=True)
        try:
            result = run(browser)
        finally:
            browser.close()
    with options.output.open('x', encoding='utf-8', newline='\n') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
    print('HTML and Python agree for', len(result['cases']), 'cases.')

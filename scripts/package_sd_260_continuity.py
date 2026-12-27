"""Rebuild the computer-only ZIP. Requires no network, hardware, or app image."""
import argparse
from hashlib import sha256
import html
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.native_recipe.continuity_review import TITLES, measure, review

FOLDER = ROOT/'docs/examples/sd260'
PAPER = ROOT/'docs/validation/sd260-continuity'
NAME = 'A7CR-2.60-R2-continuity'
PREVIOUS = 'A7CR-2.60-R2-routing'
PREVIOUS_SHA = 'db20132da095c447723168c2b25e394e525f5a30091f29098b250c1d6cb43f90'
UNCHANGED = ('six-slot-r2.a7crproject', 'A7CR6.BIN', 'six-reset-r2.BIN', 'A7CR-2.60-check.html')
SOURCES = ('scripts/check_sd_260.py', 'tools/native_recipe/__init__.py',
           'tools/native_recipe/schema.py', 'tools/native_recipe/continuity_review.py',
           'tools/native_recipe/continuity_isp_audit.py',
           'tools/native_recipe/continuity_isp_route_audit.py',
           'tools/native_recipe/assets/parameter0.json', 'tools/sd_lut/__init__.py',
           'tools/sd_lut/a7cr6.py', 'tools/sd_lut/native_bin.py')
ZIPAPP = b'''import json
from importlib.resources import files
from tools.native_recipe.continuity_review import main
data = files("tools.native_recipe").joinpath("traffic.json").read_bytes()
raise SystemExit(main(evidence=json.loads(data)))
'''


def digest(b):
    return sha256(b).hexdigest()


def archive(members, compression=ZIP_STORED):
    buf = BytesIO()
    with ZipFile(buf, 'w') as z:
        for name, data in sorted(members.items()):
            item = ZipInfo(name, (2026,12,27,0,0,0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            z.writestr(item, data, compress_type=compression,
                       compresslevel=9 if compression == ZIP_DEFLATED else None)
    return buf.getvalue()


def app(evidence):
    data = {name:(ROOT/name).read_bytes() for name in SOURCES}
    key = 'tools/native_recipe/schema.py'
    old = b'(Path(__file__).with_name("assets") / "parameter0.json").read_text()'
    if data[key].count(old) != 1:
        raise ValueError('The template loader changed')
    # A zip member is not an OS file. Only the resource accessor changes.
    data[key] = data[key].replace(b'from pathlib import Path',
        b'from importlib.resources import files').replace(old,
        b'files("tools.native_recipe").joinpath("assets").joinpath("parameter0.json").read_bytes()')
    data.update({'tools/__init__.py':b'', 'scripts/__init__.py':b'', '__main__.py':ZIPAPP,
                 'tools/native_recipe/traffic.json':evidence})
    return archive(data)


def dashboard(payload):
    data = measure(payload)['cases']
    explanations = {
        'stable': '4 个目标首次写入。后续每次取得本次保留答复，首次复用还读回活动表。',
        'absent': '缺少独立接收服务。每次均完整写入，这是本次计算采用的基准。',
        'once': '第 9 次使用前丢失活动表。当次重写，之后重新核对。',
        'reset': '第 9 次使用前接收端发生复位。旧回执失效，重新写入和读回。',
        'every-loss': '每次都丢失保留内容。完成早期探测后持续全传，额外服务字节仍计入总量。',
        'reset-edge': '第 9 次保留获准后、CPU 最后复核前收到复位。当次即全传，此会话余下使用均停止复用。',
    }
    controls, panels, summary = [], [], []
    for i, (case, message) in enumerate(explanations.items()):
        d = data[case]
        title = html.escape(TITLES[case])
        steps = ''.join('<li class="{}" aria-label="第 {} 次{}">{}</li>'.format(
            'write' if n in d['positions_per_slot'] else 'held', n,
            '写入' if n in d['positions_per_slot'] else '保留', n) for n in range(1,18))
        delta = d['saved_bytes']
        fraction = abs(delta) * 100 / data['absent']['total_bytes']
        savings = ('减少' if delta > 0 else '增加') + f' {fraction:.2f}%' if delta else '对照基准'
        width = [100*d[k]/170000 for k in ('write_bytes', 'service_bytes')]
        controls.append(f'<input type="radio" name="experiment" id="s{i}"' +
                        (' checked' if not i else '') + f'><label for="s{i}">{title}</label>')
        panels.append(f"""<article class="case c{i}" id="detail-{case}">
<header><div><div class="label">每槽完整上传</div><strong>{d['upload_per_slot']} <small>/ 17 次</small></strong></div>
<div><div class="label">六槽传输合计</div><strong>{d['total_bytes']:,} <small>B</small></strong></div>
<div><div class="label">与强制刷新对比</div><strong class="{'warn' if delta<0 else 'good'}">{savings}</strong></div></header>
<h2>{title}</h2><p>{html.escape(message)}</p>
<ol aria-label="单槽 17 次使用">{steps}</ol>
<div class="legend"><span>完整上传</span><span>保留复用</span></div>
<h3>六槽字节拆分</h3>
<div class="bar" aria-hidden="true"><b style="width:{width[0]:.4f}%"></b><i style="width:{width[1]:.4f}%"></i></div>
<div class="legend"><span>表写入 {d['write_bytes']:,} B</span><span>服务 {d['service_bytes']:,} B</span></div>
<p class="foot">查询 {d['queries']} 次 · 完成 {d['completions']} 次 · 整表读回 {d['readbacks']} 次</p></article>""")
        summary.append(f"<tr><th scope='row'>{title}</th><td>{d['uploads']}</td><td>{d['holds']}</td>"
                       f"<td>{d['total_bytes']:,}</td><td>{savings}</td></tr>")
    template = (ROOT/'scripts/continuity_traffic.html').read_text(encoding='utf-8')
    parts = {'@controls@':''.join(controls), '@panels@':''.join(panels), '@summary@':''.join(summary),
             '@sha@':payload['source_bin'],
             '@styles@':','.join(f'#s{i}:checked~.c{i}' for i in range(len(panels)))}
    for key, value in parts.items():
        if template.count(key) != 1:
            raise ValueError(key)
        template = template.replace(key, value)
    return template.encode('utf-8')


def contents():
    previous = (FOLDER/(PREVIOUS+'.zip')).read_bytes()
    if digest(previous) != PREVIOUS_SHA:
        raise ValueError('Unexpected previous kit')
    with ZipFile(BytesIO(previous)) as z:
        files = {name:z.read(PREVIOUS+'/'+name) for name in UNCHANGED}
    live, reset = review(files['A7CR6.BIN']), review(files['six-reset-r2.BIN'])
    if not all(s['mode']=='native+residual' for s in live['slots']) or not reset['full_reset']:
        raise ValueError('Example mismatch')
    evidence = (PAPER/'isp-route-pressure.json').read_bytes()
    payload = json.loads(evidence)
    files['A7CR-2.60-traffic.html'] = dashboard(payload)
    files['R2-review.pyz'] = app(evidence)
    files['README.md'] = (FOLDER/'R2-continuity.zh-CN.md').read_bytes()
    files['SHA256SUMS.txt'] = ''.join(f'{digest(v)}  {k}\n' for k,v in sorted(files.items())).encode('ascii')
    return files


def build():
    return archive({NAME+'/'+n:b for n,b in contents().items()}, ZIP_DEFLATED)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output', type=Path, required=True, help='New local ZIP path')
    args = cli.parse_args()
    data = build()
    with args.output.open('xb') as stream:
        stream.write(data)
    print(digest(data))

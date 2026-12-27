"""Read-only, standard-library R2 package comparison. No device backend."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from scripts.check_sd_260 import inspect_bin
from tools.sd_lut.native_bin import FILE_SIZE, NativeBIN
from tools.native_recipe.continuity_isp_route_audit import validate_route

VIEWS = ('normal', 'selected', 'compact', 'portrait')
STAGES = ('gamma', 'cc1', 'matrix', 'basis')
MODE = {'native+residual': '原生配方和残差', 'native-only': '仅原生配方',
        'residual-only': '仅残差', 'reset': '空配方'}
TITLES = {'absent':'无接收服务', 'stable':'稳定保留', 'once':'单次丢失', 'reset':'中途复位',
          'every-loss':'连续丢失', 'reset-edge':'判定边界复位'}
RESTRICTIONS = {'camera_io':False, 'installable':False, 'physical_isp_ack':False,
                'hardware_acceptance':'pending'}


def tag(v):
    raw = v if isinstance(v, bytes) else json.dumps(
        v, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode('ascii')
    return hashlib.sha256(raw).hexdigest()


def display_tag(icon):
    """RGBA4444LE. Disregard row padding and the RGB of fully transparent pixels."""
    raw = icon['raw']
    width, height, pitch = icon['width'], icon['height'], icon['stride']*2
    if len(raw) != pitch*height or pitch < width*2:
        raise ValueError('图片行宽或数据长度不符')
    buf = bytearray()
    for y in range(height):
        row = bytearray(raw[y*pitch:y*pitch+width*2])
        for i in range(0, len(row), 2):
            if not (row[i] & 15):
                row[i:i+2] = b'\0\0'
        buf.extend(row)
    return tag(bytes(buf))


def review(raw):
    item = inspect_bin(raw)
    # inspect_bin decodes the complete envelope before enforcing revision 2.
    doc = NativeBIN.parse(raw)
    if doc.native_contract != 2 or doc.format_version != 8 or len(doc.legacy.icons) != 24:
        raise ValueError('只接受 v8 revision 2 和 24 张内嵌标签')
    for slot, recipe, legacy in zip(item['slots'], doc.native_recipes,
                                    doc.legacy.to_slots(), strict=True):
        fingerprints = {'residual':tag(legacy['table'])}
        for name in STAGES:
            fingerprints[name] = tag(recipe[name]) if recipe is not None else None
        slot['raster_sha256'] = {}
        for name in VIEWS:
            icon = doc.legacy.icon_for(slot['slot'], name)
            if icon['code'] != slot['code'] or icon.get('derived'):
                raise ValueError('标签元数据与槽位不符')
            slot['raster_sha256'][name] = tag(icon['raw'])
            fingerprints[name] = display_tag(icon)
        slot['content'] = fingerprints
    return dict(**item, **RESTRICTIONS, views=24, authored_parameter21=False,
                displayed_text_verified=False)


def compare(left, right):
    """Compare two validated documents. No OCR or assumed equivalence."""
    result = []
    for old, new in zip(left['slots'], right['slots'], strict=True):
        changed = [k for k in ('name','code','mode') if old[k] != new[k]]
        changed += [k for k in new['content'] if new['content'][k] != old['content'][k]]
        recheck = [k for k in VIEWS if k not in changed] if 'code' in changed else []
        hidden = [k for k in VIEWS if k not in changed and
                  new['raster_sha256'][k] != old['raster_sha256'][k]]
        result.append(dict(slot=new['slot'], changed=changed, nonvisual_only=hidden,
                           inspect_unchanged_views=recheck))
    return dict(reference=left['sha256'], candidate=right['sha256'],
                changed_slots=[r['slot'] for r in result if r['changed']], slots=result)


def read_one(p):
    if not p.is_file():
        raise ValueError('请选择电脑上的普通 BIN 文件')
    with p.open('rb') as stream:
        raw = stream.read(FILE_SIZE+1)
    if len(raw) > FILE_SIZE:
        raise ValueError('文件超过 v8 大小，请选择已导出的 BIN')
    return review(raw)


def measure(payload):
    totals = validate_route(payload)
    if totals.get('hardware') is not False or totals.get('skip_authorized') is not False:
        raise ValueError('实验数据权限标记不一致')
    ref = totals['cases']['absent']['total_bytes']
    for case, row in totals['cases'].items():
        row['relative_to_forced_percent'] = round(100*row['total_bytes']/ref, 3)
        row['upload_per_slot'] = row['uploads']//6
        row['positions_per_slot'] = payload['per_slot'][case]['write_at']
    return dict(**totals, physical_isp_ack=False, scope='offline-six-slot-17-use',
                source_bin=payload['source_bin'], authored_parameter21=False,
                baseline_uses_per_slot=17, unique_targets_per_slot=4,
                forced_to_four_writes=17/4, bytes_per_write=1620)


def render(data):
    if 'cases' in data:
        print('固定样本 SHA-256  '+data['source_bin'])
        print('离线路由 1，运行参数 21。R2 使用参数 0 配方，文件未携带独立参数 21。')
        print('六槽独立回放，每槽 17 次使用，4 个目标。数字包含收发与读回开销。')
        for key, row in data['cases'].items():
            print(f"{TITLES[key]}  每槽写入 {row['upload_per_slot']:2d} 次  "
                  f"六槽总计 {row['total_bytes']:7,d} B  占强制刷新 {row['relative_to_forced_percent']:.2f}%")
        print('固定离线负载，不能据此推断机内带宽或帧率。')
        return
    doc = data['bin']
    print(f"v8 revision 2  ·  {doc['byte_count']:,} 字节  ·  24 张标签")
    print('SHA-256  '+doc['sha256'])
    for s in doc['slots']:
        print(f"  {s['slot']}   {s['code']:<5}  {s['name']}   {MODE[s['mode']]}")
    if 'changes' in data:
        print('相对基准 BIN 的变化')
        for row in data['changes']['slots']:
            changes = ', '.join(row['changed']) or '相同'
            print(f"  {row['slot']}   {changes}")
            if row['nonvisual_only']:
                print('      只有填充或全透明颜色变化  '+', '.join(row['nonvisual_only']))
            if row['inspect_unchanged_views']:
                print('      短码已修改，以下图片内容未变，请目视确认  ' +
                      ', '.join(row['inspect_unchanged_views']))
    print('已核验文件结构与标签归属。请在检查页目视确认字形。')
    if not data['ok']:
        print('文件未满足你选择的槽位条件。')


def main(argv=None, *, evidence=None):
    p = argparse.ArgumentParser(description='A7CR 2.60 R2 电脑端核验。只读本地文件，不操作相机。')
    sub = p.add_subparsers(dest='mode', required=True)
    check = sub.add_parser('check', help='核验导出的 v8 revision 2 BIN')
    check.add_argument('bin', type=Path)
    check.add_argument('--compare', type=Path, metavar='REFERENCE', help='与另一份 R2 基准文件比较')
    check.add_argument('--expect', choices=('valid','native','pair','empty'), default='valid',
                       help='分别要求格式有效、六槽原生、六槽原生加非零残差、全部清空')
    cost = sub.add_parser('traffic', help='离线复算随包的六槽传输记录')
    for cmd in (check, cost):
        cmd.add_argument('--json', action='store_true', help='输出含内容摘要的 JSON')
    args = p.parse_args(argv)
    try:
        if args.mode == 'traffic':
            if evidence is None:
                folder = Path(__file__).resolve().parents[2]/'docs/validation/sd260-continuity'
                evidence = json.loads((folder/'isp-route-pressure.json').read_bytes())
            result = dict(ok=True, **measure(evidence))
        else:
            doc = read_one(args.bin)
            ok = {'valid':True, 'native':doc['all_native'], 'empty':doc['full_reset'],
                  'pair':all(s['mode']=='native+residual' for s in doc['slots'])}[args.expect]
            result = dict(ok=ok, expect=args.expect, bin=doc, **RESTRICTIONS)
            if args.compare:
                result['changes'] = compare(read_one(args.compare), doc)
    except (ValueError, OSError, KeyError, TypeError, OverflowError) as e:
        result = dict(ok=False, error=str(e), **RESTRICTIONS)
    if args.json:
        print(json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True))
    else:
        print('仅供电脑离线核验。2.60 尚无可安装 DAT。2.70 继续停用。')
        if 'error' in result:
            print('核验失败  ' + result['error'])
        else:
            render(result)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

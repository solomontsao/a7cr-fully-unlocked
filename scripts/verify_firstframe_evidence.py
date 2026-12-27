"""Check the offline transfer exhibit against published desktop aggregates and Chrome."""
from __future__ import annotations

import argparse
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / 'docs/examples/sd260/evidence.html'
RECORDS = ROOT / 'docs/validation/sd260-firstframe'
WIDTHS = (320, 390, 620, 768, 840, 1024, 1280)
RATES = (1620, 60, 32, 1652, 36, 68, 4)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def evidence():
    def read(name):
        item = json.loads((RECORDS / f'colour-{name}.json').read_bytes())
        require((item['format'], item['revision']) == (8, 2), 'Format ' + name)
        flags = ('camera_io', 'installable', 'hardware_bandwidth',
                 'hardware_ack', 'physical_reset', 'physical_completion',
                 'physical_consumption', 'authorized_to_skip_upload')
        require(all(item[k] is False for k in flags if k in item), 'Scope ' + name)
        return item

    def checked(counts, expected):
        require(all(type(n) is int and n >= 0 for n in counts), 'Non-integral service count')
        total = sum(n * rate for n, rate in zip(counts, RATES, strict=True))
        require(total == expected, f'Cost mismatch {total} / {expected}')
        return [*counts, total]

    summary, cp, edge, budget = map(read, ['summary', 'cp', 'edge', 'budget'])
    require(cp['parameter'] == 21 and cp['route'] == 1 and cp['receiver_events'] == 'desktop software',
            'CP pressure and POST input')
    require(summary['pressure_samples'] == 72 and cp['source_bin'] == summary['source_bin'],
            'Different fixtures')
    pressure, post = {}, {}
    for k, v in summary['cases'].items():
        require(v['uses'] == 102 and v['write_bytes'] == 1620 * v['uploads'], k)
        pressure[k] = checked([v['uploads'], v['queries'], v['guarded'], v['readbacks'],
                               v['fences'], v['terminals'], 0 if k == 'absent' else 6],
                              v['modeled_bytes'])
    require(len(cp['pressure']['totals']) == 7 and not cp['pressure']['post_return_exercised_here'],
            'Pressure and POST recordings must remain separate')
    for k, v in cp['pressure']['totals'].items():
        require(v['model_bytes'] == pressure[k][-1], 'CP pressure ' + k)
    for k, v in cp['post'].items():
        require(v['lease'] == 0 and v['notifications_pending'] == 11 and v['post_returned']
                and v['slot'] == 5 and len(v['path']) == 10 and v['terminal_allowance'] % 68 == 0,
                'POST ' + k)
        post[k] = checked([v['uploads'], v['queries'], v['completions'], v['readbacks'],
                           v['barriers'], v['terminal_allowance'] // 68,
                           0 if k == 'absent' else 1], v['model_bytes'])
    require(edge['paths'] == sum(x['paths'] for x in edge['cases'].values()) == 709071
            and edge['uses'] == 17 and edge['force_bytes'] == 27540, 'Edge coverage')
    curves = {}
    for k, v in edge['cases'].items():
        worst = max(v['peak_by_retry'], key=lambda item: item['model_bytes'])
        require(worst['model_bytes'] == 29488 and worst['retry'] == 1, 'Edge peak')
        checked([worst['writes'], worst['queries'], worst['completions'], worst['readbacks'],
                 worst['fences'], worst['terminal'], 1], worst['model_bytes'])
        curves[k] = {name: v['single_event_by_position'][name] for name in 'BEDF'}
        require(all(len(points) == 17 for points in curves[k].values()), 'Event positions')
    policy = {}
    for k, v in budget['cases'].items():
        left, right = v['controller'], v['optional']
        for x in (left, right):
            checked([x['writes'], x['queries'], x['completions'], x['readbacks'],
                     x['fences'], x['terminals'], 0 if k.endswith('unavailable') else 1],
                    x['modeled_bytes'] - x['confirmation_bytes'])
        require(left['publications'] == right['publications'] and left['width'] == right['width'],
                'Publication sample ' + k)
        policy[k] = [left['publications'], left['width'], left['modeled_bytes'],
                     right['modeled_bytes'], right['confirmation_bytes']]
    return dict(pressure=pressure, post=post, edges=curves, budget=policy)


class OfflineOnly(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.policies = [], []

    def handle_starttag(self, tag, attrs):
        require(tag not in {'base', 'form', 'iframe', 'object', 'embed', 'link', 'video', 'audio'},
                'Unexpected element ' + tag)
        for k, v in attrs:
            require(k not in {'src','srcset','srcdoc','action','formaction','background',
                              'data','poster','ping','xlink:href'} and not k.startswith('on'),
                    f'Unexpected attribute {tag}.{k}')
            if k == 'href':
                require(tag == 'a' and v == 'Start-R2.html', 'Unexpected navigation')
                self.links.append(v)
        if tag == 'meta' and 'http-equiv' in dict(attrs):
            require(dict(attrs)['http-equiv'].lower() == 'content-security-policy', 'Unexpected meta')
            self.policies.append(dict(attrs)['content'])


def source(path=PAGE):
    require(path.is_file() and path.read_bytes() == PAGE.read_bytes(),
            'Select the unchanged evidence.html from the offline package')
    text = path.read_text(encoding='utf-8')
    parser = OfflineOnly()
    parser.feed(text)
    parser.close()
    require(parser.links == ['Start-R2.html'] and len(parser.policies) == 1, 'Offline navigation')
    rules = {x.strip() for x in parser.policies[0].split(';')}
    require(rules == {"default-src 'none'", "connect-src 'none'", "base-uri 'none'",
                      "form-action 'none'", "style-src 'unsafe-inline'", "script-src 'unsafe-inline'"},
            'Unexpected browser policy')
    require(not re.search(r'(?i)(https?:|@import|url\s*\(|\b(fetch|XMLHttpRequest|WebSocket|'
                          r'EventSource|sendBeacon|localStorage|sessionStorage|eval|innerHTML|'
                          r'outerHTML|readText|execCommand|FileReader|showOpenFilePicker)\b)', text),
            'Unexpected browser service')
    head = text.partition('</header>')[0]
    for item in ('电脑离线','v8 revision 2','4.25 倍','没有可安装的 2.60 DAT','2.70 仍停用',
                 '共性风险未排除','独立 ISP 硬件完成与复位回执'):
        require(item in head, 'Missing scope ' + item)
    for item in ('165,240 B','59,760 B','20,880 B','63.83%','76.47%','29,488 B','709,071',
                 '7.07%', 'AP 只观察到第 1 代诊断','独立硬件完成与复位均未验证','参数 21',
                 '28 B 控制记录','48 B 共享参数','实拍帧序'):
        require(item in text, 'Missing evidence note ' + item)
    embedded = re.findall(r'<script type="application/json" id="samples">([^<]+)</script>', text)
    require(len(embedded) == 1 and json.loads(embedded[0]) == evidence(), 'Embedded desktop totals')
    return text


TESTS = r"""
const check=(ok,why)=>{if(!ok) throw new Error(why);};
const fmt=n=>n.toLocaleString('en-US')+' B';
const finish=value=>{
  const out=document.createElement('output');
  out.id='checked'; out.textContent=JSON.stringify(value); document.body.replaceChildren(out);
};
window.addEventListener('load',()=>{
  try {
    const widths=[];
    for(const frame of document.querySelectorAll('iframe')){
      const doc=frame.contentDocument, w=frame.contentWindow;
      const el=id=>doc.getElementById(id), txt=id=>el(id).textContent;
      const select=(id,v)=>{
        el(id).value=v;
        el(id).dispatchEvent(new w.Event('change',{bubbles:true}));
      };
      const layout=()=>{
        const max=doc.documentElement.clientWidth;
        check(doc.documentElement.scrollWidth<=max,frame.width+' page overflow');
        for (const target of doc.querySelectorAll('a,button,select,.card,.timeline,.basis')){
          const box=target.getBoundingClientRect();
          check(box.width>0 && box.left>=-0.5 && box.right<=max+0.5,
                frame.width+' missing/offscreen '+(target.id||target.tagName));
          check(target.scrollWidth<=target.clientWidth+1,frame.width+' clipped '+target.textContent.slice(0,30));
        }
      };
      const click=node=>{
        node.focus();
        check(doc.activeElement===node && node.tabIndex>=0,'unfocusable control');
        node.click();
        check(node.getAttribute('aria-pressed')==='true','unselected '+node.id);
      };
      const delta=(n,b)=>n===b?'与基线相同':(n>b?'增加 ':'减少 ')+(100*Math.abs(n-b)/b).toFixed(2)+'%';
      check(!el('tools').hidden && txt('total')==='59,760 B' && txt('difference')==='减少 63.83%',
            'Initial state');
      check(Array.from(doc.querySelectorAll('.timeline li')).map(x=>x.textContent).join('|')===
            '03应用启动请求|04选择第 5 槽 NC|06显式提供帧池服务|07外部模式与算法输入|09发布软件第 1 代|11发布软件第 2 代|13发布软件第 3 代',
            'Software ticks');
      for(const mode of ['pressure','post']){
        click(el(mode));
        const rows=ref[mode], base=rows.absent[7];
        check(txt('reference')===fmt(base),'wrong denominator');
        check(el('cases').childElementCount===Object.keys(rows).length,'missing scenario');
        for(const [key,row] of Object.entries(rows)){
          const button=doc.querySelector('[data-key="'+key+'"]');
          click(button);
          for(const scope of ['withService','writeOnly']){
            click(el(scope));
            const cost=scope==='withService'?row[7]:row[0]*1620;
            check(txt('total')===fmt(cost) && txt('chartTotal')===fmt(cost) &&
                  button.querySelector('b').textContent===fmt(cost) &&
                  txt('difference')===delta(cost,base),'total '+mode+' '+key);
            const bar=n=>100*n/Math.max(base,cost);
            check(Math.abs(parseFloat(el('normalBar').style.width)-bar(base))<0.001 &&
                  Math.abs(parseFloat(el('writeBar').style.width)-bar(row[0]*1620))<0.001 &&
                  Math.abs(parseFloat(el('serviceBar').style.width)-bar(cost-row[0]*1620))<0.001,
                  'chart '+key);
            const parts=Array.from(el('costs').querySelectorAll('dd')).map(n=>n.textContent);
            check(parts.length===7 && rates.every((r,i)=>fmt(r*row[i])===parts[i]),'components '+key);
          }
        }
        click(el('withService'));
        layout();
      }
      click(el('pressure'));
      for(const [lane,set] of Object.entries(ref.edges)){
        select('lanes',lane);
        for(const [event,rows] of Object.entries(set)){
          select('event',event);
          const peak=Math.max(...rows);
          check(txt('edgeTotal')===fmt(peak),'edge peak '+lane+'/'+event);
          check(el('plot').childElementCount===17,'edge bars');
          rows.forEach((n,i)=>{
            const btn=el('plot').children[i];
            check(btn.disabled===(n===null) && btn.hasAttribute('aria-label'),'invalid edge target');
            if(n!==null){
              click(btn);
              check(txt('edgeTotal')===fmt(n) && txt('edgeDelta')===delta(n,27540) &&
                    txt('position').startsWith('第 '+(i+1)+' 次调用'),'event cost '+lane+'/'+event+'/'+i);
            }
          });
        }
      }
      check(el('budget').length===Object.keys(ref.budget).length,'budget choices');
      for(const [key,[count,width,base,next,extra]] of Object.entries(ref.budget)){
        select('budget',key);
        check(txt('original')===fmt(base) && txt('optional')===fmt(next) &&
             txt('budgetNote').includes(fmt(extra)) && txt('extra')===(next===base?'无差异':
               (next>base?'增加 ':'减少 ')+fmt(Math.abs(next-base))),'budget '+key);
      }
      layout();
      widths.push(Number(frame.width));
    }
    finish({widths,scenarios:20,cost_modes:2,edge_positions:136,budget_cases:12,software_ticks:7});
  } catch(e) { finish({error:String(e)}); }
});
"""


def harness(page):
    view = html.escape(source(page), quote=True)
    frames = ''.join(f'<iframe width="{w}" height="4800" srcdoc="{view}"></iframe>' for w in WIDTHS)
    return ('<!doctype html><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            'style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; frame-src \'self\'">'
            '<body>' + frames + '<script>const ref=' + json.dumps(evidence()) +
            ',rates=' + json.dumps(RATES) + ';' + TESTS + '</script></body>')


def find_chrome():
    paths = ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    if os.name == 'nt':
        paths += [os.path.join(os.environ[k], 'Google/Chrome/Application/chrome.exe')
                  for k in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA') if k in os.environ]
    paths += [p for name in ('google-chrome', 'chromium', 'chromium-browser') if (p := shutil.which(name))]
    for name in paths:
        if Path(name).is_file():
            return Path(name)
    raise ValueError('Provide an installed local Chrome executable via --chrome')


def verify(chrome=None, page=PAGE):
    chrome = find_chrome() if chrome is None else Path(chrome)
    require(chrome.is_file(), 'Chrome executable not found')
    with tempfile.TemporaryDirectory(prefix='r2-evidence-', ignore_cleanup_errors=True) as folder:
        tmp = Path(folder)
        local = tmp / 'evidence-test.html'
        local.write_text(harness(Path(page)), encoding='utf-8')
        proc = subprocess.run([
            str(chrome.resolve()), '--headless=new', '--disable-background-networking',
            '--host-resolver-rules=MAP * ~NOTFOUND', '--disable-default-apps',
            '--no-first-run', '--no-default-browser-check', '--disable-sync',
            '--disable-component-update', '--disable-extensions', '--disable-gpu',
            '--user-data-dir=' + str(tmp / 'profile'), '--virtual-time-budget=12000',
            '--dump-dom', local.as_uri(),
        ], capture_output=True, timeout=90)
        dom = proc.stdout.decode('utf-8', errors='replace')
        marker = '<output id="checked">'
        require(proc.returncode == 0 and dom.count(marker) == 1,
                f'Local evidence check did not finish (Chrome exit {proc.returncode})')
        report = json.loads(html.unescape(dom.split(marker)[1].split('</output>', 1)[0]))
        require(report == dict(widths=list(WIDTHS), scenarios=20, cost_modes=2,
                               edge_positions=136, budget_cases=12, software_ticks=7),
                'Browser check failed ' + str(report)[:240])
        return report


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--chrome', type=Path, help='Installed Chrome executable (auto-detected by default)')
    cli.add_argument('--page', type=Path, default=PAGE, help='Local copy of the unchanged evidence.html')
    cli.add_argument('--data-only', action='store_true', help='Check archived evidence and HTML without Chrome')
    options = cli.parse_args()
    if options.data_only:
        source(options.page)
        print(json.dumps(dict(aggregates=True, browser=False)))
    else:
        print(json.dumps(verify(options.chrome, options.page), sort_keys=True))

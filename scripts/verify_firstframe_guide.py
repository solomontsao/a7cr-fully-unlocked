"""Exercise only the local R2 guide. No commands from the page are executed."""
import argparse
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / 'docs/examples/sd260/Start-R2.html'
GUIDE = ROOT / 'docs/validation/sd260-firstframe/prepare.zh-CN.md'
LINKS = {'prepare.zh-CN.md', 'A7CR-2.60-check.html', 'evidence.html'}
WIDTHS = (320, 390, 620, 768, 840, 1024, 1280)
INVALID = ('', '-1', '+1', '.5', '5.', '101', '100.000001', '0.0000001', '1e2',
           ' 1', '1 ', 'NaN', 'Infinity', '0x10', '12,5', '５０', '100%', '2 3', '0000',
           '1;echo', '2|x', '1&&x', '../slot', '"2"', '<i>', '4=8', '$x', r'1\foo')


def require(ok, message):
    if not ok:
        raise ValueError(message)


class LocalPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.csp = []

    def handle_starttag(self, tag, attrs):
        require(tag not in {'base', 'form', 'iframe', 'object', 'embed', 'link', 'video', 'audio'},
                'Unexpected element: ' + tag)
        for key, value in attrs:
            require(key not in {'src', 'srcset', 'srcdoc', 'action', 'formaction', 'background',
                                'data', 'ping', 'poster', 'xlink:href'} and not key.startswith('on'),
                    f'Unexpected {tag}.{key}')
            if key == 'href':
                require(tag == 'a' and value in LINKS, 'Unexpected link')
                self.links.append(value)
        if tag == 'meta' and 'http-equiv' in dict(attrs):
            require(dict(attrs)['http-equiv'].lower() == 'content-security-policy', 'Unexpected meta')
            self.csp.append(dict(attrs)['content'])


def source(path):
    page = PAGE.read_bytes()
    packed = page.replace(b'href="../../validation/sd260-firstframe/', b'href="').replace(
        b'href="../../tools/', b'href="')
    require(path.is_file() and path.read_bytes() in (page, packed),
            'Select the unchanged Start-R2.html from the local kit')
    text = path.read_text(encoding='utf-8')
    if path.read_bytes() == page:
        for file in ('../../validation/sd260-firstframe/prepare.zh-CN.md',
                     '../../tools/A7CR-2.60-check.html', 'evidence.html'):
            require((PAGE.parent / file).is_file(), 'Missing source page')
        text = packed.decode('utf-8')
    parsed = LocalPage()
    parsed.feed(text)
    parsed.close()
    require(sorted(parsed.links) == sorted(LINKS), 'Local guide links')
    require(len(parsed.csp) == 1, 'Missing content policy')
    policy = {p.strip() for p in parsed.csp[0].split(';')}
    for key in ('default-src', 'connect-src', 'base-uri', 'form-action'):
        require(key + " 'none'" in policy, 'Policy missing: ' + key)
    require(not re.search(r'(?i)(https?:|@import|url\s*\(|\b(fetch|XMLHttpRequest|WebSocket|'
                          r'EventSource|sendBeacon|localStorage|sessionStorage|eval|innerHTML|'
                          r'outerHTML|readText|execCommand|FileReader|showOpenFilePicker)\b)', text),
            'Unexpected page service')
    for label in ('电脑离线', '2.60 仅接受', 'v8 revision 2', '没有可安装的 2.60 DAT', '2.70 仍停用'):
        require(label in text.partition('</header>')[0], 'Scope missing: ' + label)
    return text


def documented_commands():
    sections = re.findall(r'^\x60{3}(sh|powershell)\n(.*?)^\x60{3}', GUIDE.read_text(encoding='utf-8'),
                          flags=re.MULTILINE | re.DOTALL)
    expected = {}
    for language, key in [('sh', 'mac'), ('powershell', 'win')]:
        commands = [line for lang, body in sections if lang == language
                    for line in body.splitlines() if 'prepare-r2.pyz' in line]
        require(len(commands) == 8, 'Expected four command pairs for ' + key)
        expected[key] = commands
    return expected


TESTS = r"""
const check = (x, msg) => { if (!x) throw new Error(msg); };
const finish = result => {
  const out = document.createElement('output');
  out.id = 'checked';
  out.textContent = JSON.stringify(result);
  document.body.replaceChildren(out);
};
window.addEventListener('load', async () => {
 try {
  const widths = [];
  for (const frame of document.querySelectorAll('iframe')) {
    const w = frame.contentWindow, d = frame.contentDocument;
    const el = id => d.getElementById(id);
    const click = id => el(id).click();
    const main = () => el('make').textContent, audit = () => el('recheck').textContent;
    const rows = Array.from(d.querySelectorAll('#rows .slot'));
    const boxes = rows.map(r => r.querySelector('input[type=checkbox]'));
    const amounts = rows.map(r => r.querySelector('.amount'));
    const sources = rows.map(r => r.querySelector('select'));
    const change = (node, value) => {
       node.value = value;
       node.dispatchEvent(new w.Event(node.tagName === 'SELECT' ? 'change' : 'input',{bubbles:true}));
    };
    const disabled = () => !main() && !audit() && el('copyMake').disabled && el('copyCheck').disabled;
    const layout = action => {
       const limit = d.documentElement.clientWidth;
       check(d.documentElement.scrollWidth <= limit, 'page width ' + frame.width + '/' + action);
       for (const control of d.querySelectorAll('a, button, select, .amount, pre, .switch label')) {
          const r = control.getBoundingClientRect();
          if (!r.width) continue;
          check(r.left >= -0.5 && r.right <= limit+0.5,
                'offscreen ' + frame.width + '/' + action + '/' + control.id);
          if (control.tagName === 'PRE') check(control.scrollWidth <= control.clientWidth + 1, 'command wrap');
       }
    };
    const focus = node => {
      node.focus();
      check(node === d.activeElement && node.tabIndex >= 0, 'control not focusable');
    };
    check(!el('app').hidden && rows.length === 6, 'guide initialization');
    check(rows.map(r => r.querySelector('b').textContent).join() === 'X1D,5207,TEL,M9,NC,RN', 'slot codes');
    for (const node of [...boxes,...sources,...amounts]) check(node.getAttribute('aria-label'), 'missing label');
    const clipboard = value => Object.defineProperty(w.navigator, 'clipboard', {configurable:true, value});
    // No interaction with the host clipboard. All writes go to this local array.
    const writes = [];
    clipboard({writeText: async text => writes.push(text)});
    for (const os of ['mac','win']) {
      const cmd = examples[os];
      click(os); focus(el(os)); click('sample');
      check(main() === cmd[0] && audit() === cmd[1], 'sample '+os);
      layout(os+' sample');
      click('edit'); click('clear');
      check(disabled(), 'empty selection');
      if (frame.clientWidth <= 820) {
        check(el('jump').offsetWidth, 'narrow-screen jump missing');
        click('jump');
        check(d.activeElement === el('status'), 'jump to validation');
      }
      focus(boxes[4]); boxes[4].click(); focus(sources[4]); focus(amounts[4]);
      change(sources[4], '3'); change(amounts[4], '075.000000');
      check(main() === cmd[2] && audit() === cmd[3], 'manual slot '+os);
      click('example');
      check(main() === cmd[2] && audit() === cmd[3], 'recipe shortcut '+os);
      if (frame.clientWidth <= 820) {
        click('jump');
        check(d.activeElement === el('make'), 'jump to command');
      }
      focus(el('copyMake')); click('copyMake'); await Promise.resolve();
      focus(el('copyCheck')); click('copyCheck'); await Promise.resolve();
      check(writes.at(-2) === cmd[2] && writes.at(-1) === cmd[3], 'copy '+os);
      click('all');
      check((main().match(/--strength/g)||[]).length === 6, 'six strengths');
      for (let i=0; i<6; ++i) {
        change(sources[i], String((i+1)%6+1));
        change(amounts[i], '99.999999');
      }
      check((main().match(/--slot /g)||[]).length === 6, 'six replacements');
      layout(os+' edit');
      click('reset');
      check(main() === cmd[4] && audit() === cmd[5], 'reset '+os);
      check(boxes.every(b => b.disabled) && amounts.every(a => a.disabled), 'clear operation isolated');
      layout(os+' reset');
      click('restore');
      check(main() === cmd[6] && audit() === cmd[7], 'restore '+os);
      layout(os+' restore');
      click('verify');
      for (const [i,radio] of Array.from(d.querySelectorAll('#dest input')).entries()) {
        focus(radio); radio.click();
        check(!main() && el('build').hidden && el('copyMake').disabled && audit() === cmd[i*2+1],
              'read-only verification '+i);
      }
      layout(os+' verify');
    }
    if (frame === document.querySelector('iframe')) {
      click('edit'); click('clear'); boxes[0].click();
      for (const value of invalid) {
        change(amounts[0], value);
        check(disabled() && amounts[0].getAttribute('aria-invalid') === 'true', 'invalid strength '+value);
      }
      change(amounts[0], '0.000001');
      check(main().includes('--strength 1=0.000001 ') && el('status').textContent.includes('舍入'), 'precision');
      change(amounts[0], '0');
      check(main().includes('--strength 1=0 ') && el('status').textContent.includes('清空残差'), 'zero');
      const option = new w.Option('other','../../foreign');
      sources[0].add(option); change(sources[0], option.value);
      check(disabled() && sources[0].getAttribute('aria-invalid') === 'true', 'unknown source');
      click('clear'); click('all');
      amounts.forEach(a => change(a,'0.5'));
      check(disabled() && el('status').textContent.includes('归零'), 'rounding all');
      amounts.forEach(a => change(a, '0'));
      check(!disabled() && (main().match(/=0 /g)||[]).length === 6, 'zero all');
      change(amounts[0], '0.78125');
      check(disabled(), 'tie to even');
      change(amounts[0], '0.781251');
      check(!disabled(), 'above tie');
      change(sources[0], '6');
      check(disabled(), 'remapped rounding');
      change(amounts[0], '0.793651');
      check(!disabled(), 'RN above tie');
      click('example');
      const count = writes.length;
      amounts[4].value = 'bad';
      click('copyMake');
      check(disabled() && writes.length === count, 'stale content copied');
      click('sample'); click('mac');
      clipboard(undefined); click('copyMake');
      check(w.getSelection().toString() === main() && el('feedback').textContent.includes('⌘'), 'manual mac');
      click('win');
      clipboard({writeText: async () => { throw new Error('denied'); }});
      click('copyCheck'); await new Promise(r => setTimeout(r,0));
      check(w.getSelection().toString() === audit() && el('feedback').textContent.includes('Ctrl'), 'manual win');
      let finished;
      clipboard({writeText: () => new Promise(resolve => {finished = resolve;})});
      click('copyMake'); click('reset'); finished(); await new Promise(r => setTimeout(r,0));
      check(!el('feedback').textContent, 'late copy acknowledged on another action');
      check(!w.performance.getEntriesByType('resource').length, 'unexpected external resource');
    }
    widths.push(frame.clientWidth);
  }
  finish({widths,commands:examples.mac.length+examples.win.length,rejected:invalid.length,
          copy_fallback:true,stale_copy_blocked:true,rounding:true});
 } catch(e) { finish({failure: String(e)}); }
});
"""


def harness(path):
    view = html.escape(source(path), quote=True)
    expected = json.dumps(documented_commands()).replace('<', r'\u003c')
    invalid = json.dumps(INVALID).replace('<', r'\u003c')
    frames = ''.join(f'<iframe width="{w}" height="2800" srcdoc="{view}"></iframe>' for w in WIDTHS)
    return ('<!doctype html><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            'style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; frame-src \'self\'">'
            '<body>' + frames + '<script>const examples=' + expected + ',invalid=' + invalid +
            ';' + TESTS + '</script></body>')


def verify(chrome, page=PAGE):
    require(chrome.is_file(), 'Chrome executable not found')
    with tempfile.TemporaryDirectory(prefix='r2-guide-', ignore_cleanup_errors=True) as folder:
        tmp = Path(folder)
        local = tmp / 'guide-test.html'
        local.write_text(harness(page), encoding='utf-8')
        proc = subprocess.run([
            str(chrome.resolve()), '--headless=new', '--disable-background-networking',
            '--host-resolver-rules=MAP * ~NOTFOUND', '--disable-default-apps',
            '--no-first-run', '--no-default-browser-check', '--disable-sync',
            '--disable-component-update', '--disable-extensions', '--disable-gpu',
            '--user-data-dir=' + str(tmp/'profile'), '--virtual-time-budget=12000',
            '--dump-dom', local.as_uri(),
        ], capture_output=True, timeout=80)
        dom = proc.stdout.decode('utf-8', errors='replace')
        marker = '<output id="checked">'
        require(proc.returncode == 0 and dom.count(marker) == 1,
                f'Local guide check did not finish (Chrome exit {proc.returncode})')
        report = json.loads(html.unescape(dom.split(marker)[1].split('</output>', 1)[0]))
        require(report == dict(widths=list(WIDTHS), commands=16, rejected=len(INVALID),
                               copy_fallback=True, stale_copy_blocked=True, rounding=True),
                'Browser check: ' + str(report)[:220])
        return report


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--chrome', type=Path, required=True, help='Installed Chrome executable')
    cli.add_argument('--page', type=Path, default=PAGE, help='Local copy of the unchanged Start-R2.html')
    options = cli.parse_args()
    print(json.dumps(verify(options.chrome, options.page), sort_keys=True))

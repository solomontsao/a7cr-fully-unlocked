"""Exercise the two distributed pages with local samples in isolated headless Chrome."""
import argparse
import base64
import html
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.package_sd_260_continuity import NAME, FOLDER
from tools.sd_lut.native_bin import enable_profile21
from tools.native_recipe.continuity_boot import ACTIVE, NEUTRAL, require

TESTER=r"""
const finish=value=>{ document.body.innerHTML='<output id="result"></output>';
 document.querySelector('output').textContent=JSON.stringify(value); };
const check=(value,msg)=>{ if(!value) throw new Error(msg); };
window.addEventListener("load", async()=>{
try{
const tested=[];
for(const f of document.querySelectorAll(".traffic")){
 const d=f.contentDocument;
 check(d.documentElement.scrollWidth<=f.clientWidth,"horizontal overflow");
 for(const [i,bytes] of [55680,165240,75504,75504,168552,140280].entries()){
  d.querySelector('label[for="s'+i+'"]').click();
  const slots=Array.from(d.querySelectorAll("article")).filter(p=>p.offsetHeight);
  check(slots.length===1 && slots[0].classList.contains("c"+i),"panel");
  check(slots[0].querySelectorAll("li").length===17,"cells");
  check(slots[0].querySelectorAll(".write").length===[4,17,5,5,17,13][i],"writes");
  check(slots[0].querySelectorAll("strong")[1].textContent.includes(bytes.toLocaleString("en-US")),"bytes");
 }
 tested.push(f.clientWidth);
}
const f=document.querySelector("#bin"), app=f.contentWindow, d=f.contentDocument;
const records=[];
const make=(k,v)=>new File([Uint8Array.from(atob(v),x=>x.charCodeAt(0))],k+'.BIN');
for(const [k,raw] of Object.entries(inputs)){
 await app.loadFile([make(k,raw)]);
 const visible=!d.querySelector('#panel').hidden;
 const pictures=d.querySelectorAll('#rows canvas').length;
 const digest=d.querySelector('#hash').textContent;
 if(k==='active'||k==='reset'){
  check(visible && pictures===24 && digest===hashes[k],"accepted sample "+k);
  check(d.querySelectorAll('#rows tr').length===6,"slot count");
  check(d.querySelector('#summary').textContent.includes(k==='active'?'6 / 6':'0 / 6'),"slot type");
 } else check(!visible && !pictures && !digest && d.querySelector('#status').textContent,"invalid sample "+k);
 records.push(k);
}
const slow=app.loadFile([make('slow',inputs.active)]);
await app.loadFile([make('last',inputs.reset)]);
await slow;
check(d.querySelector('#hash').textContent===hashes.reset,"old file superseded new");
d.querySelector('#clear').click();
check(!d.querySelector('#rows').children.length && d.querySelector('#panel').hidden,"clear");
finish({panels:tested,records,late_file_rejected:true,cleared:true});
}catch(e){finish({failure:String(e)});}
});
"""


def harness():
    with ZipFile(io.BytesIO((FOLDER/(NAME+'.zip')).read_bytes())) as z:
        read=lambda k:z.read(NAME+'/'+k)
        active=read('A7CR6.BIN')
        inputs=dict(active=active,reset=read('six-reset-r2.BIN'),
                    other=enable_profile21(active)[0],broken=active[:-1])
        encoded=json.dumps({k:base64.b64encode(v).decode('ascii') for k,v in inputs.items()})
        view=html.escape(read('A7CR-2.60-traffic.html').decode('utf-8'),quote=True)
        check=html.escape(read('A7CR-2.60-check.html').decode('utf-8'),quote=True)
        frames=''.join(f'<iframe class="traffic" width="{w}" height="2050" srcdoc="{view}"></iframe>'
                       for w in (390,768,1180))
        return ('<!doctype html><meta charset="utf-8"><body>'+frames+
                f'<iframe id="bin" width="1180" height="1700" srcdoc="{check}"></iframe>'+
                '<script>const hashes='+json.dumps(dict(active=ACTIVE,reset=NEUTRAL))+
                ';const inputs='+encoded+';'+TESTER+'</script></body>')


def verify(binary):
    require(binary.is_file(),'Chrome not found')
    with tempfile.TemporaryDirectory(prefix='r2-html-',ignore_cleanup_errors=True) as dirname:
        p=Path(dirname)
        page=p/'checks.html'
        page.write_text(harness(),encoding='utf-8')
        proc=subprocess.run([str(binary),'--headless=new','--disable-background-networking',
             '--disable-default-apps','--no-first-run','--no-default-browser-check','--disable-sync',
             '--disable-component-update','--disable-extensions','--disable-gpu',
             '--user-data-dir='+str(p/'ephemeral'),'--virtual-time-budget=12000',
             '--dump-dom',page.as_uri()],timeout=80,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        output=proc.stdout.decode('utf-8',errors='replace')
        mark='<output id="result">'
        require(proc.returncode==0 and output.count(mark)==1,'Local page test did not complete')
        result=json.loads(html.unescape(output.split(mark,1)[1].split('</output>',1)[0]))
        require(result==dict(panels=[390,768,1180],records=['active','reset','other','broken'],
                             late_file_rejected=True,cleared=True),'Browser check: '+str(result)[:160])
        return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chrome',type=Path,required=True)
    print(json.dumps(verify(parser.parse_args().chrome),sort_keys=True))

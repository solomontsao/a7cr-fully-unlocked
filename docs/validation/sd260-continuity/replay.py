"""Pair a clean second run with the first. No device access or compiler needed."""
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT))
from tools.native_recipe.continuity_evidence import COUNTS
from tools.native_recipe.continuity_boot import record_hash,require
from tools.native_recipe.continuity_sink_audit import check_output

GROUPS={'route':('joint',),'composed':('complement','pool'),'transport':('ipc','ipc_faults','ipc_sdk','reset'),
        'color':('isp','isp_audit','isp_route_audit'),'drain':('sdk','snapshot','sink','video'),
        'queue':('video_delayed','video_drive','video_timer','video_paths')}
TOTAL={'route':14,'composed':15,'transport':54,'color':136,'drain':46,'queue':5}


def normalize(name,value):
    try:
        x=json.loads(value)
    except json.JSONDecodeError:
        return value
    if name=='continuity_threads':
        require(len(x)==5,'Repeat count')
        for row in x:
            require(set(row)=={'published','consumed','coalesced','retries'} and
                    all(type(y) is int and y>=0 for y in row.values()) and
                    row['published']==row['consumed']+row['coalesced']==100000 and
                    row['coalesced']>=126 and row['consumed']>=2,'Thread totals')
        return dict(repeats=5,total=500000)
    if name=='continuity_sink':
        require(len(x)==1,'One optimization per record')
        key,=x.keys()
        check_output(x[key])
        x[key]['races']={'both_orders_total':192}
    return x


def inventory(paths,second):
    tests,properties,headers={},Counter(),defaultdict(set)
    for path in paths:
        raw=path.read_bytes()
        data=gzip.decompress(raw) if path.suffix=='.gz' else raw
        root=ET.fromstring(data)
        suite,=root.findall('testsuite')
        cases=suite.findall('testcase')
        if second:
            key=path.name.split('.')[0].removeprefix('replay-')
            count=TOTAL[key]
        else:
            count=COUNTS[path.name]
        require(int(suite.get('tests'))==len(cases)==count,'Suite count '+path.name)
        require(not any(int(suite.get(k,0)) for k in ('skipped','errors','failures'))
                and not any(suite.findall('.//'+k) for k in ('error','failure','skipped')),
                'A case did not run successfully')
        for h in suite.findall('./properties/property'):
            headers[h.get('name')].add(record_hash(normalize(h.get('name'),h.get('value'))))
        for c in cases:
            name=c.get('classname')+'::'+c.get('name')
            require(name not in tests,'Duplicate case '+name)
            if second:
                group=c.get('classname').split('.')[1].removeprefix('test_sd260_continuity_')
                require(group in GROUPS[key],'Unexpected group '+name)
            props=[]
            for item in c.findall('./properties/property'):
                tag=item.get('name')
                props.append([tag,record_hash(normalize(tag,item.get('value')))])
                properties[tag]+=1
            tests[name]=record_hash(sorted(props))
    require(all(len(v)==1 for v in headers.values()),'Conflicting suite bindings')
    return tests,dict(properties),{k:next(iter(v)) for k,v in headers.items()}


def verify(paths):
    a,pa,ha=inventory([HERE/f for f in COUNTS],False)
    b,pb,hb=inventory(paths,True)
    require(set(a)==set(b) and len(a)==sum(TOTAL.values())==270, 'Case names differ')
    different=sorted(k for k in a if a[k]!=b[k])
    require(not different,'Evidence changed: '+str(different[:7]))
    require(pa==pb and ha==hb,'Suite inputs or record counts differ')
    return dict(tests=len(a),groups=TOTAL,headers=len(ha),properties=sum(pa.values()),
                paired_digest=record_hash(a),normalized_concurrency_cases=4,
                firmware_execution_on_camera=False,replay_host='desktop',
                additional_independent_cases=0)


if __name__=='__main__':
    if len(sys.argv)>1:
        result=verify([Path(p) for p in sys.argv[1:]])
    else:
        result=verify([HERE/'replay'/('replay-'+g+'.xml.gz') for g in GROUPS])
        require(result==json.loads((HERE/'replay/summary.json').read_bytes()),'Summary changed')
    print(json.dumps(result,sort_keys=True,indent=2))

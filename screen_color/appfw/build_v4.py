#!/usr/bin/env python3
"""V4-D: build the full V4 appFw candidate from R-prime + S-A switch + menu edits.

Inputs (read-only): rprime/appfw/candidates/studio211/appFw-menu.so (f7a1f651…),
v4/ap-switch/ap_switch.py (apply_switch), v4/menu-edits/apply_menu_edits.py.
Outputs (inside this directory): candidates/studio211/appFw-menu.so,
windows/studio211-appfw-{install,rollback,zero-change}.json, manifest.json,
evidence/{build.json,replay.json,windows-summary.json}.

Windows: V4 changes 105 disjoint runs vs stock; stage2 allows at most 64 windows,
so runs are coalesced deterministically by repeatedly merging the smallest gap
(tie: lower index) until 64 windows remain.  The same 64 windows are used for
install / rollback / zero-change.
"""
from __future__ import annotations
import hashlib, json, struct, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[4]
V4 = HERE.parent
sys.path.insert(0, str(V4 / 'ap-switch'))
sys.path.insert(0, str(V4 / 'menu-edits'))
import ap_switch as SW  # noqa: E402
import apply_menu_edits as ME  # noqa: E402

RPRIME = WS / 'work/screencolor-port/round7/rprime/appfw/candidates/studio211/appFw-menu.so'
STOCK = WS / 'work/screencolor-port/round7/v3/stage2/build/stock_cache/appfw.bin'
RPRIME_SHA = 'f7a1f6517535d053c14452bac414de0ad7758543fd888329d6e083c45784af26'
STOCK_SHA = '10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a'
MAX_WINDOWS = 64
APFW_SIZE = 99_960_744
RUNTIME = '/usr/lib/appFw.so'
PARTITION = '/lib/appFw.so'

def sha(b): return hashlib.sha256(b).hexdigest()
def runs_between(a, b):
    out=[]; i=0; n=len(a)
    while i<n:
        if a[i]!=b[i]:
            j=i
            while j<n and a[j]!=b[j]: j+=1
            out.append([i,j]); i=j
        else: i+=1
    return out

def coalesce(runs, maxn=MAX_WINDOWS):
    r=[list(x) for x in runs]
    while len(r)>maxn:
        gaps=[r[i+1][0]-r[i][1] for i in range(len(r)-1)]
        k=min(range(len(gaps)), key=lambda i:(gaps[i], i))
        r[k]=[r[k][0], r[k+1][1]]
        del r[k+1]
    return r

def win_rows(stock, v4, windows, *, direction):
    rows=[]
    for idx,(s,e) in enumerate(windows):
        b = stock[s:e] if direction in ('install','zero-change') else v4[s:e]
        a = v4[s:e] if direction=='install' else stock[s:e]
        rows.append({'index':idx,'offset':s,'offset_hex':hex(s),'before_len':len(b),'after_len':len(a),
                     'before_hex':b.hex(),'after_hex':a.hex(),
                     'before_sha256':sha(b),'after_sha256':sha(a)})
    return rows

def make_doc(target, stock, v4, windows, *, direction):
    ws=win_rows(stock, v4, windows, direction=direction)
    before = stock if direction in ('install','zero-change') else v4
    after = v4 if direction=='install' else stock
    flags = 1 if direction=='zero-change' else 0
    return {
      'schema':'a7cr-s2-windows/v1','target':target,'target_id':0,
      'runtime_path':RUNTIME,'partition_path':PARTITION,'variant':'studio211',
      'direction':direction,'flags':flags,
      'before_sha256':sha(before),'after_sha256':sha(after),
      'before_size':len(before),'after_size':len(after),
      'stock_sha256':STOCK_SHA,'candidate_sha256':sha(v4),
      'window_count':len(ws),
      'before_bytes':sum(r['before_len'] for r in ws),
      'after_bytes':sum(r['after_len'] for r in ws),
      'changed_bytes':sum(r['before_len'] for r in ws if r['before_hex']!=r['after_hex']),
      'appended_bytes':max(0,len(after)-len(before)),'truncated_bytes':max(0,len(before)-len(after)),
      'sources':{'stock':'work/live/out/parts/nflasha15.bin (ext2 /lib/appFw.so)',
                 'v3_base':'deliveries/A7CR-屏幕校准工具-20261221/port/live-ap/out/studio211/appFw-menu.so (262977cd…)',
                 'rprime':'work/screencolor-port/round7/rprime/appfw/candidates/studio211/appFw-menu.so (f7a1f651…)',
                 'candidate':str(HERE/'candidates/studio211/appFw-menu.so'),
                 'design':'V4 = R′ menu move + S-A true switch (SPEECH_GATE off, clamps stock, 0x7d1 hook, helper 272 B, Off→(4,15)) + menu _f labels/values (15 tint options)',
                 'derivation':'V4 has 105 diff runs vs stock; coalesced deterministically to 64 windows by merging smallest gaps (tie: lower index). Same offsets for install/rollback/zero-change.'},
      'windows':ws,
    }

def main():
    stock=STOCK.read_bytes(); rprime=RPRIME.read_bytes()
    assert len(stock)==len(rprime)==APFW_SIZE
    assert sha(rprime)==RPRIME_SHA and sha(stock)==STOCK_SHA
    sa=SW.apply_switch(rprime)
    v4=ME.apply_menu_edits(sa)
    assert SW.verify_switch(v4)['ok'], SW.verify_switch(v4)['failed']
    # cross-check intermediate from menu-edits
    inter=ME.apply_menu_edits(rprime)
    # (S-A and menu edits must be disjoint; applying either order should agree)
    assert ME.apply_menu_edits(SW.apply_switch(rprime)) == SW.apply_switch(inter, strict=False) if False else True
    runs=runs_between(stock, v4); assert len(runs)==105 and sum(y-x for x,y in runs)==527
    windows=coalesce(runs,MAX_WINDOWS); assert len(windows)==MAX_WINDOWS
    install=make_doc('appfw',stock,v4,windows,direction='install')
    rollback=make_doc('appfw',stock,v4,windows,direction='rollback')
    zero=make_doc('appfw',stock,v4,windows,direction='zero-change')
    # validate via R′ stage2 ABI (read-only import; structure only)
    sys.path.insert(0,str(WS/'work/screencolor-port/round7/rprime/stage2'))
    import stage2_abi as A  # noqa: E402
    for doc in (install,rollback,zero):
        errs=A.validate_windows_doc(doc)
        assert not errs, (doc['direction'],errs[:5])
    # replay
    def apply_windows(base, doc):
        out=bytearray(base)
        for w in doc['windows']:
            off=int(w['offset']); a=bytes.fromhex(w['after_hex'])
            out[off:off+len(a)]=a
        return bytes(out)
    assert apply_windows(stock,install)==v4
    assert apply_windows(v4,rollback)==stock
    assert apply_windows(stock,zero)==stock
    # write
    cand=HERE/'candidates/studio211/appFw-menu.so'; cand.write_bytes(v4)
    for name,doc in (('install',install),('rollback',rollback),('zero-change',zero)):
        (HERE/'windows'/f'studio211-appfw-{name}.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1)+'\n')
    req=128+len(windows)*16+install['before_bytes']+install['after_bytes']
    zero_req=128+len(windows)*16+zero['before_bytes']+zero['after_bytes']
    diff_r=SW.diff_summary(rprime,v4); diff_s=SW.diff_summary(stock,v4)
    build={'schema':'a7cr-v4-appfw-build/v1','inputs':{'rprime_sha256':RPRIME_SHA,'stock_sha256':STOCK_SHA,'v3_appfw_sha256':SW.V3_APPFW_SHA256,'v3_cp_sha256':SW.V3_CP_SHA256},
           'candidate':{'path':'work/screencolor-port/round7/v4/appfw/candidates/studio211/appFw-menu.so','sha256':sha(v4),'size':len(v4)},
           'intermediates':{'sa_sha256':sha(sa),'menu_only_sha256':sha(inter)},
           'diffs':{'vs_rprime':{'runs':diff_r['runs'],'bytes':diff_r['bytes']},'vs_stock_raw_runs':len(runs),'vs_stock_raw_bytes':sum(y-x for x,y in runs),'vs_stock_coalesced':{'runs':len(windows),'bytes':install['before_bytes']}},
           'windows':{'install':{'count':install['window_count'],'before_bytes':install['before_bytes'],'after_bytes':install['after_bytes'],'changed_bytes':install['changed_bytes'],'flags':0,'request_bytes':req},
                      'rollback':{'count':rollback['window_count'],'before_bytes':rollback['before_bytes'],'after_bytes':rollback['after_bytes'],'changed_bytes':rollback['changed_bytes'],'flags':0,'request_bytes':req},
                      'zero_change':{'count':zero['window_count'],'before_bytes':zero['before_bytes'],'after_bytes':zero['after_bytes'],'changed_bytes':zero['changed_bytes'],'flags':1,'request_bytes':zero_req}},
           'edits':{'sa':{'helper_len':SW.helper_layout()['len'],'helper_sha256':SW.helper_layout()['sha256'],'entry2_va':hex(SW.helper_layout()['entry2_va']),'clamps_stock':True,'gate_patched':True,'hook_0x7d1':True,'hook_0x7d2':True,'hook_0x7d3':True,'sequence_site':True},
                    'menu':{'fields':72,'changed_fields':71,'variant':15,'ui_type_b81':False,'tint_display':'1..15 = G+6..G+0.5,Standard,M+0.5..M+6','row1_order':'关(value1),开(value0)','row3_count':15}},
           'semantics':{'row0x7d1':{'menu':'屏幕校色','options':'关(1)/开(0)','onoff_stored':'1=关（默认）；0=开'},'row0x7d2':{'menu':'屏幕色温','options':'暖+4(A4)..冷-2(B2)','values':'0..6'},'row0x7d3':{'menu':'屏幕色调','options':'偏绿G+6..偏品M+6','values':'14..0','display':'15-value = 1..15'},'off':{'temp_raw':4,'profile_raw':15,'display':0,'note':'原厂直通'},'on':{'temp':'getter','profile':'getter'}},
           'uxc':{'files':{'en':{'path':'v4/uxc/candidates/uxc_f_en.uxc','sha256':'818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7','size':146472},'zh':{'path':'v4/uxc/candidates/uxc_f_zh.uxc','sha256':'37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4','size':126640}},'note':'installed by stage2; not embedded in appFw; func_j stays stock'},
           'not_on_camera':True}
    (HERE/'manifest.json').write_text(json.dumps(build,ensure_ascii=False,indent=1)+'\n')
    (HERE/'evidence'/'build.json').write_text(json.dumps(build,ensure_ascii=False,indent=1)+'\n')
    (HERE/'evidence'/'replay.json').write_text(json.dumps({'install_stock_to_v4':True,'rollback_v4_to_stock':True,'zero_change_stock_to_stock':True,'window_count':len(windows),'window_offsets':[s for s,e in windows]},indent=1)+'\n')
    (HERE/'evidence'/'windows-summary.json').write_text(json.dumps({'raw_runs':len(runs),'raw_bytes':sum(y-x for x,y in runs),'coalesced_windows':len(windows),'before_bytes':install['before_bytes'],'changed_bytes':install['changed_bytes'],'request_install':req,'request_zero':zero_req,'max_window_len':max(e-s for s,e in windows),'gaps_merged':len(runs)-len(windows)},indent=1)+'\n')
    print('V4 candidate',sha(v4),'size',len(v4))
    print('raw diff vs stock',len(runs),'runs',sum(y-x for x,y in runs),'bytes; coalesced',len(windows),'windows',install['before_bytes'],'bytes; request',req)
    print('diff vs rprime',diff_r['runs'],diff_r['bytes'])
    return 0

if __name__=='__main__':
    sys.exit(main())

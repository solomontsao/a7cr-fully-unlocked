"""Cross-check the published *projections* of desktop reset runs.

No private board model, original application, raw trace, clock or device is
available to this verifier. Equal paths through the simulator are not extra
independent trials. A stop is an observation to preserve, never a pass for
the corresponding hardware operation.
"""
from collections import Counter
from .continuity_boot import (CP, AP, CASES, JOINT, ap_choice, grant, after_grant,
                              require, valid_sha, record_hash)

WINDOW = {
    'active':'02f7779a7f88149627a911f78c55e85afef5bef2782c3510d17f6f7542058a21',
    'neutral':'3de8f28287d103465a6972af144746ec7c175085df270163b9493e6095e38895',
}
BOUNDARY = {
    'activate': ('081cfee7395dceaa7ff58ac18180edd38ad5773a2eac6ccec12f4890a5d8b8ac',
                 '83ab3e8e73ae65a034f8279017737dddccad0777a0fa1517ced2490110590346',
                 '24e2b87247fc7df5b0f7e0a34569ad79e9b6f0ef9323f7c6fd0ea7515d212061'),
    'neutralize': ('dd62de5e825358d75772e3799de9205ebb86c43c3229829b2cbc1cb4e55d1250',
                   '64e70214bde1d8f2c2e7110af82a4fe9d85a1c87099b3adada4f97f140d85f29',
                   '2e49d352a99543e371b1e43650426e3b9df1e53ea5283420c3ef4841f4280b9a'),
}
# (pulse count, POST entries, unmatched POST frame numbers, end condition)
STOP = {
    '-': [], 'S': [dict(core=2,pc='0x4bf51e',address='0x0',bytes=4)],
    'E': [dict(core=0,pc='0x4d0280',address='0x6e',bytes=2)],
    'L': [dict(core=3,pc='0xba6210',address='0xf3c92048',bytes=4)],
    'T': [dict(core=2,pc='0xba6d9c',address='0xf3e9000c',bytes=4)],
}
# Order within each scene is 2.53, the 2.60 experiment and 2.70.
SCENES = {
    'idle': ('unstimulated',None,(92,90,[3],'-'),(92,89,[],'-'),(92,89,[],'-')),
    'long': ('unstimulated',None,(550,548,[3],'-'),(550,547,[],'-'),(550,547,[],'-')),
    'movie': ('message_movie',4,(28,25,[3],'-'),(28,25,[],'-'),(28,25,[],'-')),
    'still': ('message_still',4,(34,32,[3],'S'),(35,31,[],'S'),(35,31,[],'S')),
    'early': ('message_still',490,(522,520,[3,498,499],'S'),(502,498,[],'E'),(523,519,[],'S')),
    'late': ('message_still',510,(550,548,[3,518,518],'-'),(523,519,[],'L'),(522,518,[],'T')),
}
VERSIONS = ('253','260','270')
ACK = {'long':'lost','movie':'late'}
# AP decisions are verified separately. Only the independently invoked CP
# replay is compared between accepted and withheld offers.
EXCEPTIONS = ('ap','approval','after_reset','offer','trace_sha256','cp_sha256')


def plan():
    """Map canonical public keys to scenario, version, worker, case and guard."""
    p = {}
    for n in SCENES:
        for v in ('253','270'):
            p[n+'/'+v] = n,v,None,None,None
        s = 'routing' if n in ('idle','movie','still') else 'sdk'
        for item in (list(CASES) if n=='idle' else (
                ['activate','empty-card'] if n in ('movie','still') else ['activate'])):
            p[n+'/base/'+item] = n,'260',s,item,None
        for kind in ('header','full'):
            if kind=='header' and n in ('early','late'):
                continue
            for item in (['activate','neutralize'] if n=='idle' or kind=='full' else ['activate']):
                p[n+'/'+kind+'/'+item] = n,'260','sdk',item,kind
    for s in ('routing','sdk'):
        p['idle/profile/'+s] = 'idle','260',s,'activate',None
    return p


def check(row, spec):
    n,ver,s,case,kind = spec
    require(row['version'] == ver and row['quanta'] == 40000 and
            all(row[k] is False for k in ('platform_ipc','isp_latch','full_boot','camera_io'))
            and row['host_file_replay'] is True, 'Scope or CPU schedule')
    for k in ('cp_sha256','state_sha256','trace_sha256','post_evidence','lease_evidence','sync_evidence'):
        require(valid_sha(row[k]), 'Digest')
    require(len(row['contexts'])==len(row['instructions'])==4 and
            len(set(row['contexts']))==4 and all(map(valid_sha, row['contexts']))
            and all(type(q) is int and q>0 for q in row['instructions']), 'Core evidence')
    cp = row['cp_sha256']
    if s is None:
        require(cp==CP[ver] and row['ap'] is None and row['offer']=='archived-control', 'Control')
    else:
        app = row['ap']
        require(app['case']==case and app['ap_sha256']==AP[s] and app['sdk_provider']=='emulated'
                and app['cp_window_sha256']==WINDOW[CASES[case][1]], 'AP and case')
        require(row['offer']==ap_choice(app,cp) and (cp in JOINT.values())==bool(kind),
                'CP activation or withheld offer')
    approval = row['approval']
    if kind:
        grant(approval, ACK.get(n,'delivered'), cp, app['input_sha256'])
        require(after_grant(approval,row['after_reset'],app)==kind, 'Reset evidence')
        a,b,c = BOUNDARY[case]
        require(approval['manifest']==b and app['offer_sha256']==c and
                (kind!='full' or approval['state_before']==a), 'Snapshot or startup changed')
    else:
        require(approval is None and row['after_reset'] is None, 'Unexpected admission')
    ref = SCENES[n]
    pulses,posts,missing,stop = ref[2+VERSIONS.index(ver)]
    require((row['procedure'],row['local_request_at'])==ref[:2] and row['pulses']==pulses and
            row['checkpoints']==pulses+1 and row['tick_end']>0, 'Wrong schedule')
    require(row['post_enter']==posts and row['post_match']==posts-len(missing)
            and row['post_rejected_frames']==missing, 'POST discrepancy')
    require(row['faults']==STOP[stop] and
            row['end']==('guest-stop' if stop!='-' else 'reference horizon'), 'Stop discrepancy')
    old = ver=='253'
    require(row['gate_before']==([0]*6 if old else list(range(6))) and
            row['gate_end']==(0 if old else 6) and row['pool_open_samples']==0, 'Pool or gates')
    require((row['issued'],row['returned'],row['pending_at_end'],row['admission_serial'],
             row['publication_epoch']) == ((0,0,0,None,None) if old else (posts,posts-1,1,0,0)),
            'Lease balance, admission, or publication')
    sync = row['sync_first']
    require(all(type(x) is int and x>0 for x in sync.values()), 'Sync rows')
    if n in ('idle','long'):
        require(not sync, 'Unexpected condition before request')
    elif n=='movie':
        require(sync=={'0x8145/0/262/256':23}, 'Movie comparison')
    else:
        require(sync.get('0x8147/0/261/256')==1, 'Still comparison')


def validate(rows):
    expected = plan()
    require(set(rows)==set(expected), 'Missing control or unexpected recording')
    for name,spec in expected.items():
        try:
            check(rows[name],spec)
        except (KeyError,TypeError,ValueError) as e:
            raise ValueError(f'{name} projection: {e}') from e
        n,ver,_,case,kind = spec
        if ver!='260':
            continue
        reference = rows[n+'/base/activate']
        value = rows[name]
        def observed(d):
            return {k:v for k,v in d.items() if k not in EXCEPTIONS}
        require(record_hash(observed(value))==record_hash(observed(reference)),
                'Execution changed within scenario '+name)
        if kind=='header':
            other = rows[n+'/full/'+case]
            require(value['trace_sha256']==other['trace_sha256'], 'Header/full replay divergence')
            small = {k:v for k,v in other['approval'].items()
                     if k not in ('packet_bytes','manifest_bytes','packet_sha256','state_before','state_bytes')}
            require(small==value['approval'], 'Receiver replay divergence')
    selected = [r for r in rows.values() if r['approval']]
    return dict(projections=len(rows), distinct_trace_hashes=len({r['trace_sha256'] for r in rows.values()}),
                distinct_context_tuples=len({tuple(r['contexts']) for r in rows.values()}),
                stops=sum(bool(r['faults']) for r in rows.values()), scenes=len(SCENES),
                scenarios_ending_with_stop={n:[v for i,v in enumerate(VERSIONS) if row[i+2][-1]!='-']
                    for n,row in SCENES.items()},
                checked_packets=sum('packet_sha256' in r['approval'] for r in selected),
                full_input_pairs=sum(n+'/full/neutralize' in rows for n in SCENES),
                ack_paths=dict(Counter(r['approval']['transport']['final_ack'] for r in selected)),
                reached_managed_publication=False, independent_receiver=False,
                installable=False, physical_acceptance=False)

"""Check the 2.60 software-publication replay ledger. No device or firmware I/O.

The public path checks the redacted evidence. --lab can reproduce that projection
from *completed* authorized lab logs. It never opens a partition or runs a CPU.
Unknown observations are failures, never zero-valued hardware receipts.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct

ARCHIVE = Path(__file__).resolve().parents[2]/'docs/validation/sd260-firstframe/cold.json'
TESTS = {
    'activation': 'finalBoth302', 'native-reset': 'finalBack302',
    'activation-frame': 'first302carry', 'reset-frame': 'first302clear',
    'no-mode-or-algorithm': 'finalNone', 'mode-only': 'finalMode302',
    'algorithm-only': 'finalAvailable', 'no-pool': 'finalWithout302',
    'no-selector': 'finalNoSelect302', 'no-start': 'finalNoStart302',
}
VERSION = 'sd260-firstframe/1'
INPUTS = ('c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3',
          '30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e')
CP_INPUTS = ('52a68dae017adc5508e7dddc6d7be6983953042489b4185d33f95e198b06bfc9',
             'ecf416580e9a6dbc6011b1b34bdc3f71d47e7735f6a100813040091effed1ef8')
WORKER = 'b6510c09c3e4c8f1c4b6a0d85749dd1c75dfef926a14837a5eea9fcaa6217831'
PAYLOAD = '668df64f35b376ea9f54644cf6b26ec481778d89ef86ad980dbfa65642e84918'
METRICS = dict(camera_io=False, hardware_acceptance=False, physical_ipc=False,
               independent_isp_completion=False, independent_isp_reset=False,
               all_async_readers=False, real_sdk_recovery=False, dat=False)
SCHEDULE = ('apmovie', 'native', 'open', 'factory', 'copy', 'hold', 'drop', 'epoch', 'readable')
IDENTITY = struct.pack('<3I', 0x402f0005, 0x1324, 253)
DIGEST = lambda b: sha256(b).hexdigest()


def need(condition, why):
    if not condition:
        raise ValueError(why)


def exact(actual, expected, why):
    # JSON equality distinguishes 1, 1.0 and true.
    def canon(v):
        return json.dumps(v, sort_keys=True, allow_nan=False)
    need(canon(actual)==canon(expected), why)


def pick(record, names):
    return {name:record[name] for name in names.split()}


def verify_digest(s):
    need(isinstance(s,str) and len(s)==64 and set(s)<=set('0123456789abcdef'), 'digest')


def read(file):
    return json.loads(Path(file).read_bytes())


def decoded_state(observation):
    state = struct.unpack('<192I',bytes.fromhex(observation['state']))
    return dict(pulse=observation['frame'],serial=state[1],worker_epoch=state[2],
                returned=state[6:8],request_restore=state[14],native=state[15],
                leased=state[18],commit=state[25],status=state[36],error=state[37],
                policy=state[40],marks=state[55:60],routes=state[91],
                main=state[92],published=state[109],copies_in_flight=state[112],
                copies_returned=state[113],pool=state[148],pool_bytes=state[147],
                shared=state[153],startup=state[188])


def extract(folder):
    """Allow-list scalar observations. Firmware, paths and raw traces stay private."""
    folder = Path(folder)
    final = read(folder/'final.json')
    trace, = folder.glob('*-trace.json')
    end, = folder.glob('*-trace-state.bin')
    z, state = read(trace), end.read_bytes()
    app, link = read(folder/'ap.json'), read(folder/'bridge.json')
    exact([len(state),z['state_bytes'],DIGEST(state)], [768,768,z['state_sha256']], 'final state')
    exact([final['stamp'],app['cp_frozen'],link['loaded_sha256']],[z['sha256']]*3,'independent load')
    exact([z['ver'], z['unicorn'],z['order'],z['invalid'],z['hardware_acceptance']],
          ['260','2.1.4','0123',[],'pending'],'CPU recording')
    if z.get('limit')=='reference horizon':
        need(z['mmio'].get('error') is None, 'hidden peripheral error')
        stop='observation-limit'
    else:
        exact(z['mmio']['error'],['unmodeled MMIO',[2,'R','0xf300b050',4,'0x0','0xb60eb8']],
              'unexpected stop')
        stop='unmodeled-peripheral-read'
    pulses = z['pulses']
    need(all(p['number']==n and p['sent'] is True for n,p in enumerate(pulses)), 'pulse schedule')
    lab = z['lab']
    windows = [decoded_state(k) for k in lab['windows']]
    need(bytes.fromhex(lab['windows'][-1]['state'])==state, 'state vs end')
    ops = []
    req = lab['requests']
    for x,y in zip(req[::2],req[1::2],strict=True):
        name=x['op']
        need(name in SCHEDULE, 'unclassified request')
        exact([x['stage'],y['stage'],y['op'],y['frame']], ['call','returned',name,x['frame']],
              'unmatched or delayed call')
        code=int(y['result'],16)
        if name in ('native','apmovie'):
            exact(code,0,'message admission')
        if name in ('open','factory'):
            need(code!=0, 'null frame')
        ops.append([x['frame'],'ee-start' if name=='apmovie' else name])
    sequence=z['ap_boundary']
    original = app['application']
    exact([original[k] for k in ('icdt_init_returned','icdt_receive_called','application_requested',
          'application_init_returned','application_thread_entered')],[True]*5,'AP path')
    exact([original[k] for k in ('icdt_receive_returned','ux_returned','application_thread_returned',
          'natural_worker','physical','camera_io','media_ready','platform_ipc')],[False]*8,'AP boundary')
    exact([sequence[k] for k in ('platform_ipc','physical','application_returned','camera_ready',
          'isp_completion','reply_received_from_cp','original_prerequisite_reply_verified')],
          [False]*7,'EE wait')
    exact([original['provider'],original['icdt_last_native_call'],original['last_native_call']],
          ['host','osal_rcv_msg_tmo','uxengine_init2'],'AP dependency')
    exact([app['device_storage'],app['media_is_fixture'],app['host_callback'],
           app['verified_on_disk_in_memory']],[False,True,True,True],'storage boundary')
    selection = [bytes.fromhex(k[8]) for k in final['colour'] if k[0]>=0 and k[2]=='0x3565e4']
    need(all(packet==IDENTITY for packet in selection),'original selector')
    returns = [[k[0],int(k[4],16),k[7]] for k in final['colour'] if k[0]>=0 and k[2]=='0x35d1ee']
    transitions = [[k[0],k[3],k[4],int(k[9][0],16)] for k in final['mode_log'] if k[2]=='0x8c8d20']
    samples=[[p,int.from_bytes(bytes.fromhex(a)[:2],'little'),int.from_bytes(bytes.fromhex(b)[:2],'little')]
             for p,a,b in z.get('input_sample',())]
    algorithm=[[k['frame'],*k['external_gamma_input']] for k in z.get('controlled_gamma',())]
    held=[]
    for row in z.get('consumer_samples',()):
        view, = row['views']
        op=row['op']
        need(op in (*SCHEDULE,'observe'), 'frame action')
        part=pick(row,'frame op published active returns denied')
        if op in ('readable','epoch'):
            part.update(result=row['result'])
        part.update(pick(view,'ref link flag'))
        if view['link']:
            part.update(pick(view,'users epoch has source points_to_cell bank_refs'))
            part['payload_sha256']=view.get('payload_sha256')
        held.append(part)
    progress=z.get('diagnostic_progress')
    if progress:
        need(progress['ap_standalone'] is None and not progress['cp']['deployable'],'linked diagnostic')
        progress=dict(**pick(progress,'observation_bytes message_bytes digest action epoch ap_observed '
            'duplicate_ignored final_completion camera_io isp_confirmed real_queue ap_linked_sha256 '
            'slot bank payload_bytes external_custody serialized_observation source_sha256 '
            'actual_sha256 reference_sha256 state_sha256'),cp=pick(progress['cp'],'bytes code_sha256'))
    publications=[]
    for item in z.get('published_banks',()):
        row=pick(item,'frame epoch serial gamma_bank colour_bank bound owners has action marks '
            'stages_returned released receipts main_epoch local_epoch published source_committed '
            'captures capture_releases hardware_latched post_received source_nonnull equal_alias '
            'shared guard colour_sha256 gamma_sha256')
        row.update({k:item.get(k) for k in ('input_sha256','payload_sha256','sealed_sha256',
                                          'expected_sha256','matched')})
        publications.append(row)
    return dict(trace_sha256=DIGEST(trace.read_bytes()),final_state_sha256=z['state_sha256'],
        cores=z['instructions'],address_digests=z['instruction_address_sha256'],
        host_jit_refreshes=len(z['cache_restarts']),pulse_count=len(pulses),stop=stop,
        operations=ops,windows=windows,controller_transitions=transitions,manual_mode=samples,
        external_algorithm=algorithm,selector_calls=len(selection),selector_returns=returns,
        selector=final['selector'],master_samples=[[k[0],k[-1]] for k in final['copies'] if k[0]>=0],
        ap=pick(app,'case worker_sha256 cp_start cp_frozen raw_sha256 offer_sha256 changed_files '
                 'sdk sdk_status'), initial_requests=[original['icdt_request'],original['request']],
        ee=pick(sequence,'host_prerequisite_reply opcode bytes wait_entered request_sha256'),
        link=pick(link,'ap_steps cp_steps camera_io physical_completion platform_ipc hardware_completion '
                 'installable loaded_before_any_handshake loaded_sha256 ready_bytes offer_bytes '
                 'selector_bytes selector_sha256 software_return observed_publication osal_kernel_simulated '
                 'start_steps slot ticket kernel_events manifest_sha256 offer_sha256'),
        selected=link.get('confirmed_selector'),publish=publications,diagnostic=progress,frame_lifetime=held)


def check_lifetime(samples, reset):
    """Retirement of read admission and object lifetime are different events."""
    plan = [(6,'factory',1),(9,'observe',1),(10,'copy',1),(10,'epoch',1),
            (10,'readable',1),(10,'hold',2),(11,'observe',2),(12,'readable',2),
            (12,'drop',1),(13,'observe',1),(14,'epoch',1),(14,'readable',1),
            (14,'drop',0),(14,'epoch',0),(14,'readable',0)]
    results = {3:1,4:1,7:1,10:1,11:0,13:0,14:0}
    exact(len(samples),len(plan),'lifetime events')
    for n, (row, (frame, op, refs)) in enumerate(zip(samples,plan,strict=True)):
        bound=2<=n<12
        published=(frame>=9)+(frame>=11)+(frame>=13)
        expected=dict(frame=frame,op=op,published=published,active=0,returns=int(n>=2),
                      denied=0,ref=refs,link=int(bound),flag=0 if reset or n<2 else 129)
        if n in results:
            expected['result']=results[n]
        if bound:
            expected.update(users=1 if published==3 else 2,epoch=1,has=int(not reset),
                            source=not reset,points_to_cell=True,
                            bank_refs=([0,1],[2,1],[2,3])[published-1],
                            payload_sha256=None if reset else PAYLOAD)
        exact(row,expected,'frame copy / read / final return '+str(n))


def check_publications(row,reset,held,fallback=False):
    action=2 if reset and not fallback else 4
    marks=[6,6,0,6,6] if reset else [1,1,0,1,1]
    payload=None if reset else PAYLOAD
    diag=row['diagnostic']
    exact(len(row['publish']),3,'three releases')
    exact(row['link']['observed_publication'],3,'last release')
    exact([d['published'] for d in row['windows']], [0]*10+[1,1,2,2,3,3], 'publication order')
    exact(row['windows'][8]['marks'],marks,'first stages')
    exact(row['controller_transitions'][:5],
          [[0,768,0,0],[4,800,0,17],[5,800,17,17],[6,803,17,1],[7,770,1,3]],
          'controller transition')
    for n, p in enumerate(row['publish'],1):
        frame=7+2*n
        window=row['windows'][frame+1]
        exact([window[k] for k in ('pulse','serial','worker_epoch','returned','leased','commit',
              'status','error','policy','marks','routes','main','published','copies_in_flight',
              'copies_returned','pool','pool_bytes','shared','startup')],
              [frame,n,0,[4,4],0,1,3,0,action,marks,15,n,n,0,int(held and n>1),
               490,13107200,6480,6], 'release vs independently sampled state')
        exact([window['native'],window['request_restore']],[int(fallback),0],
              'source and pending restore during publication')
        for key in ('gamma_sha256','colour_sha256'):
            verify_digest(p[key])
        expected=dict(frame=frame,epoch=n,serial=n,gamma_bank=n%2,colour_bank=n%2,
            bound=n,owners=1,has=int(not reset),action=action,marks=marks,
            stages_returned=[4,4],released=True,receipts=15,main_epoch=n,local_epoch=n,
            published=n,source_committed=1,captures=0,capture_releases=int(held and n>1),
            hardware_latched=False,post_received=False,source_nonnull=not reset,
            equal_alias=True,shared=6480,guard=6,colour_sha256=p['colour_sha256'],
            gamma_sha256=p['gamma_sha256'],payload_sha256=payload,sealed_sha256=payload,
            expected_sha256=payload,input_sha256=None if reset else diag['source_sha256'],
            matched=None if reset else True)
        exact(p,expected,'seal and oracle')
    exact(row['windows'][-1],dict(commit=0,copies_in_flight=0,copies_returned=int(held),
        error=0,leased=8,main=0,marks=[0]*5,native=int(held or fallback),policy=action,
        pool=490,pool_bytes=13107200,published=3,pulse=14,request_restore=0,returned=[3,2],
        routes=0,serial=4,shared=6480,startup=6,status=1,worker_epoch=4),
        'generation four is still in flight')
    exact([row['pulse_count'],row['host_jit_refreshes']],[15,14],'scheduler record')
    if fallback:
        exact([diag,row['frame_lifetime']],[None,[]],'fallback diagnostic')
        return
    for key in ('digest','source_sha256','state_sha256'):
        verify_digest(diag[key])
    expected=dict(observation_bytes=6424,message_bytes=48,digest=diag['digest'],action=action,
        epoch=1,ap_observed=True,duplicate_ignored=True,final_completion=False,camera_io=False,
        isp_confirmed=False,real_queue=False,ap_linked_sha256=WORKER,slot=5,bank=1,
        payload_bytes=0 if reset else 1620,external_custody=True,serialized_observation=True,
        source_sha256=('e27e5eb93a24a2d866e30bf027e4f0c3da9fae8968cf5eb69446e7f668356164'
                       if reset else '03a2fc03fee6591a4358a6f56ebd03bd6343b30f008c84143e47baaaa241c2a3'),
        actual_sha256=payload,reference_sha256=payload,state_sha256=diag['state_sha256'],
        cp=dict(bytes=938,code_sha256='9287beb229de37a7dde505e9ad8f3e1c5691ed7080dc8b6b031e12355ee00b24'))
    exact(diag,expected,'diagnostic only')
    if held:
        check_lifetime(row['frame_lifetime'],reset)
    else:
        exact(row['frame_lifetime'],[],'no constructed frame')


def check_link(row,reset,deliver):
    manifest=('d72cdfe00ccd73a6039dc6fcdb6dcdfb3b8da690261cc9498262b2f58db6fdd7',
              'c452534eff367157f098b20c520dd571d8e0b1fe9bd1cad26047711e7489ae23')[reset]
    offer=('b1428bf71675766b49a7c0d0922df39650b082515541ba73b7c20798b9f40c9a',
           '1ced4c1e00656a51ff10cf456e29f32cb8902e31bc1874358f4a32b9af4879bf')[reset]
    exact(row['ap'],dict(case='neutralize' if reset else 'activate',
            worker_sha256=WORKER,cp_start=CP_INPUTS[not reset],cp_frozen=CP_INPUTS[reset],
            raw_sha256=INPUTS[reset],offer_sha256=offer,changed_files=1,sdk=[1,26,1],sdk_status=0),
          'AP input and load identity')
    exact(row['initial_requests'],[5,131],'AP order')
    exact(row['ee'],dict(host_prerequisite_reply=True,opcode=0x3003,bytes=24,wait_entered=True,
          request_sha256='f63ea3b74f7943961b4199a53551f375073cf006fe8ea91592093cd6fca72530'),
          'start constructor')
    receipt=row['diagnostic'] is not None
    events=[['rcv_msg_tmo',40,0,0],['free_msg',40,0,0],['valloc_msg_wait',2688,0,0],
            ['snd_msg',2688,0,0],['valloc_msg_wait',12,1,0],['snd_msg',12,0,0]]
    if receipt:
        events.extend([['rcv_msg_tmo',48,0,0],['free_msg',48,0,0]])
        exact(row['diagnostic']['digest'],
             ('b2e91f77736781d5f08077a35a92202eb6b03d00f88c1b7d891bb64c0fc9e92c',
              '97cd91c645018d9b263729f206ed135fbc8dcb995ea29431eded70ce26c1b180')[reset],
             'diagnostic content')
    cp_steps=[[1,1,1,1],[3,2,3,3]]+([[4,4,4,4]] if deliver else [])+[[59,6,6,6]]
    exact(row['selected'],253 if deliver else None,'delivery')
    exact(row['selector_calls'],int(deliver),'selector invocation')
    need(not deliver or [4,1,253] in row['selector_returns'],'selector callback')
    exact(row['link'],dict(ap_steps=[[2,0,8,8],[64,0,7,7]],cp_steps=cp_steps,camera_io=False,
         physical_completion=False,platform_ipc=False,hardware_completion=False,installable=False,
         loaded_before_any_handshake=True,loaded_sha256=CP_INPUTS[reset],ready_bytes=40,
         offer_bytes=2688,selector_bytes=12,selector_sha256=DIGEST(IDENTITY),software_return=False,
         observed_publication=row['windows'][-1]['published'],osal_kernel_simulated=True,
         start_steps=6,slot=5,ticket=17,kernel_events=events,manifest_sha256=manifest,
         offer_sha256=offer),'serialized exchange, closure and timeout')


VERSIONS = {'253':'1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c',
            '270':'1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943'}
REFS = {ver+('-with-input' if given else '-baseline'):'ref'+ver+('mode302' if given else '')
        for ver in VERSIONS for given in (False,True)}


def reference(folder):
    folder=Path(folder)
    path,=folder.glob('*-trace.json')
    z, final=read(path),read(folder/'final.json')
    lab=z['lab']
    exact([final['stamp'],z['sha256']], [VERSIONS[z['ver']]]*2,'control input')
    exact(z['mmio']['error'], ['unmodeled MMIO',[2,'R','0xf300b050',4,'0x0','0xb60eb8']],
          'other peripheral boundary')
    exact([z['invalid'],z['order'],z['hardware_acceptance'],z['unicorn']], [[], '0123','pending','2.1.4'],
          'control profile')
    exact([[k['frame'],k['op'],k['stage']] for k in lab['requests']],
          [[f,op,stage] for f,op in ((3,'apmovie'),(4,'native'),(6,'open'))
           for stage in ('call','returned')],'same three stimuli')
    exact([bool(int(k['result'],16)) for k in lab['requests'] if k['stage']=='returned'],
          [False,False,True],'admission')
    serials=[k[8] for k in final['colour'] if k[0]>=0 and k[2]=='0x3565e4']
    exact(serials,[IDENTITY.hex()],'selector')
    snapshots=[decoded_state(w) for w in lab['windows'] if w['frame']>=7]
    # The 2.53 fixture predates this staged status ABI. Do not decode idle
    # bytes as a 2.60 status, even when the location happens to contain zero.
    return dict(version=z['ver'],cp_sha256=final['stamp'],trace_sha256=DIGEST(path.read_bytes()),
        selector=final['selector'],selector_sha256=DIGEST(IDENTITY),
        ee_sha256=z['ap_boundary']['request_sha256'],pulses=len(z['pulses']),
        stop='unmodeled-peripheral-read',host_jit_refreshes=len(z['cache_restarts']),
        cores=z['instructions'],address_digests=z['instruction_address_sha256'],
        manual_mode=[[p,int.from_bytes(bytes.fromhex(b)[:2],'little')]
                     for p,a,b in z.get('input_sample',())],
        algorithm=[[k['frame'],*k['external_gamma_input']] for k in z.get('controlled_gamma',())],
        transitions=[[k[0],k[3],k[4],int(k[9][0],16)] for k in final['mode_log'] if k[2]=='0x8c8d20'],
        marks=None if z['ver']=='253' else [[w['pulse'],w['marks']] for w in snapshots])


def recording(row, horizon=False):
    verify_digest(row['trace_sha256'])
    exact(row['stop'],'observation-limit' if horizon else 'unmodeled-peripheral-read','unexpected stop')
    exact(len(row['cores']),4,'core count')
    need(all(type(n) is int and n>100000 for n in row['cores']), 'instructions')
    exact(len(row['address_digests']),4,'per-core traces')
    for key in row['address_digests']:
        verify_digest(key)


def verify_controls(controls,cases):
    exact(sorted(controls),sorted(REFS),'controls')
    for name,ref in controls.items():
        recording(ref)
        given=name.endswith('-with-input')
        ver=name[:3]
        exact([ref['version'],ref['cp_sha256'],ref['selector'],ref['selector_sha256'],
               ref['ee_sha256'],ref['host_jit_refreshes'],ref['pulses']],
              [ver,VERSIONS[ver],253,DIGEST(IDENTITY),
               cases['activation']['ee']['request_sha256'],0,10 if ver=='253' else 14],
              'control inputs')
        exact([ref['manual_mode'],ref['algorithm']],
              [[[7,770]],[[7,0,1]]] if given else [[],[]],'external samples')
        key='activation' if given else 'no-mode-or-algorithm'
        table=cases[key]['controller_transitions']
        end=[770,3,3] if given else [803,1,1]
        history=table[:1]+([[3,768,0,0]] if ver=='253' else [])+table[1:5]
        history+=([[8,*end],[9,*end]] if ver=='253' else [[9,*table[4][1:]]])
        exact(ref['transitions'],history,'controller input order')
        if ver=='253':
            exact(ref['marks'],None,'unavailable ABI')
        else:
            active=[1,1,0,int(given),1]
            restore=[6,6,0,6*int(given),6]
            exact(ref['marks'],[[7+n,mark] for n,mark in enumerate(
                  [active,active,restore,restore]+[[0]*5]*3)],'2.70 observation')


def check_order(name,row):
    held=name.endswith('-frame')
    selected=name!='no-selector'
    reset='reset' in name
    check_link(row,reset,selected)
    recording(row,name=='no-start')
    verify_digest(row['final_state_sha256'])
    ops=[]
    if name!='no-start':
        ops.append([3,'ee-start'])
    if selected:
        ops.append([4,'native'])
    if name!='no-pool':
        ops.append([6,'factory' if held else 'open'])
    if held:
        ops.extend([[x['frame'],x['op']] for x in row['frame_lifetime']
                    if x['op'] not in ('observe','factory')])
    exact(row['operations'],ops,'stimuli')
    window=row['windows']
    exact([w['pulse'] for w in window],list(range(-1,row['pulse_count'])),'missing window')
    for w in window:
        exact(w['startup'],6,'startup')
        exact([w['pool'],w['pool_bytes'],w['shared']],
              [490,13107200,6480] if name!='no-pool' and w['pulse']>=6 else [0,0,6480],
              'pool boundary')
    expect=253 if selected else 0
    returns=([[4,1,0]] if name!='no-start' else [])+([[4,1,253]] if selected else [])
    exact([row['selector_calls'],row['selector'],row['selector_returns']],
          [int(selected),expect,returns],'selector acknowledgements')
    pulses=[0,4,5,6,7]+([9,10,11] if name=='no-pool' else
                       list(range(11 if row['pulse_count']%2==0 else 10,row['pulse_count'],2)))
    exact(row['master_samples'],[[i,expect if i>=5 else 0] for i in pulses],
          'first master copy and subsequent samples')
    mode=name not in ('no-mode-or-algorithm','algorithm-only')
    algorithm=name not in ('no-mode-or-algorithm','mode-only')
    exact(row['external_algorithm'],[[7,0,1]] if algorithm else [],'algorithm stimulus')
    exact(row['manual_mode'],[[7,768 if name=='no-start' else 803,770]] if mode else [],
          'mode stimulus')
    if name in ('activation','native-reset') or held:
        check_publications(row,reset,held)
        return
    if name=='no-selector':
        # The software generation advances with original colours. A policy
        # request of 4 alone is not evidence of a custom slot in the output.
        check_publications(row,True,False,fallback=True)
        for n,p in enumerate(row['publish'],1):
            w=window[8+2*n]
            exact([w['native'],w['policy'],w['marks'],w['published']],
                  [1,4,[6,6,0,6,6],n], 'native output without selection')
        return
    exact([row['diagnostic'],row['publish'],row['frame_lifetime']],[None,[],[]],
          'an incomplete experiment reported progress')
    need(all(w['published']==0 for w in window),'withheld publication')
    if name in ('no-mode-or-algorithm','algorithm-only','mode-only'):
        exact([window[8]['marks'],window[10]['marks'],window[10]['native']],
              [[1,1,0,0,1],[6,6,0,0,6],1], 'missing Gamma stage')
        exact(row['controller_transitions'][4],[7,770,1,3] if mode else [7,803,1,1],
              'transition alone')
        exact([row['pulse_count'],row['host_jit_refreshes']],[16,19],'mode-only record')
    if name=='no-pool':
        exact([row['pulse_count'],row['host_jit_refreshes']],[12,9],'no-pool record')
        need(all(not w['serial'] for w in window),'work without a pool')
    if name=='no-start':
        exact([row['pulse_count'],row['host_jit_refreshes']],[28,37],'no-start horizon')
        exact([window[8]['marks'],window[10]['marks']],
              [[0,0,0,1,0],[0,0,0,6,0]],'Gamma without colour')


def verify(doc):
    exact(sorted(doc), ['cases','controls','format','limits','schema'],'top level')
    exact([doc['format'],doc['limits'],doc['schema']],[[8,2],METRICS,VERSION],'scope')
    cases=doc['cases']
    exact(sorted(cases),sorted(TESTS),'case inventory')
    projections = list(cases.values())+list(doc['controls'].values())
    need(len(set(x['trace_sha256'] for x in projections))==len(projections),'duplicate trace')
    hashes=[h for x in projections for h in x['address_digests']]
    need(len(hashes)==len(set(hashes))==4*len(projections),'duplicate instruction stream')
    for name,row in cases.items():
        check_order(name,row)
    for a,b in (('activation','activation-frame'),('native-reset','reset-frame')):
        for left,right in zip(cases[a]['publish'],cases[b]['publish'],strict=True):
            exact({**right,'capture_releases':0},left,'frame and idle banks disagree')
        exact(cases[a]['diagnostic']['digest'],cases[b]['diagnostic']['digest'],'receipt mismatch')
    fallback=cases['no-selector']
    exact(fallback['publish'],[dict(p,action=4) for p in cases['native-reset']['publish']],
          'original output expected with no selection')
    verify_controls(doc['controls'],cases)
    return dict(cold=len(cases),controls=len(doc['controls']),
          observed_first=sum(r['diagnostic'] is not None for r in cases.values()),
          held_frame_tests=sum(bool(r['frame_lifetime']) for r in cases.values()),
          total_software_generations=sum(len(r['publish']) for r in cases.values()),
          custom_generations=sum(bool(p['has']) for r in cases.values() for p in r['publish']),
          interpreter_instructions=sum(sum(x['cores']) for x in projections),
          **METRICS)


def project(lab):
    return dict(schema=VERSION,format=[8,2],limits=METRICS.copy(),
                cases={k:extract(lab/v) for k,v in TESTS.items()},
                controls={k:reference(lab/v) for k,v in REFS.items()})


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--lab',type=Path,help='Completed independent CPU and application records')
    cli.add_argument('--write',type=Path,help='Export a new projection from --lab')
    cli.add_argument('--archive',type=Path,default=ARCHIVE)
    args=cli.parse_args()
    if args.write and not args.lab:
        cli.error('Cannot export without source observations')
    try:
        data=project(args.lab) if args.lab else read(args.archive)
        summary=verify(data)
        if args.write:
            with args.write.open('x',encoding='utf-8',newline='\n') as f:
                json.dump(data,f,sort_keys=True,indent=2)
                f.write('\n')
        elif args.lab:
            exact(data,read(args.archive),'private inputs vs public archive')
    except (ValueError,KeyError,OSError,TypeError,IndexError,struct.error) as exc:
        cli.error('Could not verify observations: '+str(exc))
    print(json.dumps(summary,sort_keys=True))


if __name__=='__main__':
    main()

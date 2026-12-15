"""Compare late rejection with an independently initiated native reset.
Run at the repository root. Only local 2.53 software inputs are used.
"""
from pathlib import Path
import argparse, hashlib, json, struct, sys
from types import SimpleNamespace
sys.path.insert(0, str(Path.cwd()))
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_absolute_profile_probe import (
    install_profile21, profile_inputs, CC1_COEFFICIENTS)
from tools.native_recipe.cp_joint_frames_probe import (
    JointFrames, MASTER, OWNER, MODE, DST, compact_expansion_oracle)
from tools.native_recipe.cp_joint_workers_probe import (
    SNAPSHOT, COMMIT_STATE, INNER_BANK, INNER_BYTES)
from tools.native_recipe.cp_workers_parent_probe import ParentMachine, run_parent
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler
from tools.native_recipe.cp_pack import CP_SHA256

def case(cp, bundle, *, slot, late):
    j=JointFrames(cp, bundle, contract=3, machine_factory=ParentMachine)
    m=j.machine
    install_profile21(m)
    profile_inputs(m,SNAPSHOT,MASTER)
    def perturb():
        p=CC1_COEFFICIENTS+63
        m.u.mem_write(p,bytes((m.u.mem_read(p,1)[0]^1,)))
    if not late:
        perturb()
    m.fixture['slot']=slot
    for off in (0x14,0x18):
        m.write32(0x1A694F8+off,12)
    report=run_parent(m,SimpleNamespace(**j.images),{},isolate_recipe=True,domain_match=True)
    assert report['complete_parent_returned'] and not report['error']
    jobs=[record for record in m.records[-report['queue_records']:] if record[0] in (1,2)]
    assert [record[0] for record in jobs]==[1,2]
    for record in jobs:
        assert not m.receive(record)
    def read():
        assert m.parameters[-16:]==[21]*16 and m.read32(COMMIT_STATE+68)==1
        return (bytes(m.u.mem_read(INNER_BANK,INNER_BYTES)),m.bank(1),
                list(struct.unpack('<5I',m.u.mem_read(COMMIT_STATE+92,20))))
    first=read()
    assert first[2]==([1,1,0,1,1] if late else [6,6,0,6,6])
    assert m.call(j.commit['nc_generation_ready'],1,0)==1
    if late:
        perturb()
    else:
        assert m.call('nl_cancel',1)==1
    assert not m.call(j.commit['nc_generation_ready'],1,0)
    m.call(0x4D6CB4,0x1358,count=400000)
    assert m.records[-1][0]==10
    receive_scheduler(m,m.records[-1],0x1A69478)
    assert [record[0] for record in m.records[-2:]]==[1,2]
    for record in m.records[-2:]:
        assert not m.receive(record)
    second=read()
    assert second[2]==[6,6,0,6,6] and m.state()['epoch']==2
    assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
    m.call(0x4D6CB4,0x1359,count=400000)
    assert m.records[-1][0]==12
    receive_scheduler(m,m.records[-1],0x1A694F8)
    assert m.read32(COMMIT_STATE+228)==3
    m.kernel.call(0x749C94,j.first_frame+DST,OWNER,MODE,0)
    assert j.pool.call('nf_frame_epoch',j.first_frame+DST)==2
    payload=j.pool.payload(j.first_frame)
    assert payload==compact_expansion_oracle(cp,j.native)
    return first,second,payload

def compare(cp,bundle):
    custom,recovered,frame=case(cp,bundle,slot=5,late=True)
    first,second,plain=case(cp,bundle,slot=4,late=False)
    assert custom[0]!=recovered[0] and custom[1]!=recovered[1]
    assert recovered==second and frame==plain
    differences=[hex(i) for i,(x,y) in enumerate(zip(first[1],second[1],strict=True)) if x!=y]
    assert first[0]==second[0] and differences==['0x634','0x66b']
    return dict(schema='a7cr-profile21-cancellation-control/1',
        component_code_sha256={r['name']:r['sha256'] for r in bundle.report['code']},
        source_cp_sha256=CP_SHA256,
        candidate='Slot 6 accepts parameter 21, then byte 63 of CC1 changes before collection.',
        control='Slot 5 requests reset with the same final CC1 reference. Cancel after both jobs and rerun.',
        first_native_vs_second_native_colour_difference_offsets=differences,
        candidate_first_stages=custom[2],control_first_stages=first[2],
        candidate_and_control_second_stages=second[2],
        full_equal_after_matching_two_generations=True, relocation_or_masking=False,
        compared=[dict(field=field,matching_bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest())
                  for field,blob in zip(('gamma','colour','frame_residual'),(*second[:2],frame))],
        parent_scheduler_model='Isolated paired workers and explicitly supplied event input',
        controller_field_meaning_proven=False,physical_colour_accuracy_measured=False,
        camera_io=False,hardware_acceptance=False,installable=False)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cp',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    cp=args.cp.read_bytes()
    if not __debug__ or hashlib.sha256(cp).hexdigest()!=CP_SHA256:
        raise ValueError('Use normal Python and the pinned offline 2.53 input')
    report=compare(cp,build_bundle(cp,frames=True))
    with args.output.open('x',encoding='utf8') as f:
        json.dump(report,f,indent=2,sort_keys=True)
        f.write('\n')
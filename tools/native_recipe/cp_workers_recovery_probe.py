"""Replay queued replacement with a complete native parent and original workers.

The isolated transport case rejects non-recipe child queue submissions and
enters the parent at the primary enqueue instruction. It does not claim a
full IRQ, every companion task, firmware installation or hardware acceptance.
"""
from collections import Counter
import hashlib
import struct

from .cp_workers_parent_probe import prepare, run_parent


def receive_scheduler(m,record,queue):
    a,u=m.a,m.u
    m.receiver=True;m.delivered=False;m.incoming=[record]
    u.reg_write(a.UC_ARM_REG_R0,queue)
    u.reg_write(a.UC_ARM_REG_SP,0x300BE000)
    u.reg_write(a.UC_ARM_REG_LR,0x300EF001)
    u.emu_start(0x510241,0x300EF000,count=16000000)
    m.receiver=False
    assert u.reg_read(a.UC_ARM_REG_PC)==0x510266, hex(u.reg_read(a.UC_ARM_REG_PC))


def probe(cp,*,available=1,slot=0):
    from unicorn import UC_HOOK_CODE
    m,images,fixture=prepare(cp,slot=slot)
    a,u=m.a,m.u
    m.set_inner_producer_input(0,available)
    def dispatch():
        report=run_parent(m,images,fixture,isolate_recipe=True)
        assert report['complete_parent_returned'] and not report['error'], report['error']
        assert report['native_busy']==[0,0,1,1]+9*[0], report['native_busy']
        assert report['final_marker']==249+slot
        assert report['native_points']['0x4da03e']==1
        assert m.state()['source_phase']==4 and m.state()['dispatch_open']==0
        assert m.read32(0x111D80+28)==slot
        assert [h for h,_ in m.records[-2:]]==[1,2]
        assert m.call(images.recovery.entries['nq_pump'])==0
        assert not m.receive(m.records[-2])
        assert not m.receive(m.records[-1])
        return report
    for offset in (0x14,0x18):m.write32(0x1A694F8+offset,12)
    parent=dispatch()
    lease=m.state()['source_lease'];epoch=m.state()['epoch']
    assert lease and epoch and m.state()['native_only']==0
    first_stages=list(struct.unpack('<5I',u.mem_read(0x111D80+92,20)))
    assert first_stages==[1,1,0,available,1]
    assert m.state()['gamma']==m.state()['colour']==4
    assert m.call('nl_cancel',epoch)==1  # injected eligibility failure, not an algorithm stub
    snapshot=bytes(u.mem_read(0x1733C88,0xE18))
    before=len(m.records)
    m.call(0x4D6CB4,0x1358,count=400000)
    assert len(m.records)==before+1 and m.records[-1][0]==10
    recovery_record=m.records[-1]
    assert struct.unpack('<7I',recovery_record[1])[5]==epoch
    receive_scheduler(m,recovery_record,0x1A69478)
    replacement=m.state()['epoch']
    assert replacement==epoch+1 and m.state()['native_only']==1
    assert m.read32(0x111D80+28)==slot
    assert m.state()['gamma']==m.state()['colour']==2
    jobs=m.records[-2:]
    assert [handle for handle,_ in jobs]==[1,2]
    assert m.receive(jobs[0],pause_at=0x351788)
    assert not m.receive(jobs[1])
    assert m.state()['gamma']==3 and m.state()['colour']==4
    before=len(m.records)
    m.call(0x4D6CB4,0x1359,count=400000)
    assert len(m.records)==before and m.state()['epoch']==replacement
    assert bytes(u.mem_read(0x1733C88,0xE18))==snapshot
    m.resume()
    actual=list(struct.unpack('<5I',u.mem_read(0x111D80+92,20)))
    assert actual==[6,6,0,6 if available else 0,6]
    assert m.state()['gamma']==m.state()['colour']==4
    assert m.gamma_counts['0x351780']==2
    assert m.gamma_counts.get('0x42be40',0)==2*available
    collectors=Counter()
    def trace(cpu,pc,size,data):
        if pc in (0x4DCE08,0x89D9CC,0x74C830,0xADB18C,0x4DD55A):collectors[hex(pc)]+=1
    u.hook_add(UC_HOOK_CODE,trace)
    fresh=None;fresh_stages=None
    if not available:
        before=len(m.records)
        prior_selectors=(m.selector(),m.gamma_selector())
        for tick in (0x135A,0x135B,0x135C):m.call(0x4D6CB4,tick,count=400000)
        assert len(m.records)==before+1 and m.records[-1][0]==10
        assert m.state()['source_lease']==lease and m.state()['epoch']==replacement
        assert not collectors and m.read32(0x111D80+228)==0
        receive_scheduler(m,m.records[-1],0x1A69478)
        assert len(m.records)==before+1 and m.state()['epoch']==0
        assert (m.selector(),m.gamma_selector())==prior_selectors
        assert m.state()['recovery_pending']==1 and m.state()['source_phase']==5
        # Explicit call to the epilogue release ABI after the discard. No
        # collector result, parent return, algorithm or busy word is forged.
        assert m.call(images.source.entries['ns_collector_return'])==1
        assert m.state()['source_lease']==m.read32(0x111E80+56)==0
        assert m.call(images.commit.entries['nc_collector_mask'],0)==12
        m.set_inner_producer_input(0,1)
        fresh=dispatch()
        assert m.state()['source_lease']==lease+1
        assert m.state()['epoch']==replacement+1 and m.state()['native_only']==1
        fresh_stages=list(struct.unpack('<5I',u.mem_read(0x111D80+92,20)))
        assert fresh_stages==[6,6,0,6,6]
    # Explicit already-set scheduler inputs, native SetFlag and actual waits.
    assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
    before=len(m.records)
    m.call(0x4D6CB4,0x135D,count=400000)
    assert len(m.records)==before+1 and m.records[-1][0]==12
    receive_scheduler(m,m.records[-1],0x1A694F8)
    assert m.state()['epoch']==m.state()['source_lease']==m.state()['recovery_pending']==0
    assert m.read32(0x111E80+56)==0 and m.read32(0x111D80+16)==3
    assert m.read32(0x111D80+228)==3
    assert m.read32(0x111D80+200)==slot
    assert collectors['0x4dd55a']==1
    return dict(schema='a7cr-native-queued-recovery-boundary/2',passed=True,
        cp_sha256=hashlib.sha256(cp).hexdigest(),fixture=fixture,
        parent=parent,fresh_parent=fresh,fresh_stages=fresh_stages,
        explicit_boundary_inputs=dict(parent_phase_authored=False,full_parent_executed=True,
            parent_dispatch_end_api=False,collector_event_flags=hex(0x1000100),
            isolated_other_transports=True,full_irq_executed=False,
            injected_cancel_epoch=epoch,external_gamma_token=0,external_gamma_available=available),
        source_epoch=epoch,replacement_epoch=replacement,requested_slot=slot,
        requested_slot_preserved=True,first_stages=first_stages,
        replacement_stages=actual,original_gamma_calls=dict(m.gamma_counts),
        actual_collector_calls=dict(collectors),lifecycle=m.state(),
        original_queue_transport_used=True,worker_stage_or_prepared_success_stub=False,
        native_replacement_attempts=1,unavailable_replacement_stops_requeueing=not available,
        source_bytes_unchanged_during_replacement=True,
        shared_expanded_lut_isolation_proven=False,hardware_publication_verified=False,
        complete_source_recovery_accepted=False,capability_release_allowed=False,camera_io=False)


def main():
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cp',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--unavailable',action='store_true')
    p.add_argument('--slot',type=int,choices=range(1,7),default=1)
    args=p.parse_args();report=probe(args.cp.read_bytes(),available=int(not args.unavailable),slot=args.slot-1)
    with args.output.open('x') as stream:json.dump(report,stream,indent=2);stream.write('\n')
    print(json.dumps({k:report[k] for k in ('passed','replacement_stages','actual_collector_calls')},indent=2))


if __name__=='__main__':main()

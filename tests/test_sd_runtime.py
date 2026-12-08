"""Offline executable-worker tests. Synthetic filesystem; no camera/device I/O."""
from __future__ import annotations
import ctypes
import os
from pathlib import Path
import struct
import sys
import zlib
import pytest
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_X8

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools.sd_lut.a7cr6 import A7CR6, build as make_bin, f0_encode_literal
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import Machine, File, PowerCut, elf_languages, ext2_blocks
from tools.sd_lut.runtime.oracle import Core, check_resources

BIN = (ROOT/'research/sd-lut/2.47/sd/A7CR6.BIN').read_bytes()
BIN7 = (ROOT/'research/sd-lut/2.49/sd/A7CR6.BIN').read_bytes()
CP = '/cp/cpapp-b.bin'
JOURNAL = '/usr/share/app/.a7cr-sync2.journal'
PREPARE = JOURNAL+'.prepare'

def changed_bin(version=6):
    if version==7:
        slots=A7CR6.parse(BIN7).to_slots()
        for k,slot in enumerate(slots):
            slot['name']='Future native '+str(k+1);slot['code']='T'+str(k+1)
            slot['table']=bytes([k+1])*1215
            for key in ('icon_unsel','icon_sel','icon_compact','icon_portrait'):
                raw=bytearray(slot[key])
                for at in range(0,len(raw),2):struct.pack_into('<H',raw,at,((at//2+k*4096)&65520)|15)
                slot[key]=bytes(raw)
        return make_bin(slots,format_version=7)
    doc=A7CR6.parse(BIN);slots=[]
    for k in range(6):
        raw=bytearray(doc.icons[2*k]['raw']);selected=bytearray(doc.icons[2*k+1]['raw'])
        # Change every visible pixel; do not rely on fonts or the six shipped names.
        for y in range(35):
            for x in range(70):
                at=(y*80+x)*2
                struct.pack_into('<H',raw,at,(x*16+y*256+k*4096)|15)
                struct.pack_into('<H',selected,at,((x+y+k)&15)*4096|0x0f0f)
        slots.append({'name':('Future '+str(k+1)).ljust(31,'x'),'code':'T'+str(k+1),
            'table':bytes([k+1])*1215,'icon_unsel':bytes(raw),'icon_sel':bytes(selected)})
    return make_bin(slots)

def boundary_bin(version=7,upper=True):
    """Legal extremes for all fixed-size name, LUT and image fields."""
    slots=A7CR6.parse(BIN7).to_slots()
    for k,slot in enumerate(slots):
        slot['name']=chr(126-k)*31 if upper else chr(33+k)
        slot['code']='Z'+str(k)+'9Z' if upper else 'A'+str(k)
        slot['table']=bytes([0x3f if upper else 0xc0])*1215
        for key in ('icon_unsel','icon_sel','icon_compact','icon_portrait'):
            slot[key]=bytes([255 if upper else 0])*len(slot[key])
    return make_bin(slots,format_version=version)

def string_fixture():
    count=2866;base=(16+2*count+3)&~3
    b=bytearray(base);b[:8]=b'uxc\7\0\0\0\0';struct.pack_into('<HHI',b,8,8,5,count|(count<<12))
    b[16:16+2*count]=b'\xff\xff'*count
    for i,text in [(0,b'Untouched resource')]+[(2860+k,b'Old '+str(k).encode()) for k in range(6)]:
        struct.pack_into('<H',b,16+2*i,(len(b)-base)//4)
        b+=struct.pack('<I',0x1e00a000+i)+text+b'\0'
        b+=bytes(-len(b)%4)
    return bytes(b)

def image_fixture(group):
    ids=([0x6c5+k for k in range(6)]+[0x8ef+13*k for k in range(6)]+[0x181a+13*k for k in range(6)]) if not group else [0x13a3+k for k in range(6)]
    count=max(ids)+1;desc=count|(((count+1)&~1)<<12);base=16+((desc>>11)&0x7ffc)
    b=bytearray(base);b[:8]=b'uxd\7\0\0\0\0';struct.pack_into('<HHI',b,8,8,group,desc)
    b[16:16+2*count]=b'\xff\xff'*count
    payloads=[]
    for i in [0]+ids:
        at=len(b);struct.pack_into('<H',b,16+2*i,(at-base)//4)
        small=group or i>=0x181a
        w,h,stride=(58,30,64) if small else (70,35,80)
        payload=f0_encode_literal(bytes([0x31,0x42])*(stride*h))
        b+=struct.pack('<IIHHII',0x1a000000+group*8192+i,0xc0000000,w,h,len(payload),0)
        payloads.append((at,payload))
    for at,payload in payloads:
        struct.pack_into('<I',b,at+16,len(b)-at-4);b+=payload
    return bytes(b)

def synthetic(names=None):
    if names is None:
        langs=[f'string_test{i:02d}_horizontal.uxc' for i in range(68)]
        names=b''.join(n.encode().ljust(42,b'\0') for n in langs)
    else:langs=[names[i:i+42].split(b'\0')[0].decode() for i in range(0,len(names),42)]
    data={'/usr/share/app/'+n:string_fixture() for n in langs}
    data.update({'/usr/share/app/image_00_32_IPSX.uxc':image_fixture(0),
                 '/usr/share/app/image_01_32_IPSX.uxc':image_fixture(1)})
    cp=bytearray(b'\xa5'*(0x8020+7290+100));cp[0x8000:0x8008]=b'A7L6'+struct.pack('<I',0x10006)
    data[CP]=bytes(cp)
    return names,{p:File(b,i+1) for i,(p,b) in enumerate(data.items())}

@pytest.fixture(scope='session')
def compiled(tmp_path_factory):
    out=Path(os.environ.get('A7CR_RUNTIME_BUILD',tmp_path_factory.mktemp('runtime-build')))
    elf,library,report=build(out)
    return elf,Core(library),report

def raw(files,keys):return {p:files[p].data for p in keys}

def legacy_journal(files,core,bin_data,state=0):
    old=raw(files,files);new={p:core.transform(p,b,bin_data) for p,b in old.items()}
    j=bytearray(1168);j[:8]=b'A7CSYNC2'
    struct.pack_into('<5I',j,8,2,71,zlib.crc32(bin_data),sum(old[p]!=new[p] for p in files),state)
    for i,p in enumerate(files):
        a,b=old[p],new[p]
        if p==CP:a,b=a[0x8000:0x8000+7322],b[0x8000:0x8000+7322]
        struct.pack_into('<4I',j,28+16*i,len(a),zlib.crc32(a),len(b),zlib.crc32(b))
    struct.pack_into('<I',j,1164,zlib.crc32(j[:1164]))
    return bytes(j),old,new

def test_memory_core_and_changed_artwork(compiled):
    _,core,_=compiled;_,files=synthetic();old=raw(files,files)
    for data in [BIN,changed_bin()]:
        assert core.lib.sync_validate(data,len(data))==0
        new={p:core.transform(p,b,data) for p,b in old.items()}
        assert check_resources(old,new,data)=={'language_files':68,'names':408,'exact_icons':12,'derived_icons':12,'cp_tables':6}
        again={p:core.transform(p,b,data) for p,b in new.items()}
        assert again==new
        old=new
    for data in [b'',b'123456789',bytes(range(256))*100]:
        assert core.lib.sync_crc(data,len(data))==zlib.crc32(data)

@pytest.mark.parametrize('offset',[0,8,24,28,64,0x1cba,0x1cc2,0x1e42,0x1e56,0x1fa6,0x14756])
def test_corrupt_bin_rejected(compiled,offset):
    _,core,_=compiled;bad=bytearray(BIN);bad[offset]^=0x40
    assert core.lib.sync_validate(bytes(bad),len(bad))<0

def test_capacity_and_malformed_resources(compiled):
    _,core,_=compiled
    for name,data,fun in [('names',string_fixture(),core.lib.sync_names),('bank',image_fixture(0),core.lib.sync_bank)]:
        buffer=ctypes.create_string_buffer(data)
        args=[buffer,len(data),len(data),BIN]+([0] if name=='bank' else [])
        assert fun(*args)<0 and buffer.raw[:len(data)]==data
        buffer[0]=0
        assert fun(*args)<0
    header=ctypes.create_string_buffer(string_fixture()[:16])
    assert core.lib.sync_names(header,16,16,BIN)<0

@pytest.mark.parametrize('slide',[0,0x40000000])
def test_worker_switch_idempotent_and_aslr(compiled,slide):
    elf,core,_=compiled;languages,files=synthetic(elf_languages(elf));before=raw(files,files)
    stable_sizes=None
    for data in [BIN,changed_bin(),BIN7,changed_bin(7),BIN]:
        machine=Machine(elf,languages,files,data,slide=slide,accelerate_crc=False)
        result=machine.run();assert result['status']==0 and result['changed']==71
        after=raw(machine.files,before)
        check_resources(before,after,data)
        assert after=={p:core.transform(p,b,data) for p,b in before.items()}
        sizes={p:len(b) for p,b in after.items()}
        assert stable_sizes is None or stable_sizes==sizes
        stable_sizes=sizes
        assert result['usr_flags']==result['initial_usr_flags']==0xc11
        repeat=Machine(elf,languages,machine.files,data,slide=slide,accelerate_crc=False)
        result=repeat.run();assert result['status']==0 and result['changed']==0
        assert not [e for e in repeat.events if e['op'] in ('write','pwrite','rename','unlink') and e['path'].startswith(('/usr','/cp'))]
        files=repeat.files;before=after

@pytest.mark.parametrize('bad',[None,b'',BIN[:-1],BIN7[:-1],BIN+b'junk',BIN7+b'junk',b'\0'*len(BIN)])
def test_worker_missing_invalid_bin_no_writes(compiled,bad):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf));m=Machine(elf,languages,files,bad)
    assert m.run()['status']<0 and raw(m.files,files)==raw(files,files)
    assert not [e for e in m.events if e['op'] in ('write','pwrite','rename','unlink') and e['path'].startswith(('/usr','/cp'))]

@pytest.mark.parametrize('scenario',['read_only','disk_full','stage_fsync','rename','cp_short_then_error','symlink','orphan','read_error'])
def test_faults_preserve_or_restore_old_files(compiled,scenario):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf));fired=0
    if scenario=='symlink':files[next(iter(files))].mode=0o120777
    if scenario=='orphan':files['/usr/share/app/.'+Path(next(iter(files))).name+'.a7s2-stage']=File(b'foreign',9999)
    fourth=Path(list(files)[3]).name
    def fault(m,e):
        nonlocal fired
        match=(scenario=='read_only' and e['op']=='mount' and not e['flags']&1 or
            scenario=='disk_full' and e['op']=='write' and 'image_00' in e['path'] or
            scenario=='stage_fsync' and e['op']=='fsync' and e['path'].endswith('-stage') or
            scenario=='rename' and e['op']=='rename' and fourth in e['path'] or
            scenario=='read_error' and e['op']=='read' and fourth in e['path'])
        if match and not fired:fired+=1;return -28 if scenario=='disk_full' else -5
        if scenario=='cp_short_then_error' and e['op']=='pwrite' and fired<2:
            fired+=1;return 100 if fired==1 else -5
    m=Machine(elf,languages,files,BIN,fault=fault)
    result=m.run();assert result['status']<0
    assert raw(m.files,files)==raw(files,files)
    assert not [p for p in m.files if p not in files and p.startswith(('/usr','/cp'))]

@pytest.mark.parametrize('cut',['prepare_partial','prepare_fsync','prepare_link','prepare_unlink','journal','backup','stage','first_rename','middle_rename','cp_partial','cp_complete','commit_rename','cleanup'])
def test_power_cut_then_recovery_without_bin(compiled,cut):
    elf,core,_=compiled;languages,files=synthetic(elf_languages(elf))
    first,middle=Path(list(files)[0]).name,Path(list(files)[40]).name
    def fault(m,e):
        if cut=='cp_partial' and e['op']=='pwrite':return 100
        if cut=='prepare_partial' and e['op']=='write' and e['path']==PREPARE:return 128
        match=(cut=='prepare_partial' and e['op']=='after_write' and e['path']==PREPARE or
            cut=='prepare_fsync' and e['op']=='fsync' and e['path']==PREPARE or
            cut=='prepare_link' and e['op']=='after_link' and e['path']==PREPARE or
            cut=='prepare_unlink' and e['op']=='after_unlink' and e['path']==PREPARE or
            cut=='journal' and e['op']=='fsync' and e['path']=='/usr/share/app' and JOURNAL in m.files or
            cut=='backup' and e['op']=='after_link' and e['target'].endswith('-back') or
            cut=='stage' and e['op']=='after_write' and e['path'].endswith('-stage') or
            cut=='first_rename' and e['op']=='after_rename' and first in e['path'] or
            cut=='middle_rename' and e['op']=='after_rename' and middle in e['path'] or
            cut in ('cp_partial','cp_complete') and e['op']=='after_pwrite' or
            cut=='commit_rename' and e['op']=='after_rename' and e['path']==JOURNAL+'.commit' or
            cut=='cleanup' and e['op']=='after_unlink' and e['path'].endswith('-back'))
        if match:raise PowerCut()
    m=Machine(elf,languages,files,BIN,fault=fault);assert m.run()['power_cut']
    resumed=Machine(elf,languages,m.files,None);result=resumed.run();assert result['status']==-130
    expected=raw(files,files)
    if cut in ('commit_rename','cleanup'):expected={p:core.transform(p,b,BIN) for p,b in expected.items()}
    assert raw(resumed.files,files)==expected
    assert not [p for p in resumed.files if p not in files and p.startswith(('/usr','/cp'))]
    retry=Machine(elf,languages,resumed.files,changed_bin());assert retry.run()['status']==0
    check_resources(raw(files,files),raw(retry.files,files),changed_bin())

@pytest.mark.parametrize('flags',[0xc11,0xc10,0xc17])
def test_original_mount_flags_preserved(compiled,flags):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf))
    m=Machine(elf,languages,files,BIN7,usr_flags=flags)
    assert m.run()['status']==0 and m.usr_flags==flags
    check_resources(raw(files,files),raw(m.files,files),BIN7)
    if not flags&1:assert not [e for e in m.events if e['op']=='mount']

def test_ext2_mount_data_preserved(compiled):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf))
    m=Machine(elf,languages,files,BIN7,mount_options=['errors=continue','acl'])
    assert m.run()['status']==0 and m.usr_flags==0xc11
    calls=[e for e in m.events if e['op']=='mount']
    assert len(calls)==2 and all(e['data']=='errors=continue,acl' for e in calls)
    assert m.extra_mount_options==['errors=continue','acl']

def test_failed_mount_readback_still_restores_original_flags(compiled):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf));fired=False
    def corrupt_readback(m,e):
        nonlocal fired
        if e['op']=='after_mount' and not fired:
            fired=True;m.files['/proc/self/mounts'].data=b'/dev/nflasha15 /usr ext2 ro 0 0\n'
    m=Machine(elf,languages,files,BIN7,fault=corrupt_readback)
    assert m.run()['status']==-183 and m.usr_flags==0xc11
    assert raw(m.files,files)==raw(files,files)

@pytest.mark.parametrize('options',[
    {'usr_device':'/dev/unknown'}, {'usr_type':'vfat'}, {'mount_options':['unknown_option']},
    {'mount_data':b'/dev/nflasha15 /usr ext2 ro 0 0\n/dev/nflasha15 /usr ext2 ro 0 0\n'},
    {'mount_data':b'/dev/nflasha15 /usr-not-real ext2 ro 0 0\n'}])
def test_unknown_mount_identity_is_rejected(compiled,options):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf))
    m=Machine(elf,languages,files,BIN7,**options)
    assert m.run()['status']<0 and raw(m.files,files)==raw(files,files)
    assert not [e for e in m.events if e['op'] in ('write','pwrite','rename','link') and e['path'].startswith(('/usr','/cp'))]

@pytest.mark.parametrize('options',[{'free_blocks':0},{'free_inodes':1},{'block_size':768}])
def test_capacity_preflight_preserves_every_target(compiled,options):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf))
    m=Machine(elf,languages,files,BIN7,**options)
    assert m.run()['status']<0 and raw(m.files,files)==raw(files,files)
    assert m.usr_flags==0xc11
    assert not [e for e in m.events if e['op'] in ('write','pwrite','rename','link') and e['path'].startswith(('/usr','/cp'))]

def test_capacity_exact_acceptance_boundary_and_reserved_blocks(compiled):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf))
    def run(blocks,**kw):
        m=Machine(elf,languages,files,BIN7,free_blocks=blocks,**kw);r=m.run()
        assert r['status'] in (0,-190)
        if r['status']:assert raw(m.files,files)==raw(files,files)
        return m,r
    lo,hi=0,8192
    assert run(hi)[1]['status']==0
    while hi-lo>1:
        mid=(lo+hi)//2
        if run(mid)[1]['status']==0:hi=mid
        else:lo=mid
    m,r=run(hi);assert r['status']==0 and hi>r['peak_extra_blocks']
    assert run(hi-1)[1]['status']==-190
    # Root can use ext2 reserved blocks; a non-root uid must respect bavail.
    assert run(hi,reserved_blocks=hi,euid=0)[1]['status']==0
    assert run(hi,reserved_blocks=hi,euid=1000)[1]['status']==-190
    commits=[e for e in m.events if e['op'] in ('after_rename','after_pwrite')]
    resource_commits=[e for e in commits if not e['path'].startswith(JOURNAL)]
    assert resource_commits[-1]['op']=='after_pwrite' and resource_commits[-1]['path']==CP

@pytest.mark.parametrize('size',[0,1,7,8,15,16,20,23,24,27,28,128,1167,1168])
def test_orphan_prepare_is_cleaned_without_bin(compiled,size):
    elf,core,_=compiled;languages,files=synthetic(elf_languages(elf))
    j,_,_=legacy_journal(files,core,BIN7)
    dirty=dict(files);dirty[PREPARE]=File(j[:size],9000,0o100600,0,0)
    m=Machine(elf,languages,dirty,None)
    assert m.run()['status']==-130 and PREPARE not in m.files
    assert raw(m.files,files)==raw(files,files) and m.usr_flags==0xc11

@pytest.mark.parametrize('problem',['symlink','directory','oversized','stage','commit','bad_main',
                                    'foreign_prefix','mode','owner','full_crc','committed_state'])
def test_prepare_conflict_preserved(compiled,problem):
    elf,core,_=compiled;languages,files=synthetic(elf_languages(elf));dirty=dict(files)
    j,_,_=legacy_journal(files,core,BIN7,state=int(problem=='committed_state'))
    payload=j+b'x' if problem=='oversized' else j if problem in ('full_crc','committed_state') else j[:128]
    if problem=='foreign_prefix':payload=b'foreign'
    if problem=='full_crc':payload=payload[:-1]+bytes([payload[-1]^1])
    mode=0o120777 if problem=='symlink' else 0o040755 if problem=='directory' else 0o100644 if problem=='mode' else 0o100600
    dirty[PREPARE]=File(payload,9000,mode,1000 if problem=='owner' else 0,0)
    if problem=='stage':dirty['/usr/share/app/.'+Path(next(iter(files))).name+'.a7s2-stage']=File(b'foreign',9001)
    if problem=='commit':dirty[JOURNAL+'.commit']=File(b'foreign',9001)
    if problem=='bad_main':dirty[JOURNAL]=File(b'bad',9001)
    m=Machine(elf,languages,dirty,None)
    assert m.run()['status']<0 and raw(m.files,dirty)==raw(dirty,dirty)

def test_prepare_install_does_not_replace_racing_main_journal(compiled):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf))
    def race(m,e):
        if e['op']=='link' and e['target']==JOURNAL:
            m.files[JOURNAL]=File(b'foreign journal',9900);return -17
    m=Machine(elf,languages,files,BIN7,fault=race)
    assert m.run()['status']<0 and m.files[JOURNAL].data==b'foreign journal'
    assert raw(m.files,files)==raw(files,files)

@pytest.mark.parametrize('state',[0,1])
def test_248_journal_schema_recovers_before_reading_bin(compiled,state):
    elf,core,_=compiled;languages,files=synthetic(elf_languages(elf))
    j,old,new=legacy_journal(files,core,BIN,state)
    dirty={p:File(new[p] if state else old[p],i+1) for i,p in enumerate(files)}
    if not state:
        first=next(iter(files));dirty[first].data=new[first]
        dirty['/usr/share/app/.'+Path(first).name+'.a7s2-back']=File(old[first],9000)
    dirty[JOURNAL]=File(bytes(j),9001)
    m=Machine(elf,languages,dirty,None)
    assert m.run()['status']==-130 and raw(m.files,files)==(new if state else old)
    assert JOURNAL not in m.files and m.usr_flags==0xc11

def test_restore_mount_failure_is_reported_after_coherent_commit(compiled):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf))
    def fail(m,e):
        if e['op']=='mount' and e['flags']&1:return -1
    m=Machine(elf,languages,files,BIN7,fault=fail)
    assert m.run()['status']==-184 and not m.usr_ro
    check_resources(raw(files,files),raw(m.files,files),BIN7)

def test_model_indirect_block_accounting():
    assert ext2_blocks(12*1024)==12
    assert ext2_blocks(13*1024)==14
    assert ext2_blocks((12+256)*1024)==269
    assert ext2_blocks((12+256+1)*1024)==272

def test_proc_mounts_is_symlink_and_worker_reads_regular_self_mounts(compiled):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf))
    m=Machine(elf,languages,files,BIN7)
    assert m.files['/proc/mounts'].mode&0o170000==0o120000
    assert m.files['/proc/self/mounts'].stat_size==0
    assert m.run()['status']==0
    paths=[e['path'] for e in m.events if e['op']=='open']
    assert '/proc/self/mounts' in paths and '/proc/mounts' not in paths

def test_capacity_origin_survives_cold_boot_with_hardlinked_prepare(compiled):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf))
    def cut(m,e):
        if e['op']=='after_link' and e['path']==PREPARE:raise PowerCut()
    m=Machine(elf,languages,files,BIN7,fault=cut,free_blocks=4000)
    assert m.run()['power_cut']
    assert m.files[JOURNAL] is m.files[PREPARE]
    before=m.capacity()
    resumed=Machine(elf,languages,m.files,None)
    assert resumed.capacity()==before
    assert resumed.files[JOURNAL] is resumed.files[PREPARE]
    assert resumed.run()['status']==-130 and resumed.capacity()==(4000,10000)

def model_syscall(machine,number,*args):
    """Exercise the syscall model itself, independently of worker decisions."""
    for i,arg in enumerate(args):
        if isinstance(arg,str):
            address=machine.heap+0x10000+0x400*i
            machine.uc.mem_write(address,arg.encode()+b'\0');arg=address
        machine.uc.reg_write(UC_ARM64_REG_X0+i,arg&((1<<64)-1))
    machine.uc.reg_write(UC_ARM64_REG_X8,number)
    machine.syscall(machine.uc,0,None)
    value=machine.uc.reg_read(UC_ARM64_REG_X0)
    return value-(1<<64) if value&(1<<63) else value

def test_model_hardlinks_nlink_ctime_and_same_inode_rename(compiled):
    elf,_,_=compiled;path='/usr/share/app/large';back=path+'.back'
    m=Machine(elf,None,{path:File(b'a'*(13*1024),1)},None,usr_readonly=False,free_blocks=100)
    f=m.files[path];before=m.capacity();original_mtime=f.epoch
    assert struct.unpack_from('<q',m.stat(f),64)[0]==28  # 13 data + one indirect block.
    assert model_syscall(m,37,-100,path,-100,back,0)==0
    assert m.files[back] is f and m.capacity()==before
    assert struct.unpack_from('<I',m.stat(f),20)[0]==2
    assert f.epoch==original_mtime and f.ctime>original_mtime
    linked_stat=m.stat(f)
    assert model_syscall(m,38,-100,back,-100,path)==0
    assert m.files[back] is m.files[path] and m.stat(f)==linked_stat
    assert model_syscall(m,35,-100,back,0)==0
    assert struct.unpack_from('<I',m.stat(f),20)[0]==1 and m.capacity()==before
    assert model_syscall(m,37,-100,path,-100,'/cp/cross-device',0)==-18
    assert '/cp/cross-device' not in m.files

def test_model_unlinked_inode_held_by_fd_or_external_mapping(compiled):
    elf,_,_=compiled;path='/usr/share/app/large'
    m=Machine(elf,None,{path:File(b'a'*(13*1024),1)},None,usr_readonly=False,
              free_blocks=100,held_paths=[path])
    f=m.files[path];fd=model_syscall(m,56,-100,path,0,0)
    assert fd>=0 and model_syscall(m,35,-100,path,0)==0
    assert path not in m.files and struct.unpack_from('<I',m.stat(f),20)[0]==0
    assert m.capacity()==(100,10000)
    assert model_syscall(m,57,fd)==0 and m.capacity()==(100,10000)
    # A cold boot drops the external mapping even while this old model still
    # holds it; preserve the original allocation baseline, not the old free.
    reboot=Machine(elf,None,m.files,None)
    assert reboot.capacity()==(114,10001)
    m.release_held(path)
    assert m.capacity()==(114,10001)

def test_usr_backups_share_inode_and_never_copy_old_data(compiled):
    elf,core,_=compiled;languages,files=synthetic(elf_languages(elf));linked=[]
    def inspect(m,e):
        if e['op']=='after_link' and e['target'].endswith('.a7s2-back'):
            source,back=m.files[e['path']],m.files[e['target']]
            assert source is back and source.dev==1
            assert struct.unpack_from('<I',m.stat(source),20)[0]==2
            linked.append(e['path'])
    m=Machine(elf,languages,files,BIN7,fault=inspect,held_paths=[p for p in files if p.startswith('/usr/')])
    result=m.run();assert result['status']==0 and len(linked)==70
    assert not [e for e in m.events if e['op'] in ('write','pwrite') and e['path'].endswith('.a7s2-back')]
    assert any(e['op']=='write' and e['path'].endswith('-cp.back') for e in m.events)
    new=raw(m.files,files);check_resources(raw(files,files),new,BIN7)
    limit=sum(ext2_blocks(len(b)) for p,b in new.items() if p.startswith('/usr/'))+2*ext2_blocks(7322)+2*ext2_blocks(1168)
    assert result['peak_extra_blocks']<=limit
    assert result['peak_extra_inodes']<=74
    retained=m.capacity()[0];m.release_held()
    assert m.capacity()[0]>retained

@pytest.mark.parametrize('at',[0,40,69])
def test_interrupted_resource_hardlink_restores_without_bin(compiled,at):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf));count=0
    def cut(m,e):
        nonlocal count
        if e['op']=='after_link' and e['target'].endswith('.a7s2-back'):
            current=count;count+=1
            if current==at:raise PowerCut()
    m=Machine(elf,languages,files,BIN7,fault=cut)
    assert m.run()['power_cut']
    resumed=Machine(elf,languages,m.files,None)
    assert resumed.run()['status']==-130 and raw(resumed.files,files)==raw(files,files)
    assert not [p for p in resumed.files if p.startswith('/usr/') and p not in files]
    assert resumed.capacity()==(59690,10000)

@pytest.mark.parametrize('at',[0,40,69])
def test_resource_link_failure_rolls_back_all_staging(compiled,at):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf));count=0
    def fail(m,e):
        nonlocal count
        if e['op']=='link' and e['target'].endswith('.a7s2-back'):
            current=count;count+=1
            if current==at:return -28
    m=Machine(elf,languages,files,BIN7,fault=fail)
    assert m.run()['status']<0 and count==at+1
    assert raw(m.files,files)==raw(files,files)
    assert not [e for e in m.events if e['op'] in ('rename','pwrite') and not e['path'].startswith(JOURNAL)]
    assert not [p for p in m.files if p.startswith('/usr/') and p not in files]

@pytest.mark.parametrize('problem',['inode','device'])
def test_backup_link_identity_mismatch_stops_before_commit(compiled,problem):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf));fired=False
    def mismatch(m,e):
        nonlocal fired
        if e['op']=='after_link' and e['target'].endswith('.a7s2-back') and not fired:
            fired=True;old=m.files[e['target']]
            m.files[e['target']]=File(old.data,old.ino+(10000 if problem=='inode' else 0),
                old.mode,old.uid,old.gid,old.epoch,dev=2 if problem=='device' else old.dev,ctime=old.ctime)
    m=Machine(elf,languages,files,BIN7,fault=mismatch)
    assert m.run()['status']<0 and fired and raw(m.files,files)==raw(files,files)
    assert not [e for e in m.events if e['op'] in ('rename','pwrite') and not e['path'].startswith(JOURNAL)]

def test_preexisting_resource_hardlink_is_rejected_without_deleting_alias(compiled):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf));first=next(iter(files))
    alias='/usr/share/app/unrelated-existing-alias';files[alias]=files[first]
    m=Machine(elf,languages,files,BIN7)
    assert m.run()['status']==-195 and raw(m.files,files)==raw(files,files)
    assert m.files[alias] is m.files[first]
    assert struct.unpack_from('<I',m.stat(m.files[first]),20)[0]==2
    assert not [p for p in m.files if p.startswith('/usr/') and p not in files]

@pytest.mark.parametrize('which',['backup','live'])
def test_backup_inode_fsync_failure_restores_link_count(compiled,which):
    elf,_,_=compiled;languages,files=synthetic(elf_languages(elf));first=next(iter(files))
    target='/usr/share/app/.'+Path(first).name+'.a7s2-back' if which=='backup' else first
    fired=False
    def fail(m,e):
        nonlocal fired
        if e['op']=='fsync' and e['path']==target:
            fired=True;return -1
    m=Machine(elf,languages,files,BIN7,fault=fail)
    assert m.run()['status']==-198 and fired and raw(m.files,files)==raw(files,files)
    assert all(struct.unpack_from('<I',m.stat(m.files[p]),20)[0]==1 for p in files)
    assert not [p for p in m.files if p.startswith('/usr/') and p not in files]

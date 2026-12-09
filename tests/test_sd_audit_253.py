"""Independent boundary checks reject instruction, allocation and LUT drift."""
import hashlib
import struct
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import audit_sd_firmware_253 as audit


def ap_pair():
    before=bytearray(0x3e9b300)
    before[audit.AP_MARKER[0]:audit.AP_MARKER[1]]=b'A7C2H001A7CRIC06'
    for at,old,_ in audit.AP_VERSION_PATCHES:before[at:at+len(old)]=old
    for at in (0x3e96074,0x3e989d8):
        delta=(0x3e9b000-(at&~4095))>>12
        word=0x90000008|((delta&3)<<29)|(((delta>>2)&0x7ffff)<<5)
        struct.pack_into('<I',before,at,word)
    after=bytearray(before);after[audit.AP_MARKER[0]:audit.AP_MARKER[1]]=b'A7C2H001A7CRIC07'
    for at,_,new in audit.AP_VERSION_PATCHES:after[at:at+len(new)]=new
    return before,after


def test_version_pool_relocation_keeps_non_version_value():
    report=audit.validate_version_only_ap(*ap_pair())
    assert report['instruction_count']==3 and report['constant_pool_reordered']
    first=report['constant_loads_verified'][0]
    assert first['before_value']==first['after_value']=='0400000060ffffff'

@pytest.mark.parametrize('offset',[0xa0,0x3e90308,0x3e96080,0x3e989e0,0x3e9b1ac,0x3e9b2f4])
def test_ap_version_boundary_rejects_word_and_state_drift(offset):
    before,after=ap_pair();after[offset]^=1
    with pytest.raises(ValueError):audit.validate_version_only_ap(before,after)

@pytest.mark.parametrize('ranges', [(),((2,4),(3,6)),((4,3),),((0,11),)])
def test_patch_allowlist_must_be_nonempty_ordered_disjoint_bounded(ranges):
    with pytest.raises(ValueError):audit.reviewed_ranges(ranges,10,'unit')


def fat_image(monkeypatch):
    monkeypatch.setattr(audit,'CP_BYTES',1024)
    data=bytearray(4096);data[510:512]=b'\x55\xaa'
    struct.pack_into('<H',data,11,512);data[13]=1
    struct.pack_into('<H',data,14,1);data[16]=2
    struct.pack_into('<H',data,17,16);struct.pack_into('<H',data,22,1)
    data[54:62]=b'FAT12   '
    # FAT12: cluster 2 -> 3 -> EOC; two identical copies.
    fat=bytearray(512);fat[:6]=bytes.fromhex('f8ffff03f0ff')
    data[512:1024]=fat;data[1024:1536]=fat
    data[1536:1547]=b'CPAPP-B BIN';data[1547]=0x20
    struct.pack_into('<H',data,1536+26,2);struct.pack_into('<I',data,1536+28,1024)
    return data


def test_fat_map_spanning_cluster_preserves_all_other_bytes(tmp_path,monkeypatch):
    before=fat_image(monkeypatch);after=bytearray(before)
    after[2048+510:2048+514]=b'ABCD'
    a=tmp_path/'a';b=tmp_path/'b';a.write_bytes(before);b.write_bytes(after)
    assert audit.compare_partition_outside_cp(a,b,((510,514),))['CP_clusters']==2
    after[3500]=1;b.write_bytes(after)
    with pytest.raises(ValueError,match='after reviewed ranges'):audit.compare_partition_outside_cp(a,b,((510,514),))

@pytest.mark.parametrize('kind',['fat_copy','cycle','tail','directory_timestamp'])
def test_fat_metadata_and_chain_drift_is_rejected(tmp_path,monkeypatch,kind):
    before=fat_image(monkeypatch);after=bytearray(before)
    if kind=='fat_copy':after[1027]^=1
    elif kind in ('cycle','tail'):
        # cluster 2 self-cycle, or cluster 3 has a valid data successor after expected EOF.
        for start in (512,1024):
            if kind=='cycle':after[start+3]=2
            else:after[start+4]=0x40;after[start+5]=0
    else:after[1536+22]=1
    a=tmp_path/'a';b=tmp_path/'b';a.write_bytes(before);b.write_bytes(after)
    with pytest.raises(ValueError):audit.compare_partition_outside_cp(a,b,((510,514),))


def test_a7l6_window_cannot_be_expanded_into_patch_permission(monkeypatch):
    before=bytes(100);after=bytearray(before)
    monkeypatch.setattr(audit,'CP_BYTES',100);monkeypatch.setattr(audit,'BASE_CP',hashlib.sha256(before).hexdigest())
    monkeypatch.setattr(audit,'CP_WINDOW',(10,30));after[20]=1
    with pytest.raises(ValueError,match='overlap'):audit.validate_cp_scope(before,after,((20,21),))

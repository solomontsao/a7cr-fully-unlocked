"""Independent adverse-I/O review of project files and delayed validation."""
import errno
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from bin_studio.project import Project, ProjectError
from tools.sd_lut.a7cr6 import A7CR6


def _unsupported_link(*args,**kwargs):
    raise OSError(errno.EOPNOTSUPP,'injected filesystem without hard links')


class _PartialWriter:
    def __init__(self,stream,target,replacement=False):
        self.stream=stream;self.target=target;self.replacement=replacement
    def __getattr__(self,name):return getattr(self.stream,name)
    def __enter__(self):self.stream.__enter__();return self
    def write(self,data):
        self.stream.write(data[:23]);self.stream.flush()
        raise OSError(errno.ENOSPC,'injected partial output')
    def __exit__(self,*args):
        result=self.stream.__exit__(*args)
        if self.replacement:
            # Replace only after closing the failed writer, also valid on Windows.
            new=self.target.with_name('other-writer.complete')
            new.write_bytes(b'new owner content')
            os.replace(new,self.target)
        return result


def _partial_failure(monkeypatch,target,*,replacement=False):
    original_open=Path.open
    def opener(path,mode='r',*args,**kwargs):
        stream=original_open(path,mode,*args,**kwargs)
        return _PartialWriter(stream,target,replacement) if path==target and mode=='xb' else stream
    monkeypatch.setattr(os,'link',_unsupported_link)
    monkeypatch.setattr(Path,'open',opener)


def test_partial_no_hardlink_output_is_removed_and_project_stays_dirty(tmp_path,monkeypatch):
    p=Project.new_neutral();p.rename_slot(0,'Pending','PN')
    target=tmp_path/'new.BIN';before=p.to_bin()
    _partial_failure(monkeypatch,target)
    with pytest.raises(OSError,match='partial output'):p.export_bin(target)
    assert not target.exists()
    assert not list(tmp_path.glob('.a7cr-bin-*.tmp'))
    assert p.to_bin()==before and p.is_dirty


def test_failed_project_save_does_not_claim_saved_or_leave_partial(tmp_path,monkeypatch):
    p=Project.new_neutral();p.rename_slot(0,'Pending','PN')
    target=tmp_path/'new.a7crproject'
    _partial_failure(monkeypatch,target)
    with pytest.raises(OSError):p.save(target)
    assert p.path is None and p.is_dirty and not target.exists()


def test_failure_cleanup_preserves_a_different_new_owner(tmp_path,monkeypatch):
    p=Project.new_neutral();target=tmp_path/'new.BIN'
    _partial_failure(monkeypatch,target,replacement=True)
    with pytest.raises(OSError):p.export_bin(target)
    assert target.read_bytes()==b'new owner content'
    assert not list(tmp_path.glob('.a7cr-bin-*.tmp'))


def test_exclusive_fallback_never_removes_file_created_by_other_writer(tmp_path,monkeypatch):
    p=Project.new_neutral();target=tmp_path/'new.BIN'
    def race(source,destination):
        Path(destination).write_bytes(b'external creator')
        _unsupported_link()
    monkeypatch.setattr(os,'link',race)
    with pytest.raises(FileExistsError):p.export_bin(target)
    assert target.read_bytes()==b'external creator'
    assert not list(tmp_path.glob('.a7cr-bin-*.tmp'))


def test_fallback_fsync_failure_removes_own_complete_but_unconfirmed_output(tmp_path,monkeypatch):
    p=Project.new_neutral();target=tmp_path/'new.BIN';calls=[]
    actual_fsync=os.fsync
    def fsync(fd):
        calls.append(fd)
        if len(calls)==2:raise OSError(errno.ENOSPC,'injected destination fsync')
        return actual_fsync(fd)
    monkeypatch.setattr(os,'link',_unsupported_link);monkeypatch.setattr(os,'fsync',fsync)
    with pytest.raises(OSError,match='destination fsync'):p.export_bin(target)
    assert len(calls)==2 and not target.exists()


def test_staging_failure_preserves_explicit_overwrite_destination(tmp_path,monkeypatch):
    p=Project.new_neutral();target=tmp_path/'existing.BIN';target.write_bytes(b'original file')
    def fail(fd):raise OSError(errno.ENOSPC,'injected staging fsync')
    monkeypatch.setattr(os,'fsync',fail)
    with pytest.raises(OSError,match='staging fsync'):p.export_bin(target,overwrite=True)
    assert target.read_bytes()==b'original file'
    assert not list(tmp_path.glob('.a7cr-bin-*.tmp'))


@pytest.mark.parametrize('bad',[
    {'map':{1:'value'}},
    {'nested':[{'key':{True:1}}]},
    {'tuple':(1,2)},
    {'nested':[float('nan')]},
    {'nested':{'infinity':float('inf')}},
])
@pytest.mark.parametrize('field',['report','source'])
def test_late_metadata_validation_is_atomic_and_roundtrip_types_do_not_drift(bad,field):
    p=Project.new_default();before=p.slots;revision=p.revision
    value={'table':bytes([1])*1215,'report':{},'source':{}}
    value[field]=bad
    with pytest.raises(ProjectError):p.apply_conversion(2,value)
    assert p.slots==before and p.revision==revision


def test_cyclic_metadata_rejected_without_mutating_project():
    p=Project.new_default();before=p.to_bin();cycle={};cycle['self']=cycle
    with pytest.raises(ProjectError):p.apply_conversion(0,{'table':bytes(1215),'report':cycle,'source':{}})
    assert p.to_bin()==before and p.revision==0


def test_v6_import_project_roundtrip_preserves_original_large_assets(tmp_path):
    original=Project.new_default().to_bin(6)
    source=tmp_path/'source.BIN';source.write_bytes(original)
    p=Project.from_bin(source);saved=tmp_path/'self-contained.a7crproject';p.save(saved)
    source.unlink()
    q=Project.load(saved)
    assert q.to_bin(6)==original and p.slots==q.slots
    promoted=A7CR6.parse(q.to_bin(7));old=A7CR6.parse(original)
    for index in range(1,7):
        assert promoted.icon_for(index,'normal')['raw']==old.icon_for(index,'normal')['raw']
        assert promoted.icon_for(index,'selected')['raw']==old.icon_for(index,'selected')['raw']
        assert promoted.tables[index-1][0]==old.tables[index-1][0]


def test_generated_icon_label_change_leaves_all_other_slots_identical():
    p=Project.new_default();before=p.slots
    p.rename_slot(3,'Four views','VIEW')
    after=p.slots
    assert after[:3]==before[:3] and after[4:]==before[4:]
    parsed=A7CR6.parse(p.to_bin())
    assert parsed.short_codes[3]=='VIEW'
    for view in ('normal','selected','compact','portrait'):
        icon=parsed.icon_for(4,view)
        assert icon['code']=='VIEW' and icon['slot']==4

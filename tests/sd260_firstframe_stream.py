"""AArch64 worker fixture for a single independently selected test volume."""
import struct
from unittest.mock import patch

import sd260_size_support
from sd260_guard_support import CELL
from sd260_session import sha
from test_sd260_continuity_sdk import BlockingWorker
from tools.sd_lut.runtime import firstframe_stream as reader


def build(folder, lto=False):
    with patch.object(sd260_size_support,'sd260_size',reader):
        elf,report=sd260_size_support.build(folder,lto=lto)
    report['external_guard_bytes']=reader.GUARD_BYTES
    for name in ('continuity_sdk.py','continuity_sdk.c','firstframe_stream_read.c','firstframe_stream.py'):
        path=reader.SOURCE/name
        report['sources'][str(path.relative_to(reader.SOURCE.parents[2]))]=sha(path.read_bytes())
    return elf,report


class SingleDrive(BlockingWorker):
    """Same emulated synchronous SDK as the previous worker.

    Override drive probing statistics because a complete attempt no longer
    starts at A. Each open is a distinct attempt on this one volume.
    """
    def __init__(self,*args,drive='A',media=None,**kw):
        super().__init__(*args,sd_drive=drive,**kw)
        self.media_word=reader.media_word(self.key,media)
        self.uc.mem_write(CELL+reader.MEDIA_OFFSET,struct.pack('<I',self.media_word))

    def sd_open(self,uc,address,size,user):
        path=self.cstr(self.reg(0))
        assert path==self.sd_drive+':/A7CR6.BIN' and self.reg(1)==1 and not self.sd_handles
        if self.sd_drive!='A':
            self.sd_scans+=1
        super().sd_open(uc,address,size,user)


def sample(key,drive='A',generation=1):
    return reader.Media(key,generation,drive,True,True,True,True)

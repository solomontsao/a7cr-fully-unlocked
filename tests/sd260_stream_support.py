"""A/B measurements on complete in-memory R2 inputs. No clock or device."""
import pytest

from sd260_session import R2Session, sha, cold_state
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_r2_stream import specialise
from tools.native_recipe.cp_publication_ack import BASE, LOCK_RETURN, UNLOCK_RETURN
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from tools.native_recipe.cp_publication_ack_probe import TARGETS, CHUNKS
from tools.native_recipe.cp_upload_receipt_probe import UploadTrace, check_trace


class StreamSession(R2Session):
    """Build the comparison *before* the in-memory AP trial, never mid-run."""
    def __init__(self, original):
        from tools.native_recipe import cp_memory
        self.cp = original.cp
        self.bundle = specialise(self.cp, original.bundle)
        memory = bytearray(original._cold)
        assert sha(memory)==original.fixture_sha
        for offset, raw in self.bundle.fragments.items():
            old = original.bundle.fragments[offset]
            assert memory[offset:offset+len(old)]==old
            if old != raw:
                assert CP_BASE+offset in (BASE, LOCK_RETURN)
                assert not any(memory[offset+len(old):offset+len(raw)])
                memory[offset:offset+len(raw)] = raw
        for offset, raw in self.bundle.fragments.items():
            assert memory[offset:offset+len(raw)]==raw
        assert memory[cp_memory.STATE_FILE:cp_memory.STATE_FILE+cp_memory.STATE_BYTES]==cold_state()
        self._cold = bytes(memory)
        self.fixture_sha = sha(self._cold)
        assert self.fixture_sha != original.fixture_sha


@pytest.fixture(scope='module')
def streamed(session):
    return StreamSession(session)


class CopyMeter:
    """Observe decoded instructions, read/write widths, addresses and grouping.

    Count only the copy interval from return of the peer interlock through
    the last copy. Timing, caches, bus cycles and WFE latency are unknown.
    """
    def __init__(self, u):
        from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_HOOK_MEM_READ
        from unicorn.arm_const import UC_ARM_REG_PC
        self.u, self.pc = u, UC_ARM_REG_PC
        self.trace = UploadTrace(u)
        self.hooks = []
        self.clear()
        # A global instruction hook avoids missing helper calls. Install only
        # after the unrelated colour processing has finished.
        self.hooks.append(u.hook_add(UC_HOOK_CODE,self.execute))
        self.hooks.append(u.hook_add(UC_HOOK_MEM_READ,self.read,begin=SNAPSHOT_VA-32,
                                     end=SNAPSHOT_VA+3240+31))
        for target in TARGETS:
            self.hooks.append(u.hook_add(UC_HOOK_MEM_WRITE,self.store,begin=target,
                                         end=target+0xFFFF))
        u.ctl_flush_tb()

    def execute(self, u, pc, size, data):
        if pc == LOCK_RETURN:
            assert self.running is False
            self.running = True
            self.start = self.count
        if pc in (0x78ACE0,UNLOCK_RETURN) and self.running:
            self.running = False
            (self.spans if pc==0x78ACE0 else self.failed).append(self.count-self.start)
        if self.running:
            self.count += 1

    def read(self, u, kind, address, size, value, data):
        if self.running:
            self.source.append((address,size))

    def store(self, u, kind, address, size, value, data):
        if not self.running:
            return
        assert size == 4
        self.dest.append((address,size))
        pc = u.reg_read(self.pc)
        if self.last != pc:
            self.groups.append(0)
        self.last = pc
        self.groups[-1] += 1

    def clear(self):
        self.running, self.last, self.count, self.groups = False, None, 0, []
        self.spans, self.failed, self.source, self.dest = [], [], [], []
        self.trace.clear()

    def finish(self, observer, epoch, expected, target, source, serial, *, fast):
        assert not self.running and not observer.pending
        event = observer.transfers[-1]
        assert event['ticket']==serial and event['payload']==source and event['target']==target
        assert event['locks']==event['unlocks']==1 and event['lock_result']==event['status']==0
        assert event['gate_clear_before_finish'] and observer.payload(target)==expected
        assert len(event['copies'])==(0 if fast else 8)
        checked = check_trace(self.trace,target=target,source=source,epoch=epoch,
                              ticket=serial,payload=expected)
        assert not self.trace.reads and checked['cpu_stores_match']
        assert self.groups == [width for _,n in CHUNKS
                               for width in [4]*(n//16)+([(n%16)//4] if n%16 else [])]
        assert sum(self.groups)==405 and not self.failed and self.spans==[self.count]
        assert self.source == [(source+i,4) for i in range(0,1620,4)]
        assert self.dest == [(target+off+i,4) for off,n in CHUNKS for i in range(0,n,4)]
        return self.count, tuple(self.trace.writes), tuple(self.groups)

    def close(self):
        self.trace.close()
        for hook in self.hooks:
            self.u.hook_del(hook)
        self.hooks.clear()

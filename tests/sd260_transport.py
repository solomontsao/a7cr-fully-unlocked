"""Real host datagrams between independent emulated AP and CP processors.

No camera IPC is inferred. The separate host storage service delivers the
actual frozen CP file. Neither that service nor the CP gets a copy of the
AP offer outside the datagram protocol. Private interpreter memory only.
"""
from dataclasses import replace
import json
import multiprocessing
import os
import socket
import struct
import time
import traceback
from types import FunctionType, SimpleNamespace

from unicorn import Uc, UC_ARCH_ARM, UC_ARCH_ARM64, UC_MODE_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn import arm_const as arm, arm64_const as a64

from sd260_handoff import Id, Frozen, Adapter, SUCCESS, REF, MAIL
from sd260_session import sha
from tools.native_recipe.colour_transport import LAB, build

EMPTY,BIND,SEND,WAIT,READY,SENT,TAKEN,REJECTED,TIMEOUT,RESET,SPENT = range(11)
SIZE,HEADER,DATA,PARTS=2688,32,256,12
LOCAL,KEY,FRAME,PACKET,END,STACK=(LAB+i*4096 for i in (1,2,3,4,5,15))
BUDGET=5000


def ms():
    return time.monotonic_ns()//1_000_000


class Transport:
    """A single owner drives the target C code. Clock and I/O are explicit."""
    def __init__(self,image,key,cpu=None):
        self.ap='ct_bind' in image.entries
        self.image=image
        if self.ap:
            self.u=cpu if cpu is not None else Uc(UC_ARCH_ARM64,UC_MODE_ARM)
            self.r0,self.lr=a64.UC_ARM64_REG_X0,a64.UC_ARM64_REG_X30
            self.pc,self.sp=a64.UC_ARM64_REG_PC,a64.UC_ARM64_REG_SP
        else:
            self.u=cpu if cpu is not None else Uc(UC_ARCH_ARM,UC_MODE_THUMB)
            self.r0,self.lr=arm.UC_ARM_REG_R0,arm.UC_ARM_REG_LR
            self.pc,self.sp=arm.UC_ARM_REG_PC,arm.UC_ARM_REG_SP
        self.u.mem_map(LAB,65536)
        self.u.mem_write(LAB,image.code)
        self.u.mem_write(KEY,key.packed())
        self.u.mem_write(LOCAL+2724,b'guard')
        self.size=DATA if self.ap else HEADER

    def call(self,name,*args):
        u=self.u
        for i,value in enumerate((LOCAL,*args)):
            u.reg_write(self.r0+i,value&0xffffffff)
        u.reg_write(self.sp,STACK)
        u.reg_write(self.lr,END+int(not self.ap))
        u.emu_start(self.image.entries['ct_'+name],END,count=2_000_000)
        assert u.reg_read(self.pc)==END and u.reg_read(self.sp)==STACK
        assert u.mem_read(LOCAL+2724,5)==b'guard'
        return u.reg_read(self.r0)

    def init(self,now,budget=BUDGET):
        return self.call('init',KEY,now,budget)

    def state(self):
        return struct.unpack('<2I',self.u.mem_read(LOCAL+24,8))

    def bind(self,data,now):
        self.u.mem_write(PACKET,data)
        return self.call('bind',PACKET,len(data),now)

    def emit(self,now):
        self.u.mem_write(FRAME,b'\xa5'*(self.size+1))
        status=self.call('out',FRAME,self.size,now)
        data=bytes(self.u.mem_read(FRAME,self.size))
        assert self.u.mem_read(FRAME+self.size,1)==b'\xa5'
        if status not in (WAIT,READY):
            assert data==b'\xa5'*self.size
            return status,None
        return status,data

    def feed(self,data,now):
        assert len(data)<=4096
        if data:
            self.u.mem_write(FRAME,data)
        return self.call('in',FRAME,len(data),now)

    def take(self,now,dest=PACKET):
        before=bytes(self.u.mem_read(dest,SIZE+1))
        status=self.call('take',dest,SIZE,now)
        after=bytes(self.u.mem_read(dest,SIZE+1))
        if status!=TAKEN:
            assert after==before
            return status,None
        assert before[-1]==after[-1]
        return status,after[:-1]


def send(sock,data,deadline):
    left=deadline-ms()
    if left<=0:
        return False
    sock.settimeout(left/1000)
    try:
        return sock.send(data)==len(data)
    except TimeoutError:
        return False


def receive(sock,maximum,deadline):
    left=deadline-ms()
    if left<=0:
        return None
    sock.settimeout(left/1000)
    try:
        # An oversized datagram must never look like a valid prefix.
        return sock.recv(maximum+1)
    except TimeoutError:
        return None


def _publisher(peer,service,elf,key,files,raw,expected_cp,image,final_ack):
    """The child has its own AP CPU, VFS, clock and socket descriptor."""
    from sd260_linked import Joined,BUFFER
    from test_sd_native_transaction import CP,durable
    from test_sd260_linked import FLOW
    try:
        expected=durable(files)|{CP:expected_cp}
        m=Joined(elf,key,files,raw,expected)
        log=m.boot(0,retry=True)
        status,packet=m.result()
        assert m.events_cpu==FLOW and status==SUCCESS and log['changed_targets']==1
        assert m.frozen.files==expected and packet[8:-4]==m.frozen.manifest(key)
        tx=Transport(image,key,m.uc)
        # Simulated file service only. No Offer, digest list or receipt here.
        service.send('file')
        service.send_bytes(m.frozen.files[CP])
        assert service.poll(90) and service.recv()=='begin'
        zero=ms()
        assert tx.init(zero)==BIND
        # Bind the AArch64 publisher's in-place buffer without host rewriting it.
        assert tx.call('bind',BUFFER+5756,SIZE,ms())==SEND
        frames,acks=[],[]
        for i in range(PARTS):
            outcome,block=tx.emit(ms())
            assert outcome==WAIT and tx.state()==(WAIT,i)
            assert send(peer,block,zero+BUDGET)
            frames.append(sha(block))
            reply=receive(peer,HEADER,zero+BUDGET)
            if i==PARTS-1 and final_ack!='normal':
                assert reply is None and tx.call('tick',ms())==TIMEOUT
                assert tx.state()==(TIMEOUT,PARTS-1)
                elapsed=ms()-zero
                if final_ack=='late':
                    # The transaction is closed. A separate test observation
                    # delivers one delayed datagram to the spent endpoint.
                    service.send('expired')
                    reply=receive(peer,HEADER,ms()+120000)
                    assert reply is not None and len(reply)==HEADER
                    assert tx.feed(reply,ms())==SPENT and tx.state()==(TIMEOUT,PARTS-1)
                    acks.append(sha(reply))
                break
            assert reply is not None and len(reply)==HEADER
            result=tx.feed(reply,ms())
            assert result==(SENT if i==PARTS-1 else SEND)
            acks.append(sha(reply))
        if final_ack=='normal':
            assert tx.state()==(SENT,PARTS)
            elapsed=ms()-zero
        assert tx.call('stop')==SPENT and tx.emit(ms())==(SPENT,None)
        service.send(dict(pid=os.getpid(),data=frames,acks=acks,
                          packet=sha(packet),flow=m.events_cpu,cp=sha(m.frozen.files[CP]),
                          final=tx.state()[0],confirmed=tx.state()[1],elapsed_ms=elapsed))
    except BaseException:
        service.send(dict(error=traceback.format_exc()))
        raise
    finally:
        service.close()
        peer.close()


def _message(channel,timeout):
    if not channel.poll(timeout):
        raise TimeoutError('AP replay control did not return')
    result=channel.recv()
    if isinstance(result,dict) and 'error' in result:
        raise AssertionError(result['error'])
    return result


def transport_once(pair,baseline,reservation,inputs,*,mode='disconnected',final_ack='normal'):
    """Execute a queued AP transaction and drive PRELOAD and POST on one CP.

    The test uses the same fixture inputs as test_sd260_preload. It returns
    a JSON-compatible observation, never files, handles or an executable.
    """
    import test_sd260_preload as prior
    from test_sd_native_transaction import CP,durable
    from tools.sd_lut.runtime.emulate import elf_languages
    assert mode in ('disconnected','stable','lost','reset')
    assert final_ack in ('normal','lost','late')
    raw,zero=inputs
    key=Id(boot=53,owner=6,generation=31)
    ap,cp=build('AP'),build('CP')
    image=prior.build('PRELOAD')
    files=dict(baseline)
    files[CP]=replace(files[CP],data=reservation.expected(zero))
    expected=reservation.expected(raw)
    context=multiprocessing.get_context('spawn')
    parent,worker=context.Pipe()
    local,remote=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
    child=context.Process(target=_publisher,args=(
        remote,worker,pair[0],key,files,raw,expected,ap,final_ack))
    child.start()
    remote.close()
    worker.close()
    observed={}
    try:
        assert _message(parent,150)=='file'
        assert parent.poll(15)
        actual=parent.recv_bytes(maxlength=len(expected))
        assert actual==expected
        frozen=Frozen.freeze(SimpleNamespace(languages=elf_languages(pair[0])),
                             raw,durable(files)|{CP:actual})
        def setup(group,cpu):
            assert group[2] is None and group[3] is frozen and not observed
            reader=Adapter(image,key,cpu)
            rx=Transport(cp,key,cpu)
            assert reader.u is rx.u and not any(cpu.mem_read(MAIL,SIZE))
            cpu.mem_write(REF,frozen.manifest(key))
            cpu.mem_write(prior.LOAD,bytes.fromhex('7047'))
            cpu.mem_write(prior.SERVICES,struct.pack('<3I',REF,prior.LOAD|1,prior.TASK))
            reader.trace=[]
            def seen(u,pc,width,name):
                reader.trace.append(name)
            for name,addr in (dict(image.entries)|{'load':prior.LOAD,'task':prior.TASK}).items():
                cpu.hook_add(UC_HOOK_CODE,seen,name,begin=addr&~1,end=addr&~1)
            data,acks=[],[]
            start=ms()
            assert rx.init(start)==WAIT
            parent.send('begin')
            for i in range(PARTS):
                frame=receive(local,DATA,start+BUDGET)
                assert frame is not None and len(frame)==DATA
                assert rx.feed(frame,ms())==SEND
                status,reply=rx.emit(ms())
                assert status==(READY if i==PARTS-1 else WAIT)
                if i==PARTS-1 and final_ack!='normal':
                    # A fault in the host transport *after* generation.
                    # The CP cannot infer the AP's receipt from a local write.
                    observed['withheld']=reply
                else:
                    assert send(local,reply,start+BUDGET)
                data.append(sha(frame))
                acks.append(sha(reply))
                assert not any(cpu.mem_read(MAIL,SIZE))
            status,offer=rx.take(ms(),MAIL)
            assert status==TAKEN and rx.state()==(TAKEN,PARTS)
            assert rx.take(ms(),MAIL)==(SPENT,None)
            assert rx.feed(frame,ms())==SPENT and not reader.trace
            # The prior verifier reports the size of the actual received
            # offer. Give it the bytes only after the C copy to MAIL.
            group[2]=offer
            observed.update(frames=data,acks=acks,packet=sha(offer),elapsed_ms=ms()-start)
            return reader

        # Reuse the previous test's full verifier with a local function namespace.
        # No assignment to prior.setup, no monkeypatch of any previous validator.
        original=prior.test_one_invocation_before_load_to_async_post
        run=FunctionType(original.__code__,dict(original.__globals__,setup=setup),
                         original.__name__,original.__defaults__,original.__closure__)
        records={}
        run([image,key,None,frozen],inputs,reservation,mode,records.__setitem__)
        result=json.loads(records['preload'])
        if final_ack=='late':
            assert _message(parent,10)=='expired'
            assert send(local,observed['withheld'],ms()+2000)
        outcome=_message(parent,10)
        child.join(10)
        assert child.exitcode==0 and child.pid==outcome['pid']!=os.getpid()
        assert observed['packet']==outcome['packet']
        seen=PARTS-int(final_ack=='lost')
        assert observed['frames']==outcome['data'] and observed['acks'][:seen]==outcome['acks']
        assert outcome['confirmed']==PARTS-int(final_ack!='normal')
        assert outcome['final']==(SENT if final_ack=='normal' else TIMEOUT)
        assert len(set(observed['frames']))==len(set(observed['acks']))==PARTS
        assert outcome['cp']==result['ap_sha256']==result['post']['ap_output_sha256']==sha(actual)
        assert result['post']['case']==mode and result['source_sha256']==sha(raw)
        assert result['custom_entry'] and result['flow'].count('task')==1
        return dict(ap=ap.report(),cp=cp.report(),ap_flow=outcome['flow'],
                    cp_flow=result['flow'],packet_sha256=observed['packet'],
                    data_sha256=observed['frames'],ack_sha256=observed['acks'],
                    datagrams=PARTS,receipts=outcome['confirmed'],data_bytes=DATA*PARTS,
                    ack_policy=final_ack,ack_generated=PARTS,ack_delivered=seen,
                    receipt_bytes=HEADER*seen,budget_ms=BUDGET,
                    tx_elapsed_ms=outcome['elapsed_ms'],rx_elapsed_ms=observed['elapsed_ms'],
                    tx_status=outcome['final'],rx_status=TAKEN,boot=key.boot,
                    process_count=2,distinct_pids=True,host_socket='AF_UNIX/SOCK_DGRAM',
                    host_file_service=True,host_identity=True,joined_callback=True,
                    callback_sha256=pair[2]['sha256'],preload=result)
    finally:
        local.close()
        parent.close()
        child.join(5)
        if child.is_alive():
            child.terminate()
            child.join(5)
        child.close()

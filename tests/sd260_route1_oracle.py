"""Original consumer algorithms on independently supplied R2 target data.

Only source inputs are copied from the completed parent. No candidate output,
receipt, prepared flag or selector is supplied to the reference algorithms.
"""
import hashlib
import struct

from tools.native_recipe.cp_joint_workers_probe import (
    install_native_table_oracle,INNER_BANK,INNER_BYTES)
from tools.native_recipe.cp_joint_frames_probe import (
    compact_expansion_oracle,SIZE,DST,OWNER,MODE)
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from tools.native_recipe.cp_pack import PROPOSED_VA,RECORDS_OFFSET,RECORD_BYTES,GAMMA_OFFSET
from tools.native_recipe.cp_workers_probe import SNAPSHOT,COLOUR_BANK,COLOUR_BYTES,load_native_coefficients
from tools.sd_lut.native_bin import NativeBIN

COMMIT,LIFE=0x111D80,0x111D00


def reference(j,slot):
    if hasattr(j,'route1_oracle'):return j.route1_oracle
    from tools.native_recipe.cp_commit_collector_probe import CollectorMachine
    from tools.native_recipe.cp_workers_services import ColourBufferService,BUFFER_VIRTUAL
    m=CollectorMachine(j.cp,j.images['lifecycle'])
    m.prepare_inner_route();m.warmup()
    service=ColourBufferService(m)
    assert service.initialize_native()==BUFFER_VIRTUAL
    m.u.mem_map(MODE&~4095,0x20000)
    # The existing independent Gamma table helper uses 31100000. Relocate
    # only this authored debug-input DB, through its original decoder, first.
    extent=(m.collector_database['bytes']+4095)&~4095
    data=bytes(m.u.mem_read(0x31100000,extent))
    m.u.mem_map(0x32200000,extent);m.u.mem_write(0x32200000,data)
    assert m.kernel.call(0x55E1B4,0x32200000)==0
    m.u.mem_unmap(0x31100000,extent)
    j.route1_oracle=(m,service)
    return m,service


def compare(j,raw,slot,parameter):
    m=j.machine;recipe=NativeBIN.parse(raw).native_recipes[slot]
    assert recipe is not None
    oracle,service=reference(j,slot)
    # Same actual parent output is the independent original workers' input.
    # The reference is unmodified CP consumer code, with native target tables.
    source=bytes(m.u.mem_read(SNAPSHOT,0x5088))
    oracle.u.mem_write(SNAPSHOT,source)
    if parameter==21:
        from tools.native_recipe.cp_absolute_profile_probe import (
            install_profile21,authored_bank21_oracle,MATRIX,CHROMA)
        install_profile21(oracle)
    if not hasattr(oracle,'route1_rows'):
        oracle.route1_rows=install_native_table_oracle(oracle,j.cp,recipe,j.pack,j.grids,slot)
    else:
        start=RECORDS_OFFSET+slot*RECORD_BYTES+GAMMA_OFFSET
        oracle.u.mem_write(0x31100000,j.pack[start:start+14*576])
        load_native_coefficients(oracle,recipe)
    rows=oracle.route1_rows
    # Native data-table replacement is an oracle input. Signal an actual
    # external source change for each replacement, as the original standalone
    # reference's token=1 does on its first generation. Never set dirty,
    # prepared, selector or stage results in this independent reference.
    token=getattr(oracle,'route1_token',0)+1
    oracle.route1_token=token;oracle.set_inner_producer_input(token,1)
    if parameter==21:
        for address,key in ((MATRIX+0x1E0,'matrix_hex'),(CHROMA+0x1250,'cc1_hex')):
            oracle.u.mem_write(address,bytes.fromhex(recipe['basis'][key]))
        authored_bank21_oracle(oracle,recipe)
    assert oracle.run_gamma()['counts']['0x42be40']==1
    plain=oracle.run_colour()
    assert plain['native_parameter']==parameter and oracle.parameters[-16:]==[parameter]*16
    domain=m.read32(COMMIT+68);index=m.read32(LIFE+36)
    inner=INNER_BANK-INNER_BYTES+(m.read32(COMMIT+76)^1)*INNER_BYTES
    actual_gamma=bytes(m.u.mem_read(inner,INNER_BYTES))
    # Original native workers advance their outer selectors themselves;
    # the candidate defers the same stores until its managed collectors.
    assert (oracle.selector(),oracle.gamma_selector())==(index,m.read32(LIFE+32)),(
        slot,token,(oracle.selector(),oracle.gamma_selector()),(index,m.read32(LIFE+32)))
    expected_gamma=bytearray(oracle.u.mem_read(inner,INNER_BYTES))
    custom_row=52+slot*2+domain
    for offset in (0x18,0x20,0x1C0,0x1C4):
        assert struct.unpack_from('<I',expected_gamma,offset)[0]==rows[domain]
        assert struct.unpack_from('<I',actual_gamma,offset)[0]==custom_row
        struct.pack_into('<I',expected_gamma,offset,custom_row)
    # Both original collectors advanced the reference and candidate through
    # the previous generation. Internal pointer fields now match byte-for-byte.
    for offset,relative in ((0x1B8,0x40C),(0x1BC,0x3DC)):
        assert struct.unpack_from('<I',expected_gamma,offset)[0]==inner+relative
        assert struct.unpack_from('<I',actual_gamma,offset)[0]==inner+relative
    assert actual_gamma==expected_gamma,[(hex(i),a,b) for i,(a,b) in enumerate(zip(actual_gamma,expected_gamma)) if a!=b][:16]
    actual_colour=m.bank(index);expected_colour=bytearray(oracle.bank(index))
    candidate_grid=struct.unpack_from('<I',actual_colour,0x7E8)[0]
    oracle_grid=struct.unpack_from('<I',expected_colour,0x7E8)[0]
    assert candidate_grid==PROPOSED_VA+0xF400+slot*1215
    assert oracle_grid==0x110020+slot*1215
    for machine,grid in ((m,candidate_grid),(oracle,oracle_grid)):
        assert machine.u.mem_read(grid,1215)==j.grids[slot]
    struct.pack_into('<I',expected_colour,0x7E8,candidate_grid)
    assert actual_colour==expected_colour,[(hex(i),a,b) for i,(a,b) in enumerate(zip(actual_colour,expected_colour)) if a!=b][:16]
    expanded=compact_expansion_oracle(j.cp,j.grids[slot])
    for machine,colour in ((m,actual_colour),(oracle,expected_colour)):
        pointer=struct.unpack_from('<I',colour,0x684)[0]
        assert machine.u.mem_read(pointer,SIZE)==expanded
    assert m.u.mem_read(SNAPSHOT_VA+index*SIZE,SIZE)==expanded
    j.verify_retained()
    from tools.native_recipe.cp_commit_collector_probe import run_collector
    if not getattr(oracle,'route1_bound',False):
        from tools.native_recipe.cp_joint_frames_probe import MASTER
        # Bind the reference owner to its actual current native worker banks.
        # The complete original collector advances inner Gamma as well;
        # no selector or bank history is authored by the reference fixture.
        oracle.u.mem_write(MASTER,source)
        oracle.call(0xB2E73E,MASTER,OWNER)
        oracle.write32(oracle.read32(OWNER+4),0x1357)
        for at in (0x8D0F84,0x8CEF7A,0xA15A46):oracle.call(at)
        oracle.route1_bound=True
    assert oracle.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
    history=run_collector(oracle)
    assert history['original_collector_returned'] and history['error'] is None,history
    assert oracle.selector()==oracle.gamma_selector()==index
    return dict(parameter=parameter,slot=slot,bank=index,domain=domain,
        source_sha256=hashlib.sha256(source).hexdigest(),
        oracle_external_change_token=token,
        gamma_bytes=INNER_BYTES,gamma_sha256=hashlib.sha256(actual_gamma).hexdigest(),
        colour_bytes=COLOUR_BYTES,colour_sha256=hashlib.sha256(actual_colour).hexdigest(),
        matrix_and_cc1_in_full_colour_bank=True,
        expanded_bytes=SIZE,expanded_sha256=hashlib.sha256(expanded).hexdigest(),
        sealed_bytes=SIZE,native_custom_consumers_installed=False,
        relocated_row_offsets=[0x18,0x20,0x1C0,0x1C4],
        verified_internal_bank_pointers={'0x1b8':'bank+0x40c','0x1bc':'bank+0x3dc'},
        relocated_grid_pointer=0x7E8)


def retain(j,slot,epoch):
    m=j.machine;expanded=compact_expansion_oracle(j.cp,j.grids[slot])
    frame=j.first_frame if not j.frames else j.pool.factory()
    assert frame and frame not in [row[0] for row in j.frames]
    m.kernel.call(0x749C94,frame+DST,OWNER,MODE,0)
    assert j.pool.call('nf_frame_epoch',frame+DST)==epoch
    assert j.pool.payload(frame)==expanded
    j.frames.append((frame,epoch,expanded,m.read32(frame+0x33F4)))
    j.verify_retained()
    return dict(frame=hex(frame),epoch=epoch,bytes=SIZE,
                sha256=hashlib.sha256(expanded).hexdigest(),original_copy_749c94=True)


def retain_native(j,epoch):
    """Check actual replacement bank/seal/private frame against native code."""
    m=j.machine;expanded=compact_expansion_oracle(j.cp,j.native)
    index=m.read32(LIFE+36)
    assert index in (0,1) and m.selector()==m.gamma_selector()==index
    pointer=struct.unpack_from('<I',m.bank(index),0x684)[0]
    assert bytes(m.u.mem_read(pointer,SIZE))==expanded
    assert bytes(m.u.mem_read(SNAPSHOT_VA+index*SIZE,SIZE))==expanded
    frame=j.first_frame if not j.frames else j.pool.factory()
    assert frame and frame not in [row[0] for row in j.frames]
    m.kernel.call(0x749C94,frame+DST,OWNER,MODE,0)
    assert j.pool.call('nf_frame_epoch',frame+DST)==epoch
    assert j.pool.payload(frame)==expanded
    j.frames.append((frame,epoch,expanded,m.read32(frame+0x33F4)))
    j.verify_retained()
    return dict(bank=index,frame=hex(frame),epoch=epoch,bytes=SIZE,
        sealed_and_actual_frame_sha256=hashlib.sha256(expanded).hexdigest(),
        oracle='original compact expansion on independently supplied native input',
        original_copy_749c94=True)

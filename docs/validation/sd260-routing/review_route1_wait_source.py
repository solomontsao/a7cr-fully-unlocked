"""Read-only source checks for the original route-one finite-wait chain.

This checks the supplied plaintext application instructions. It does not run a
scheduler, supply a signal, infer hardware time units or complete a collector.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, default=HERE / 'review-route1-wait-source.json')
args = parser.parse_args()
if not __debug__:
    raise RuntimeError('Assertions must be enabled')
sha = lambda raw: hashlib.sha256(raw).hexdigest()
cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
assert sha(cp) == '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c'
base = 0x108000
checks = []

def instruction(address, mnemonic, operands, *, thumb=False):
    mode = (CS_MODE_THUMB if thumb else CS_MODE_ARM) | CS_MODE_LITTLE_ENDIAN
    current = next(Cs(CS_ARCH_ARM, mode).disasm(cp[address-base:address-base+8], address))
    assert (current.mnemonic, current.op_str) == (mnemonic, operands), hex(address)
    checks.append(dict(address=hex(address), instruction=mnemonic + ' ' + operands,
                       instruction_sha256=sha(current.bytes)))

for at, mnemonic, operands in (
    (0x4DCE34,'movw','r1, #0x200'), (0x4DCE38,'movt','r1, #0x100'),
    (0x4DCE4E,'movs','r0, #4'), (0x4DCE50,'movs','r2, #2'),
    (0x4DCE52,'str','r0, [sp]'), (0x4DCE58,'blx','#0x5ea744'),
    (0x4DCE5C,'cbz','r0, #0x4dce72'), (0x4DCE6E,'bl','#0xb443d8'),
    (0x4DD36C,'movs','r0, #4'), (0x4DD36E,'mov.w','r1, #0x100'),
    (0x4DD372,'movs','r2, #2'), (0x4DD374,'str','r0, [sp]'),
    (0x4DD37A,'blx','#0x5ea744'), (0x4DD37E,'cbz','r0, #0x4dd39a'),
    (0x4DD3BE,'mov.w','r1, #0x800'), (0x4DD3C2,'blx','#0x5e9a4c'),
    (0x4DD4B2,'mov.w','r1, #0x1000'), (0x4DD4B6,'blx','#0x5e9a4c')):
    instruction(at, mnemonic, operands, thumb=True)
for row in (
    (0x5F636C,'bl','#0x5f0498'),
    (0x5F0498,'mrc','p15, #0, r0, c0, c0, #5'),
    (0x5F04A4,'and','r0, r0, #3'), (0x5F04BC,'str','r1, [r0, #0x38]'),
    (0x5F04C0,'str','r2, [r1, #0x10]'), (0x5F04C8,'tst','r1, #3'),
    (0x5F04CC,'bxne','lr'), (0x5F04DC,'str','r1, [r0]'),
    (0x5F04E0,'stmib','r0, {r1, r2}'), (0x5F04E4,'str','r1, [r0, #0xc]'),
    (0x5EA77C,'ldr','r2, [r2, #0x40]'), (0x5EA78C,'bne','#0x5eaa40'),
    (0x5EA794,'tst','r2, #0x80'), (0x5EA798,'bne','#0x5eaa40'),
    (0x5F4CFC,'ldr','r0, [r7, #0x38]'), (0x5F4D18,'str','r3, [r6, #0x2c]'),
    (0x5F4D1C,'str','r6, [r6, #0x30]'), (0x5F4D28,'ldr','r1, [r0, #8]'),
    (0x5F4D2C,'add','r2, r1, r8'), (0x5F4D34,'bl','#0x5f063c'),
    (0x5F1798,'bfc','r0, #7, #1'), (0x5F17A0,'bl','#0x5f0950'),
    (0x5F17A8,'orr','r0, r0, #0x80'),
    (0x5F0978,'ldr','r2, [r2, #0x40]'), (0x5F0984,'beq','#0x5f0be4'),
    (0x5F098C,'tst','r1, #0x80'), (0x5F0990,'bne','#0x5f0c1c'),
    (0x5F0A58,'ldr','fp, [r0, #0x38]'), (0x5F0A5C,'ldr','r1, [fp, #8]'),
    (0x5F0A60,'add','r2, r1, #1'), (0x5F0A68,'str','r2, [fp, #8]'),
    (0x5F0BCC,'bl','#0x5f1858'), (0x5F18BC,'ldr','r1, [r4, #4]'),
    (0x5F18C0,'ldr','r0, [r4, #8]'), (0x5F18C4,'blx','r1'),
    (0x5F46A0,'mvn','r1, #0x31'), (0x5F46A8,'str','r1, [r4, #0x24]'),
    (0x5F46BC,'bl','#0x5e54b0'), (0x5F46C4,'bl','#0x5e8f10')):
    instruction(*row)
report = dict(schema='sd260-route1-independent-wait-source-review/1',
    static_source_checks_passed=True, native_timeout_execution_accepted=False,
    input_cp_sha256=sha(cp), review_script_sha256=sha(Path(__file__).read_bytes()),
    original_main=dict(route1_wait_mask='0x1000200', wait_mode=2, fifth_argument=4,
        nonzero_wait_return_diagnosed_then_continues=True,
        second_wait=dict(mask='0x100',mode=2,fifth_argument=4,call='0x4dd37a'),
        original_body_event_masks=['0x800','0x1000'],
        original_800_independent_isp_ack_verified=False),
    time_heap_initializer=dict(entry='0x5f0498', original_startup_call='0x5f636c',
        argument_registers_consumed=False, cpu_identity='MPIDR & 3',
        per_cpu_heap_field='0x38', heap='0x1b2f2f4', heap_storage='0x1b2a00c',
        cpu_zero_initial_words=[0,0,1,0], complete_platform_initialization=False),
    tick=dict(entry='0x5f0950', original_timer_callback_call='0x5f17a0',
        argument_registers_consumed=False, heap_counter_increment=1,
        per_cpu_40_must_be_nonzero=True, cpsr_irq_mask_must_be_clear=True,
        duration_unit='unverified native tick unit', physical_clock_verified=False),
    wait_preconditions=dict(per_cpu_40_must_be_zero=True, cpsr_irq_mask_must_be_clear=True,
        incompatible_with_tick_context=True),
    expiry=dict(callback='0x5f462c', return_code_unsigned='0xffffffce',
        return_code_signed=-50, task_result_offset='0x24',
        original_ready_enqueue='0x5e8f10', scheduled_context_resumption_verified=False),
    checks=checks, camera_io=False, hardware_completion=False, installable=False)
args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(dict(static_source_checks_passed=True, checked_instructions=len(checks))))

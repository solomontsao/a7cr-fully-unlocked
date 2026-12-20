"""Compose an offline R2 worker without modifying the archived worker.

Write worker_source() to a temporary .c file. Compile with -I pointing to
this directory, A7CR_SD260=1 and COLOUR_EMULATION=1. The harness provides
the 32-byte sd260_guard_cell, the worker's original services and factory.
The only input is the pinned application source, never a firmware image.
"""
from hashlib import sha256
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
BASE = '0fc51b2715743b834f97dadc8c3b9380522976707aa80bf8a1ae720454e9eec4'


def worker_source():
    text = (SOURCE / 'sync_worker.c').read_text(encoding='utf-8')
    if sha256(text.encode()).hexdigest() != BASE:
        raise ValueError('Unreviewed sync_worker.c')

    def edit(old, new, count=1):
        nonlocal text
        if text.count(old) != count:
            raise ValueError('Unexpected worker boundary: ' + old)
        text = text.replace(old, new)

    # Leave recovery and restoration intact, even if the deadline arrived
    # before the factory managed to schedule its callback.
    stop = 'if(!guard_reading())return GUARD_EXPIRED;'
    edit('phase(c,3);status=get_bin(c);if(status)return status;',
         'phase(c,3);' + stop + 'status=get_bin(c);if(status)return status;' + stop)
    edit('path[0]=drive;handle=0;', stop + 'path[0]=drive;handle=0;')
    edit('if(!opened)return -130;', 'if(!opened)return guard_reading()?-130:GUARD_EXPIRED;')

    # Once a handle exists, all exits must still reach the original close.
    # Keep the raw close result even if an earlier error already won.
    edit('u64 got=0;u32 take=wanted-at;',
         'if(!guard_reading()){status=GUARD_EXPIRED;break;}u64 got=0;u32 take=wanted-at;', 2)
    edit('if(!status){u64 got=0;int r=a7cr_sd_read',
         'if(!status&&!guard_reading())status=GUARD_EXPIRED;'
         'if(!status){u64 got=0;int r=a7cr_sd_read')
    edit('if(a7cr_sd_close(handle)&&!status)status=-133;',
         'sd260_guard_cell.bin_close=a7cr_sd_close(handle);'
         'if(sd260_guard_cell.bin_close&&!status)status=-133;'
         'if(!status&&!guard_reading())status=GUARD_EXPIRED;')
    edit('status=wait_for_sd(out);if(status)break;',
         'if(!guard_reading()){status=GUARD_EXPIRED;break;}'
         'status=wait_for_sd(out);if(status)break;'
         'if(!guard_reading()){status=GUARD_EXPIRED;break;}')
    edit('i64 r=sc(101,',
         'if(!guard_reading()){w32(d+228,(u32)GUARD_EXPIRED);return GUARD_EXPIRED;}'
         'i64 r=sc(101,')

    # Preflight can take time. Check only between complete file operations.
    # The last atomic decision is immediately before creating PREPARE. A
    # cancellation during remount still takes the normal restoration path.
    edit('c->target=i;\n  char live[180];path_for(i,0,live);int n=read_file',
         stop + 'c->target=i;\n  char live[180];path_for(i,0,live);int n=read_file')
    edit('if(!c->changed)return 0;',
         'if(!c->changed)return guard_change(GUARD_OPEN,GUARD_FINAL)==GUARD_OPEN?0:GUARD_EXPIRED;')
    for stage in (5, 6, 7, 8):
        anchor = f'phase(c,{stage});'
        edit(anchor, anchor + stop)
    edit('phase(c,9);status=create_file',
         'phase(c,9);if(guard_change(GUARD_OPEN,GUARD_STAGING)!=GUARD_OPEN)'
         'return GUARD_EXPIRED;status=create_file')

    # Do not interrupt an individual mutation, rollback, marker installation
    # or cleanup. A complete uncommitted journal is recoverable throughout.
    rollback = 'if(!guard_staging()){status=GUARD_EXPIRED;goto rollback;}'
    for anchor in ('phase(c,10);for(u32 i=0;i<COUNT;i++){',
                   'phase(c,11);for(u32 i=0;i<COUNT;i++)if(entry_changed(c->journal+28+16*i)){',
                   'phase(c,12);for(u32 i=0;i<COUNT;i++){', 'phase(c,13);'):
        edit(anchor, anchor + rollback)
    edit('if(rename_file(JOURNAL ".commit",JOURNAL))',
         'if(guard_change(GUARD_STAGING,GUARD_FINAL)!=GUARD_STAGING)'
         '{status=GUARD_EXPIRED;goto rollback;}if(rename_file(JOURNAL ".commit",JOURNAL))')

    # Never start the optional SD log. Keep both local diagnostic locations.
    edit('int drive_known=c->bin_drive_known && status!=-184;', 'int drive_known=0;')

    # Signal completion only after returning from the actual transaction
    # worker, including unmap, mount restoration and the local diagnostics.
    edit('__attribute__((section(".entry"))) void *a7cr_sync_entry(void*unused){',
         'static __attribute__((noinline)) int guard_worker(void*unused){')
    edit('diagnostic_export(out,0);return 0;', 'diagnostic_export(out,0);return -160;')
    edit('#endif\n return 0;\n}\n', '#endif\n return status;\n}\n')
    return '#include "sd260_guard.c"\n' + text + '''
__attribute__((section(".entry"))) void *a7cr_sync_entry(void *unused) {
    if (!guard_begin()) return (void *)1;
    guard_finish(guard_worker(unused));
    return (void *)0;
}
'''

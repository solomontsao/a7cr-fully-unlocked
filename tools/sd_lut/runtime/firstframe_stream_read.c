/* Offline AArch64 media reader. No runtime ABI is asserted on a device.
 * The launcher freezes one verified physical-medium snapshot, or zero,
 * before starting the worker. Invalidation must cancel the same session. */
#if !defined(COLOUR_EMULATION) || !defined(A7CR_SD260)
#error "Application replay only"
#endif
_Static_assert(__builtin_offsetof(GuardState,media)==36, "Media snapshot offset");
enum { SD_NO_ROUTE=-204, SD_UNCERTAIN=-205, SD_OPEN_FAILED=-206, SD_LIMIT=-207 };
/* A 1 KiB service can supply a 191452-byte R2 payload in 189 calls
 * including header and EOF. Keep three spare calls for fragmentation. */
enum { SD_READ_BUDGET=192 };
_Static_assert((BIN_SIZE_V8-64+1023)/1024+2+3<=SD_READ_BUDGET, "R2 read budget");

/* One read loop with three stopping points. A terminal failure after open
 * always reaches the one close below. A short read costs a full call. */
static int get_bin(struct Context *c) {
    GuardWord media=sd260_guard_cell.media;
    u32 drive=media & 255u;
    if (!(media>>8) || drive<'A' || drive>'Z') return SD_NO_ROUTE;
    if (!guard_reading()) return GUARD_EXPIRED;
    char path[]="A:/A7CR6.BIN";
    path[0]=(char)drive;
    void *handle=0;
    w32(c->diag+244,r32(c->diag+244)+1);
    io_mark(IO_OPEN);
    int rc=guard_reading() ? a7cr_sd_open(path,1,&handle) : GUARD_EXPIRED;
    io_mark(IO_NONE);
    w32(c->diag+248,(u32)rc);
    /* With an ambiguous return, neither close an unowned handle nor retry.
     * Preserve raw status, require independent resource accounting. */
    if ((rc==0)!=(handle!=0)) return SD_UNCERTAIN;
    if (rc) return guard_reading() ? SD_OPEN_FAILED : GUARD_EXPIRED;
    c->bin_drive_known=1;
    w32(c->diag+68,drive);
    u32 at=0,wanted=64,calls=SD_READ_BUDGET,window=8192;
    int status=0;
    for (;;) {
        if (!guard_reading()) { status=GUARD_EXPIRED; break; }
        if (!calls) { status=SD_LIMIT; break; }
        --calls;
        u64 got=0;
        u32 take=wanted-at;
        if (take>window) take=window;
        if (!take) {
            if (io_read(handle,c->scratch,1,&got) || got) status=-132;
            break;
        }
        if (io_read(handle,c->bin+at,take,&got) || !got || got>take) {
            status=-131; break;
        }
        /* Adjust to a short service response. Never let a single tiny
         * fragment force all remaining requests to become tiny. */
        if (got<take && take>1024) window=got>1024 ? (u32)got : 1024;
        at+=(u32)got;
        if (at==64 && wanted==64) {
            if (!eq(c->bin,(const u8*)"A7CR6\0\0\0",8) ||
                r32(c->bin+8)!=8 || r32(c->bin+20)!=BIN_SIZE_V8 ||
                r32(c->bin+48)!=2) { status=-90; break; }
            wanted=BIN_SIZE_V8;
        }
    }
    io_mark(IO_CLOSE);
    sd260_guard_cell.bin_close=a7cr_sd_close(handle);
    io_mark(IO_NONE);
    if (sd260_guard_cell.bin_close && !status) status=-133;
    if (!status && !guard_reading()) status=GUARD_EXPIRED;
    c->bin_size=wanted;
    return status ? status : sync_validate(c->bin,wanted);
}

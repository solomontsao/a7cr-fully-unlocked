/* A7CR updater-partition dump worker (READ-ONLY).
 *
 * Loaded by SET_FILE2's libJit.so dlopen/dlclose path inside the Jiritsu
 * daemon (euid 0).  Opens /dev/nflasha1 O_RDONLY, reads one requested chunk
 * into a static buffer, writes it to /tmp/jiritsu/a7cr.updater.chunk and a
 * small status record to /tmp/jiritsu/a7cr.updater.result.
 *
 * It never opens the block device for writing, never touches firmware,
 * settings, mounts or preload, and unlinks its own staging file so the
 * host can re-trigger it.  Modelled on the pinned probe.c conventions.
 */
typedef unsigned long u64;
typedef unsigned int u32;
typedef long i64;
typedef unsigned char u8;

static i64 sc(i64 no,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f) {
    register i64 x0 __asm__("x0")=a, x1 __asm__("x1")=b;
    register i64 x2 __asm__("x2")=c, x3 __asm__("x3")=d;
    register i64 x4 __asm__("x4")=e, x5 __asm__("x5")=f;
    register i64 x8 __asm__("x8")=no;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8) : "memory","cc");
    return x0;
}
static i64 open_ro(const char *p) { return sc(56,-100,(i64)p,0,0,0,0); }
static i64 open_wr(const char *p) { return sc(56,-100,(i64)p,0x241,0644,0,0); }
static void cl(i64 fd) { if(fd>=0) sc(57,fd,0,0,0,0,0); }
static i64 rd_all(i64 fd, u8 *out, u32 n) {
    u32 done=0; int retries=0;
    while(done<n) {
        i64 r=sc(63,fd,(i64)(out+done),n-done,0,0,0);
        if(r==-4 && retries++<4) continue;
        if(r<0) return r;
        if(r==0) return -5;
        done+=(u32)r;
    }
    return done;
}
static int wr_all(i64 fd, const void *data, u32 n) {
    u32 done=0; int retries=0;
    while(done<n) {
        i64 r=sc(64,fd,(i64)((const u8*)data+done),n-done,0,0,0);
        if(r==-4 && retries++<4) continue;
        if(r<=0 || (u64)r>n-done) return -5;
        done+=(u32)r;
    }
    return 0;
}

struct Req { u8 magic[8]; u32 version, offset, length, reserved; };
struct Rep {
    u8 magic[8]; u32 version, pad;
    i64 status, euid;
    u64 device_size;
    u32 offset, length, read_bytes, reserved;
    i64 err;
};
static u8 buf[8*1024*1024];
static struct Rep rep;
static const u8 rq_magic[8]={'A','7','U','P','D','0','0','1'};

static void put_result(void) {
    i64 fd=open_wr("/tmp/jiritsu/a7cr.updater.result");
    if(fd<0) return;
    wr_all(fd,&rep,sizeof(rep));
    sc(82,fd,0,0,0,0,0);
    cl(fd);
}

__attribute__((visibility("default"))) void _init(void) {
    for(u32 i=0;i<8;i++) rep.magic[i]=rq_magic[i];
    rep.version=1; rep.euid=sc(175,0,0,0,0,0,0);
    /* Remove the staging file first, exactly like the pinned probe worker. */
    sc(35,-100,(i64)"/tmp/jiritsu/libJit.so",0,0,0,0);

    i64 fd=open_ro("/tmp/jiritsu/a7cr.updater.request");
    if(fd<0) { rep.status=-2; rep.err=fd; put_result(); return; }
    struct Req q;
    if(rd_all(fd,&q,sizeof(q))!=sizeof(q)) { cl(fd); rep.status=-3; put_result(); return; }
    cl(fd);
    for(u32 i=0;i<8;i++) if(q.magic[i]!=rq_magic[i]) { rep.status=-4; put_result(); return; }
    if(q.version!=1 || q.length==0 || q.length>sizeof(buf)) { rep.status=-22; put_result(); return; }
    rep.offset=q.offset; rep.length=q.length;

    i64 dev=open_ro("/dev/nflasha1");
    if(dev<0) dev=open_ro("/dev/cnflasha1");
    if(dev<0) dev=open_ro("/dev/block/252:129");
    if(dev<0) { rep.status=-5; rep.err=dev; put_result(); return; }

    u64 size=0;
    i64 rc=sc(29,dev,0x80081272,(i64)&size,0,0,0);   /* BLKGETSIZE64 */
    if(rc<0 || size==0) {
        i64 end=sc(62,dev,0,2,0,0,0);                /* lseek SEEK_END fallback */
        size = end>0 ? (u64)end : 0;
    }
    rep.device_size=size;
    if(size==0 || (u64)q.offset > size || (u64)q.offset + q.length > size) {
        cl(dev); rep.status=-6; put_result(); return;
    }
    if(sc(62,dev,(i64)q.offset,0,0,0,0)!=(i64)q.offset) { cl(dev); rep.status=-7; put_result(); return; }
    i64 got=rd_all(dev,buf,q.length);
    cl(dev);
    if(got!=q.length) { rep.status=-8; rep.err=got; put_result(); return; }
    rep.read_bytes=(u32)got;

    i64 out=open_wr("/tmp/jiritsu/a7cr.updater.chunk");
    if(out<0) { rep.status=-9; rep.err=out; put_result(); return; }
    i64 w=wr_all(out,buf,rep.read_bytes);
    sc(82,out,0,0,0,0,0);
    cl(out);
    if(w) { rep.status=-10; put_result(); return; }
    rep.status=0;
    put_result();
    /* Return normally to dlopen; never exit or modify the hosting process. */
}

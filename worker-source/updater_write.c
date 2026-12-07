/* A7CR updater-partition chunk writer (WRITE-CAPABLE, offline-built).
 *
 * Runs inside the Jiritsu daemon via the reviewed libJit.so dlopen path
 * (euid 0).  A request carries one <=256 KiB aligned chunk with BOTH the
 * expected old bytes and the desired new bytes.  The worker:
 *   1. optionally verifies the full /dev/nflasha1 SHA-256 against the host
 *      backup (flags bit 0),
 *   2. verifies every 4 KiB sector against the old bytes BEFORE writing,
 *   3. pwrite()s each sector, fsync()s, reads every sector back and compares,
 *   4. on any write/readback failure restores this chunk from the old bytes,
 *   5. fail-stops and records a detailed result.
 * It never touches any other device/path and never exits the host process.
 */
typedef unsigned long u64;
typedef unsigned int u32;
typedef long i64;
typedef unsigned char u8;
#include "sha256.h"

static i64 sc(i64 no,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f) {
    register i64 x0 __asm__("x0")=a, x1 __asm__("x1")=b;
    register i64 x2 __asm__("x2")=c, x3 __asm__("x3")=d;
    register i64 x4 __asm__("x4")=e, x5 __asm__("x5")=f;
    register i64 x8 __asm__("x8")=no;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8) : "memory","cc");
    return x0;
}
static i64 open_rd(const char *p) { return sc(56,-100,(i64)p,0,0,0,0); }
static i64 open_wr(const char *p) { return sc(56,-100,(i64)p,0x241,0644,0,0); }
static i64 open_rw(const char *p) { return sc(56,-100,(i64)p,2,0,0,0); }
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
static u64 rd64(u64 fd, u64 off, u8 *buf, u32 n) {
    u32 done=0;
    while(done<n) {
        i64 r=sc(67,fd,(i64)(buf+done),n-done,off+done,0,0);
        if(r==-4) continue;
        if(r<=0) return 0;
        done+=(u32)r;
    }
    return done;
}
static int wr64(u64 fd, u64 off, const u8 *buf, u32 n) {
    u32 done=0;
    while(done<n) {
        i64 r=sc(68,fd,(i64)(buf+done),n-done,off+done,0,0);
        if(r==-4) continue;
        if(r<=0) return -1;
        done+=(u32)r;
    }
    return 0;
}
static int eq(const u8 *a,const u8 *b,u32 n) { for(u32 i=0;i<n;i++) if(a[i]!=b[i]) return 0; return 1; }
static void sha(const u8 *p,u32 n,u8 *out) { SHA256 s; sha_init(&s); sha_add(&s,p,n); sha_end(&s,out); }

#define CHUNK (256*1024)
#define SECTOR 4096
struct Req {
    u8 magic[8]; u32 version; u32 mode;
    u64 offset; u32 length; u32 flags;
    u8 full_old_sha[32]; u8 old_sha[32]; u8 new_sha[32];
} __attribute__((packed));
struct Rep {
    u8 magic[8]; u32 version; u32 phase;
    i64 status; u64 offset;
    u32 length; u32 written; u32 rolled; u32 err;
    u8 full_sha[32]; u8 chunk_sha[32];
    u32 full_checked; u32 sectors;
} __attribute__((packed));

static u8 oldbuf[CHUNK], newbuf[CHUNK], curbuf[CHUNK];
static struct Req q;
static struct Rep rep;
static const u8 magic[8]={'A','7','U','P','W','0','0','1'};

static void put_result(void) {
    i64 fd=open_wr("/tmp/jiritsu/a7cr.updater.write.result");
    if(fd<0) return;
    wr_all(fd,&rep,sizeof(rep));
    sc(82,fd,0,0,0,0,0);
    cl(fd);
}
static void fail(i64 st,u32 phase,u32 err) {
    rep.status=st; rep.phase=phase; rep.err=err; put_result();
}
static i64 rollback(i64 dev,u64 off,u32 len,u32 written) {
    u32 sectors=written; u32 ok=0;
    for(u32 i=0;i<sectors;i++) {
        u64 o=off+(u64)i*SECTOR;
        if(wr64(dev,o,oldbuf+i*SECTOR,SECTOR)!=0) break;
        if(rd64(dev,o,curbuf,SECTOR)!=SECTOR || !eq(curbuf,oldbuf+i*SECTOR,SECTOR)) break;
        ok++;
    }
    sc(82,dev,0,0,0,0,0);
    rep.rolled=ok;
    return ok==sectors?0:-1;
}

__attribute__((visibility("default"))) void _init(void) {
    for(u32 i=0;i<8;i++) rep.magic[i]=magic[i];
    rep.version=1; rep.full_checked=0;
    sc(35,-100,(i64)"/tmp/jiritsu/libJit.so",0,0,0,0);

    i64 fd=open_rd("/tmp/jiritsu/a7cr.updater.write.request");
    if(fd<0) { fail(-2,1,0); return; }
    if(rd_all(fd,(u8*)&q,sizeof(q))!=sizeof(q)) { cl(fd); fail(-3,1,0); return; }
    cl(fd);
    for(u32 i=0;i<8;i++) if(q.magic[i]!=magic[i]) { fail(-4,1,0); return; }
    if(q.version!=1 || q.mode!=0 || q.length==0 || q.length>CHUNK ||
       (q.length%SECTOR)!=0 || (q.offset%SECTOR)!=0) { fail(-22,1,0); return; }

    i64 ff=open_rd("/tmp/jiritsu/a7cr.updater.write.request");
    if(ff<0) { fail(-5,1,0); return; }
    sc(62,ff,(i64)sizeof(q),0,0,0,0);
    if(rd_all(ff,oldbuf,q.length)!=q.length) { cl(ff); fail(-6,1,0); return; }
    if(rd_all(ff,newbuf,q.length)!=q.length) { cl(ff); fail(-7,1,0); return; }
    cl(ff);

    u8 h[32]; sha(oldbuf,q.length,h);
    if(!eq(h,q.old_sha,32)) { fail(-8,1,0); return; }
    sha(newbuf,q.length,h);
    if(!eq(h,q.new_sha,32)) { fail(-9,1,0); return; }

    i64 dev=open_rw("/dev/nflasha1");
    if(dev<0) dev=open_rw("/dev/cnflasha1");
    if(dev<0) dev=open_rw("/dev/block/252:129");
    if(dev<0) { fail(-10,2,0); return; }

    u64 size=0;
    i64 rc=sc(29,dev,0x80081272,(i64)&size,0,0,0);
    if(rc<0 || size==0) {
        i64 end=sc(62,dev,0,2,0,0,0);
        size=end>0?(u64)end:0;
    }
    if(size!=0xBF80ULL*512) { cl(dev); fail(-11,3,(u32)size); return; }
    if(q.offset+q.length>size) { cl(dev); fail(-12,3,0); return; }

    if(q.flags&1) {
        SHA256 s; sha_init(&s); u64 off=0;
        while(off<size) {
            u32 n=(u32)((size-off)>CHUNK?CHUNK:(size-off));
            if(rd64(dev,off,curbuf,n)!=n) { cl(dev); fail(-13,4,0); return; }
            sha_add(&s,curbuf,n); off+=n;
        }
        sha_end(&s,rep.full_sha); rep.full_checked=1;
        if(!eq(rep.full_sha,q.full_old_sha,32)) { cl(dev); fail(-14,4,0); return; }
    }

    u32 ns=q.length/SECTOR;
    for(u32 i=0;i<ns;i++) {
        u64 o=q.offset+(u64)i*SECTOR;
        if(rd64(dev,o,curbuf,SECTOR)!=SECTOR || !eq(curbuf,oldbuf+i*SECTOR,SECTOR)) {
            cl(dev); fail(-20,5,i); return;
        }
    }
    for(u32 i=0;i<ns;i++) {
        if(wr64(dev,q.offset+(u64)i*SECTOR,newbuf+i*SECTOR,SECTOR)!=0) {
            rollback(dev,q.offset,q.length,i+1); cl(dev); fail(-30,6,i); return;
        }
        rep.written=i+1;
    }
    rep.phase=7;
    if(sc(82,dev,0,0,0,0,0)<0) { rollback(dev,q.offset,q.length,ns); cl(dev); fail(-31,7,0); return; }
    for(u32 i=0;i<ns;i++) {
        u64 o=q.offset+(u64)i*SECTOR;
        if(rd64(dev,o,curbuf,SECTOR)!=SECTOR || !eq(curbuf,newbuf+i*SECTOR,SECTOR)) {
            rollback(dev,q.offset,q.length,ns); cl(dev); fail(-32,8,i); return;
        }
    }
    sha(newbuf,q.length,rep.chunk_sha);
    rep.sectors=ns; rep.length=q.length; rep.offset=q.offset;
    cl(dev); rep.status=0; rep.phase=10; put_result();
}

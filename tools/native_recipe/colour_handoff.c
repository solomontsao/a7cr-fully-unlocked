/* Strict v8 revision 2 custom-colour startup. No transport, filesystem,
 * native fallback policy or peripheral control is implemented here. */
#include "colour_handoff.h"

_Static_assert(sizeof(Word)==4 && sizeof(Manifest)==2676 && sizeof(Offer)==2688,
               "handoff format");
_Static_assert(sizeof(Evidence)==3044 && sizeof(Publisher)==24 && sizeof(Reader)==2700,
               "application state layout");

static int owner(const Identity *a, const Identity *b) {
    return b && a->boot && a->generation && a->owner && a->boot==b->boot &&
           a->generation==b->generation && a->owner==b->owner;
}

/* One weak attempt on local RAM only. Loss of the exclusive reservation
 * closes the latch conservatively, even without a competing winner.
 * No second call after a refusal can make an early decision succeed.
 */
static __attribute__((noinline)) int take(Word *latch) {
    Word zero=0;
    if (__atomic_compare_exchange_n(latch,&zero,1,1,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE))
        return 1;
    __atomic_store_n(latch,1,__ATOMIC_RELEASE);
    return 0;
}

static __attribute__((noinline)) Word checksum(const void *src, Word length) {
    const unsigned char *bytes=src;
    Word r=~0u;
    for (Word i=0;i<length;i++) {
        r ^= bytes[i];
        for (Word j=0;j<8;j++) r=(r>>1)^((0u-(r&1u))&0xedb88320u);
    }
    return ~r;
}

static __attribute__((noinline)) int equal(const void *left, const void *right, Word length) {
    const unsigned char *a=left,*b=right;
    for (Word i=0;i<length;i++) if (a[i]!=b[i]) return 0;
    return 1;
}

static void copy(Manifest *to, const Manifest *from) {
    unsigned char *dst=(unsigned char *)to;
    const unsigned char *src=(const unsigned char *)from;
    for (Word i=0;i<sizeof(*to);i++) dst[i]=src[i];
}

static int matches(const Identity *key, const Manifest *a, const Manifest *b) {
    if (!a || !b || !owner(key,&a->id) || a->count!=71) return 0;
    const Word *h=a->header;
    /* Fixed little-endian R2 BIN fields, including the CRC of the first 24 bytes. */
    static const Word header[] = {0x52433741,0x36,8,6,1215,191452,994865281,
                                  128,128,136026,136156,55296,2};
    if (!equal(h,header,sizeof(header)) ||
        h[13]>63 || h[14] || h[15] || a->items[0].length!=h[5] ||
        a->items[71].length!=18085024) return 0;
    for (Word i=0;i<72;i++) if (!a->items[i].length) return 0;
    return equal(a,b,sizeof(*a));
}

#define OFFER_R2 0x324f4843u

#ifdef HANDOFF_AP
/* The actual sync callback returns NULL even on a failed transaction.
 * Only the post-return path may inspect the captured worker records.
 */
Word ho_run(Publisher *p, const Identity *key, void *(*worker)(void *)) {
    if (!owner(&p->id,key)) return WRONG_CALLER;
    if (!take(&p->invoked)) return SPENT;
    if (!worker || worker((void *)0)) return DECLINED;
    __atomic_store_n(&p->returned,1,__ATOMIC_RELEASE);
    return SUCCESS;
}

static int completed(const Evidence *e) {
    /* Fixed field checks share one loop. Each pair is a Word index in the
     * caller-owned Evidence and the complete required 32-bit value. */
    enum { START=4, RESULT=20, DIAG=28 };
    _Static_assert(__builtin_offsetof(Evidence,start)==4*START &&
                   __builtin_offsetof(Evidence,result)==4*RESULT &&
                   __builtin_offsetof(Evidence,diagnostic)==4*DIAG, "worker records");
    static const unsigned char checks[][2] = {
        {0,7}, {1,0},
        {START+2,1}, {START+3,64}, {START+6,8}, {START+7,0}, {START+8,1}, {START+9,31},
        {START+10,0}, {START+11,2}, {START+13,0}, {START+14,0},
        {RESULT+2,2}, {RESULT+3,0}, {RESULT+5,71},
        {DIAG+2,3}, {DIAG+5,7}, {DIAG+6,0}, {DIAG+7,0}, {DIAG+8,0},
        {DIAG+14,8}, {DIAG+29,0}, {DIAG+31,0}, {DIAG+49,0}, {DIAG+50,1},
        {DIAG+59,3}, {DIAG+60,0}
    };
    if (!e || e->original_flags!=e->final_flags) return 0;
    for (Word i=0;i<sizeof(checks)/sizeof(checks[0]);i++) {
        const unsigned char *at=(const unsigned char *)e+4*checks[i][0];
        if (*(const Word *)at!=checks[i][1]) return 0;
    }
    const Word *s=e->start, *r=e->result, *d=e->diagnostic;
    return equal(s,"A7CSTRT1",8) && s[4]==0x260 && s[5] && s[15]==checksum(s,60) &&
           equal(r,"A7CSYN02",8) && r[4]<=71 && r[7]==checksum(r,28) &&
           equal(d,"A7CSDG01",8) && d[3]==256 && d[4]==0x260 && d[9]==0x7fffffff &&
           (!d[10] || d[10]==0x7fffffff) && d[11]==~0u && d[12]==~0u &&
           d[13]==r[4] && d[15]==191452 && d[16]==e->current.bin_crc &&
           d[28]==e->original_flags && d[30]==e->final_flags &&
           d[54]>0 && d[54]<=31 && d[61]==d[54] && d[63]==checksum(d,252);
}

Word ho_publish(Publisher *p, const Identity *key, const Evidence *e,
                const Manifest *expected, Offer *out) {
    if (!owner(&p->id,key)) return WRONG_CALLER;
    if (!__atomic_load_n(&p->returned,__ATOMIC_ACQUIRE)) return PENDING;
    if (!take(&p->sealed)) return SPENT;
    if (!out || !completed(e) || !matches(&p->id,&e->current,expected)) return DECLINED;
    out->tag=OFFER_R2;
    out->length=sizeof(*out);
    copy(&out->image,&e->current);
    out->crc=checksum(out,sizeof(*out)-4);
    return SUCCESS;
}
#else
/* A stale caller cannot spend another reader's turn. A stale or missing
 * offer presented by the real reader DOES consume its sole decision.
 */
Word ho_choose(Reader *r, const Identity *key, const Offer *in, const Manifest *frozen) {
    if (!owner(&r->id,key)) return WRONG_CALLER;
    if (!take(&r->decided)) return SPENT;
    if (!in || in->tag!=OFFER_R2 || in->length!=sizeof(*in) ||
        in->crc!=checksum(in,sizeof(*in)-4) ||
        !matches(&r->id,&in->image,frozen)) return DECLINED;
    copy(&r->chosen,frozen);
    /* A startup attempt arriving while validation was in flight has
     * already closed this boot. Never publish over that refusal. */
    Word pending=0;
    if (!__atomic_compare_exchange_n(&r->accepted,&pending,1,1,
                                     __ATOMIC_RELEASE,__ATOMIC_RELAXED))
        return DECLINED;
    return SUCCESS;
}

/* A second check binds the accepted frozen set to the actual loaded image.
 * An out-of-order or failed start spends the single start permit.
 */
Word ho_enter(Reader *r, const Identity *key, const Manifest *loaded, void (*task)(void)) {
    if (!owner(&r->id,key)) return WRONG_CALLER;
    if (!take(&r->entered)) return SPENT;
    if (__atomic_load_n(&r->accepted,__ATOMIC_ACQUIRE)!=1 || !task ||
        !matches(&r->id,&r->chosen,loaded)) {
        __atomic_store_n(&r->accepted,2,__ATOMIC_RELEASE);
        __atomic_store_n(&r->decided,1,__ATOMIC_RELEASE);
        return DECLINED;
    }
    task();
    return SUCCESS;
}
#endif

/* Application framing only. Receipts confirm complete frame validation.
 * They do not confirm boot, a loader decision or a hardware event. */
#include "colour_transport.h"
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error Expected little-endian R2 records
#endif
_Static_assert(sizeof(Word)==4 && sizeof(Offer)==CT_PARTS*CT_PAYLOAD, "R2 format");
_Static_assert(sizeof(ColourLink)==2724, "state size");
#define DATA 0x32445443u
#define ACK  0x32415443u
#define SHAPE ((CT_PARTS<<16)|CT_PAYLOAD)
#define ENVELOPE 0x324f4843u
#ifdef CT_AP
enum { INITIAL=CT_BIND, RX=ACK, TX=DATA, IN_SIZE=CT_HEADER, OUT_SIZE=CT_FRAME };
#else
enum { INITIAL=CT_WAIT, RX=DATA, TX=ACK, IN_SIZE=CT_FRAME, OUT_SIZE=CT_HEADER };
#endif

static Word get(const unsigned char *p) {
    return (Word)p[0]|((Word)p[1]<<8)|((Word)p[2]<<16)|((Word)p[3]<<24);
}
static void put(unsigned char *p, Word x) {
    for (Word i=0;i<4;i++) p[i]=(unsigned char)(x>>(8*i));
}
static void copy(void *to, const void *from, Word n) {
    unsigned char *d=to;
    const unsigned char *p=from;
    for (Word i=0;i<n;i++) d[i]=p[i];
}
static Word crc(Word c, const unsigned char *p, Word n) {
    for (Word i=0;i<n;i++) {
        c ^= p[i];
        for (Word bit=0;bit<8;bit++) c=(c>>1)^((0u-(c&1u))&0xedb88320u);
    }
    return c;
}
static Word frame_crc(const unsigned char *p, Word n) {
    return ~crc(crc(~0u,p,28),p+CT_HEADER,n-CT_HEADER);
}
static Word valid(const ColourLink *s) {
    const Offer *o=&s->offer;
    const Identity *k=&o->image.id;
    const Word *h=o->image.header;
    return o->tag==ENVELOPE && o->length==sizeof(*o) &&
           k->boot==s->id.boot && k->owner==s->id.owner && k->generation==s->id.generation &&
           o->image.count==71 && h[0]==0x52433741 && h[1]==0x36 && h[2]==8 &&
           h[3]==6 && h[4]==1215 && h[5]==191452 && h[12]==2 && h[13]<=63 &&
           !h[14] && !h[15] && s->offer_crc==o->crc &&
           ~crc(~0u,(const unsigned char *)o,sizeof(*o)-4)==o->crc;
}
static Word reject(ColourLink *s) { return s->phase=CT_REJECTED; }
static Word active(const ColourLink *s) {
    return s->phase>=CT_BIND && s->phase<=CT_READY;
}
Word ct_init(ColourLink *s, const Identity *id, Word now, Word budget) {
    if (s->phase!=CT_EMPTY) return CT_SPENT;
    if (!id || !id->boot || !id->generation || !id->owner || !budget || budget>0x7fffffffu)
        return reject(s);
    s->id=*id;
    s->start=now;
    s->budget=budget;
    s->elapsed=s->seq=s->offer_crc=0;
    return s->phase=INITIAL;
}
Word ct_tick(ColourLink *s, Word now) {
    if (s->phase==CT_EMPTY) return reject(s);
    if (!active(s)) return CT_SPENT;
    Word delta=now-s->start;
    if (delta>=s->budget || delta<s->elapsed) return s->phase=CT_TIMEOUT;
    s->elapsed=delta;
    return s->phase;
}
Word ct_stop(ColourLink *s) {
    if (!active(s) && s->phase!=CT_EMPTY) return CT_SPENT;
    return s->phase=CT_RESET;
}
static Word step(ColourLink *s, Word now, Word expected) {
    Word p=ct_tick(s,now);
    if (p==CT_SPENT || p==CT_TIMEOUT || p==CT_REJECTED) return p;
    if (p!=expected || (expected!=CT_READY && s->seq>=CT_PARTS)) return reject(s);
    return 0;
}
#ifdef CT_AP
Word ct_bind(ColourLink *s, const Offer *o, Word size, Word now) {
    Word error=step(s,now,CT_BIND);
    if (error) return error;
    if (!o || size!=sizeof(*o)) return reject(s);
    copy(&s->offer,o,size);
    s->offer_crc=s->offer.crc;
    if (!valid(s)) return reject(s);
    return s->phase=CT_SEND;
}
#else
Word ct_take(ColourLink *s, Offer *o, Word size, Word now) {
    Word error=step(s,now,CT_READY);
    if (error) return error;
    if (!o || size!=sizeof(*o) || s->seq!=CT_PARTS || !valid(s)) return reject(s);
    copy(o,&s->offer,size);
    return s->phase=CT_TAKEN;
}
#endif

Word ct_in(ColourLink *s, const unsigned char *p, Word size, Word now) {
    Word error=step(s,now,CT_WAIT);
    if (error) return error;
    if (!p || size!=IN_SIZE || get(p)!=RX || get(p+4)!=s->id.boot ||
        get(p+8)!=s->id.owner || get(p+12)!=s->id.generation ||
        get(p+16)!=s->seq || get(p+20)!=SHAPE || get(p+28)!=frame_crc(p,size))
        return reject(s);
#ifndef CT_AP
    if (!s->seq) s->offer_crc=get(p+24);
#endif
    if (get(p+24)!=s->offer_crc) return reject(s);
#ifdef CT_AP
    return s->phase=(++s->seq==CT_PARTS ? CT_SENT : CT_SEND);
#else
    copy((unsigned char *)&s->offer+s->seq*CT_PAYLOAD,p+CT_HEADER,CT_PAYLOAD);
    if (s->seq+1==CT_PARTS && !valid(s)) return reject(s);
    return s->phase=CT_SEND;
#endif
}
Word ct_out(ColourLink *s, unsigned char *p, Word size, Word now) {
    Word error=step(s,now,CT_SEND);
    if (error) return error;
    if (!p || size!=OUT_SIZE) return reject(s);
    put(p,TX); put(p+4,s->id.boot); put(p+8,s->id.owner); put(p+12,s->id.generation);
    put(p+16,s->seq); put(p+20,SHAPE); put(p+24,s->offer_crc);
#ifdef CT_AP
    copy(p+CT_HEADER,(const unsigned char *)&s->offer+s->seq*CT_PAYLOAD,CT_PAYLOAD);
#endif
    put(p+28,frame_crc(p,size));
#ifdef CT_AP
    return s->phase=CT_WAIT;
#else
    return s->phase=(++s->seq==CT_PARTS ? CT_READY : CT_WAIT);
#endif
}

/* Test bridge. Each child process starts with its own empty globals.
 * The actors' only shared business messages are the existing application
 * notes, offer and selection. The parent's readbacks never travel on that
 * path. All startup, selector, clock and pool events refer to this host. */
#include <string.h>
#include "firstframe_post.h"
#include "firstframe_defer.h"
#include "firstframe_budget.h"

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

enum { AP=11, CP=12, LUT_BYTES=1620, MAX_OUT=FFQ_SIZE+LUT_BYTES };
static FfAp ap;
static FfNote inbox;
static Offer outbound;
static unsigned rx, tx, sent, tick;

static int allocate(Word to, void **p, Word n, Word mode) {
    if (tx || rx || to!=CP || mode || n!=sizeof outbound) return -1;
    *p=&outbound;
    tx=1;
    return 0;
}
static void source(void *p, Word actor) {
    if (tx==1 && p==&outbound && actor==AP) tx=2;
}
static int post(Word to, void *p) {
    if (to!=CP || p!=&outbound || tx!=2 || sent) return -1;
    tx=0;
    sent=1;
    return 0;
}
static int release(Word to, void *p) {
    if (to==AP && p==&inbox && rx==2) { rx=0; return 0; }
    if (to==CP && p==&outbound && tx) { tx=0; return 0; }
    return -1;
}
static int receive(Word to, void **p, Word mode) {
    if (to!=AP || !p || mode || rx!=1) return -1;
    *p=&inbox;
    rx=2;
    return 0;
}
static Word sender(void *p) { return p==&inbox && rx==2 ? CP : 0; }
static Word bytes(void *p) { return p==&inbox && rx==2 ? sizeof inbox : 0; }
static Word now(void) { return ++tick; }
static const FfMailbox box={CP,AP,allocate,source,post,release,receive,sender,bytes,now};

static FfReceiver cp;
static FfQueue queue;
static FfqJob job;
static Manifest witness;
static FFBudget budget;
static FFCImage image;
static CRWord grid[CR_WORDS];
static uint32_t slot, mode;
static unsigned phase;

/* The Python actors have separately validated the entire immutable BIN.
 * Rebind to the actual selection here too. Otherwise two caller-supplied,
 * byte-identical views from a different slot could agree with one another.
 * This local check is a binding, not a standalone BIN parser. */
enum { BIN_LEN=191452 };
static unsigned char bound[FFQ_SIZE];
static int bind_slot(const unsigned char *raw) {
    Word crc=~0u;
    if (slot<1 || slot>6 || witness.header[12]!=2 ||
        witness.header[13]>63 || memcmp(raw,witness.header,64) ||
        witness.items[0].length!=BIN_LEN) return 0;
    for (unsigned i=0;i<BIN_LEN;i++) {
        crc^=raw[i];
        for (unsigned j=0;j<8;j++) crc=(crc>>1)^((0u-(crc&1u))&0xedb88320u);
    }
    if (witness.bin_crc!=~crc) return 0;
    unsigned index=slot-1;
    const unsigned char *record=raw+136156u+index*9216u;
    const unsigned char *table=raw+192u+index*1215u;
    unsigned present=(witness.header[13]>>index)&1u;
    if (!present) {
        if (mode!=FFBATCH_CLEAR) return 0;
        for (unsigned i=0;i<9216;i++) if (record[i]) return 0;
        for (unsigned i=0;i<1215;i++) if (table[i]) return 0;
        return 1;
    }
    if (mode!=FFBATCH_CUSTOM || memcmp(record,"A7NRCP02",8)) return 0;
    memcpy(bound,record+768,56);
    memcpy(bound+56,record+832,8680-832);
    unsigned output=7904;
    for (unsigned group=0;group<8;group++)
        for (unsigned z=group>>2;z<5;z+=2)
            for (unsigned y=(group>>1)&1u;y<9;y+=2)
                for (unsigned x=group&1u;x<9;x+=2) {
                    unsigned i=(z*9+y)*9+x;
                    Word packed=((table[i]&127u)<<22)|((table[i+405]&127u)<<12)|
                                ((table[i+810]&127u)<<2);
                    if (output>FFQ_SIZE-4) return 0;
                    memcpy(bound+output,&packed,sizeof packed);
                    output+=4;
                }
    return output==FFQ_SIZE;
}

/* The host preparer is an independent local allocation and byte check.
 * A failure in a recorded run is never changed to a success. */
static int stage_or_read(unsigned op, const unsigned char *p, unsigned n, unsigned char *out) {
    FfBatchKey *k=&job.offer.key;
    FfBatchColor *v=&job.color;
    if (op==14) {
        if (phase!=5 || n || ffq_prepare(&queue,k,2,0)!=FFQ_CLOSED) return -1;
        phase=14;
        return 0;
    }
    if (op>=6 && op<=9) {
        if (phase!=5 || ffq_stage(&queue,k,v,2,op-6,n?p:NULL,n)!=FFQ_OK) return -1;
        FfqPass early={0};
        return ffq_take(&queue,2,&early)==FFQ_WAIT ? 0 : -1;
    }
    if (op==10) {
        if (mode==FFBATCH_CUSTOM && (n!=FFQ_SIZE || memcmp(p,bound,FFQ_SIZE))) return -1;
        if (phase!=5 || ffq_publish(&queue,k,v,3,n?p:NULL,n)!=FFQ_OK) return -1;
        FfqPass early={0};
        if (ffq_take(&queue,3,&early)!=FFQ_WAIT) return -1;
        if (mode==FFBATCH_CUSTOM) {
            if (n!=FFQ_SIZE) return -1;
            memcpy(grid,p+FFQ_SIZE-LUT_BYTES,LUT_BYTES);
            image=(FFCImage){v->epoch,slot,0,v->color_bank,grid,v->snapshot};
            if (!ffb_open(&budget,8,2,NULL) || !ffb_publish(&budget,&image,NULL)) return -1;
        }
        if (ffq_prepare(&queue,k,3,1)!=FFQ_OK) return -1;
        phase=10;
        return 0;
    }
    if ((op==11 || op==12 || op==15) && !n) {
        FfqPass token={0};
        uint32_t role=op==12 ? FFBATCH_AUX : FFBATCH_MAIN;
        if (phase!=(op==12 ? 11u : 10u) || ffq_take(&queue,4,&token)!=FFQ_OK ||
            token.node.role!=role) return -1;
        if (op==15) {
            if (ffq_tick(&queue,8)!=FFQ_HELD ||
                ffq_copy(&queue,&token,8,out,FFQ_SIZE)!=FFQ_HELD ||
                ffq_return(&queue,&token,9)!=FFQ_CLOSED) return -1;
            phase=15;
            return 0;
        }
        if (ffq_copy(&queue,&token,4,out,FFQ_SIZE)!=FFQ_OK) return -1;
        int length=FFQ_SIZE;
        /* Two desktop transfer requests exercise the no-provider path.
         * Additional bytes are CPU output sent to the supervisor for checking,
         * not a claim that both original callbacks do hardware uploads. */
        if (mode==FFBATCH_CUSTOM) {
            if (ffb_begin(&budget,3,1)!=FFC_ORIGINAL) return -1;
            memcpy(out+FFQ_SIZE,out+FFQ_SIZE-LUT_BYTES,LUT_BYTES);
            if (ffb_finish(&budget,3,&image,!memcmp(grid,out+FFQ_SIZE,LUT_BYTES))!=FFC_ORIGINAL)
                return -1;
            length+=LUT_BYTES;
        }
        int want=(role==FFBATCH_MAIN) ? FFQ_OK :
                 (mode==FFBATCH_CUSTOM ? FFQ_CUSTOM : FFQ_CLEARED);
        if (ffq_return(&queue,&token,4)!=want) return -1;
        phase=op;
        return length;
    }
    return -1;
}

static int run(unsigned op, const unsigned char *p, unsigned n, unsigned char *out) {
    FfNote note={0};
    if (op==1 && !phase && n==sizeof(FfKey)+sizeof(Offer)+sizeof inbox) {
        Offer offer;
        memcpy(&ap.local.key,p,sizeof(FfKey));
        memcpy(&offer,p+sizeof(FfKey),sizeof offer);
        memcpy(&inbox,p+sizeof(FfKey)+sizeof offer,sizeof inbox);
        ap.deadline=30;
        rx=1;
        if (ff_poll(&ap,&box,&offer,0)!=FF_SENT || rx || tx || !sent) return -1;
        memcpy(out,&outbound,sizeof outbound);
        phase=1;
        return sizeof outbound;
    }
    if (op==2 && phase==1 && n==sizeof inbox) {
        memcpy(&inbox,p,n);
        rx=1;
        if (ff_poll(&ap,&box,NULL,1)!=FF_SOFTWARE || rx || tx) return -1;
        phase=2;
        return 0;
    }
    if (op==3 && !phase && n==sizeof(FfKey)+sizeof(Manifest)+4+BIN_LEN) {
        FfKey *k=&cp.local.key;
        memcpy(k,p,sizeof *k);
        memcpy(&witness,p+sizeof *k,sizeof witness);
        memcpy(&mode,p+sizeof *k+sizeof witness,4);
        cp.reader.id=k->id;
        cp.deadline=30;
        slot=k->marker-248u;
        if (!bind_slot(p+sizeof *k+sizeof witness+4)) return -1;
        FfBatchSession s={k->id.boot,k->id.owner,k->id.generation,k->ticket};
        if (ffq_open(&queue,s,0,8,2)!=FFQ_OK) return -1;
        FfEvent e={*k,1,FF_READY,0,sizeof(Offer),6};
        if (ff_step(&cp,&e,NULL,NULL,&note)!=FF_READY) return -1;
        memcpy(out,&note,sizeof note);
        phase=3;
        return sizeof note;
    }
    if (op==4 && phase==3 && n==sizeof(Offer)) {
        Offer offer;
        memcpy(&offer,p,n);
        FfEvent e={cp.local.key,2,FF_OFFER,n,0,0};
        if (ff_step(&cp,&e,&offer,&witness,NULL)!=FF_CHOSEN) return -1;
        phase=4;
        return 0;
    }
    if (op==5 && phase==4 && n==12) {
        Word selector[3];
        memcpy(selector,p,n);
        FfKey *k=&cp.local.key;
        FfEvent e={*k,3,FF_SELECTED,n,1,selector[2]};
        if (ff_step(&cp,&e,selector,NULL,NULL)!=FF_SELECTED) return -1;
        unsigned active=mode==FFBATCH_CUSTOM ? slot : 0;
        job.offer=(FfBatchOffer){{queue.log.session,1,k->serial,k->ticket,1,1,1,mode,active},
                                 {{FFBATCH_MAIN,1,1},{FFBATCH_AUX,2,2}},1,0};
        job.color=(FfBatchColor){1,k->ticket,0,0,mode,active,1};
        job.deadline=8;
        if (ffq_submit(&queue,&job)!=FFQ_OK) return -1;
        FfqPass early={0};
        if (ffq_take(&queue,1,&early)!=FFQ_WAIT) return -1;
        phase=5;
        return 0;
    }
    if (op==13 && phase==12 && !n && !queue.log.count && !queue.active) {
        if (mode==FFBATCH_CUSTOM) ffb_stop(&budget);
        if (ffq_abort(&queue)!=FFQ_CLOSED) return -1;
        FfEvent e={cp.local.key,5,FF_SOFTWARE,0,1,1};
        if (ff_step(&cp,&e,NULL,&witness,&note)!=FF_SOFTWARE) return -1;
        memcpy(out,&note,sizeof note);
        phase=13;
        return sizeof note;
    }
    return stage_or_read(op,p,n,out);
}

EXPORT int relay(unsigned op,const unsigned char *input,unsigned n,unsigned char *out,unsigned capacity) {
    if (!input || !out || capacity<MAX_OUT || phase==99) return -1;
    int r=run(op,input,n,out);
    if (r<0) phase=99;
    return r;
}

/* Test translation unit for one AP offer, a queue and a separate receiver.
 * Reuse the exact relay's private CP context for stages 3..10 and its final
 * software note. No camera binary or platform resource. The previous relay
 * use of its own no-provider path (11/12) is not available through chain. */
#include "sd260_firstframe_relay.c"
#include "sd260_firstframe_transport.h"
#include "firstframe_output.h"

static FfOutput delivery;
static unsigned char copies[2][FFQ_SIZE];
static unsigned connected, prepared, served, finished;
static CRWord replied;

#if defined(FF_TEST_CPU)
/* Disposable interpreter I/O. Publish one bounded request in ordinary test
 * RAM. A synchronous test observer copies the reply before C continues.
 * Unattended calls fail with a negative status. No actual port is implied. */
struct TestExchange {
    CRWord op, n, cap;
    int status;
    unsigned char bytes[1652];
    volatile CRWord published;
};
struct TestExchange test_exchange;
static int exchange(unsigned op,const void *data,unsigned n,void *out,unsigned cap) {
    volatile struct TestExchange *t=&test_exchange;
    if (n>sizeof t->bytes || cap>sizeof t->bytes || (!!n)!=!!data || (!!cap)!=!!out)
        return -1;
    t->op=op; t->n=n; t->cap=cap; t->status=-2;
    for (unsigned i=0;i<n;i++) t->bytes[i]=((const unsigned char *)data)[i];
    t->published=1;
    int result=t->status;
    if (result<0 || (unsigned)result!=cap) return -1;
    for (unsigned i=0;i<cap;i++) ((unsigned char *)out)[i]=t->bytes[i];
    return result;
}
#else
EXPORT int attach(Transfer callback) {
    if (transfer || phase || !callback) return -1;
    transfer=callback;
    return 0;
}
#endif

static int write_table(void *ctx,unsigned path,unsigned ch,const CRWord *p,unsigned n) {
    if (ctx!=&delivery || (path!=FFC_ORIGINAL && path!=FFC_UPLOAD) ||
        ch>=CR_CHANNELS || !p || n!=LUT_BYTES || memcmp(p,copies[1]+FFQ_SIZE-n,n))
        return 0;
    unsigned id=path==FFC_ORIGINAL ? 11+ch : 5u;
    return transfer(id,p,n,NULL,0)==0;
}

static int connect_queue(unsigned enabled) {
#if defined(FF_TEST_CPU)
    if (transfer) return -1;
    transfer=exchange;
#endif
    if (!transfer || phase!=10 || prepared || enabled>1 || (mode==FFBATCH_CLEAR && enabled))
        return -1;
    CRWord plan[CR_CHANNELS]={1,1,1,14}, initial[3];
    /* Neutralization performs no receiver operation. There is no claim of
     * physically restoring a table. In custom mode also count link startup
     * on the full-write, unmonitored path. */
    int active=mode==FFBATCH_CUSTOM;
    if (active && transfer(2,NULL,0,initial,sizeof initial)!=(int)sizeof initial) return -1;
    if (enabled) {
        port=(FFCPort){{2,CISP_DEFERRED,initial[0],initial[1],query,completion,sample,8},
                       barrier,terminal,initial[2]};
    }
    if (active) ffb_stop(&budget); /* prior relay's pre-read staging only */
    if (ffo_open(&delivery,&queue,&job,3,8,2,active?bound:NULL,active?FFQ_SIZE:0,
                 active?plan:NULL,enabled?&port:NULL)!=FFO_OK) return -1;
    connected=enabled;
    prepared=1;
    return 0;
}

static int dispatch(unsigned char *out) {
    if (phase!=10 || served!=2 || finished) return -1;
    unsigned custom=mode==FFBATCH_CUSTOM;
    unsigned count=0;
    for (;custom && count<17;count++) {
        unsigned ch=count<3 ? count : 3;
        if ((connected && transfer(3,NULL,0,&port.bank.reset,4)!=4) ||
            ffo_send(&delivery,ch,6,write_table,&delivery)!=FFO_OK) break;
    }
    int done=ffo_finish(&delivery,7);
    if ((custom && count==17 && done!=FFO_DONE) || (!custom && done!=FFO_CLEAR) ||
        (custom && count<17 && done!=FFO_STOP)) return -1;
    CRWord result[]={count,(unsigned)done};
    memcpy(out,result,sizeof result);
    finished=1;
    phase=done==FFO_STOP ? 99 : 12;
    return sizeof result;
}

static int operation(unsigned op,const unsigned char *in,unsigned n,unsigned char *out,unsigned cap) {
    if (!in || !out || cap<MAX_OUT || phase==99) return -1;
    if (op>=3 && op<=10 && !prepared) return relay(op,in,n,out,cap);
    if (op==20 && n==4) {
        CRWord value;
        memcpy(&value,in,4);
        return connect_queue(value);
    }
    if (!prepared || n) return -1;
    if ((op==11 || op==12) && phase==10 && op==11+served && served<2) {
        if (ffo_read(&delivery,served?FFBATCH_AUX:FFBATCH_MAIN,4+served,
                     copies[served],FFQ_SIZE)!=FFO_OK) return -1;
        memcpy(out,copies[served],FFQ_SIZE);
        ++served;
        return FFQ_SIZE;
    }
    if (op==21) return dispatch(out);
    if (op==13 && finished && phase==12 && !replied) {
        replied=1;
        return relay(op,in,n,out,cap);
    }
    return -1;
}

EXPORT int chain(unsigned op,const unsigned char *in,unsigned n,unsigned char *out,unsigned cap) {
    int r=operation(op,in,n,out,cap);
    if (r<0) phase=99;
    return r;
}

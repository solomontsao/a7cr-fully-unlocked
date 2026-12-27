/* Application dispatcher for an isolated, disposable desktop channel.
 * The blocking host callback and process lifetime do not meet a camera
 * provider's bounded-call or asynchronous cancellation requirements. */
#include <string.h>
#include "firstframe_budget.h"
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif

typedef int (*Transfer)(unsigned, const void *, unsigned, void *, unsigned);
static Transfer transfer;
static FFCPort port;
static FFBudget budget;

static int query(const CRQuery *q,CRReply *reply) {
    return transfer(4,q,sizeof *q,reply,sizeof *reply)==(int)sizeof *reply;
}
static CRWord completion(CRDone *done,CRWord length) {
    return transfer(6,NULL,0,done,length)==(int)sizeof *done ? sizeof *done : 0;
}
static CRWord sample(CISPSample *out,CRWord length) {
    return transfer(7,NULL,0,out,length)==(int)sizeof *out ? sizeof *out : 0;
}
static int sequence(void) {
    /* No field from the reply can stand in for the independent event read. */
    return transfer(9,NULL,0,&port.event_sequence,4)==4;
}
static CRWord barrier(FFCBarrier *b,CRWord length) {
    return transfer(10,NULL,0,b,length)==(int)sizeof *b && sequence() ? sizeof *b : 0;
}
static CRWord terminal(const CRQuery *q,FFCEnd *out,CRWord length) {
    return transfer(8,q,sizeof *q,out,length)==(int)sizeof *out && sequence() ?
           sizeof *out : 0;
}

/* Once per process. 17 returns mean 17 software operations. Incomplete or
 * uncertain terminal results stop the pass with no retry or recovery claim.
 * The independent receiver audit is examined by a different process. */
EXPORT int exercise(Transfer send,const unsigned char *table,unsigned length,
                    unsigned slot,unsigned provider,unsigned char *actions) {
    if (transfer || !send || !table || length!=1620 || !slot || slot>6 ||
        provider>1 || !actions) return -1;
    transfer=send;
    CRWord plan[CR_CHANNELS]={1,1,1,14}, data[CR_WORDS], initial[3];
    memcpy(data,table,sizeof data);
    if (provider) {
        if (transfer(2,NULL,0,initial,sizeof initial)!=(int)sizeof initial) return -1;
        port=(FFCPort){{2,CISP_DEFERRED,initial[0],initial[1],query,completion,sample,8},
                       barrier,terminal,initial[2]};
    }
    FFCImage image={1,slot,0,0,data,1};
    if (!ffb_open(&budget,8,2,provider?&port:NULL) ||
        !ffb_publish(&budget,&image,plan)) return -1;
    int count=0;
    for (;count<17;count++) {
        unsigned ch=count<3 ? (unsigned)count : 3u;
        if (provider && transfer(3,NULL,0,&port.bank.reset,4)!=4) break;
        int path=ffb_begin(&budget,ch,1);
        if (path==FFC_ORIGINAL || path==FFC_UPLOAD) {
            unsigned op=path==FFC_ORIGINAL ? 11+ch : 5u;
            if (transfer(op,data,sizeof data,NULL,0)!=0) break;
        } else if (path!=FFC_PINNED) break;
        int done=ffb_finish(&budget,ch,&image,1);
        if (done!=(path==FFC_ORIGINAL ? FFC_ORIGINAL : FFC_CONSUMED)) break;
        actions[count]=(unsigned char)path;
    }
    ffb_stop(&budget);
    return count;
}

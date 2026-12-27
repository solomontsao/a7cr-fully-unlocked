/* Internal desktop callbacks shared by the provider and queue experiments. */
#ifndef R2_DESKTOP_TRANSPORT_H
#define R2_DESKTOP_TRANSPORT_H
#include "firstframe_budget.h"

typedef int (*Transfer)(unsigned, const void *, unsigned, void *, unsigned);
static Transfer transfer;
static FFCPort port;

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

#endif

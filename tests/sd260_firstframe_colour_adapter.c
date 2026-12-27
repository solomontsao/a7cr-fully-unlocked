/* For the isolated continuity_joint desktop comparison only. The simulated
 * receiver accepts one published fixture, and runs under the existing
 * synchronous CP reader. No real platform provider or program location.
 */
#ifndef R2_RECEIVER_LAB
#error "Interpreter fixture only"
#endif
#include "../tools/native_recipe/firstframe_colour.h"

typedef CRWord W;
typedef volatile W V;
typedef W (*CPUUse)(W,W);
typedef W (*CPUEnd)(W,V *,V *,W);
#define ACK ((V *)LAB_ACK)
#define PUB ((V *)LAB_PUBLICATION)
#define SESSION ((FFC *)LAB_STATE)
#define PROVIDER ((const volatile FFCPort *)LAB_PORT)
#define INPUT ((const FFCImage *)LAB_INPUT)
#define PLAN ((const W *)LAB_PLAN)
_Static_assert(sizeof(FFCImage)==24 && sizeof(FFCPort)==44 && sizeof(FFC)<=3072,"Lab pages");

static W get(V *p) { return __atomic_load_n(p,__ATOMIC_ACQUIRE); }

static __attribute__((noinline)) W channel(W dest) {
    switch (dest) {
    case TEST_TARGET0: return 0;
    case TEST_TARGET1: return 1;
    case TEST_TARGET2: return 2;
    case TEST_TARGET3: return 3;
    default: return 4;
    }
}
static int recent(W dest, W data) {
    W ch=channel(dest);
    if (ch>=4 || data!=(W)INPUT->table || get(PUB+13)!=INPUT->epoch || get(ACK+13))
        return 0;
    V *r=ACK+ch*3;
    return get(r)==INPUT->epoch && r[1]==data && r[2]==dest;
}

static int opening(FFC *s) {
    return ffc_open(s,8,2,PROVIDER->bank.format ? PROVIDER : 0) &&
           ffc_publish(s,INPUT,PLAN);
}

W lab_reuse(W descriptor,W handle,CPUUse reuse) {
    W mask=reuse(descriptor,handle);
    if (!mask || mask>>31 || get(ACK+13)) return 0;
    W dest=((V *)handle)[1], data=((V *)descriptor)[5];
    W ch=channel(dest);
    FFC *s=SESSION;
    if (!s->phase && !opening(s)) return mask;
    if (INPUT->bank>1 || data!=TEST_FIRST+INPUT->bank*1620u ||
        data!=(W)INPUT->table || get(PUB+13)!=INPUT->epoch) {
        ffc_stop(s);
        return mask;
    }
    int path=ffc_begin(s,ch,recent(dest,data));
    if (path==FFC_PINNED) {
        if (reuse(descriptor,handle)==mask && ((V *)descriptor)[5]==data &&
            ((V *)handle)[1]==dest && recent(dest,data)) {
            int rc=ffc_finish(s,ch,INPUT,1);
            if (rc==FFC_CONSUMED && reuse(descriptor,handle)==mask &&
                ((V *)descriptor)[5]==data && ((V *)handle)[1]==dest &&
                recent(dest,data)) return mask|0x80000000u;
            if (rc==FFC_RETRY) {
                ffc_begin(s,ch,0);
                return mask;
            }
        }
        ffc_stop(s);
    }
    return mask;
}

__attribute__((used,retain)) W lab_finish(W ticket,V *handle,V *packet,W error,CPUEnd finish) {
    W valid=finish(ticket,handle,packet,error);
    W dest=handle[1],ch=channel(dest);
    if (ticket) ffc_finish(SESSION,ch,INPUT,valid && recent(dest,packet[1]));
    return valid;
}

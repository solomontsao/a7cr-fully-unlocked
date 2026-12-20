/* All input ports and storage for this binding live in the interpreter.
 * No camera service, memory allocation or address is implied. */
#ifndef R2_RECEIVER_LAB
#error "No device provider"
#endif
#include "../tools/native_recipe/colour_receipt.h"
typedef volatile CRWord reg_t;
#define state ((CRState *)LAB_STATE)
#define provider ((volatile CRPort *)LAB_PORT)
#define cpu ((volatile CRWord *)LAB_ACK)

static unsigned slot(CRWord target) {
    switch(target) {
    case TEST_TARGET0: return 0;
    case TEST_TARGET1: return 1;
    case TEST_TARGET2: return 2;
    case TEST_TARGET3: return 3;
    default: return 4;
    }
}
static unsigned index_of(CRWord pointer) {
    if (pointer==TEST_FIRST) return 0;
    if (pointer==TEST_FIRST+1620) return 1;
    return 2;
}
static int matches(CRWord channel,CRWord epoch,CRWord payload,CRWord target) {
    if (channel>=4 || !epoch || cpu[13]) return 0;
    reg_t *r=cpu+channel*3;
    return r[0]==epoch && r[1]==payload && r[2]==target;
}

CRWord lab_choose(CRWord epoch,CRWord payload,CRWord target) {
    CRWord ch=slot(target);
    return cr_begin(state,provider,epoch,ch,index_of(payload),
                    matches(ch,epoch,payload,target));
}

void lab_end(CRWord valid,CRWord epoch,CRWord payload,CRWord target) {
    CRWord ch=slot(target);
    int ok=valid && matches(ch,epoch,payload,target);
    cr_finish(state,provider,epoch,ch,index_of(payload),ok ? (const CRWord *)payload : 0);
}

/* Interpreter pages only. No production service address is assigned. */
#ifndef R2_RECEIVER_LAB
#error "A platform implementation is not available"
#endif
#include "../tools/native_recipe/continuity_isp.h"

#define state ((CISPState *)LAB_STATE)
#define provider ((volatile CISPPort *)LAB_PORT)
#define cpu ((volatile CRWord *)LAB_ACK)

_Static_assert(sizeof(CISPPort) == 32 && sizeof(CISPState) == 1784, "test page layout");
static unsigned slot(CRWord target) {
    switch (target) {
    case TEST_TARGET0: return 0;
    case TEST_TARGET1: return 1;
    case TEST_TARGET2: return 2;
    case TEST_TARGET3: return 3;
    default: return 4;
    }
}
static unsigned bank(CRWord pointer) {
    if (pointer == TEST_FIRST) return 0;
    if (pointer == TEST_FIRST + 1620) return 1;
    return 2;
}
static int matches(CRWord ch, CRWord epoch, CRWord payload, CRWord target) {
    if (ch >= 4 || !epoch || cpu[13]) return 0;
    volatile CRWord *r = cpu + ch * 3;
    return r[0] == epoch && r[1] == payload && r[2] == target;
}

CRWord lab_choose(CRWord epoch, CRWord payload, CRWord target) {
    CRWord ch = slot(target);
    int ok = matches(ch, epoch, payload, target);
    if (!cisp_begin(state, provider, epoch, ch, bank(payload), (const CRWord *)payload, ok))
        return 0;
    /* CPU status can change during the receiver callbacks. */
    if (!matches(ch, epoch, payload, target)) return cisp_stop(state);
    return 1;
}
void lab_end(CRWord valid, CRWord epoch, CRWord payload, CRWord target) {
    CRWord ch = slot(target);
    int ok = valid && matches(ch, epoch, payload, target);
    cisp_finish(state, provider, epoch, ch, bank(payload), ok ? (const CRWord *)payload : 0);
}

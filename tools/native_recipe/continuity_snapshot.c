/* Three places: one published, one possibly held and one writable.
 * Publication and pin use sequentially consistent, lock-free 32-bit words.
 * The publisher avoids the published and successfully leased slots.
 * A tentative pin can still race an earlier writer selection. The reader
 * advertises a pin, then verifies that the original publication is still
 * current before the first payload load. A race before that validation is
 * reported to the caller, without inspecting data or spinning. If a writer
 * checked the pin before it became visible, it must still avoid the then
 * published slot. Monotone tags rule out ABA within the session.
 */
#include "continuity_snapshot.h"

_Static_assert(sizeof(SnapWord)==4 && sizeof(SnapBox)==164, "snapshot ABI");
_Static_assert(__atomic_always_lock_free(4,0), "requires lock-free aligned words");
static SnapWord load(const SnapWord *p) {
    return __atomic_load_n(p, __ATOMIC_SEQ_CST);
}
static void store(SnapWord *p, SnapWord x) {
    __atomic_store_n(p, x, __ATOMIC_SEQ_CST);
}
static int live(const SnapBox *s, SnapWord session) {
    return s && session && session != ~0u && s->session == session;
}
static int valid(SnapWord tag) {
    return tag == 0 || ((tag & 3u) && tag >= 5u && tag < 0xfffffffcu);
}

int snap_start(SnapBox *s, SnapWord session, SnapWord format, SnapWord revision) {
    if (!s || !session || session==~0u || format!=8 || revision!=2 || s->session ||
        s->latest || s->seen || s->pin || s->serial) return SNAP_ERROR;
    s->session=session;
    return SNAP_OK;
}

int snap_publish(SnapBox *s, SnapWord session, const SnapBody *input) {
    if (!live(s, session) || !input) return SNAP_ERROR;
    SnapWord previous=load(&s->latest), held=load(&s->pin);
    if (!valid(previous) || !valid(held)) return SNAP_ERROR;
    if (previous>=0xfffffff8u || load(&s->serial)>=~0u-1u) return SNAP_ROTATE;
    SnapWord index=1;
    while (index == (previous & 3u) || index == (held & 3u)) index++;
    for (SnapWord k=0; k<48; ++k) s->slot[index-1].bytes[k]=input->bytes[k];
    store(&s->latest, (previous & ~3u) + 4u + index);
    return SNAP_OK;
}

int snap_begin(SnapBox *s, SnapWord session, SnapLease *out) {
    if (!live(s, session) || !out || load(&s->pin)) return SNAP_ERROR;
    SnapWord prior=load(&s->serial);
    if (prior>=~0u-1u) return SNAP_ROTATE;
    SnapWord tag=load(&s->latest);
    if (!valid(tag) || !valid(s->seen) || s->seen>tag) return SNAP_ERROR;
    if (tag==s->seen) return SNAP_IDLE;
    store(&s->pin,tag);
    if (load(&s->latest)!=tag) {
        store(&s->pin,0);
        return SNAP_RETRY;
    }
    out->session=session;
    out->serial=prior+1u;
    store(&s->serial,out->serial);
    out->stamp=tag;
    out->view=&s->slot[(tag & 3u)-1];
    return SNAP_OK;
}

int snap_end(SnapBox *s, const SnapLease *lease, SnapWord consumed) {
    if (!lease || !live(s,lease->session) || consumed>1 || !lease->serial ||
        lease->serial!=load(&s->serial) || !lease->stamp || !valid(lease->stamp) ||
        lease->stamp!=load(&s->pin) || lease->view!=&s->slot[(lease->stamp&3u)-1])
        return SNAP_ERROR;
    if (consumed) s->seen=lease->stamp;
    store(&s->pin,0);
    return SNAP_OK;
}

int snap_pending(const SnapBox *s, SnapWord session) {
    if (!live(s,session)) return SNAP_ERROR;
    SnapWord tag=load(&s->latest);
    if (!valid(tag) || !valid(s->seen) || s->seen>tag) return SNAP_ERROR;
    return tag!=s->seen;
}

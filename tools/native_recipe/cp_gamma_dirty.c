/* Invalidate the native Gamma cache only for a live joint-generation worker.
 * No prepared flag, source token, coefficient, output or completion is written.
 * The adapter still obeys the native availability and geometry checks.
 */
typedef unsigned int u32;
#define LIFE ((volatile u32 *)0x111d00u)
#define COMMIT ((volatile u32 *)0x111d80u)
static u32 load(volatile u32 *p) { return __atomic_load_n(p,__ATOMIC_ACQUIRE); }
u32 ng_force_dirty(u32 work) {
    if (work!=0x2012838u || load(LIFE)!=0x314c524eu
        || load(COMMIT)!=0x31434e41u || load(COMMIT+4)!=1u
        || load(COMMIT+2)!=0x173dd98u || load(COMMIT+3)!=0x1733c88u
        || !load(COMMIT+1) || load(COMMIT+1)!=load(LIFE+2)
        || load(LIFE+6)!=3u || load(LIFE+10) || load(COMMIT+5)
        || load(COMMIT+26)) return 0;
    return 1;
}
/* The native coefficient cache does not include the SD recipe generation.
 * Its original input construction has already run before AD4F00. Re-enter
 * the original builder for the joint worker, preserving AD7444's registered
 * callback, priority override and validity decisions. */
u32 ng_inner_dirty(u32 input) {
    return input==0x206e344u && ng_force_dirty(0x2012838u);
}

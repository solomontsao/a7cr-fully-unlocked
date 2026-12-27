/* Interpreter-only split between the CPU's original receipt checks and
 * the optional service adapter. Both ABIs are statically typed here. */
#if !defined(NR_SD260) || !defined(R2_RECEIVER_LAB)
#error "Only a controlled R2 software-receiver comparison is supported"
#endif
#define na_reuse cpu_reuse
#define na_finish cpu_finish
#include "cp_publication_ack.c"
#undef na_reuse
#undef na_finish

typedef u32 (*CpuUse)(u32,u32);
typedef u32 (*CpuEnd)(u32,vu32 *,vu32 *,u32);
u32 na_reuse(u32 descriptor,u32 handle) {
    return ((u32 (*)(u32,u32,CpuUse))LAB_REUSE)(descriptor,handle,cpu_reuse);
}
u32 na_finish(u32 ticket,vu32 *handle,vu32 *packet,u32 error) {
    return ((u32 (*)(u32,vu32 *,vu32 *,u32,CpuEnd))LAB_FINISH)(ticket,handle,packet,error,cpu_finish);
}

/* Compile the existing managed colour transfer and add two optional
 * service calls for a lab session. Both services are local Thumb code.
 * The original CPU gate, upload interlock and receipts stay in force. */
#if !defined(NR_SD260) || !defined(R2_RECEIVER_LAB)
#error "CPU test only"
#endif
#define na_reuse cpu_reuse
#define na_finish cpu_finish
#include "cp_publication_ack.c"
#undef na_reuse
#undef na_finish

u32 na_reuse(u32 descriptor,u32 handle) {
    u32 mask=cpu_reuse(descriptor,handle);
    if (!mask || mask>>31 || A->pending) return mask;
    u32 epoch=load(NP+13), payload=((vu32 *)descriptor)[5], target=((vu32 *)handle)[1];
    if (((u32 (*)(u32,u32,u32))LAB_CHOOSE)(epoch,payload,target) &&
        cpu_reuse(descriptor,handle)==mask && epoch==load(NP+13) &&
        ((vu32 *)descriptor)[5]==payload && ((vu32 *)handle)[1]==target && !A->pending)
        return mask|0x80000000u;
    return mask;
}

u32 na_finish(u32 ticket,vu32 *handle,vu32 *packet,u32 error) {
    /* An unrelated or repeated completion must not consume the current
     * receiver request. Preserve the original null-safe early return. */
    if (!ticket || ticket!=load(&A->pending)) return cpu_finish(ticket,handle,packet,error);
    u32 valid=cpu_finish(ticket,handle,packet,error);
    /* Error and cancellation may withdraw the packet before completing.
     * Close this receiver use without inspecting invalidated pointers. */
    if (!valid) {
        ((void (*)(u32,u32,u32,u32))LAB_END)(0,load(NP+13),0,0);
        return 0;
    }
    ((void (*)(u32,u32,u32,u32))LAB_END)(valid,load(NP+13),packet[1],handle[1]);
    return valid;
}

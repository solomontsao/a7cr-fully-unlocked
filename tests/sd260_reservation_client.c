/* A bounded cache policy experiment for the software receiver only.
 * The test linker provides an isolated client and a synthetic mailbox.
 * No camera mailbox, register, reset source, transport or clock is known.
 * The standard R2 application does not depend on this file.
 */
#ifndef R2_SOFTWARE_RECEIVER_TEST
#error This client requires the isolated receiver test
#endif

typedef unsigned int word;
typedef volatile word vword;
struct request {
    word boot, reset, use, epoch, channel, bank;
};
struct mailbox {
    word attached, format, revision, boot, reset, serial;
    struct request request;
    struct request response;
    word held;
};
_Static_assert(sizeof(struct mailbox)==76,"test mailbox");
#define box ((volatile struct mailbox *)TEST_BOX)
#define state ((vword *)CPU_RECEIPTS)
#define strict ((word (*)(word,word))(ORIGINAL_LOOKUP|1u))

/* Only a fresh reservation of immutable contents for this particular use
 * can avoid a full copy. Exact existing CPU identity is also necessary.
 * No generic timeout, stale response or software ticket grants a hold.
 * A real implementation would need the peripheral to provide that property.
 */
__attribute__((section(".entry"))) word choose(word descriptor,word handle) {
    word mask=strict(descriptor,handle);
    if (!mask || (mask&0x80000000u) || box->attached!=1 || box->format!=8 ||
        box->revision!=2 || !box->boot || !box->reset || box->serial>=0xfffffffeu ||
        state[13]) return mask;
    word channel=mask==2?0:mask==4?1:mask==8?2:mask==32?3:4;
    if (channel==4) return mask;
    word payload=((vword *)descriptor)[5];
    word bank=payload==FIRST_SNAPSHOT?0:payload==FIRST_SNAPSHOT+1620?1:2;
    if (bank==2) return mask;
    word target=((vword *)handle)[1];
    word epoch=*((vword *)PUBLISH_EPOCH);
    vword *row=state+3*channel;
    if (!epoch || epoch==0xffffffffu) return mask;
    word boot=box->boot, reset=box->reset, use=box->serial+1;
    box->serial=use;
    box->held=0;
    box->request.boot=boot;
    box->request.reset=reset;
    box->request.epoch=epoch;
    box->request.channel=channel;
    box->request.bank=bank;
    /* The model observes the final word and may reserve the active bank.
     * It never changes a CPU register or the branch taken by this function. */
    __atomic_thread_fence(__ATOMIC_RELEASE);
    box->request.use=use;
    __atomic_thread_fence(__ATOMIC_ACQUIRE);
    if (box->held!=1 || box->response.use!=use || box->response.boot!=boot ||
        box->response.reset!=reset || box->response.epoch!=epoch ||
        box->response.channel!=channel || box->response.bank!=bank ||
        row[0]!=epoch || row[1]!=payload || row[2]!=target || state[13] ||
        box->boot!=boot || box->reset!=reset || box->attached!=1 ||
        box->format!=8 || box->revision!=2 || box->serial!=use ||
        strict(descriptor,handle)!=mask ||
        *((vword *)PUBLISH_EPOCH)!=epoch || ((vword *)handle)[1]!=target ||
        ((vword *)descriptor)[5]!=payload) return mask;
    return mask|0x80000000u;
}

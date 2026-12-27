/* Desktop integration. Keep the software observers, budget and communication
 * entry points together. No camera service or receiver is provided. */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "firstframe_progress.h"
#include "firstframe_notify.h"
#include "firstframe_drain.h"
#include "firstframe_stream_copy.h"
#include "firstframe_budget.h"
#include "firstframe_batch.h"

#define CHECK(c) do { if (!(c)) { fprintf(stderr,"check failed, line %d\n",__LINE__); return 1; } } while (0)

static int read_fields(unsigned fields[13]) {
    for (unsigned i=0;i<13;i++) {
        int ch=getchar();
        unsigned n=0;
        if (ch<'0' || ch>'9') return 0;
        do {
            unsigned digit=(unsigned)(ch-'0');
            if (n>(UINT32_MAX-digit)/10u) return 0;
            n=n*10u+digit;
            ch=getchar();
        } while (ch>='0' && ch<='9');
        if (i==12 && ch=='\r') ch=getchar();
        if (ch!=(i==12 ? '\n' : ' ')) return 0;
        fields[i]=n;
    }
    return 1;
}

static int replay(uint32_t mode) {
    unsigned f[13];
    CHECK(read_fields(f));
    const unsigned at=f[0],req=f[1],src=f[2],target=f[3],before=f[4],body=f[5],
                   callback=f[6],epoch=f[7],gamma=f[8],color=f[9],action=f[10],has=f[11],prepared=f[12];
    CHECK((mode==FFBATCH_CUSTOM && action==4 && has==1) ||
          (mode==FFBATCH_CLEAR && action==2 && has==0));
    CHECK(at<callback && before+1u==target && epoch==target && prepared==0);
    /* These nonzero host labels stand for separate lifetimes. They confer no
     * snapshot hold and cannot supply an absent preparation result. */
    FfBatchSession session={1,2,3,4};
    FfBatchQueue queue={0};
    FfBatchRecord out={0};
    const unsigned slot=mode==FFBATCH_CUSTOM ? 5 : 0;
    FfBatchOffer start={{session,1,req,src,target,body,1,mode,slot},
        {{FFBATCH_MAIN,1,1},{FFBATCH_AUX,2,2}},at,before};
    CHECK(ffbatch_open(&queue,session,before));
    CHECK(ffbatch_push(&queue,&start)==FFBATCH_RECORDED);
    FfBatchEvent e={.key=start.key,.tick=at,.kind=FFBATCH_PREP_FAILED};
    CHECK(ffbatch_accept(&queue,&e)==FFBATCH_CLEANUP_ONLY);
    e.tick=callback; e.kind=FFBATCH_PUBLISHED;
    e.color=(FfBatchColor){epoch,src,gamma,color,mode,slot,1};
    CHECK(ffbatch_accept(&queue,&e)==FFBATCH_CLEANUP_ONLY);
    e.color=(FfBatchColor){0}; e.kind=FFBATCH_DELIVERED;
    CHECK(ffbatch_accept(&queue,&e)==FFBATCH_CLEANUP_ONLY);
    CHECK(ffbatch_peek(&queue,&out));
    CHECK(out.unusable && !out.pin && !out.prepared && !out.seen && out.delivered);
    CHECK(out.published.epoch==target);
    /* No lifetime authority was supplied, so do not manufacture the tail. */
    return 0;
}

static int fallback(void) {
    static FFBudget b;
    CRWord table[CR_WORDS]={0}, copy[CR_WORDS]={0};
    for (unsigned i=0;i<CR_WORDS;i++) table[i]=(i%63+1)<<2;
    CHECK(ffb_open(&b,8,2,NULL));
    FFCImage image={1,5,0,0,table,1};
    CHECK(ffb_publish(&b,&image,NULL));
    for (unsigned visit=0;visit<2;visit++) {
        CHECK(ffb_begin(&b,3,image.lease)==FFC_ORIGINAL);
        memcpy(copy,table,sizeof table);
        CHECK(ffb_finish(&b,3,&image,!memcmp(copy,table,sizeof table))==FFC_ORIGINAL);
    }
    ffb_stop(&b);
    return 0;
}

int main(void) {
    struct stream_copy buf=STREAM_COPY_INIT(7);
    uint64_t ticket=stream_try_copy(&buf,STREAM_READER);
    CHECK(ticket && !stream_try_copy(&buf,STREAM_WRITER));
    CHECK(stream_end_copy(&buf,ticket,0)==-1);
    CHECK(!stream_try_copy(&buf,STREAM_WRITER));
    CHECK(!ff_notify_bind(NULL,NULL,NULL,NULL,0));
    CHECK(!ffd_describe(NULL,0,NULL));
    CHECK(!replay(FFBATCH_CUSTOM) && !replay(FFBATCH_CLEAR));
    CHECK(getchar()==EOF && !ferror(stdin));
    CHECK(!fallback());
    puts("two cleanup-only records, two full copies, no receiver");
    return 0;
}

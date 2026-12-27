/* R2 host-only transfer-cost boundary experiment. The common simulated
 * receiver performs the actual queries, cancellations and terminal actions.
 * Its file-based test entry is not run. We use a deterministic nonzero table.
 */
#define main unused_sample_entry
#include "sd260_firstframe_colour.c"
#undef main

/* A single slot has either the original four-channel plan or 17 calls to
 * the same channel. Once the three singleton channels are past, both
 * experiments exercise exactly one channel. */
typedef struct {
    char op[WIDTH+1], action[WIDTH+1];
    unsigned writes, retry;
} Trial;

static unsigned single;
static const CRWord mono[4]={0,0,0,WIDTH};
static void restart(Trial *trial) {
    start(1);
    publish(5,0,single ? mono : plan);
    *trial=(Trial){0};
}

/* B = reset before request. E = reset after a verified hold, before the
 * terminal. D = receiver reports loss. F = explicit external invalidation.
 * A dot advances without a fault. Do not issue a second request if an
 * operation may already have taken effect. */
static int step(Trial *x,unsigned pos,char op) {
    unsigned ch=(single || pos>=3) ? 3 : pos;
    unsigned before=d.applies;
    d.clock++;
    if (op=='B') reset();
    if (op=='D' || op=='F') {
        assert(d.owner[ch].active);
        drop(ch);
        if (op=='F') assert(ffc_override(&cpu,1u<<ch));
    }
    int path=ffc_begin(&cpu,ch,1);
    if (op=='E') {
        if (path!=FFC_PINNED) return 0;
        assert(d.outstanding && d.current.active);
        reset();
        assert(finish(ch,path)==FFC_RETRY);
        assert(d.applies==before && !d.outstanding);
        path=ffc_begin(&cpu,ch,1);
        assert(path==FFC_ORIGINAL || path==FFC_UPLOAD);
        x->retry++;
    }
    int result=finish(ch,path);
    assert(path==FFC_UPLOAD || path==FFC_ORIGINAL || path==FFC_PINNED);
    assert(result==(path==FFC_ORIGINAL ? FFC_ORIGINAL : FFC_CONSUMED));
    assert(d.applies==before+(path!=FFC_ORIGINAL));
    assert(d.applies==d.ends && !d.outstanding);
    assert(!memcmp(d.bank[ch],image.table,sizeof d.bank[ch]));
    x->op[pos]=op;
    x->action[pos]=path==FFC_ORIGINAL ? 'N' : path==FFC_UPLOAD ? 'U' : 'H';
    x->writes+=path!=FFC_PINNED;
    return 1;
}

typedef struct {
    Trial trial;
    unsigned bytes,queries,completions,readbacks,fences,ends,losses,resets;
} Record;

static Record observe(Trial x) {
    assert(d.queries==d.ends+x.retry);
    assert(x.writes+d.ends-d.completions==WIDTH);
    assert(d.ends==d.applies && d.clock==WIDTH+1);
    unsigned cost=x.writes*sizeof d.bank[0]
        + d.queries*(sizeof(CRQuery)+sizeof(CRReply))
        + d.completions*sizeof(CRDone) + d.readbacks*sizeof(CISPSample)
        + d.fences*(sizeof(FFCBarrier)+sizeof(CRWord))
        + d.ends*(sizeof(CRQuery)+sizeof(FFCEnd)+sizeof(CRWord))
        + sizeof(CRWord);
    return (Record){x,cost,d.queries,d.completions,d.readbacks,
                    d.fences,d.ends,d.losses,d.resets};
}

static void report(const char *name,unsigned index,unsigned long long count,Record r) {
    printf("%u %s %u %llu %s %s %u %u %u %u %u %u %u %u %u %u\n",
           single,name,index,count,r.trial.op,r.trial.action,r.bytes,
           r.trial.writes,r.queries,r.completions,r.readbacks,r.fences,
           r.ends,r.losses,r.resets,r.trial.retry);
}

static void one_fault(void) {
    const char cases[]=".BEDF";
    for (unsigned k=0;k<sizeof cases-1;k++) {
        for (unsigned pos=0;pos<(k?WIDTH:1);pos++) {
            char c=cases[k];
            if ((c=='D' || c=='F') && pos<=(single?0u:3u)) continue;
            Trial x;
            restart(&x);
            unsigned n;
            for (n=0;n<WIDTH;n++) if (!step(&x,n,n==pos ? c : '.')) break;
            if (n==WIDTH) report("one",k?pos+1:0,1,observe(x));
            else assert(c=='E' && pos<=(single?0u:3u));
        }
    }
}

/* State is restored exactly between independent branches. The entire CPU
 * context and receiver pointers refer to these same static objects. The
 * current image, immutable table, boot and fault kind stay constant. */
static unsigned long long leaves[WIDTH+1];
static Record worst[WIDTH+1];

static void explore(Trial x,unsigned pos) {
    if (pos==WIDTH) {
        Record r=observe(x);
        leaves[x.retry]++;
        if (worst[x.retry].bytes<r.bytes) worst[x.retry]=r;
        return;
    }
    unsigned ch=(single || pos>=3) ? 3 : pos;
    int active=d.owner[ch].active!=0;
    Device saved_device=d;
    FFC saved_cpu=cpu;
    FFCPort saved_port=port;
    /* Ignore additional resets after the controller disables its port.
     * They cannot generate further calls. Loss is injected only while
     * an active monitored table exists. */
    const char *op=active ? ".BEDF" : cpu.port ? ".B" : ".";
    for (;*op;op++) {
        Trial next=x;
        if (step(&next,pos,*op)) explore(next,pos+1);
        d=saved_device;
        cpu=saved_cpu;
        port=saved_port;
    }
}

static void search(void) {
    Trial x;
    restart(&x);
    memset(leaves,0,sizeof leaves);
    memset(worst,0,sizeof worst);
    explore(x,0);
    for (unsigned k=0;k<=WIDTH;k++) {
        if (!leaves[k]) continue;
        Record r=worst[k];
        restart(&x);
        for (unsigned n=0;n<WIDTH;n++) assert(step(&x,n,r.trial.op[n]));
        Record fresh=observe(x);
        assert(fresh.bytes==r.bytes && !strcmp(fresh.trial.action,r.trial.action));
        report("peak",k,leaves[k],fresh);
    }
}

/* Counterfactual host policy, separate from the original controller. A
 * new physical reset is always injected on call 17. After the early reset
 * at a hold, retire only after the proven cancellation has retried once
 * and the ordinary write has returned. No future hold in this session.
 * This experiment does not provide a hardware reset or cancellation. */
static void conservative(void) {
    unsigned at=single?1u:4u;
    Trial x;
    restart(&x);
    for (unsigned n=0;n<=at;n++) assert(step(&x,n,n==at?'E':'.'));
    assert(x.retry==1 && x.action[at]=='N' && d.fences==1 && !d.outstanding);
    assert(d.last_reset.boot==d.boot && d.last_reset.after==d.reset &&
           d.last_reset.issued==d.issued && d.last_reset.consumed==d.consumed &&
           d.last_reset.cancelled==d.issued && !d.last_reset.outstanding);
    assert(cpu.last_event==d.sequence && cpu.binding.bank.reset==d.reset);
    for (unsigned i=0;i<CR_CHANNELS;i++)
        assert(!d.owner[i].active && !d.visible[i].active && !cpu.owner[i]);
    ffc_stop(&cpu);
    unsigned prior=d.applies;
    for (unsigned n=at+1;n<WIDTH;n++) {
        d.clock++;
        if (n==WIDTH-1) reset();
        write_full(3,FFC_ORIGINAL);
        assert(!d.outstanding && d.applies==prior && d.fences==1);
        assert(!memcmp(d.bank[3],image.table,sizeof d.bank[3]));
        x.op[n]=n==WIDTH-1?'B':'.';
        x.action[n]='N';
        x.writes++;
    }
    assert(d.resets==2 && x.writes==WIDTH && d.queries==2);
    Record first=observe(x);
    report("retire",1,1,first);
    unsigned total=first.bytes;
    /* Five later, independently initialized sessions without provider.
     * Full uploads are required even if the caller believes the last
     * table may still be present. Do not infer that a reset was received. */
    for (unsigned t=0;t<5;t++) {
        start(0);
        publish(5,0,single?mono:plan);
        for (unsigned n=0;n<WIDTH;n++) {
            unsigned ch=(single || n>=3) ? 3 : n;
            d.clock++;
            if (n==at || n==WIDTH-1) reset();
            one(ch,FFC_ORIGINAL);
            total+=sizeof d.bank[ch];
        }
        assert(d.resets==2 && !d.queries && !d.completions && !d.readbacks &&
               !d.applies && !d.ends && !d.fences && !d.outstanding);
    }
    printf("%u group 6 %u\n",single,total);
}

int main(void) {
    for (unsigned i=0;i<CR_WORDS;i++)
        table[4][0][i]=((i%63+1)<<22) | ((i%31+1)<<12) | ((i%7+1)<<2);
    for (single=0;single<2;single++) {
        one_fault();
        search();
        conservative();
    }
    return 0;
}

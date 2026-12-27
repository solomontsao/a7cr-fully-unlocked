/* Desktop threads. The forced first overlap also makes a tester that
 * accidentally serializes all accesses fail, even with a single core. */
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include "continuity_snapshot.h"
#ifdef NDEBUG
#error "assertions required"
#endif
enum { TOTAL=100000, SESSION=79 };
static _Atomic unsigned stage;
static SnapBox box;
static unsigned count, retry, skipped;

static void gate(unsigned n) {
    while (atomic_load(&stage)<n) sched_yield();
}
static SnapBody make(SnapWord n) {
    SnapBody b;
    for (SnapWord i=0; i<12; i++) {
        SnapWord word=n^(i*0x9e3779b9u);
        memcpy(b.bytes+4*i,&word,4);
    }
    return b;
}
static void *produce(void *arg) {
    (void)arg;
    for (unsigned i=1; i<=TOTAL; i++) {
        SnapBody b=make(i);
        assert(snap_publish(&box,SESSION,&b)==SNAP_OK);
        if (i==1) {
            atomic_store(&stage,1);
            gate(2);
        } else if (i==128) {
            atomic_store(&stage,3);
            gate(4);
        }
        if (!(i%64)) sched_yield();
    }
    return NULL;
}
static void *consume(void *arg) {
    (void)arg;
    gate(1);
    unsigned last=0;
    while (last!=TOTAL) {
        SnapLease r={0};
        int rc=snap_begin(&box,SESSION,&r);
        if (rc==SNAP_RETRY || rc==SNAP_IDLE) {
            retry+=(rc==SNAP_RETRY);
            sched_yield();
            continue;
        }
        assert(rc==SNAP_OK);
        SnapBody b;
        memcpy(b.bytes,r.view->bytes,24);
        if (!last) {
            atomic_store(&stage,2);
            gate(3);
        } else if (count%13==0) sched_yield();
        memcpy(b.bytes+24,r.view->bytes+24,24);
        SnapWord n;
        memcpy(&n,b.bytes,4);
        assert(n>last && n<=TOTAL && n==(r.stamp>>2));
        SnapBody expected=make(n);
        assert(!memcmp(&b,&expected,sizeof(b)));
        assert(snap_end(&box,&r,1)==SNAP_OK);
        if (!last) {
            assert(n==1 && snap_pending(&box,SESSION)==1);
            atomic_store(&stage,4);
        }
        skipped+=n-last-1;
        last=n;
        count++;
    }
    assert(snap_pending(&box,SESSION)==0 && !box.pin);
    return NULL;
}
int main(void) {
    pthread_t writer,reader;
    assert(snap_start(&box,SESSION,8,2)==SNAP_OK);
    assert(!pthread_create(&writer,NULL,produce,NULL));
    assert(!pthread_create(&reader,NULL,consume,NULL));
    assert(!pthread_join(writer,NULL));
    assert(!pthread_join(reader,NULL));
    assert(skipped+count==TOTAL && count>=2 && skipped>=126 && !box.pin);
    printf("%u %u %u %u\n",TOTAL,count,skipped,retry);
    return 0;
}

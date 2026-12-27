/* Standalone pthread contention test over a synthetic 48-byte snapshot.
 * No parameter data or calls into the camera. Run sanitizers separately. */
#include "firstframe_stream_copy.h"
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>

#ifdef NDEBUG
#error "This test requires assertions"
#endif

static struct stream_copy slot = STREAM_COPY_INIT(11);
static uint32_t snapshot[12];
static _Atomic unsigned ready, start;

struct job {
    uint32_t role;
    unsigned admitted;
    unsigned deferred;
};

static void *run(void *context)
{
    struct job *job = context;
    uint32_t last = 0;
    atomic_fetch_add(&ready, 1);
    while (!atomic_load(&start))
        sched_yield();

    for (unsigned i = 0; i < 1000000; i++) {
        uint64_t token = stream_try_copy(&slot, job->role);
        if (!token) {
            job->deferred++;
            if (job->deferred % 256 == 0)
                sched_yield();
            continue;
        }
        if (job->role == STREAM_WRITER) {
            for (unsigned j = 0; j < 12; j++)
                snapshot[j] = job->admitted + 1;
        } else {
            assert(snapshot[0] >= last);
            last = snapshot[0];
            for (unsigned j = 1; j < 12; j++)
                assert(snapshot[j] == last);
        }
        assert(stream_end_copy(&slot, token, 1) == 1);
        job->admitted++;
    }
    assert(job->admitted > 0);
    return NULL;
}

int main(void)
{
    pthread_t a, b;
    struct job reader = {STREAM_READER, 0, 0}, writer = {STREAM_WRITER, 0, 0};
    assert(!pthread_create(&a, NULL, run, &reader));
    assert(!pthread_create(&b, NULL, run, &writer));
    while (atomic_load(&ready) < 2)
        sched_yield();
    atomic_store(&start, 1);
    assert(!pthread_join(a, NULL));
    assert(!pthread_join(b, NULL));
    unsigned total = reader.deferred + writer.deferred;
    assert(reader.admitted + writer.admitted + total == 2000000);
    assert(snapshot[0] == writer.admitted);
    printf("read %u write %u deferred %u\n", reader.admitted, writer.admitted, total);
    return 0;
}

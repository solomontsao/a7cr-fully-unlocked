/* Synthetic host queues. Exercise the race between a second notification
 * and owner retirement using two real threads. No device, SDK or firmware. */
#include "firstframe_notify.h"
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#ifdef NDEBUG
#error "Do not disable the test assertions"
#endif

enum { N = 10000, HERE = 11, PEER = 12 };
typedef struct {
    FfNotify n;
    FfKey key;
    FfNote slot;
    Word posted, received, freed, lease;
    Word first, second, mode;
    _Atomic Word delivered, first_exit, second_exit;
} Test;
static _Thread_local Test *actor;
static _Thread_local Offer buffer;
static const Offer data = {
    .tag = 0x324f4843, .length = sizeof(Offer),
    .image = { .id = { 13, 4, 6 } }, .crc = 31
};

static void await(_Atomic Word *flag)
{
    while (!atomic_load_explicit(flag, memory_order_acquire))
        sched_yield();
}

static int allocate(Word channel, void **p, Word n, Word mode)
{
    assert(channel == PEER && n == sizeof(buffer) && !mode && !actor->lease);
    actor->lease = PEER;
    *p = &buffer;
    return 0;
}

static void source(void *p, Word origin)
{
    assert(p == &buffer && origin == HERE && actor->lease == PEER);
}

static int post(Word dest, void *p)
{
    Test *t = actor;
    assert(t->lease == PEER && dest == PEER && !t->posted);
    assert(!memcmp(p, &data, sizeof(data)));
    t->lease = 0;
    t->posted++;
    atomic_store_explicit(&t->delivered, 1, memory_order_release);
    if (t->mode == 0 || t->mode == 3)
        await(&t->second_exit);
    return 0;
}

static int receive(Word channel, void **p, Word wait)
{
    Test *t = actor;
    assert(channel == HERE && !wait && !t->lease && t->received < 2);
    t->lease = HERE;
    if (!t->received)
        t->slot = (FfNote){t->key, FF_READY_R2, sizeof(data), 0, 0};
    else {
        assert(t->posted == 1 && t->freed == 1);
        t->slot = (FfNote){t->key, FF_DONE_R2, 0, data.crc, 1};
    }
    t->received++;
    *p = &t->slot;
    return 0;
}

static int release(Word channel, void *p)
{
    assert(channel == HERE && p == &actor->slot && actor->lease == HERE);
    actor->lease = 0;
    actor->freed++;
    return 0;
}

static Word sender(void *p) { assert(p == &actor->slot); return PEER; }
static Word length(void *p) { assert(p == &actor->slot); return sizeof(FfNote); }
static Word sample(void) { return 20; }
static const FfMailbox mailbox = {
    PEER, HERE, allocate, source, post, release, receive, sender, length, sample
};

static void *respond(void *opaque)
{
    Test *cases = opaque;
    for (unsigned i = 0; i < N; i++) {
        Test *t = actor = cases + i;
        await(&t->delivered);
        if (t->mode == 1)
            await(&t->first_exit);
        t->second = ff_notify_event(&t->n, &t->key, FF_DONE_R2, 20);
        if (t->mode == 3)
            assert(ff_notify_event(&t->n, &t->key, FFN_TICK, 50) == FFN_DRAINING);
        atomic_store_explicit(&t->second_exit, 1, memory_order_release);
    }
    return NULL;
}

int main(void)
{
    alarm(60);
    Test *cases = calloc(N, sizeof(Test));
    assert(cases);
    for (unsigned i = 0; i < N; i++) {
        Test *t = cases + i;
        t->mode = i % 4;
        t->key = (FfKey){data.image.id, i+1, 1, 249+i%6};
        atomic_init(&t->delivered, 0);
        atomic_init(&t->first_exit, 0);
        atomic_init(&t->second_exit, 0);
        assert(ff_notify_bind(&t->n, &t->key, &mailbox, &data, 50) == FFN_IDLE);
    }
    pthread_t peer;
    assert(!pthread_create(&peer, NULL, respond, cases));
    for (unsigned i = 0; i < N; i++) {
        Test *t = actor = cases + i;
        t->first = ff_notify_event(&t->n, &t->key, FF_READY_R2, 20);
        atomic_store_explicit(&t->first_exit, 1, memory_order_release);
    }
    assert(!pthread_join(peer, NULL));
    unsigned done = 0, expired = 0;
    for (unsigned i = 0; i < N; i++) {
        Test *t = cases + i;
        Word state = ff_notify_status(&t->n, &t->key);
        int nested = t->second == FFN_PENDING && t->first == FF_SOFTWARE;
        int separate = t->first == FF_SENT && t->second == FF_SOFTWARE;
        assert(t->posted == 1 && !t->lease && t->freed == t->received);
        if (t->mode == 3) {
            assert(state == FF_UNCERTAIN && t->received == 1);
            assert(t->first == FF_UNCERTAIN && t->second == FFN_PENDING);
            expired++;
        } else {
            assert(state == FF_SOFTWARE && t->received == 2);
            assert(t->mode == 0 ? nested : t->mode == 1 ? separate : nested || separate);
            done++;
        }
    }
    printf("channels=%u local=%u revoked=%u FfAp=%zu FfNotify=%zu FfMailbox=%zu\n",
           N, done, expired, sizeof(FfAp), sizeof(FfNotify), sizeof(FfMailbox));
    free(cases);
    return 0;
}

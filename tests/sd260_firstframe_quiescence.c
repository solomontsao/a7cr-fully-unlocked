/* A separate, portable scheduling model for the source-level review.
 * Never linked to the original workers. No target addresses, interrupts,
 * queue calls, code injection or timers. A busy owner is observed once
 * rather than waiting for it to return. */
#include <assert.h>
#include <stdatomic.h>
#include <stdio.h>

#ifdef NDEBUG
#error "Assertions are required for this test"
#endif

typedef struct {
    _Atomic unsigned lock;
    unsigned epoch, queued, source_epoch, lease, phase, flags;
    unsigned worker[2], dispatch, auxiliary, irq, busy[13];
    unsigned ticket, writer, active, copying, cancelled;
    unsigned gate_epoch, waiting_main, completed, body, stack;
    unsigned taken, released, conflicts, decisions;
    int ordinary_ready;
} Model;

static void init(Model *m, unsigned epoch)
{
    *m = (Model){ .epoch=epoch, .source_epoch=epoch, .phase=4, .worker={4,4},
                  .lease=8, .ticket=8, .gate_epoch=epoch, .completed=epoch,
                  .waiting_main=1, .ordinary_ready=1 };
    atomic_init(&m->lock, 0);
}

static int take(Model *m)
{
    unsigned expected = 0;
    if (!atomic_compare_exchange_strong_explicit(&m->lock, &expected, 1,
                                                 memory_order_acquire, memory_order_relaxed)) {
        ++m->conflicts;
        return 0;
    }
    assert(m->taken == m->released);
    ++m->taken;
    return 1;
}

static void drop(Model *m)
{
    assert(m->taken == m->released+1 && atomic_load(&m->lock) == 1);
    atomic_store_explicit(&m->lock, 0, memory_order_release);
    ++m->released;
}

static int common(const Model *m, unsigned epoch)
{
    if (m->epoch != epoch || m->source_epoch != epoch || m->phase != 4 ||
        !m->lease || m->lease != m->ticket || m->dispatch || m->auxiliary ||
        m->irq || m->active || m->copying)
        return 0;
    for (unsigned i = 0; i < 13; ++i)
        if (m->busy[i])
            return 0;
    return 1;
}

static int ordinary(Model *m, unsigned epoch)
{
    if (!epoch || !take(m))
        return 0;
    int ok = common(m, epoch) && !m->writer;
    for (unsigned i = 0; i < 2; ++i)
        ok = ok && (m->worker[i] == 4 || m->worker[i] == 5);
    if (ok && m->queued == epoch)
        m->flags |= 4;
    drop(m);
    return ok;
}

static int pending(Model *m, unsigned epoch)
{
    if (!epoch || !take(m))
        return 0;
    int ok = common(m, epoch) && m->worker[0] == 4 && m->worker[1] == 4 &&
             (m->flags & 4) && m->writer == epoch && !m->cancelled &&
             m->gate_epoch == epoch && m->waiting_main && m->completed == epoch &&
             !m->body && !m->stack;
    drop(m);
    return ok;
}

static int quiet(Model *m, unsigned epoch)
{
    return ordinary(m, epoch) || pending(m, epoch);
}

static int ready(Model *m, unsigned epoch)
{
    if (pending(m, epoch))
        return 1;
    ++m->decisions;
    return m->ordinary_ready;
}

/* Only the admission and the queue ticket are modeled. No worker body
 * or collector is assumed to have run. */
static int callback(Model *m, unsigned epoch, int want_collect)
{
    int allow = m->queued == epoch && quiet(m, epoch) && ready(m, epoch) == want_collect;
    if (m->queued == epoch)
        m->queued = 0;
    return allow;
}

static int pump(Model *m)
{
    unsigned epoch = m->epoch;
    if (!quiet(m, epoch) || m->queued)
        return 0;
    m->queued = epoch;
    return ready(m, epoch) ? 1 : 2;
}

static void clear(const Model *m, unsigned count)
{
    assert(m->taken == count && m->released == count);
    assert(atomic_load(&m->lock) == 0 && !m->conflicts);
}

int main(void)
{
    Model m;
    /* The unqueued pump cannot set the seal. A queued action can. */
    init(&m, 2);
    assert(pump(&m) == 1 && m.queued == 2 && m.flags == 0);
    clear(&m, 2);
    assert(callback(&m, 2, 1) && m.queued == 0 && m.flags == 4);
    clear(&m, 4);
    /* A repeated pump checks quiescence but cannot replace this ticket. */
    init(&m, 2);
    m.queued = 2;
    assert(!pump(&m) && m.queued == 2 && m.flags == 4);
    clear(&m, 1);
    assert(!callback(&m, 1, 1) && m.queued == 2);
    clear(&m, 1);
    init(&m, 2);
    m.queued = 2;
    m.writer = 2;
    m.flags = 4;
    assert(callback(&m, 2, 1) && !m.decisions);
    clear(&m, 3);

    unsigned cases = 0;
    for (unsigned epoch = 1; epoch <= 3; ++epoch)
    for (unsigned first = 0; first <= 6; ++first)
    for (unsigned second = 0; second <= 6; ++second)
    for (unsigned writer = 0; writer < 3; ++writer)
    for (unsigned sealed = 0; sealed <= 1; ++sealed)
    for (unsigned busy = 0; busy <= 13; ++busy)
    for (unsigned normal = 0; normal <= 1; ++normal)
    for (unsigned collect = 0; collect <= 1; ++collect) {
        init(&m, epoch);
        m.worker[0] = first;
        m.worker[1] = second;
        m.writer = writer == 1 ? epoch : writer == 2 ? epoch + 3 : 0;
        m.queued = epoch;
        m.flags = sealed ? 5 : 1;
        m.ordinary_ready = normal;
        if (busy)
            m.busy[busy-1] = 1;
        int regular = !busy && writer == 0 && first >= 4 && first <= 5 &&
                      second >= 4 && second <= 5;
        int waiting = !busy && writer == 1 && sealed && first == 4 && second == 4;
        int allowed = waiting ? (int)collect : regular && normal == collect;
        assert(callback(&m, epoch, (int)collect) == allowed);
        assert(m.queued == 0 && m.flags == ((regular || sealed) ? 5u : 1u));
        assert(m.decisions == (unsigned)regular);
        clear(&m, waiting ? 3 : 2);
        ++cases;
    }
    /* Deliberately hold an independent owner's claim. The host model stops
     * at the failed admission. It makes no time bound for production code. */
    init(&m, 2);
    m.queued = 2;
    assert(take(&m));
    assert(!ordinary(&m, 2) && !pending(&m, 2));
    assert(m.conflicts == 2 && m.released == 0 && atomic_load(&m.lock) == 1);
    drop(&m);
    assert(callback(&m, 2, 1) && m.released == m.taken && !atomic_load(&m.lock));
    printf("matrix=%u regular_pairs=2 waiting_pairs=3 foreign_busy=2\n", cases);
    return 0;
}

/* Only for the isolated CPU test. The lifecycle is built as its own translation
 * unit. Bind the timer's two lock calls to that same lifecycle implementation. */
extern unsigned nl_timer_enter(unsigned *);
extern void nl_timer_leave(unsigned);
#define NL_TIMER_ENTER ((unsigned)nl_timer_enter)
#define NL_TIMER_LEAVE ((unsigned)nl_timer_leave)
#include "../tools/native_recipe/cp_workers_timer.c"

/* Exercise the real private idle predicate only while a timer part is active.
 * Do not synthesize a job return, dispatch an external task or clear a hold. */
u32 check_active_timer(void) {
    u32 saved;
    if (!nl_timer_enter(&saved)) return 0;
    if (!STATE->inside && !STATE->pending && !STATE->running) {
        nl_timer_leave(saved);
        return 0;
    }
    release_if_idle();
    u32 result = LIFE[29];
    nl_timer_leave(saved);
    return result;
}

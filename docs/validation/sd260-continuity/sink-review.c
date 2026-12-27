/* Host-only independent exercise of the serialized software state machine.
 * No CISP client, hardware, device driver, physical cleanup or JIT. The caller
 * supplies synthetic events and synchronous use. Time belongs to this test.
 */
#ifdef NDEBUG
#error "Assertions must be enabled"
#endif
#include "continuity_sink.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
enum {INIT=25, TTL=17, EXPIRES=INIT+TTL, ACT=57};
typedef struct { CSink s; CRWord ch,bank,use,serial,times,owner,reset; CRQuery requested; } T;
static CSinkEvent ev(T *t, unsigned kind, CRQuery q) {
    return (CSinkEvent){.seq=++t->serial,.kind=kind,.claim=q,.latched_by=kind==CSINK_CONSUME?t->owner:0};
}
static void actual(void *p,CRQuery q) {
    T *t=p;
    assert(!memcmp(&t->requested,&q,sizeof q));
    ++t->times;
}
static CRQuery claim(T *t, CRWord active) {
    return (CRQuery){.id={.boot=101,.reset=t->reset,.use=++t->use,.epoch=3,
                           .channel=t->ch,.bank=t->bank},.active=active};
}
static void open_t(T *t, unsigned ch, unsigned bank) {
    *t=(T){.ch=ch,.bank=bank,.reset=2};
    CSinkEvent boot=ev(t,CSINK_BOOT,(CRQuery){.id={.boot=101,.reset=2}});
    assert(csink_open(&t->s,8,2,INIT,TTL,&boot,sizeof boot,actual,t)==CSINK_OK);
}
static int event(T *t,unsigned now,unsigned type,CRQuery q) {
    CSinkEvent e=ev(t,type,q);
    return csink_event(&t->s,now,&e,sizeof e);
}
static void grant(T *t,int k) {
    CRReply r={0};
    CRQuery q=claim(t,k?ACT:0);
    assert(csink_request(&t->s,INIT,&q,&r)==1);
    if (!k) {
        assert(r.result==CR_ARMED);
        t->owner=q.id.use;
        q.active=ACT;
        assert(event(t,INIT,CSINK_COMPLETE,q)==1);
        CRDone d;
        assert(csink_completion(&t->s,INIT,&d,sizeof d)==sizeof d);
    } else {
        assert(r.result==CR_HELD);
        if (k==1) {
            CISPSample sample={.query=q,.words=405},out;
            for(unsigned i=0;i<405;++i) sample.data[i]=i^0x9057u;
            assert(csink_read(&t->s,INIT,&sample,sizeof sample,&out,sizeof out)==sizeof out);
            assert(!memcmp(&sample,&out,sizeof out));
        }
    }
    assert(csink_approve(&t->s,INIT,&q)==1);
    t->requested=q;
}
static void act(T *t,int kind,int after) {
    CRQuery q=t->requested;
    if(kind==0) {
        q.id.use=t->owner; assert(event(t,INIT,CSINK_LOST,q)==1);
    } else if(kind==1) {
        CRQuery ctl={.id={.boot=101,.reset=++t->reset}};
        assert(event(t,INIT,CSINK_RESET,ctl)==1);
    } else if(kind==2) {
        assert(csink_tick(&t->s,EXPIRES)==(after?CSINK_OK:CSINK_EXPIRED));
    } else {
        assert(kind==3);
        assert(csink_cancel(&t->s,INIT,&q)==(after?0:1));
    }
}
int main(void) {
    int pre=0, post=0, deadlines=0, implicit=0, explicit_expiry=0, cancel_after=0;
    for(unsigned ch=0;ch<4;ch++)for(unsigned bank=0;bank<2;bank++)for(int held=0;held<3;held++) {
        for(int test=0;test<13;test++){
            T t;
            open_t(&t,ch,bank);
            for(int k=0;k<=held;k++){
                grant(&t,k);
                if(k<held) assert(event(&t,INIT,CSINK_CONSUME,t.requested)==1);
            }
            unsigned before=t.times;
            assert(before==(unsigned)held);
            CRQuery original=t.requested;
            if(test<4) {
                act(&t,test,0);
                assert(!event(&t,test==2?EXPIRES:INIT,CSINK_CONSUME,original));
                assert(t.times==before); pre++;
            } else if(test<8) {
                assert(event(&t,INIT,CSINK_CONSUME,original)==1);
                act(&t,test-4,1);
                assert(!event(&t,test==6?EXPIRES:INIT,CSINK_CONSUME,original));
                assert(t.times==before+1);
                if(test==7)cancel_after++; else post++;
            } else if(test<11) {
                unsigned now=EXPIRES+test-9;
                assert(event(&t,now,CSINK_CONSUME,original)==(test==8));
                assert(t.times==before+(test==8));
                assert(!event(&t,now,CSINK_CONSUME,original));
                assert(t.times==before+(test==8)); deadlines++;
            } else if (test==11) {
                /* Discovering the old timeout during a request must not
                 * silently accept that request, even as a new upload. */
                CRQuery next=claim(&t,ACT);
                CRReply reply={0}, untouched=reply;
                assert(!csink_request(&t.s,EXPIRES,&next,&reply));
                assert(!memcmp(&reply,&untouched,sizeof reply));
                assert(!t.s.action && t.times==before);
                assert(!csink_tick(&t.s,EXPIRES+1));
                assert(!csink_request(&t.s,EXPIRES+1,&next,&reply));
                assert(!event(&t,EXPIRES+1,CSINK_CONSUME,original) && t.times==before);
                implicit++;
            } else {
                /* Drive the receiver clock separately and retire the old
                 * observation. This fixture has no asynchronous dependencies.
                 * The caller must ensure real dependent work has quiesced. */
                assert(csink_tick(&t.s,EXPIRES)==CSINK_EXPIRED);
                assert(t.s.action && t.times==before);
                t.requested=(CRQuery){0};
                t.owner=0;
                const unsigned now=EXPIRES+1;
                assert(csink_tick(&t.s,now)==CSINK_OK);
                CRQuery next=claim(&t,ACT);
                CRReply reply={0};
                assert(csink_request(&t.s,now,&next,&reply)==1 && reply.result==CR_ARMED);
                assert(t.times==before && t.s.pending.active==0);
                next.active=ACT+1;
                t.owner=next.id.use;
                t.requested=next;
                assert(event(&t,now,CSINK_COMPLETE,next));
                CRDone done, expected={next.id,next.active,CR_COMPLETE};
                assert(csink_completion(&t.s,now,&done,sizeof done)==sizeof done);
                assert(!memcmp(&done,&expected,sizeof done));
                assert(csink_approve(&t.s,now,&next) && t.times==before);
                assert(event(&t,now,CSINK_CONSUME,next) && t.times==before+1);
                assert(!event(&t,now,CSINK_CONSUME,original) && t.times==before+1);
                explicit_expiry++;
            }
        }
    }
    printf("{\"termination_before_use\":%d,\"termination_after_use\":%d,"
           "\"late_cancel_rejected\":%d,\"deadline_checks\":%d,"
           "\"implicit_expiry_stopped\":%d,\"explicit_expiry_rearmed_consumed\":%d}\n",
           pre,post,cancel_after,deadlines,implicit,explicit_expiry);
    return 0;
}

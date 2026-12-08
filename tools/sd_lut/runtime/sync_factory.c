/* ABI-compatible replacement for the original once-per-boot pthread factory.
 * Called only by the two existing register-preserving AP hook stubs. */
typedef unsigned int u32;
typedef unsigned long usize;
extern __attribute__((visibility("hidden"))) u32 a7cr_once;
extern __attribute__((visibility("hidden"))) void *a7cr_dlsym(void *,const char *);
extern __attribute__((visibility("hidden"))) void *a7cr_sync_entry(void *);
__attribute__((visibility("hidden"),section(".factory"),used)) void a7cr_sync_start(void){
 u32 expected=0;
 if(!__atomic_compare_exchange_n(&a7cr_once,&expected,1,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE))return;
 int(*init)(void*)=a7cr_dlsym(0,"pthread_attr_init");
 int(*detach)(void*,int)=a7cr_dlsym(0,"pthread_attr_setdetachstate");
 int(*stack)(void*,usize)=a7cr_dlsym(0,"pthread_attr_setstacksize");
 int(*create)(void*,const void*,void*(*)(void*),void*)=a7cr_dlsym(0,"pthread_create");
 int(*destroy)(void*)=a7cr_dlsym(0,"pthread_attr_destroy");
 if(!init||!detach||!stack||!create||!destroy)return;
 __attribute__((aligned(16))) unsigned char attr[64]={0};usize thread=0;
 if(init(attr))return;
 if(!detach(attr,1)&&!stack(attr,0x40000))create(&thread,attr,a7cr_sync_entry,0);
 destroy(attr);
}

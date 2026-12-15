/* Called by the two original register-preserving AP hook stubs.
 * The 256-byte state is an explicitly extended, loader-zeroed RW PT_LOAD tail.
 * Only the CAS winner writes it or the startup snapshot. A failed launch is
 * released AFTER its final snapshot; a successful create stays latched even
 * when pthread_attr_destroy fails. No SDK calls or waits occur on this path. */
typedef unsigned int u32;
typedef unsigned long usize;
typedef long i64;
struct StartupState {u32 gate,attempts;u32 reserved[62];};
_Static_assert(sizeof(struct StartupState)==256,"startup state size");
extern __attribute__((visibility("hidden"))) struct StartupState a7cr_startup_state;
extern __attribute__((visibility("hidden"))) void *a7cr_dlsym(void *,const char *);
extern __attribute__((visibility("hidden"))) void *a7cr_sync_entry(void *);
extern __attribute__((visibility("hidden"))) u32 sync_crc(const unsigned char*,usize);
#define RUNNING 0x7ffffffe
#define UNREACHED 0x7fffffff
static i64 call(i64 nr,i64 a,i64 b,i64 c,i64 d){
 register i64 x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c,x3 __asm__("x3")=d,x8 __asm__("x8")=nr;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x8):"memory","cc");return x0;
}
static void snapshot(u32 phase,int status,u32 mask,int destroyed,u32 outcome){
 /* This local snapshot has no pointers, padding or private device identity.
  * CRC detects a short/interrupted best-effort write. PID is not a boot ID. */
 u32 record[16]={0};unsigned char*bytes=(unsigned char*)record;
 const char magic[8]={'A','7','C','S','T','R','T','1'};
 for(u32 i=0;i<8;i++)bytes[i]=(unsigned char)magic[i];
#ifdef A7CR_SD270
 record[2]=1;record[3]=64;record[4]=0x270;record[5]=a7cr_startup_state.attempts;
#elif defined(A7CR_SD260)
 record[2]=1;record[3]=64;record[4]=0x260;record[5]=a7cr_startup_state.attempts;
#else
 record[2]=1;record[3]=64;record[4]=0x253;record[5]=a7cr_startup_state.attempts;
#endif
 record[6]=phase;record[7]=(u32)status;record[8]=outcome==1?0:1;record[9]=mask;
 record[10]=(u32)destroyed;record[11]=outcome;record[12]=(u32)call(172,0,0,0,0);
 record[13]=outcome==1?phase:0;record[15]=sync_crc(bytes,60);
 /* O_NONBLOCK + O_NOFOLLOW avoid waiting on an accidental FIFO/symlink.
  * No fsync on this diagnostic /tmp path and no effect on the launch result.
  * gate=0 describes the failed attempt AFTER this write, before release below. */
 i64 fd=call(56,-100,(i64)"/tmp/a7cr.sync2.start",1|64|512|0x800|0x20000,0600);
 if(fd<0)return;
 usize at=0;
 for(u32 tries=0;tries<4&&at<64;tries++){
  i64 n=call(64,fd,(i64)(bytes+at),64-at,0);
  if(n==-4)continue;if(n<=0||n>(i64)(64-at))break;at+=(usize)n;
 }
 call(57,fd,0,0,0);
}
__attribute__((visibility("hidden"),section(".factory"),used)) void a7cr_sync_start(void){
 u32 expected=0;
 if(!__atomic_compare_exchange_n(&a7cr_startup_state.gate,&expected,1,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE))return;
 if(a7cr_startup_state.attempts!=0xffffffff)a7cr_startup_state.attempts++;
 u32 mask=0,phase=2;int status=-1,destroyed=UNREACHED,created=0;
 snapshot(1,RUNNING,mask,destroyed,0);snapshot(2,RUNNING,mask,destroyed,0);
 int(*init)(void*)=a7cr_dlsym(0,"pthread_attr_init");if(init)mask|=1;
 int(*detach)(void*,int)=a7cr_dlsym(0,"pthread_attr_setdetachstate");if(detach)mask|=2;
 int(*stack)(void*,usize)=a7cr_dlsym(0,"pthread_attr_setstacksize");if(stack)mask|=4;
 int(*create)(void*,const void*,void*(*)(void*),void*)=a7cr_dlsym(0,"pthread_create");if(create)mask|=8;
 int(*destroy)(void*)=a7cr_dlsym(0,"pthread_attr_destroy");if(destroy)mask|=16;
 if(mask!=31)goto failed;
 __attribute__((aligned(16))) unsigned char attr[64]={0};usize thread=0;
 phase=3;snapshot(phase,RUNNING,mask,destroyed,0);status=init(attr);if(status)goto failed;
 phase=4;snapshot(phase,RUNNING,mask,destroyed,0);status=detach(attr,1);
 if(!status){phase=5;snapshot(phase,RUNNING,mask,destroyed,0);status=stack(attr,0x40000);}
 if(!status){phase=6;snapshot(phase,RUNNING,mask,destroyed,0);status=create(&thread,attr,a7cr_sync_entry,0);created=!status;}
 snapshot(7,RUNNING,mask,destroyed,0);destroyed=destroy(attr);
 if(created){snapshot(8,0,mask,destroyed,2);return;}
failed:
 snapshot(phase,status,mask,destroyed,1);
 __atomic_store_n(&a7cr_startup_state.gate,0,__ATOMIC_RELEASE);
}

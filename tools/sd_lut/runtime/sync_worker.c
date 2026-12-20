/* Offline-built AArch64 worker for the existing once-per-boot AP thread.
 * Stages all changed files before replacing any live file. The durable journal
 * allows an interrupted transaction to roll back on the next cold boot.
 * Only the identified /usr ext2 mount is made writable, for the transaction or
 * recovery window, and its original state is restored before returning.
 */
#include "sync_core.c"
extern __attribute__((visibility("hidden"))) const char a7cr_languages[68][42];
extern int a7cr_sd_open(const char*,u32,void**);
extern int a7cr_sd_read(void*,void*,u64,u64*);
extern int a7cr_sd_close(void*);
extern int a7cr_sd_write(void*,const void*,u64);
#define COUNT 71
#define JLEN (32+COUNT*16)
#define AT_FDCWD -100
#define NOFOLLOW 0x20000
#define JOURNAL "/usr/share/app/.a7cr-sync2.journal"
#define PREPARE JOURNAL ".prepare"
#ifndef MAX_BIN_SIZE
#define MAX_BIN_SIZE 136026u
#endif
struct Metadata {u8 raw[128];};
struct Context {u8 bin[MAX_BIN_SIZE];u8 scratch[65536];u8 journal[JLEN];u8 *buffer,*diag;u32 changed,bin_size,phase,target,cp_size,cp_contract;u64 mount_flags;int mount_changed,writable,bin_drive_known;char mount_data[256];};
static u64 r64(const u8*p){return r32(p)|((u64)r32(p+4)<<32);}
static void w64(u8*p,u64 n){w32(p,(u32)n);w32(p+4,(u32)(n>>32));}
#define UNREACHED 0x7fffffff
#define RUNNING 0x7ffffffe
#define MAX_ATTEMPTS 31
static void diagnostic_snapshot(u8*d);
static void diag_init(u8*d){
#ifdef A7CR_SD260
 /* The strict worker also identifies itself before a BIN is available. */
 zero(d,256);cp(d,(const u8*)"A7CSDG01",8);w32(d+8,3);w32(d+12,256);w32(d+16,0x260);
#else
 zero(d,256);cp(d,(const u8*)"A7CSDG01",8);w32(d+8,2);w32(d+12,256);w32(d+16,0x253);
#endif
 for(u32 i=24;i<=40;i+=4)w32(d+i,UNREACHED);
 w32(d+44,0xffffffff);w32(d+48,0xffffffff);w32(d+68,'A');w64(d+112,~0ull);w64(d+120,~0ull);
 for(u32 i=0;i<18;i++)w32(d+128+4*i,UNREACHED);w32(d+128,0);
 for(u32 i=204;i<=212;i+=4)w32(d+i,UNREACHED);
 w32(d+228,UNREACHED);w32(d+236,1);w32(d+240,RUNNING);w32(d+248,UNREACHED);
}
static void phase_end(struct Context*c,int status){
 u8*d=c->diag;if(r32(d+128+4*c->phase)==RUNNING)w32(d+128+4*c->phase,(u32)status);
 if(status<0&&r32(d+44)==0xffffffff){w32(d+44,c->phase);w32(d+48,c->target);if(r32(d+28)==UNREACHED)w32(d+28,(u32)status);}
}
static void phase(struct Context*c,u32 id){phase_end(c,0);c->phase=id;c->target=0xffffffff;w32(c->diag+128+4*id,RUNNING);w32(c->diag+52,c->changed);diagnostic_snapshot(c->diag);}
static i64 sc(i64 nr,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f){
 register i64 x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c,x3 __asm__("x3")=d,x4 __asm__("x4")=e,x5 __asm__("x5")=f,x8 __asm__("x8")=nr;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8):"memory","cc");return x0;
}
static i64 open_file(const char*p,i64 flags,i64 mode){return sc(56,AT_FDCWD,(i64)p,flags|NOFOLLOW,mode,0,0);}
static i64 close_file(i64 fd){return sc(57,fd,0,0,0,0,0);}
static i64 fsync_file(i64 fd){return sc(82,fd,0,0,0,0,0);}
static i64 remove_file(const char*p){return sc(35,AT_FDCWD,(i64)p,0,0,0,0);}
static i64 rename_file(const char*a,const char*b){return sc(38,AT_FDCWD,(i64)a,AT_FDCWD,(i64)b,0,0);}
/* Every transaction sidecar, including CP's backup/stage, belongs here.
 * CP is updated in place: its regular-file fsync/readback is separate. */
static int app_directory_sync(void){i64 fd=open_file("/usr/share/app",0x10000,0);if(fd<0)return -101;i64 r=fsync_file(fd),c=close_file(fd);return r||c?-102:0;}
static int str_eq(const char*a,const char*b){return slen(a)==slen(b)&&eq((const u8*)a,(const u8*)b,slen(a));}
/* Match the four-attempt EINTR limit used by the startup wait. Count across
 * a whole transfer, including short reads/writes. On exhaustion the callers
 * take their normal I/O error, close and recovery paths. This bounds retries
 * only when the syscall returns, not the latency of any single syscall. */
static int retry_interrupt(i64 result,u32*interrupts){
 if(result!=-4)return 0;
#ifdef A7CR_SD260
 return ++*interrupts<4;
#else
 (void)interrupts;return 1;
#endif
}
static int mount_state(struct Context*c,u64*flags,char*data){
 /* /proc pseudo files report st_size=0. Read the stream until EOF instead. */
 /* /proc/mounts is itself a symlink: NOFOLLOW applies to the final component. */
 i64 fd=open_file("/proc/self/mounts",0,0);if(fd<0)return -180;u32 n=0;int status=0;
 u32 interrupts=0;
 while(n<8191){i64 r=sc(63,fd,(i64)c->scratch+n,8191-n,0,0,0);
  if(retry_interrupt(r,&interrupts))continue;
  if(r<0||r>(i64)(8191-n)){status=-180;break;}if(!r)break;n+=r;}
 if(n==8191)status=-180;if(close_file(fd)&&!status)status=-180;if(status)return status;c->scratch[n]=0;
 u32 found=0;char*line=(char*)c->scratch;*flags=0;data[0]=0;
 while(*line){char*end=line;while(*end&&*end!='\n')end++;char*next=*end?end+1:end;*end=0;
  char*fields[4];char*p=line;u32 count=0;
  while(*p&&count<4){while(*p==' '||*p=='\t')p++;if(!*p)break;fields[count++]=p;while(*p&&*p!=' '&&*p!='\t')p++;if(*p)*p++=0;}
  if(count>=2&&str_eq(fields[1],"/usr")){
   if(count!=4||found++||!str_eq(fields[0],"/dev/nflasha15")||!str_eq(fields[2],"ext2"))return -181;
   p=fields[3];u32 mode=0,used=0;
   while(*p){char*q=p;while(*q&&*q!=',')q++;char*after=*q?q+1:q;*q=0;
    if(str_eq(p,"ro")||str_eq(p,"rw")){if(mode++)return -181;if(p[1]=='o')*flags|=1;}
    else if(str_eq(p,"nosuid"))*flags|=2;else if(str_eq(p,"nodev"))*flags|=4;else if(str_eq(p,"noexec"))*flags|=8;
    else if(str_eq(p,"sync"))*flags|=16;else if(str_eq(p,"dirsync"))*flags|=128;
    else if(str_eq(p,"noatime"))*flags|=1024;else if(str_eq(p,"nodiratime"))*flags|=2048;
    else if(str_eq(p,"relatime"))*flags|=2097152;else if(str_eq(p,"strictatime"))*flags|=16777216;else if(str_eq(p,"lazytime"))*flags|=33554432;
    else if(str_eq(p,"suid")||str_eq(p,"dev")||str_eq(p,"exec")||str_eq(p,"async")||str_eq(p,"atime")||str_eq(p,"diratime")){}
    else{
     if(!str_eq(p,"errors=continue")&&!str_eq(p,"errors=remount-ro")&&!str_eq(p,"errors=panic")&&!str_eq(p,"grpid")&&!str_eq(p,"bsdgroups")&&!str_eq(p,"nogrpid")&&!str_eq(p,"sysvgroups")&&!str_eq(p,"user_xattr")&&!str_eq(p,"nouser_xattr")&&!str_eq(p,"acl")&&!str_eq(p,"noacl"))return -181;
     u32 size=slen(p);if(used+size+2>256)return -181;if(used)data[used++]=',';cp((u8*)data+used,(const u8*)p,size);used+=size;data[used]=0;
    }p=after;
   }if(mode!=1)return -181;
  }line=next;
 }return found==1?0:-181;
}
static int set_mount(struct Context*c,u64 flags){
 i64 r=sc(40,0,(i64)"/usr",0,flags|32,c->mount_data[0]?(i64)c->mount_data:0,0);if(r)return -182;
 u64 current;char data[256];int status=mount_state(c,&current,data);
 return status||current!=flags||!str_eq(data,c->mount_data)?-183:0;
}
static int ensure_writable(struct Context*c){
 if(c->writable)return 0;
 int status=set_mount(c,c->mount_flags&~1ull);
 /* A successful remount followed by a failed readback must still be restored. */
 if(status!=-182)c->mount_changed=1;
 if(!status)c->writable=1;return status;
}
static u64 allocation(u64 size,u64 block){
 u64 count=(size+block-1)/block,total=count,ptrs=block/4,left=count>12?count-12:0;
 if(left){total++;u64 take=left<ptrs?left:ptrs;left-=take;}
 if(left){u64 capacity=ptrs*ptrs,take=left<capacity?left:capacity;total+=1+(take+ptrs-1)/ptrs;left-=take;}
 if(left)total+=1+(left+ptrs*ptrs-1)/(ptrs*ptrs)+(left+ptrs-1)/ptrs;
 return total;
}
static int space_budget(struct Context*c){
 u8 stat[120];zero(stat,sizeof(stat));if(sc(43,(i64)"/usr/share/app",(i64)stat,0,0,0,0))return -191;
 u64 block=r64(stat+8),unit=r64(stat+72);if(!unit)unit=block;
 if(r64(stat)!=0xef53||block<512||block>65536||(block&(block-1))||unit!=block)return -192;
 u64 free=r64(stat+24),available=r64(stat+32),inodes=2,entries=2,need=2*allocation(JLEN,block);
 /* Root can allocate ext2 reserved blocks; non-root uses the smaller bavail. */
 if(sc(175,0,0,0,0,0,0)!=0&&available<free)free=available;
 for(u32 i=0;i<COUNT;i++){const u8*e=c->journal+28+16*i;if(r32(e)==r32(e+8)&&r32(e+4)==r32(e+12))continue;
  /* /usr backups retain the existing inode; only their new stages allocate
   * file trees. CP is updated in place and still needs an independent copy. */
  need+=allocation(r32(e+8),block);inodes++;entries+=2;
  if(i==70){need+=allocation(r32(e),block);inodes++;}
 }
 /* Directory entries/indirect blocks plus a 1 MiB reserve, beyond file trees. */
 need+=(180*entries+block-1)/block+16+(1048576+block-1)/block;
 /* Observation only: preserve the exact 2.50 admission formula and decision. */
 w64(c->diag+72,block);w64(c->diag+80,free);w64(c->diag+88,need);
 w64(c->diag+96,r64(stat+48));w64(c->diag+104,inodes);
 return free<need||r64(stat+48)<inodes?-190:0;
}
static int is_cp(const char*p){const char*q="/cp/cpapp-b.bin";return slen(p)==slen(q)&&eq((const u8*)p,(const u8*)q,slen(q));}
static void path_for(u32 index,u32 kind,char*out){
 if(index==70&&kind){const char*p=kind==1?"/usr/share/app/.a7cr-sync2-cp.stage":"/usr/share/app/.a7cr-sync2-cp.back";cp((u8*)out,(const u8*)p,slen(p)+1);return;}
 const char*folder=index==70?"/cp/":"/usr/share/app/";u32 pos=0;while(*folder)out[pos++]=*folder++;
 if(kind)out[pos++]='.';
 const char*name=index<68?a7cr_languages[index]:index==68?"image_00_32_IPSX.uxc":index==69?"image_01_32_IPSX.uxc":"cpapp-b.bin";
 u32 limit=index<68?42:32,k=0;while(k<limit&&name[k])out[pos++]=name[k++];
 if(kind){const char*s=kind==1?".a7s2-stage":".a7s2-back";while(*s)out[pos++]=*s++;}out[pos]=0;
}
static int transfer(i64 fd,u8*data,u32 size,int write){
 u32 at=0,interrupts=0;
 while(at<size){
  i64 n=sc(write?64:63,fd,(i64)(data+at),size-at,0,0,0);
  if(retry_interrupt(n,&interrupts))continue;
  if(n<=0||n>(i64)(size-at))return -103;at+=(u32)n;
 }
 return 0;
}
static int transfer_at(i64 fd,u8*data,u32 size,u32 offset,int write){
 u32 at=0,interrupts=0;
 while(at<size){
  i64 n=sc(write?68:67,fd,(i64)(data+at),size-at,offset+at,0,0);
  if(retry_interrupt(n,&interrupts))continue;
  if(n<=0||n>(i64)(size-at))return -103;at+=(u32)n;
 }
 return 0;
}
static int cp_capability(i64 fd,u64 size,u32*contract){
 *contract=0;
 u8 descriptor[4096];
 if(size>=NATIVE_CAPABILITY_FILE){
  if(size<NATIVE_CAPABILITY_FILE+64||transfer_at(fd,descriptor,64,NATIVE_CAPABILITY_FILE,0))return -88;
  int version=sync_native_capability(descriptor,64);if(version<0)return version;
  if(version){*contract=version;return NATIVE_CP_BYTES;}
 }
 /* A lost descriptor/header must not turn a native CP into LUT-only success.
  * Original legacy CP has an entirely unoccupied prospective pack window. */
 for(u32 at=NATIVE_PACK_FILE;at<NATIVE_PACK_FILE+NATIVE_PACK_BYTES&&at<size;){
  u32 take=NATIVE_PACK_FILE+NATIVE_PACK_BYTES-at;if(take>sizeof(descriptor))take=sizeof(descriptor);if(take>size-at)take=size-at;
  if(transfer_at(fd,descriptor,take,at,0)||!zeros(descriptor,take))return -88;at+=take;
 }
 return LEGACY_CP_BYTES;
}
static int select_cp(struct Context*c){
 i64 fd=open_file("/cp/cpapp-b.bin",0,0);if(fd<0)return -88;struct Metadata m;
 int status=sc(80,fd,(i64)&m,0,0,0,0)||(r32(m.raw+16)&0xf000)!=0x8000?-88:cp_capability(fd,r64(m.raw+48),&c->cp_contract);
 if(close_file(fd))return -88;if(status<0)return status;c->cp_size=status;return 0;
}
static int cp_matches(struct Context*c,i64 fd,u64 size){
 u32 contract;return cp_capability(fd,size,&contract)==NATIVE_CP_BYTES&&contract==c->cp_contract;
}
static int read_file(struct Context*c,const char*path,u8*buf,u32 capacity,struct Metadata*meta){
 i64 fd=open_file(path,0,0);if(fd<0)return (int)fd;
 struct Metadata after;i64 r=sc(80,fd,(i64)meta,0,0,0,0);u64 size=(u64)r32(meta->raw+48)|((u64)r32(meta->raw+52)<<32);
 if(r||(r32(meta->raw+16)&0xf000)!=0x8000||size>capacity){close_file(fd);return -104;}
 int window=is_cp(path);if(window){if(size<CP_WINDOW_FILE+c->cp_size||(c->cp_size==NATIVE_CP_BYTES&&!cp_matches(c,fd,size))||sc(62,fd,CP_WINDOW_FILE,0,0,0,0)!=CP_WINDOW_FILE){close_file(fd);return -161;}size=c->cp_size;}
 int status=transfer(fd,buf,size,0);u8 extra;
 if(!status&&!window&&sc(63,fd,(i64)&extra,1,0,0,0)!=0)status=-105;
 if(!status&&(sc(80,fd,(i64)&after,0,0,0,0)||!eq(meta->raw,after.raw,64)||!eq(meta->raw+88,after.raw+88,32)))status=-106;
 if(close_file(fd)&&!status)status=-107;return status?status:(int)size;
}
static int file_equals(struct Context*c,const char*path,const u8*expected,u32 size){
 i64 fd=open_file(path,0,0);if(fd<0)return -108;int window=is_cp(path);if(window&&sc(62,fd,0x8000,0,0,0,0)!=0x8000){close_file(fd);return -162;}u32 at=0;int status=0;
 while(at<size){u32 take=size-at;if(take>65536)take=65536;int r=transfer(fd,c->scratch,take,0);if(r||!eq(c->scratch,expected+at,take)){status=-109;break;}at+=take;}
 if(!status&&!window&&sc(63,fd,(i64)c->scratch,1,0,0,0)!=0)status=-110;
 if(close_file(fd)&&!status)status=-111;return status;
}
static int create_file(struct Context*c,const char*path,const u8*data,u32 size,const struct Metadata*meta){
 i64 mode=meta?(r32(meta->raw+16)&0777):0600;
 i64 fd=open_file(path,1|64|128,mode);if(fd<0)return (int)fd;
 int status=transfer(fd,(u8*)data,size,1);
 if(!status&&meta&&sc(55,fd,r32(meta->raw+24),r32(meta->raw+28),0,0,0))status=-112;
 if(!status&&sc(52,fd,mode,0,0,0,0))status=-113;
 if(!status&&fsync_file(fd))status=-114;
 if(close_file(fd)&&!status)status=-115;
 if(!status)status=file_equals(c,path,data,size);
 if(status)remove_file(path); /* This call exclusively created this file. */
 return status;
}
static int link_backup(struct Context*c,const char*live,const char*back,u32 size,const struct Metadata*meta){
 /* Both paths are on the verified /usr ext2 mount. Refuse aliases and never
  * fall back to a full copy after budgeting for a hard link. linkat without
  * AT_SYMLINK_FOLLOW cannot dereference a substituted final-component symlink. */
 if(r32(meta->raw+20)!=1)return -195;
 if(sc(37,AT_FDCWD,(i64)live,AT_FDCWD,(i64)back,0,0))return -196;
 struct Metadata m;int status=0;
 for(u32 k=0;k<2;k++){
  i64 fd=open_file(k?live:back,0,0);if(fd<0)return -197;
  if(sc(80,fd,(i64)&m,0,0,0,0)||!eq(m.raw,meta->raw,20)||r32(m.raw+20)!=2||
     !eq(m.raw+24,meta->raw+24,40))status=-197;
  if(!status&&fsync_file(fd))status=-198;
  if(close_file(fd)&&!status)status=-198;if(status)return status;
 }
 /* Validate the linked old bytes before transforming the in-memory buffer. */
 return file_equals(c,back,c->buffer,size);
}
static int entry_changed(const u8*e){return r32(e)!=r32(e+8)||r32(e+4)!=r32(e+12);}
static int transform(struct Context*c,u32 i,u32 n){
#ifdef A7CR_SD260
 if(c->cp_size!=NATIVE_CP_BYTES||c->cp_contract!=2)return -88;
 if(i<70)return i<68?admitted_names(c->buffer,n,MAX_FILE,c->bin):admitted_bank(c->buffer,n,MAX_FILE,c->bin,i-68);
#else
 if(i<70)return i<68?sync_names(c->buffer,n,MAX_FILE,c->bin):sync_bank(c->buffer,n,MAX_FILE,c->bin,i-68);
 if(c->cp_size==LEGACY_CP_BYTES)return sync_cp_window(c->buffer,n,c->bin);
#endif
 /* Read only 3352 hash-pinned source bytes, never the entire executable. */
 const u32 offsets[4]={0xe050c4-0x108000,0xe05304-0x108000,0xe062c4-0x108000,0x1208220-0x108000};
 i64 fd=open_file("/cp/cpapp-b.bin",0,0);if(fd<0)return -89;int status=0;
 for(u32 k=0;k<4&&!status;k++)status=transfer_at(fd,c->scratch+576*k,k<3?576:1624,offsets[k],0);
 if(close_file(fd)&&!status)status=-89;if(status)return status;
#ifdef A7CR_SD260
 return sd260_apply_window(c->buffer,n,c->bin,c->bin_size,c->scratch,1728,c->scratch+1728,1624,c->cp_contract);
#else
 return sync_cp_native_window_contract(c->buffer,n,c->bin,c->bin_size,c->scratch,1728,c->scratch+1728,1624,c->cp_contract);
#endif
}
static int restore_or_commit(struct Context*c,u32 i,const char*source,const char*live){
 if(i!=70)return rename_file(source,live)||app_directory_sync()?-163:0;
 struct Metadata m;int n=read_file(c,source,c->buffer,MAX_FILE,&m);if(n!=(int)c->cp_size||!eq(c->buffer,(const u8*)"A7L6",4)||r32(c->buffer+4)!=0x10006)return -164;
 i64 fd=open_file(live,2,0);if(fd<0)return -165;u8 header[8];int status=0;
 if(sc(80,fd,(i64)&m,0,0,0,0)||r64(m.raw+48)<CP_WINDOW_FILE+c->cp_size||(c->cp_size==NATIVE_CP_BYTES&&!cp_matches(c,fd,r64(m.raw+48)))||transfer_at(fd,header,8,CP_WINDOW_FILE,0)||!eq(header,c->buffer,8))status=-166;
 if(!status&&transfer_at(fd,c->buffer+8,c->cp_size-8,CP_WINDOW_FILE+8,1))status=-167;
 if(!status&&fsync_file(fd))status=-168;if(close_file(fd)&&!status)status=-169;
 if(!status)status=file_equals(c,live,c->buffer,c->cp_size);return status;
}
static int cleanup(struct Context*c){
 for(u32 i=0;i<COUNT;i++)if(entry_changed(c->journal+28+16*i))for(u32 k=1;k<=2;k++){char p[180];path_for(i,k,p);i64 r=remove_file(p);if(r&&r!=-2)return -127;}
 i64 r=remove_file(JOURNAL ".commit");if(r&&r!=-2)return -128;
 if(app_directory_sync()||remove_file(JOURNAL)||app_directory_sync())return -126;return 0;
}
static int sidecars_absent(void){
 for(u32 i=0;i<COUNT;i++)for(u32 k=1;k<=2;k++){char p[180];path_for(i,k,p);i64 fd=open_file(p,0,0);if(fd>=0){close_file(fd);return -142;}if(fd!=-2)return -143;}
 i64 fd=open_file(JOURNAL ".commit",0,0);if(fd>=0){close_file(fd);return -142;}return fd==-2?0:-143;
}
static int uninstalled_prepare(struct Context*c){
 struct Metadata m;int n=read_file(c,PREPARE,c->scratch,JLEN,&m);if(n==-2)return 0;if(n<0||sidecars_absent())return -193;
 u8 head[16]={'A','7','C','S','Y','N','C','2',2,0,0,0,COUNT,0,0,0};if(n>8&&c->scratch[8]==3)head[8]=3;
 if((r32(m.raw+16)&0777)!=0600||r32(m.raw+24)!=(u32)sc(175,0,0,0,0,0,0)||!eq(c->scratch,head,n<16?n:16))return -193;
 if(n>=24&&(!r32(c->scratch+20)||r32(c->scratch+20)>COUNT))return -193;
 for(int i=24;i<n&&i<28;i++)if(c->scratch[i])return -193;
 if(n==JLEN&&sync_crc(c->scratch,JLEN-4)!=r32(c->scratch+JLEN-4))return -193;
 int status=ensure_writable(c);if(status)return status;
 /* No main journal means no target was ever committed by this preparation. */
 return remove_file(PREPARE)||app_directory_sync()?-193:0;
}
static int recover(struct Context*c){
 struct Metadata meta;int n=read_file(c,JOURNAL,c->journal,JLEN,&meta);if(n==-2)return uninstalled_prepare(c);
 if(n!=JLEN||!eq(c->journal,(const u8*)"A7CSYNC2",8)||(r32(c->journal+8)!=2&&r32(c->journal+8)!=3)||r32(c->journal+12)!=COUNT||r32(c->journal+24)>1||sync_crc(c->journal,JLEN-4)!=r32(c->journal+JLEN-4))return -120;
 c->cp_size=LEGACY_CP_BYTES;c->cp_contract=0;
 if(r32(c->journal+8)==3){w32(c->diag+8,3);if(select_cp(c)||c->cp_size!=NATIVE_CP_BYTES)return -120;}
 const u8*ce=c->journal+28+16*70;if(r32(ce)!=c->cp_size||r32(ce+8)!=c->cp_size)return -120;
 struct Metadata prep;int pn=read_file(c,PREPARE,c->scratch,JLEN,&prep);
 if(pn!=-2&&(pn!=JLEN||!eq(c->scratch,c->journal,JLEN)||!eq(meta.raw,prep.raw,16)))return -193;
 int mounted=ensure_writable(c);if(mounted)return mounted;
 if(pn==JLEN&&(remove_file(PREPARE)||app_directory_sync()))return -193;
 /* Last four bytes are checksum; entries start at 28, leaving four at end. */
 for(u32 pass=0;pass<2;pass++)for(u32 i=0;i<COUNT;i++){
  const u8*e=c->journal+28+16*i;u32 oldn=r32(e),oldcrc=r32(e+4),newn=r32(e+8),newcrc=r32(e+12);
  if(oldn>MAX_FILE||newn>MAX_FILE||!oldn||!newn)return -121;
  if(r32(c->journal+24)){
   if(pass)continue;char live[180];path_for(i,0,live);n=read_file(c,live,c->buffer,MAX_FILE,&meta);
   if(n<0||(u32)n!=newn||sync_crc(c->buffer,n)!=newcrc)return -129;continue;
  }
  if(!entry_changed(e))continue;
  char live[180],back[180];path_for(i,0,live);path_for(i,2,back);
  n=read_file(c,live,c->buffer,MAX_FILE,&meta);if(n<0)return -122;u32 crc=sync_crc(c->buffer,n);
  if((u32)n==oldn&&crc==oldcrc)continue;
  if(i!=70&&((u32)n!=newn||crc!=newcrc))return -123;
  n=read_file(c,back,c->buffer,MAX_FILE,&meta);if(n<0||(u32)n!=oldn||sync_crc(c->buffer,n)!=oldcrc)return -124;
  if(pass&&restore_or_commit(c,i,back,live))return -125;
 }
 return cleanup(c);
}
static int get_bin(struct Context*c){
 char path[]="A:/A7CR6.BIN";void*handle=0;int opened=0;
 w32(c->diag+244,r32(c->diag+244)+1);
 for(char drive='A';drive<='Z';drive++){path[0]=drive;handle=0;int r=a7cr_sd_open(path,1,&handle);w32(c->diag+248,(u32)r);if(!r&&handle){opened=1;c->bin_drive_known=1;w32(c->diag+68,drive);break;}}
 if(!opened)return -130;u32 at=0,wanted=64;int status=0;
 while(at<wanted){u64 got=0;u32 take=wanted-at;if(take>8192)take=8192;int r=a7cr_sd_read(handle,c->bin+at,take,&got);
  if(r||!got||got>take){status=-131;break;}at+=got;}
 if(!status){u32 version=r32(c->bin+8);wanted=r32(c->bin+20);
  if(!eq(c->bin,(const u8*)"A7CR6\0\0\0",8)||!((version==6&&wanted==83802)||(version==7&&wanted==136026)||(version==8&&wanted==BIN_SIZE_V8)))status=-10;
 }
 while(!status&&at<wanted){u64 got=0;u32 take=wanted-at;if(take>8192)take=8192;int r=a7cr_sd_read(handle,c->bin+at,take,&got);
  if(r||!got||got>take){status=-131;break;}at+=got;
 }
 if(!status){u64 got=0;int r=a7cr_sd_read(handle,c->scratch,1,&got);if(r||got)status=-132;}
 if(a7cr_sd_close(handle)&&!status)status=-133;c->bin_size=wanted;return status?status:sync_validate(c->bin,wanted);
}
static int run(struct Context*c){
 phase(c,1);int status=mount_state(c,&c->mount_flags,c->mount_data);if(status)return status;c->writable=!(c->mount_flags&1);
 w32(c->diag+20,2);w64(c->diag+112,c->mount_flags);
 phase(c,2);status=recover(c);phase_end(c,status);w32(c->diag+32,(u32)status);if(status)return status;
#ifdef A7CR_SD260
 /* Recovery and a new transaction are independent writable windows.
  * Restore and verify the original mount before the very first SD call.
  * On failure keep mount_changed for the common exit cleanup, but never
  * enter the SDK, even if the final restoration attempt succeeds. */
 if(c->mount_changed){
  phase(c,16);int restored=set_mount(c,c->mount_flags);phase_end(c,restored);
  w32(c->diag+40,(u32)restored);if(restored)return -184;
  c->mount_changed=0;c->writable=!(c->mount_flags&1);
 }
#endif
 phase(c,3);status=get_bin(c);if(status)return status;
 w32(c->diag+20,r32(c->diag+20)|1);w32(c->diag+56,r32(c->bin+8));w32(c->diag+60,c->bin_size);w32(c->diag+64,sync_crc(c->bin,c->bin_size));
 if(r32(c->bin+8)==8)w32(c->diag+8,3);
#ifdef A7CR_SD260
 /* Gate new transactions only. Earlier journal recovery still needs the
  * original snapshot length and historical capability decoders. */
 if(!sd260_package(c->bin))return -90;
#endif
 status=select_cp(c);if(status)return status;if(c->cp_size==NATIVE_CP_BYTES)w32(c->diag+8,3);
 if(r32(c->bin+8)==8&&c->cp_size!=NATIVE_CP_BYTES)return -88;
 if(r32(c->bin+8)==8&&!accepts_contract(c->cp_contract,r32(c->bin+48)))return -90;
 zero(c->journal,JLEN);cp(c->journal,(const u8*)"A7CSYNC2",8);w32(c->journal+8,c->cp_size==NATIVE_CP_BYTES?3:2);w32(c->journal+12,COUNT);w32(c->journal+16,sync_crc(c->bin,c->bin_size));
 c->changed=0;struct Metadata meta;phase(c,4);
 for(u32 i=0;i<COUNT;i++){
  c->target=i;
  char live[180];path_for(i,0,live);int n=read_file(c,live,c->buffer,MAX_FILE,&meta);if(n<0)return -140;
  if(i<70&&r32(meta.raw+20)!=1)return -195;
  u8*e=c->journal+28+16*i;w32(e,n);w32(e+4,sync_crc(c->buffer,n));int newn=transform(c,i,n);if(newn<0)return newn;
  w32(e+8,newn);w32(e+12,sync_crc(c->buffer,newn));
  if(!entry_changed(e)&&file_equals(c,live,c->buffer,newn))return -141; /* CRC collision: stop, never silently skip. */
  if(entry_changed(e))c->changed++;
 }
 if(!c->changed)return 0;w32(c->journal+20,c->changed);w32(c->journal+JLEN-4,sync_crc(c->journal,JLEN-4));
 /* Refuse orphan/conflicting sidecars before starting a transaction. */
 phase(c,5);status=sidecars_absent();if(status)return status;
 phase(c,6);status=space_budget(c);if(status)return status;
 phase(c,7);status=ensure_writable(c);if(status)return status;
 /* Recheck after the mount transition, before journal, backups, or targets. */
 phase(c,8);status=space_budget(c);if(status)return status;
 phase(c,9);status=create_file(c,PREPARE,c->journal,JLEN,0);if(status)return status;
 /* linkat atomically installs the durable inode and refuses an existing name. */
 if(sc(37,AT_FDCWD,(i64)PREPARE,AT_FDCWD,(i64)JOURNAL,0,0)){remove_file(PREPARE);return -194;}
 if(app_directory_sync()||remove_file(PREPARE)||app_directory_sync())return -144;
 phase(c,10);for(u32 i=0;i<COUNT;i++){
  const u8*e=c->journal+28+16*i;if(!entry_changed(e))continue;
  c->target=i;
  char live[180],back[180],stage[180];path_for(i,0,live);path_for(i,1,stage);path_for(i,2,back);
  int n=read_file(c,live,c->buffer,MAX_FILE,&meta);if(n<0||(u32)n!=r32(e)||sync_crc(c->buffer,n)!=r32(e+4)){status=-145;goto rollback;}
  status=i==70?create_file(c,back,c->buffer,n,&meta):link_backup(c,live,back,n,&meta);if(status)goto rollback;
  n=transform(c,i,n);if(n<0||(u32)n!=r32(e+8)||sync_crc(c->buffer,n)!=r32(e+12)){status=-146;goto rollback;}
  status=create_file(c,stage,c->buffer,n,&meta);if(status)goto rollback;
  if(app_directory_sync()){status=-147;goto rollback;}
 }
 phase(c,11);for(u32 i=0;i<COUNT;i++)if(entry_changed(c->journal+28+16*i)){
  c->target=i;
  char live[180],stage[180];path_for(i,0,live);path_for(i,1,stage);
  if(restore_or_commit(c,i,stage,live)){status=-148;goto rollback;}
 }
 phase(c,12);for(u32 i=0;i<COUNT;i++){
  c->target=i;
  const u8*e=c->journal+28+16*i;char live[180];path_for(i,0,live);int n=read_file(c,live,c->buffer,MAX_FILE,&meta);
  if(n<0||(u32)n!=r32(e+8)||sync_crc(c->buffer,n)!=r32(e+12)){status=-149;goto rollback;}
 }
 /* Atomically mark committed BEFORE deleting backups; cleanup is restartable. */
 phase(c,13);w32(c->journal+24,1);w32(c->journal+JLEN-4,sync_crc(c->journal,JLEN-4));
 status=create_file(c,JOURNAL ".commit",c->journal,JLEN,0);if(status)goto rollback;
 if(rename_file(JOURNAL ".commit",JOURNAL)){status=-150;goto rollback;}
 if(app_directory_sync())return -152;
 phase(c,14);return cleanup(c);
rollback:
 {phase_end(c,status);phase(c,15);int restored=recover(c);phase_end(c,restored);w32(c->diag+36,(u32)restored);return restored?restored:status;}
}
static void diagnostic_file(const char*path,u8*data,u32 size){
 /* Logging is best effort and bounded, including repeated EINTR. Never use
  * /usr or CP as a fallback, or create a parent directory for a log. */
 i64 fd=open_file(path,1|64|512|0x800,0600);if(fd<0)return;u32 at=0;
 for(u32 tries=0;at<size&&tries<4;tries++){i64 n=sc(64,fd,(i64)(data+at),size-at,0,0,0);if(n==-4)continue;if(n<=0||n>(i64)(size-at))break;at+=(u32)n;}
 /* /tmp snapshots are observations, not durable transaction evidence. */
 close_file(fd);
}
static void diagnostic_snapshot(u8*d){
 w32(d+200,1);w32(d+252,sync_crc(d,252));diagnostic_file("/tmp/a7cr.sd-diagnostic",d,256);
}
static void diagnostic(int status,u32 changed){
 /* Fixed binary record, no pointer/address or private data output. */
 u8 out[32];zero(out,32);cp(out,(const u8*)"A7CSYN02",8);w32(out+8,2);w32(out+12,(u32)status);w32(out+16,changed);w32(out+20,COUNT);w32(out+28,sync_crc(out,28));
 diagnostic_file("/tmp/a7cr.sync2.result",out,32);
 diagnostic_file("/tmp/jiritsu/a7cr.sync2.result",out,32);
}
static void diagnostic_export(u8*d,int drive_known){
 /* Export only AFTER the transaction and mount restoration attempt. Sony's
  * wrapper returns 1 for a short write; all log errors are nonfatal. This is
  * a bounded final snapshot, never a replacement for the durable journal. */
 diagnostic_snapshot(d); /* Preserve completion even if a Sony log call blocks. */
#ifdef A7CR_SD260
 /* A failed startup/recovery or exhausted BIN search has no known volume.
  * Keep both local records. Do not probe the SDK again or truncate an
  * unrelated A: log just to report that no BIN drive was opened. */
 if(!drive_known){diagnostic_file("/tmp/jiritsu/a7cr.sd-diagnostic",d,256);return;}
#else
 if(!drive_known&&r32(d+140)==UNREACHED){
  /* A failure before BIN validation may still be diagnosable on its SD.
   * Probe ONLY the fixed BIN name read-only; no reads, execution, or arbitrary
   * writable-volume search. This is not a transaction/get_bin attempt. */
  char bin[]="A:/A7CR6.BIN";
  for(char drive='A';drive<='Z';drive++){void*h=0;bin[0]=drive;if(!a7cr_sd_open(bin,1,&h)&&h){a7cr_sd_close(h);w32(d+68,drive);drive_known=1;break;}}
 }
 /* Earlier workers use the published fixed A: fallback when no BIN drive
  * is known. It is never evidence that A: contains the BIN. */
#endif
 {
  char path[]="A:/A7CRSYN.LOG";path[0]=(char)r32(d+68);void*handle=0;
  int opened=a7cr_sd_open(path,14,&handle);if(!opened&&!handle)opened=-201;w32(d+204,(u32)opened);
  diagnostic_snapshot(d);
  if(!opened){w32(d+200,0);w32(d+252,sync_crc(d,252));int written=a7cr_sd_write(handle,d,256);w32(d+208,(u32)written);diagnostic_snapshot(d);w32(d+212,(u32)a7cr_sd_close(handle));}
 }
 diagnostic_snapshot(d);diagnostic_file("/tmp/jiritsu/a7cr.sd-diagnostic",d,256);
}
static int wait_for_sd(u8*d){
 /* Never retain a temporary writable remount during relative nanosleep:
  * preserve the original ro/rw state. The 30,000 ms field is a requested
  * budget, not elapsed time. Bound EINTR to four syscall attempts. */
 i64 req[2]={1,0},rem[2];w32(d+220,r32(d+220)+1);w32(d+224,r32(d+220)*1000);
 w32(d+236,2);w32(d+228,RUNNING);diagnostic_snapshot(d);
 for(u32 i=0;i<4;i++){
  rem[0]=-1;rem[1]=-1;i64 r=sc(101,(i64)req,(i64)rem,0,0,0,0);w32(d+228,(u32)r);
  if(!r)return 0;
  if(r!=-4)return -202;
  w32(d+232,r32(d+232)+1);diagnostic_snapshot(d);
  if(rem[0]<0||rem[1]<0||rem[1]>=1000000000||rem[0]>req[0]||(rem[0]==req[0]&&rem[1]>req[1]))return -202;
  req[0]=rem[0];req[1]=rem[1];
 }
 return -202;
}
__attribute__((section(".entry"))) void *a7cr_sync_entry(void*unused){
 (void)unused;u8 out[256];diag_init(out);w32(out+128,RUNNING);diagnostic_snapshot(out);
 usize size=MAX_FILE+sizeof(struct Context);i64 mem=sc(222,0,size,3,0x22,-1,0);
 if(mem<0&&mem>=-4095){w32(out+20,4);w32(out+24,(u32)-160);w32(out+28,(u32)-160);w32(out+44,0);w32(out+128,(u32)-160);w32(out+196,0);w32(out+236,3);w32(out+240,(u32)-160);diagnostic(-160,0);diagnostic_export(out,0);return 0;}
 struct Context*c=(struct Context*)mem;c->buffer=(u8*)mem+sizeof(struct Context);c->diag=out;int status;
 for(;;){
  /* Each attempt re-inspects the mount and runs journal recovery first. Never
   * reuse writable/recovery/target state from the previous completed attempt. */
  u8 lifecycle[36];cp(lifecycle,out+216,36);diag_init(out);cp(out+216,lifecycle,36);
  w32(out+216,r32(out+216)+1);w32(out+236,1);w32(out+240,RUNNING);
  c->changed=0;c->bin_size=0;c->phase=0;c->target=0xffffffff;c->cp_size=LEGACY_CP_BYTES;c->cp_contract=0;c->mount_changed=0;c->writable=0;c->bin_drive_known=0;
  status=run(c);phase_end(c,status);if(r32(out+28)==UNREACHED)w32(out+28,(u32)status);
#ifdef A7CR_SD260
  /* A failed pre-SD restore already owns the first-failure stage.
   * Keep that error intact through cleanup, including in snapshots.
   * Record the retry outcome separately, without clearing status -184. */
  if(c->mount_changed && c->phase==16){
   int retry=set_mount(c,c->mount_flags);w32(out+40,(u32)retry);
   if(!retry)w64(out+120,c->mount_flags);
  }else
#endif
  if(c->mount_changed){phase(c,16);int restored=set_mount(c,c->mount_flags);phase_end(c,restored);w32(out+40,(u32)restored);if(restored)status=-184;else w64(out+120,c->mount_flags);}
  else if(r32(out+20)&2)w64(out+120,c->mount_flags);
  w32(out+240,(u32)status);w32(out+24,(u32)status);w32(out+52,c->changed);
  if(status!=-130||r32(out+216)>=MAX_ATTEMPTS)break;
  status=wait_for_sd(out);if(status)break;
 }
 w32(out+196,0);w32(out+20,r32(out+20)|4);w32(out+236,3);w32(out+24,(u32)status);
#ifdef A7CR_SD260
 /* Optional diagnostic I/O must not retain the transaction mapping. */
 /* Never enter the optional SD logger after a failed restore. */
 u32 changed=c->changed;int drive_known=c->bin_drive_known && status!=-184;
 sc(215,mem,size,0,0,0,0);
 diagnostic(status,changed);diagnostic_export(out,drive_known);
#else
 diagnostic(status,c->changed);diagnostic_export(out,c->bin_drive_known);sc(215,mem,size,0,0,0,0);
#endif
 return 0;
}

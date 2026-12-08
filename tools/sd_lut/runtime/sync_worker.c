/* Offline-built AArch64 worker for the existing once-per-boot AP thread.
 * Stages all changed files before replacing any live file. The durable journal
 * allows an interrupted transaction to roll back on the next cold boot.
 * It does not mount/remount filesystems or retry device operations.
 */
#include "sync_core.c"
extern __attribute__((visibility("hidden"))) const char a7cr_languages[68][42];
extern int a7cr_sd_open(const char*,u32,void**);
extern int a7cr_sd_read(void*,void*,u64,u64*);
extern int a7cr_sd_close(void*);
#define COUNT 71
#define JLEN (32+COUNT*16)
#define AT_FDCWD -100
#define NOFOLLOW 0x20000
#define JOURNAL "/usr/share/app/.a7cr-sync2.journal"
struct Metadata {u8 raw[128];};
struct Context {u8 bin[BIN_SIZE];u8 scratch[65536];u8 journal[JLEN];u8 *buffer;u32 changed;};
static i64 sc(i64 nr,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f){
 register i64 x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c,x3 __asm__("x3")=d,x4 __asm__("x4")=e,x5 __asm__("x5")=f,x8 __asm__("x8")=nr;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8):"memory","cc");return x0;
}
static i64 open_file(const char*p,i64 flags,i64 mode){return sc(56,AT_FDCWD,(i64)p,flags|NOFOLLOW,mode,0,0);}
static i64 close_file(i64 fd){return sc(57,fd,0,0,0,0,0);}
static i64 fsync_file(i64 fd){return sc(82,fd,0,0,0,0,0);}
static i64 remove_file(const char*p){return sc(35,AT_FDCWD,(i64)p,0,0,0,0);}
static i64 rename_file(const char*a,const char*b){return sc(38,AT_FDCWD,(i64)a,AT_FDCWD,(i64)b,0,0);}
static int directory_sync(int which){const char*p=which==70?"/cp":"/usr/share/app";i64 fd=open_file(p,0x10000,0);if(fd<0)return -101;i64 r=fsync_file(fd),c=close_file(fd);return r||c?-102:0;}
static int is_cp(const char*p){const char*q="/cp/cpapp-b.bin";return slen(p)==slen(q)&&eq((const u8*)p,(const u8*)q,slen(q));}
static void path_for(u32 index,u32 kind,char*out){
 if(index==70&&kind){const char*p=kind==1?"/usr/share/app/.a7cr-sync2-cp.stage":"/usr/share/app/.a7cr-sync2-cp.back";cp((u8*)out,(const u8*)p,slen(p)+1);return;}
 const char*folder=index==70?"/cp/":"/usr/share/app/";u32 pos=0;while(*folder)out[pos++]=*folder++;
 if(kind)out[pos++]='.';
 const char*name=index<68?a7cr_languages[index]:index==68?"image_00_32_IPSX.uxc":index==69?"image_01_32_IPSX.uxc":"cpapp-b.bin";
 u32 limit=index<68?42:32,k=0;while(k<limit&&name[k])out[pos++]=name[k++];
 if(kind){const char*s=kind==1?".a7s2-stage":".a7s2-back";while(*s)out[pos++]=*s++;}out[pos]=0;
}
static int transfer(i64 fd,u8*data,u32 size,int write){u32 at=0;while(at<size){i64 n=sc(write?64:63,fd,(i64)(data+at),size-at,0,0,0);if(n==-4)continue;if(n<=0||n>(i64)(size-at))return -103;at+=(u32)n;}return 0;}
static int read_file(const char*path,u8*buf,u32 capacity,struct Metadata*meta){
 i64 fd=open_file(path,0,0);if(fd<0)return (int)fd;
 struct Metadata after;i64 r=sc(80,fd,(i64)meta,0,0,0,0);u64 size=(u64)r32(meta->raw+48)|((u64)r32(meta->raw+52)<<32);
 if(r||(r32(meta->raw+16)&0xf000)!=0x8000||size>capacity){close_file(fd);return -104;}
 int window=is_cp(path);if(window){if(size<0x8000+7322||sc(62,fd,0x8000,0,0,0,0)!=0x8000){close_file(fd);return -161;}size=7322;}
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
static int entry_changed(const u8*e){return r32(e)!=r32(e+8)||r32(e+4)!=r32(e+12);}
static int transform(struct Context*c,u32 i,u32 n){
 return i<68?sync_names(c->buffer,n,MAX_FILE,c->bin):i<70?sync_bank(c->buffer,n,MAX_FILE,c->bin,i-68):sync_cp_window(c->buffer,n,c->bin);
}
static int restore_or_commit(struct Context*c,u32 i,const char*source,const char*live){
 if(i!=70)return rename_file(source,live)||directory_sync(i)?-163:0;
 struct Metadata m;int n=read_file(source,c->buffer,MAX_FILE,&m);if(n!=7322||!eq(c->buffer,(const u8*)"A7L6",4)||r32(c->buffer+4)!=0x10006)return -164;
 i64 fd=open_file(live,2,0);if(fd<0)return -165;u8 header[8];int status=0;
 if(sc(67,fd,(i64)header,8,0x8000,0,0)!=8||!eq(header,c->buffer,8))status=-166;
 u32 at=8;while(!status&&at<7322){i64 r=sc(68,fd,(i64)(c->buffer+at),7322-at,0x8000+at,0,0);if(r==-4)continue;if(r<=0||r>(i64)(7322-at)){status=-167;break;}at+=r;}
 if(!status&&fsync_file(fd))status=-168;if(close_file(fd)&&!status)status=-169;
 if(!status)status=file_equals(c,live,c->buffer,7322);return status;
}
static int cleanup(struct Context*c){
 for(u32 i=0;i<COUNT;i++)if(entry_changed(c->journal+28+16*i))for(u32 k=1;k<=2;k++){char p[180];path_for(i,k,p);i64 r=remove_file(p);if(r&&r!=-2)return -127;}
 i64 r=remove_file(JOURNAL ".commit");if(r&&r!=-2)return -128;
 if(directory_sync(0)||remove_file(JOURNAL)||directory_sync(0))return -126;return 0;
}
static int recover(struct Context*c){
 struct Metadata meta;int n=read_file(JOURNAL,c->journal,JLEN,&meta);if(n==-2)return 0;
 if(n!=JLEN||!eq(c->journal,(const u8*)"A7CSYNC2",8)||r32(c->journal+8)!=2||r32(c->journal+12)!=COUNT||r32(c->journal+24)>1||sync_crc(c->journal,JLEN-4)!=r32(c->journal+JLEN-4))return -120;
 /* Last four bytes are checksum; entries start at 28, leaving four at end. */
 for(u32 pass=0;pass<2;pass++)for(u32 i=0;i<COUNT;i++){
  const u8*e=c->journal+28+16*i;u32 oldn=r32(e),oldcrc=r32(e+4),newn=r32(e+8),newcrc=r32(e+12);
  if(oldn>MAX_FILE||newn>MAX_FILE||!oldn||!newn)return -121;
  if(r32(c->journal+24)){
   if(pass)continue;char live[180];path_for(i,0,live);n=read_file(live,c->buffer,MAX_FILE,&meta);
   if(n<0||(u32)n!=newn||sync_crc(c->buffer,n)!=newcrc)return -129;continue;
  }
  if(!entry_changed(e))continue;
  char live[180],back[180];path_for(i,0,live);path_for(i,2,back);
  n=read_file(live,c->buffer,MAX_FILE,&meta);if(n<0)return -122;u32 crc=sync_crc(c->buffer,n);
  if((u32)n==oldn&&crc==oldcrc)continue;
  if(i!=70&&((u32)n!=newn||crc!=newcrc))return -123;
  n=read_file(back,c->buffer,MAX_FILE,&meta);if(n<0||(u32)n!=oldn||sync_crc(c->buffer,n)!=oldcrc)return -124;
  if(pass&&restore_or_commit(c,i,back,live))return -125;
 }
 return cleanup(c);
}
static int get_bin(struct Context*c){
 char path[]="A:/A7CR6.BIN";void*handle=0;int opened=0;
 for(char drive='A';drive<='Z';drive++){path[0]=drive;handle=0;if(!a7cr_sd_open(path,1,&handle)&&handle){opened=1;break;}}
 if(!opened)return -130;u32 at=0;int status=0;
 while(at<BIN_SIZE){u64 got=0;u32 take=BIN_SIZE-at;if(take>8192)take=8192;int r=a7cr_sd_read(handle,c->bin+at,take,&got);
  if(r||!got||got>take){status=-131;break;}at+=got;}
 if(!status){u64 got=0;int r=a7cr_sd_read(handle,c->scratch,1,&got);if(r||got)status=-132;}
 if(a7cr_sd_close(handle)&&!status)status=-133;return status?status:sync_validate(c->bin,BIN_SIZE);
}
static int run(struct Context*c){
 int status=recover(c);if(status)return status;status=get_bin(c);if(status)return status;
 zero(c->journal,JLEN);cp(c->journal,(const u8*)"A7CSYNC2",8);w32(c->journal+8,2);w32(c->journal+12,COUNT);w32(c->journal+16,sync_crc(c->bin,BIN_SIZE));
 c->changed=0;struct Metadata meta;
 for(u32 i=0;i<COUNT;i++){
  char live[180];path_for(i,0,live);int n=read_file(live,c->buffer,MAX_FILE,&meta);if(n<0)return -140;
  u8*e=c->journal+28+16*i;w32(e,n);w32(e+4,sync_crc(c->buffer,n));int newn=transform(c,i,n);if(newn<0)return newn;
  w32(e+8,newn);w32(e+12,sync_crc(c->buffer,newn));
  if(!entry_changed(e)&&file_equals(c,live,c->buffer,newn))return -141; /* CRC collision: stop, never silently skip. */
  if(entry_changed(e))c->changed++;
 }
 if(!c->changed)return 0;w32(c->journal+20,c->changed);w32(c->journal+JLEN-4,sync_crc(c->journal,JLEN-4));
 /* Refuse orphan/conflicting sidecars before starting a transaction. */
 for(u32 i=0;i<COUNT;i++)if(entry_changed(c->journal+28+16*i))for(u32 k=1;k<=2;k++){
  char p[180];path_for(i,k,p);i64 fd=open_file(p,0,0);if(fd>=0){close_file(fd);return -142;}if(fd!=-2)return -143;
 }
 status=create_file(c,JOURNAL,c->journal,JLEN,0);if(status)return status;if(directory_sync(0))return -144;
 for(u32 i=0;i<COUNT;i++){
  const u8*e=c->journal+28+16*i;if(!entry_changed(e))continue;
  char live[180],back[180],stage[180];path_for(i,0,live);path_for(i,1,stage);path_for(i,2,back);
  int n=read_file(live,c->buffer,MAX_FILE,&meta);if(n<0||(u32)n!=r32(e)||sync_crc(c->buffer,n)!=r32(e+4)){status=-145;goto rollback;}
  status=create_file(c,back,c->buffer,n,&meta);if(status)goto rollback;
  n=transform(c,i,n);if(n<0||(u32)n!=r32(e+8)||sync_crc(c->buffer,n)!=r32(e+12)){status=-146;goto rollback;}
  status=create_file(c,stage,c->buffer,n,&meta);if(status)goto rollback;
  if(directory_sync(0)||directory_sync(i)){status=-147;goto rollback;}
 }
 for(u32 i=0;i<COUNT;i++)if(entry_changed(c->journal+28+16*i)){
  char live[180],stage[180];path_for(i,0,live);path_for(i,1,stage);
  if(restore_or_commit(c,i,stage,live)){status=-148;goto rollback;}
 }
 for(u32 i=0;i<COUNT;i++){
  const u8*e=c->journal+28+16*i;char live[180];path_for(i,0,live);int n=read_file(live,c->buffer,MAX_FILE,&meta);
  if(n<0||(u32)n!=r32(e+8)||sync_crc(c->buffer,n)!=r32(e+12)){status=-149;goto rollback;}
 }
 /* Atomically mark committed BEFORE deleting backups; cleanup is restartable. */
 w32(c->journal+24,1);w32(c->journal+JLEN-4,sync_crc(c->journal,JLEN-4));
 status=create_file(c,JOURNAL ".commit",c->journal,JLEN,0);if(status)goto rollback;
 if(rename_file(JOURNAL ".commit",JOURNAL)){status=-150;goto rollback;}
 if(directory_sync(0))return -152;
 return cleanup(c);
rollback:
 {int restored=recover(c);return restored?restored:status;}
}
static void diagnostic(int status,u32 changed){
 /* Fixed binary record, no pointer/address or private data output. */
 u8 out[32];zero(out,32);cp(out,(const u8*)"A7CSYN02",8);w32(out+8,2);w32(out+12,(u32)status);w32(out+16,changed);w32(out+20,COUNT);w32(out+28,sync_crc(out,28));
 const char*path="/tmp/jiritsu/a7cr.sync2.result";i64 fd=open_file(path,1|64|512,0600);if(fd>=0){transfer(fd,out,32,1);fsync_file(fd);close_file(fd);}
}
__attribute__((section(".entry"))) void *a7cr_sync_entry(void*unused){
 (void)unused;usize size=MAX_FILE+sizeof(struct Context);i64 mem=sc(222,0,size,3,0x22,-1,0);if(mem<0&&mem>=-4095){diagnostic(-160,0);return 0;}
 struct Context*c=(struct Context*)mem;c->buffer=(u8*)mem+sizeof(struct Context);c->changed=0;
 int status=run(c);diagnostic(status,c->changed);sc(215,mem,size,0,0,0,0);return 0;
}

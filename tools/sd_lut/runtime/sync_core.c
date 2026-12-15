/* A7CR SD synchronization core. Pure bounded memory transformations.
 * All images originate from A7CR6.BIN; no font or OCR dependency.
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef long long i64;
typedef unsigned long usize;
#define BIN_SIZE 83802u /* legacy v6; keep existing fixture ABI */
#define BIN_SIZE_V7 136026u
#define BIN_SIZE_V8 191452u
#define BIN_SIZE_V9 190684u
#if defined(A7CR_SD260) || defined(A7CR_SD270)
#define A7CR_SD_STRICT 1
#endif
#ifdef A7CR_SD270
#define MAX_BIN_SIZE BIN_SIZE_V9
#else
#define MAX_BIN_SIZE BIN_SIZE_V8
#endif
#define ICON_OFF_V7 8438u
#define SMALL_ICON_SIZE 4324u
#define ICON_SIZE 6308u
#define NAME_OFF 0x1cc2u
#define CODE_OFF 0x1d82u
#define ICON_OFF 0x1fa6u
#define MAX_FILE (32u*1024u*1024u)
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
static u16 r16(const u8*p){return p[0]|((u16)p[1]<<8);}
static u32 r32(const u8*p){return r16(p)|((u32)r16(p+2)<<16);}
static void w16(u8*p,u16 n){p[0]=n;p[1]=n>>8;}
static void w32(u8*p,u32 n){w16(p,n);w16(p+2,n>>16);}
static void cp(u8*d,const u8*s,usize n){for(usize i=0;i<n;i++)d[i]=s[i];}
static void zero(u8*d,usize n){for(usize i=0;i<n;i++)d[i]=0;}
/* Shared comparisons keep the complete transaction inside the existing cave. */
static __attribute__((noinline)) int eq(const u8*a,const u8*b,usize n){for(usize i=0;i<n;i++)if(a[i]!=b[i])return 0;return 1;}
static usize slen(const char*s){usize n=0;while(s[n])n++;return n;}
API u32 sync_crc(const u8*p,usize n){u32 c=~0u;for(usize i=0;i<n;i++){c^=p[i];for(int k=0;k<8;k++)c=(c>>1)^(0xedb88320u&-(c&1));}return ~c;}
static u32 fnv(const u8*p,usize n){u32 h=0x811c9dc5;for(usize i=0;i<n;i++)h=(h^p[i])*0x01000193;return h;}
API int sync_decode(const u8*in,u32 n,u8*out,u32 wanted){
 u32 at=0,total=0;while(total<wanted){u32 count=wanted-total;if(count>4096)count=4096;u32 done=0;int ended=0;
  if(at>=n||in[at++]!=0xf0)return -1;
  while(!ended){if(at>=n)return -2;u8 flags=in[at++];for(u32 bit=0;bit<8;bit++){
   if(flags&(1u<<bit)){if(n-at<2)return -3;u32 a=in[at++],b=in[at++];if(!a&&!b){ended=1;break;}
    u32 distance=((a&15)<<8)|b,k=a>>4,len=k<14?k+3:(k==14?32:64);
    if(!distance||distance>done||len>count-done)return -4;
    for(u32 j=0;j<len;j++){out[total+done]=out[total+done-distance];done++;}
   }else{if(at>=n||done>=count)return -5;out[total+done++]=in[at++];}
  }}if(done!=count)return -6;total+=count;
 }return at==n?0:-7;
}
static u32 literal(const u8*raw,u32 n,u8*out){u32 at=0;for(u32 start=0;start<n;start+=4096){u32 count=n-start;if(count>4096)count=4096;out[at++]=0xf0;u32 pos=0;
 while(count-pos>=8){out[at++]=0;cp(out+at,raw+start+pos,8);at+=8;pos+=8;}
 u32 tail=count-pos;out[at++]=1u<<tail;cp(out+at,raw+start+pos,tail);at+=tail;out[at++]=0;out[at++]=0;
 }return at;}
static u32 image_id(u32 slot,u32 view){
 return view==0?0x20006c5+slot:view==1?0x20008ef+13*slot:view==2?0x200181a+13*slot:0x20033a3+slot;
}
static const u8* bin_legacy(const u8*b){return r32(b+8)==8?b+128:b;}
static const u8* bin_table(const u8*b,u32 slot){
#ifdef A7CR_SD270
 return b+55808+1215*slot;
#else
 return bin_legacy(b)+64+1215*slot;
#endif
}
static const u8* bin_name(const u8*b,u32 slot){
#ifdef A7CR_SD270
 return b+128+64*slot+8;
#else
 return bin_legacy(b)+NAME_OFF+32*slot;
#endif
}
/* b must have passed sync_validate before resource transformations. */
static const u8* bin_icon(const u8*b,u32 slot,u32 view){
#ifdef A7CR_SD270
 u32 offset=view==0?0:view==1?6308:view==2?12616:16940;return b+63100+slot*21264+offset;
#else
 if(r32(b+8)==7){u32 offset=view==0?0:view==1?6308:view==2?12616:16940;return b+ICON_OFF_V7+slot*21264+offset;}
 return b+ICON_OFF+(2*slot+((view==1||view==2)?1:0))*ICON_SIZE;
#endif
}
static int sync_validate_legacy(const u8*b,u32 n){
 if((n!=BIN_SIZE&&n!=BIN_SIZE_V7)||!eq(b,(const u8*)"A7CR6\0\0\0",8))return -10;
 u32 version=r32(b+8),per=version==6?2:4,count=6*per;
 if((version!=6&&version!=7)||(version==6?n!=BIN_SIZE:n!=BIN_SIZE_V7)||r32(b+12)!=6||r32(b+16)!=1215||r32(b+20)!=n)return -10;
 if(sync_crc(b,24)!=r32(b+24))return -11;for(u32 i=28;i<64;i++)if(b[i])return -12;
 for(u32 i=64;i<64+7290;i++)if((b[i]&0xc0)!=0&&(b[i]&0xc0)!=0xc0)return -13;
 if(!eq(b+0x1cba,(const u8*)"A7NM",4)||r32(b+0x1cbe)!=2||sync_crc(b+0x1cba,392)!=r32(b+0x1e42))return -14;
 for(u32 i=0;i<12;i++){const u8*s=b+NAME_OFF+32*i;u32 len=0;while(len<32&&s[len]){u8 c=s[len];if(i<6?(c<32||c>126):!((c>='A'&&c<='Z')||(c>='0'&&c<='9')))return -15;len++;}
  if(i<6?(!len||len>31):(len<2||len>4))return -16;for(u32 k=len;k<32;k++)if(s[k])return -17;
 }
 if(!eq(b+0x1e46,(const u8*)"A7IC",4)||r32(b+0x1e4a)!=(version==6?2u:3u)||r32(b+0x1e4e)!=count||r32(b+0x1e52)!=ICON_SIZE||sync_crc(b+0x1e46,n-4-0x1e46)!=r32(b+n-4))return -18;
 u32 at=0x1e56+28*count;u8 raw[5600];
 for(u32 i=0;i<count;i++){const u8*r=b+0x1e56+28*i;u32 slot=i/per,view=i%per,size=view<2?ICON_SIZE:SMALL_ICON_SIZE;
  u32 variant=view==0?0:view==1?3:view==2?2:1;
  if(r32(r)!=image_id(slot,view)||r32(r+4)!=size||r32(r+12)!=(view==3?1u:0u)||r32(r+16)!=variant||!eq(r+20,b+CODE_OFF+32*slot,8))return -19;
  if(at>n-4||size>n-4-at)return -20;
  if(sync_crc(b+at,size)!=r32(r+8)||sync_decode(b+at,size,raw,view<2?5600:3840))return -20;
  at+=size;
 }return at==n-4?0:-20;
}
API int sync_compact(const u8*normal,u8*out){
 /* Preserve the complete authored 70x35 picture, including arbitrary artwork.
  * Deterministic nearest-neighbor 70x35 -> 58x30; 64-pixel destination stride. */
 zero(out,3840);for(u32 y=0;y<30;y++)for(u32 x=0;x<58;x++){u32 src=((y*35/30)*80+x*70/58)*2;u32 dst=(y*64+x)*2;out[dst]=normal[src];out[dst+1]=normal[src+1];}return 0;
}
static int bank_header(const u8*p,u32 n,u32 group,u32*count,u32*base){
 if(n<16||(n&3)||!eq(p,(const u8*)"uxd\7\0\0\0\0",8)||r16(p+8)!=8||r16(p+10)!=group)return -30;
 u32 d=r32(p+12),c=d&8191;if(!c||d!=(c|(((c+1)&~1u)<<12))||16+2*c>n)return -31;
 *count=c;*base=16+((d>>11)&0x7ffc);return 0;
}
static int record(const u8*p,u32 n,u32 group,u32 base,u32 index,u32*at,u32*field,u32*start,u32*len){
 u32 pointer=r16(p+16+index*2);if(pointer==65535)return 1;u32 a=base+pointer*4;
 if(a>n||n-a<20||r32(p+a)!=0x1a000000+group*8192+index)return -32;
 u32 f=(r32(p+a+4)&0x8000000)?32:12;if(n-a<f+8)return -33;
 u32 l=r32(p+a+f),off=r32(p+a+f+4);if(off>n-a-4)return -34;u32 s=a+4+off;
 if(s<a+f+8||l>n-s)return -35;*at=a;*field=f;*start=s;*len=l;return 0;
}
#ifdef A7CR_SD_STRICT
/* These historical entry points have no package length or CP contract.
 * Retain their ABI for existing host tools, but never authorize a partial
 * resource update through them. Only the worker calls the private helpers
 * after complete package validation and CP admission. */
API int sync_bank(u8*p,u32 n,u32 cap,const u8*b,u32 group){return -90;}
API int sync_names(u8*p,u32 n,u32 cap,const u8*b){return -90;}
API int sync_cp_window(u8*p,u32 n,const u8*b){return -90;}
API int sync_cp(u8*p,u32 n,const u8*b){return -90;}
static int admitted_bank(u8*p,u32 n,u32 cap,const u8*b,u32 group){
#else
API int sync_bank(u8*p,u32 n,u32 cap,const u8*b,u32 group){
#endif
 b=bin_legacy(b);
 if(group>1||n>cap||n>MAX_FILE)return -36;u32 count,base;if(bank_header(p,n,group,&count,&base))return -37;
 u32 ids[18],ats[18],starts[18],sizes[18],wanted=group?6:18;
 for(u32 k=0;k<wanted;k++){u32 slot=group?k:k/3;u32 view=group?3:k%3;
  ids[k]=view==0?0x6c5+slot:view==1?0x8ef+13*slot:view==2?0x181a+13*slot:0x13a3+slot;
  if(ids[k]>=count)return -38;u32 f,a,s,l;int r=record(p,n,group,base,ids[k],&a,&f,&s,&l);
  u32 width=view<2?70:58,height=view<2?35:30;
  if(r||f!=12||r32(p+a+4)!=0xc0000000||r16(p+a+8)!=width||r16(p+a+10)!=height)return -39;
  ats[k]=a;starts[k]=s;sizes[k]=l;
 }
 /* Verify the full index and prevent overwriting shared/aliased metadata. */
 for(u32 i=0;i<count;i++){u32 a,f,s,l;int r=record(p,n,group,base,i,&a,&f,&s,&l);if(r<0)return r;if(r)continue;
  for(u32 k=0;k<wanted;k++)if(i!=ids[k]&&a==ats[k])return -40;
 }
 u32 original=n;
 if(n>=16&&eq(p+n-16,(const u8*)"A7CBANK2",8)){
  original=r32(p+n-8);if(original<base||original>n-16||r32(p+n-4)!=group)return -41;
  u32 pos=(original+3)&~3u;for(u32 k=0;k<wanted;k++){u32 len=(!group&&k%3<2)?6308:4324;if(starts[k]!=pos||sizes[k]!=len)return -42;pos+=len;}
  if(pos+16!=n)return -43;
  /* No unrelated record may point into our reusable tail. */
  for(u32 i=0;i<count;i++){u32 a,f,s,l;int r=record(p,n,group,base,i,&a,&f,&s,&l);if(r)continue;int own=0;for(u32 k=0;k<wanted;k++)own|=(i==ids[k]);if(!own&&(s>original||l>original-s))return -44;}
 }
 u32 out=(original+3)&~3u,need=group?6*4324:12*6308+6*4324;
 if(out>cap||need+16>cap-out)return -45;
 u8 raw[5600],small[3840];
 for(u32 k=0;k<wanted;k++){u32 slot=group?k:k/3,view=group?3:k%3;
  const u8*payload=bin_icon(b,slot,view);u32 len;
  if(view<2||r32(b+8)==7||r32(b+8)==9){len=view<2?ICON_SIZE:SMALL_ICON_SIZE;cp(p+out,payload,len);}
  else{if(sync_decode(payload,ICON_SIZE,raw,5600))return -46;sync_compact(raw,small);len=literal(small,3840,p+out);if(len!=SMALL_ICON_SIZE)return -47;}
  w32(p+ats[k]+12,len);w32(p+ats[k]+16,out-ats[k]-4);out+=len;
 }
 cp(p+out,(const u8*)"A7CBANK2",8);w32(p+out+8,original);w32(p+out+12,group);return out+16;
}
#ifdef A7CR_SD_STRICT
static int admitted_names(u8*p,u32 n,u32 cap,const u8*b){
#else
API int sync_names(u8*p,u32 n,u32 cap,const u8*b){
#endif
 b=bin_legacy(b);
 if(n<16||(n&3)||n>cap||!eq(p,(const u8*)"uxc\7\0\0\0\0",8)||r16(p+8)!=8||r16(p+10)!=5)return -50;
 u32 count=r32(p+12)&8191;if(count!=2866||r32(p+12)!=(count|(count<<12)))return -51;u32 base=(16+count*2+3)&~3u;
 if(base>n)return -51;
 u32 original=n;
 if(n>=16&&eq(p+n-16,(const u8*)"A7CNAME2",8)){original=r32(p+n-8);if(r32(p+n-4)!=6||original<base||original+216+16!=n)return -52;
  for(u32 k=0;k<6;k++)if(base+4*r16(p+16+2*(2860+k))!=original+36*k)return -53;
 }
 if(original>cap||232>cap-original||(original-base)/4+54>=65535)return -54;
 /* Validate every active record; avoid tail aliases from unrelated indices. */
 for(u32 i=0;i<count;i++){u32 ptr=r16(p+16+2*i);if(ptr==65535)continue;u32 at=base+ptr*4;
  if(at>n||n-at<5||r32(p+at)!=0x1e00a000+i)return -55;
  u32 end=at+4;while(end<n&&p[end])end++;if(end==n)return -56;
  if(i<2860&&end>=original)return -57;
 }
 for(u32 k=0;k<6;k++){u32 at=original+36*k;w32(p+at,0x1e00ab2c+k);cp(p+at+4,bin_name(b,k),32);w16(p+16+2*(2860+k),(at-base)/4);}
 cp(p+original+216,(const u8*)"A7CNAME2",8);w32(p+original+224,original);w32(p+original+228,6);return original+232;
}
#ifdef A7CR_SD_STRICT
static int admitted_luts(u8*p,u32 n,const u8*b){
#else
API int sync_cp_window(u8*p,u32 n,const u8*b){
#endif
 /* This legacy-only API must never silently discard native recipe stages. */
 if(r32(b+8)==8)return -61;
 if(n!=7322||!eq(p,(const u8*)"A7L6",4)||r32(p+4)!=0x10006)return -60;
 for(u32 k=0;k<6;k++){w32(p+8+4*k,fnv(bin_table(b,k),1215));cp(p+32+1215*k,bin_table(b,k),1215);}return n;
}
#ifndef A7CR_SD_STRICT
API int sync_cp(u8*p,u32 n,const u8*b){
 if(n<0x8020+7290)return -60;int r=sync_cp_window(p+0x8000,7322,b);return r<0?r:(int)n;
}
#endif
#include "sync_native.c"
#include "sync_native_pack.c"

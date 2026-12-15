/* v8 portable contract. Included after the legacy pure core. No CP layout
 * claim: persistence and activation require the separately checked backend. */
#define NATIVE_RECORD_SIZE 9216u
#define NATIVE_OFFSET 136156u
#define NATIVE_BYTES (6u*NATIVE_RECORD_SIZE)
static const u8 native_abi[32]={0xd3,0x8d,0x78,0x53,0x2b,0x5e,0xb5,0xa0,0xa2,0x76,0x95,0x42,0x2b,0x30,0x01,0xa4,0xe6,0x27,0x91,0xc3,0xc8,0x01,0x00,0x11,0x40,0xf4,0x0d,0x18,0xe4,0xb0,0x30,0xde};
static const u8 absolute_abi[32]={0x14,0xa0,0x7b,0xcd,0x09,0xb5,0x82,0x85,0x91,0x45,0xdb,0x52,0x19,0xb7,0x01,0xee,0x01,0xc4,0x3c,0x3d,0xc8,0x3f,0xae,0x62,0x24,0xe1,0xdb,0x9a,0x87,0xe6,0x5b,0x44};
static const u8 profile_abi[32]={0x30,0x07,0x95,0x57,0xe4,0x92,0xd4,0xb0,0x3f,0x2b,0x97,0x98,0xc7,0x9b,0x21,0xba,0x15,0x9e,0xdd,0x3f,0x3d,0xaf,0x88,0x31,0x05,0x3c,0x1e,0x77,0x45,0x53,0x8b,0xdb};
static const u8 sd270_abi[32]={0x90,0x86,0xaa,0x8e,0xf4,0x10,0x0e,0xdb,0xf7,0x60,0x36,0x56,0x1a,0xd1,0x72,0x9a,0xe9,0xd0,0x9c,0x45,0xff,0x02,0x8d,0x1a,0xc1,0x70,0xd6,0x85,0x2a,0x0a,0xd2,0x91};
static const u8 *contract_abi(u32 v){return v==1?native_abi:v==2?absolute_abi:v==3?profile_abi:sd270_abi;}
static int native_matches(const u8 *p,const char *prefix,u32 v){
 return v>=1&&v<=4&&eq(p,(const u8*)prefix,7)&&p[7]=='0'+v;
}
struct Sha256 {u32 h[8];u64 bytes;u8 block[64];u32 used;};
static u32 shr(u32 x,u32 n){return (x>>n)|(x<<(32-n));}
static const u32 sha_k[64]={
 0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
 0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
 0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
 0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
 0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
 0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
 0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
 0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
static void sha_block(struct Sha256*s){
 u32 w[64];for(u32 i=0;i<16;i++){const u8*p=s->block+4*i;w[i]=((u32)p[0]<<24)|((u32)p[1]<<16)|((u32)p[2]<<8)|p[3];}
 for(u32 i=16;i<64;i++)w[i]=w[i-16]+(shr(w[i-15],7)^shr(w[i-15],18)^(w[i-15]>>3))+w[i-7]+(shr(w[i-2],17)^shr(w[i-2],19)^(w[i-2]>>10));
 u32 a=s->h[0],b=s->h[1],c=s->h[2],d=s->h[3],e=s->h[4],f=s->h[5],g=s->h[6],h=s->h[7];
 for(u32 i=0;i<64;i++){u32 t1=h+(shr(e,6)^shr(e,11)^shr(e,25))+((e&f)^((~e)&g))+sha_k[i]+w[i];u32 t2=(shr(a,2)^shr(a,13)^shr(a,22))+((a&b)^(a&c)^(b&c));h=g;g=f;f=e;e=d+t1;d=c;c=b;b=a;a=t1+t2;}
 s->h[0]+=a;s->h[1]+=b;s->h[2]+=c;s->h[3]+=d;s->h[4]+=e;s->h[5]+=f;s->h[6]+=g;s->h[7]+=h;
}
static void sha_init(struct Sha256*s){
 const u32 h[8]={0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
 for(u32 i=0;i<8;i++)s->h[i]=h[i];s->bytes=0;s->used=0;
}
static void sha_update(struct Sha256*s,const u8*p,u32 n){
 s->bytes+=n;for(u32 i=0;i<n;i++){s->block[s->used++]=p[i];if(s->used==64){sha_block(s);s->used=0;}}
}
static void sha_end(struct Sha256*s,u8*out){
 u64 bits=s->bytes*8;s->block[s->used++]=0x80;if(s->used>56){while(s->used<64)s->block[s->used++]=0;sha_block(s);s->used=0;}
 while(s->used<56)s->block[s->used++]=0;for(u32 i=0;i<8;i++)s->block[56+i]=(u8)(bits>>(56-8*i));sha_block(s);
 for(u32 i=0;i<8;i++)for(u32 j=0;j<4;j++)out[4*i+j]=(u8)(s->h[i]>>(24-8*j));
}
API void sync_sha256(const u8*p,u32 n,u8*out){struct Sha256 s;sha_init(&s);sha_update(&s,p,n);sha_end(&s,out);}
static int zeros(const u8*p,u32 n){for(u32 i=0;i<n;i++)if(p[i])return 0;return 1;}
static int s16(const u8*p){u32 v=r16(p);return v<32768?(int)v:(int)v-65536;}
static int i16(int v){return v>=-32768&&v<=32767;}
static int wrap16(int v){return (int)(((u32)v+32768)&65535)-32768;}
/* Return 0 for explicit reset, 1 for active, negative for malformed. */
API int sync_native_record(const u8*p,u32 n){
 if(n!=NATIVE_RECORD_SIZE)return -71;if(zeros(p,n))return 0;
 u32 version=r32(p+8);if(!native_matches(p,"A7NRCP0",version)||r32(p+12)!=n||r32(p+16)!=0||r32(p+20)!=3||r32(p+24)!=14||r32(p+28))return -72;
 if(!eq(p+32,contract_abi(version),32)||!zeros(p+96,32)||!zeros(p+824,8)||!zeros(p+8680,n-8680))return -73;
 u8 digest[32];sync_sha256(p+128,640,digest);if(!eq(digest,p+64,32))return -74;
 for(u32 i=0;i<14;i++){
  u32 wanted=i<6?0:i<13?1:2;if(r32(p+768+4*i)!=wanted)return -75;
  const u8*y=p+832+516*i;if(r32(y))return -76;u32 prev=0;
  for(u32 j=0;j<129;j++){u32 v=r32(y+4*j);if(v<prev||v>0x3ffff)return -76;prev=v;}
 }
 for(u32 p0=0;p0<3;p0++)for(u32 sel=0;sel<16;sel++){
  int d[6];for(u32 j=0;j<6;j++){u32 at=2*(96*p0+6*sel+j);d[j]=s16(p+8056+at)-s16(p+128+at);}
  int values[9]={d[0]+d[1],-d[0],-d[1],-d[2],d[2]+d[3],-d[3],-d[4],-d[5],d[4]+d[5]};
  for(u32 j=0;j<9;j++)if(!i16(values[j]))return -77;
 }
 for(u32 plane=0;plane<3;plane++)for(u32 j=0;j<8;j++){
  int before=s16(p+704+2*j);if(plane)before=wrap16(before+s16(p+704+16*plane+2*j));
  int value=s16(p+8632+16*plane+2*j);if(j>=4&&(value<0||value>1023))return -78;
  if(!i16(value-before))return -78;
 }
 return 1;
}
#ifdef A7CR_SD270
#include "sync_v9.c"
#endif
API int sync_validate(const u8*b,u32 n){
#ifdef A7CR_SD270
 return sync_validate_v9(b,n);
#else
 if(n!=BIN_SIZE_V8)return sync_validate_legacy(b,n);
 if(!eq(b,(const u8*)"A7CR6\0\0\0",8)||r32(b+8)!=8||r32(b+12)!=6||r32(b+16)!=1215||r32(b+20)!=n)return -80;
 u32 contract=r32(b+48);
 if(sync_crc(b,24)!=r32(b+24)||r32(b+28)!=128||r32(b+32)!=128||r32(b+36)!=BIN_SIZE_V7||r32(b+40)!=NATIVE_OFFSET||r32(b+44)!=NATIVE_BYTES||(contract<1||contract>3)||r32(b+52)>63)return -81;
 if(!zeros(b+56,8)||!zeros(b+96,32)||!zeros(b+128+BIN_SIZE_V7,NATIVE_OFFSET-128-BIN_SIZE_V7))return -82;
 u8 header[128],digest[32];cp(header,b,128);zero(header+24,4);zero(header+64,32);
 struct Sha256 s;sha_init(&s);sha_update(&s,header,128);sha_update(&s,b+128,n-128);sha_end(&s,digest);if(!eq(digest,b+64,32))return -83;
 int r=sync_validate_legacy(b+128,BIN_SIZE_V7);if(r)return r;u32 mask=0;
 for(u32 i=0;i<6;i++){const u8*p=b+NATIVE_OFFSET+i*NATIVE_RECORD_SIZE;r=sync_native_record(p,NATIVE_RECORD_SIZE);if(r<0)return r;if(r){if(r32(p+8)!=contract)return -84;mask|=1u<<i;}}
 return mask==r32(b+52)?0:-84;
#endif
}

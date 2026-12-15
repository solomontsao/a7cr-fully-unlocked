/* Flat 2.70 transport. No caller-supplied offset may escape the canonical
 * fixed sections; the entire file is checked before any resource is changed. */
#define V9_DIRECTORY 128u
#define V9_RECORDS 512u
#define V9_RESIDUALS 55808u
#define V9_ICONS 63100u
static int v9_label(const u8*p,u32 n,int code){
 u32 len=0;while(len<n&&p[len]){u8 c=p[len];if(code?!((c>='A'&&c<='Z')||(c>='0'&&c<='9')):(c<32||c>126))return 0;len++;}
 return (code?(len>=2&&len<=4):(len>=1&&len<=31))&&len<n&&zeros(p+len,n-len);
}
static int sync_validate_v9(const u8*b,u32 n){
 const u32 head[6]={9,128,BIN_SIZE_V9,6,0x270,4};
 const u32 layout[8]={128,64,512,9216,55808,1215,63100,127584};
 if(n!=BIN_SIZE_V9)return -90;
 if(!eq(b,(const u8*)"A7CR270\0",8)||!eq(b+8,(const u8*)head,24)||
    !eq(b+32,sd270_abi,32)||!eq(b+96,(const u8*)layout,32)||!zeros(b+63098,2))return -91;
 u8 digest[32],empty[32]={0};struct Sha256 h;sha_init(&h);sha_update(&h,b,64);
 sha_update(&h,empty,32);sha_update(&h,b+96,n-96);sha_end(&h,digest);if(!eq(digest,b+64,32))return -83;
 u8 raster[5600];
 for(u32 slot=0;slot<6;slot++){
  const u8*d=b+128+64*slot;u32 mode=r32(d+4);
  if(r32(d)!=slot+1||mode>1||r32(d+48)!=512+9216*slot||r32(d+52)!=55808+1215*slot||
     r32(d+56)!=63100+21264*slot||r32(d+60)||!v9_label(d+8,32,0)||!v9_label(d+40,8,1))return -92;
  const u8*record=b+512+9216*slot,*grid=b+55808+1215*slot;
  int active=sync_native_record(record,9216);if(active<0)return active;
  if((u32)active!=mode||(mode?r32(record+8)!=4:!zeros(grid,1215)))return -93;
  for(u32 i=0;i<1215;i++)if((grid[i]&0xc0)!=0&&(grid[i]&0xc0)!=0xc0)return -13;
  for(u32 view=0;view<4;view++)if(sync_decode(bin_icon(b,slot,view),view<2?6308:4324,raster,view<2?5600:3840))return -20;
 }
 return 0;
}
static u32 v9_mask(const u8*b){u32 mask=0;for(u32 i=0;i<6;i++)mask|=r32(b+128+64*i+4)<<i;return mask;}

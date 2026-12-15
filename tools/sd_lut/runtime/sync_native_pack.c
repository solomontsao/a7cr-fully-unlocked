/* Pure reference compiler for the proposed CP data ABI. This file does not
 * select a write range or install consumers. AP integration requires the
 * independent BOOT ownership/lifetime and consumer acceptance gates. */
#define NATIVE_PACK_BYTES 0x11280u
#define NATIVE_PACK_VA 0x112000u
#define NATIVE_RUNTIME_RECORD 0x2600u
#define NATIVE_PACK_FILE 0xa000u
#define CP_WINDOW_FILE 0x8000u
#define LEGACY_CP_BYTES 7322u
#define NATIVE_CP_BYTES (NATIVE_PACK_FILE+NATIVE_PACK_BYTES-CP_WINDOW_FILE)
#define NATIVE_CAPABILITY_FILE 0x1b300u
/* Immutable, outside the journal snapshot. Only a separately accepted complete
 * consumer installation may publish this descriptor; pack compilation cannot.
 * A7NRAP01, version, snapshot offset/length, pack offset/length, all-stages flag,
 * followed by the exact native ABI digest. */
static const u32 native_capability_layout[5]={CP_WINDOW_FILE,NATIVE_CP_BYTES,NATIVE_PACK_FILE,NATIVE_PACK_BYTES,1};
/* Read-only decoder. This code never emits or installs a descriptor. Revision
 * 1 promises live-basis equality; revision 2 promises absolute joint handling.
 * Neither descriptor is evidence that its promised implementation is complete. */
API int sync_native_capability(const u8*p,u32 n){
 if(n!=64)return -88;if(zeros(p,n))return 0;u32 v=r32(p+8);
 if(!native_matches(p,"A7NRAP0",v)||
    !eq(p+12,(const u8*)native_capability_layout,20)||!eq(p+32,contract_abi(v),32))return -88;
 return v;
}
static const u8 native_template_hashes[3][32]={{0x0e,0x2b,0x1d,0x1d,0xa8,0x20,0x14,0x74,0xf3,0x51,0xec,0xc1,0x8a,0x49,0xc9,0xf1,0xe4,0xdf,0x6a,0xd5,0x97,0x98,0x4a,0x96,0x5e,0x7c,0x06,0xc2,0x3e,0xbd,0x1b,0x50},{0x6c,0xb6,0xc9,0x4b,0xbb,0x2e,0x59,0xa8,0x39,0x8b,0x7f,0xbf,0xba,0xed,0xcf,0x8e,0x4a,0x49,0x83,0x4b,0xd7,0xe6,0x36,0x8f,0x26,0x1e,0xc7,0x58,0x69,0x86,0x44,0x3b},{0xe3,0x4e,0x30,0x7e,0xca,0x6a,0xe1,0x31,0x16,0xf6,0x20,0x7d,0xc0,0x88,0xa7,0x12,0x35,0x01,0xac,0xe1,0x8c,0xd5,0xf5,0x2d,0xfe,0xa3,0x76,0xd4,0xe8,0x97,0xf6,0xc1}};
static const u8 native_table_routes_hash[32]={0x04,0xff,0xe4,0x6d,0x99,0x56,0x29,0x00,0x27,0x06,0x47,0xa3,0x18,0xec,0x33,0x34,0x6c,0x91,0x5d,0x4b,0x0f,0x1b,0x08,0x38,0x16,0x10,0x54,0xd8,0x47,0xb1,0x2e,0x95};
static const u8 native_source_cp_hash[32]={0x1b,0xe9,0xe7,0x5a,0x25,0x84,0x84,0x9f,0x1d,0x90,0x5a,0x4b,0xe4,0xce,0x7d,0x89,0xc5,0xcf,0xb9,0x70,0x54,0xc8,0x5b,0xb3,0x0a,0xd7,0x70,0x5c,0xff,0x73,0x0f,0x7c};
API u32 sync_native_pack_crc(const u8*p,u32 n){
 u32 c=~0u;for(u32 i=0;i<n;i++){c^=(i>=64&&i<68)?0:p[i];for(int k=0;k<8;k++)c=(c>>1)^(0xedb88320u&-(c&1));}return ~c;
}
#ifdef A7CR_SD260
/* Called only after sync_validate has checked the whole envelope, embedded
 * v7 payload, all six records and the mask. This includes all-reset files. */
static int sd260_package(const u8*b){
 return r32(b+8)==8&&r32(b+48)==2;
}
#endif
#ifdef A7CR_SD270
static u32 package_contract(const u8*b){return 4;}
static u32 package_mask(const u8*b){return v9_mask(b);}
static const u8* package_record(const u8*b,u32 slot){return b+512+slot*NATIVE_RECORD_SIZE;}
#else
static u32 package_contract(const u8*b){return r32(b+8)==8?r32(b+48):1;}
static u32 package_mask(const u8*b){return r32(b+8)==8?r32(b+52):0;}
static const u8* package_record(const u8*b,u32 slot){return b+NATIVE_OFFSET+slot*NATIVE_RECORD_SIZE;}
#endif
API int sync_compile_native_pack(u8*out,u32 cap,const u8*b,u32 bn,const u8*templates,u32 tn,const u8*table_routes,u32 trn){
 if(cap<NATIVE_PACK_BYTES||tn!=1728||trn!=1624)return -85;
 int valid=sync_validate(b,bn);if(valid)return valid;
#ifdef A7CR_SD260
 if(!sd260_package(b))return -90;
#endif
#ifdef A7CR_SD270
 if(r32(b+8)!=9)return -90;
#endif
 u8 digest[32];for(u32 i=0;i<3;i++){sync_sha256(templates+576*i,576,digest);if(!eq(digest,native_template_hashes[i],32))return -86;}
 sync_sha256(table_routes,1624,digest);if(!eq(digest,native_table_routes_hash,32))return -87;
 u32 mask=package_mask(b),contract=package_contract(b);
 zero(out,NATIVE_PACK_BYTES);cp(out,(const u8*)"A7NRRUN",7);out[7]=(u8)('0'+contract);
 w32(out+8,contract);w32(out+12,NATIVE_PACK_BYTES);w32(out+16,mask);w32(out+20,6);w32(out+24,NATIVE_RUNTIME_RECORD);
 cp(out+32,contract_abi(contract),32);w32(out+68,sync_crc(table_routes,1456));cp(out+80,native_source_cp_hash,32);
 w32(out+112,NATIVE_PACK_VA+0x100);w32(out+116,52);w32(out+120,64);w32(out+124,NATIVE_PACK_VA+0x800);
 w32(out+128,NATIVE_PACK_VA+0x8a8);w32(out+132,NATIVE_PACK_VA+0x1000);w32(out+136,NATIVE_PACK_VA+0xf400);
 cp(out+0x100,table_routes,1456);cp(out+0x800,table_routes+1456,168);
 for(u32 slot=0;slot<6;slot++){
  u32 at=0x1000+slot*NATIVE_RUNTIME_RECORD,grid=0xf400+slot*1215;u8*record=out+at;
  if(mask&(1u<<slot)){
   const u8*p=package_record(b,slot);
   for(u32 s=0;s<16;s++)for(u32 plane=0;plane<3;plane++){
    int d[6];for(u32 j=0;j<6;j++){u32 index=2*(96*plane+6*s+j);d[j]=s16(p+8056+index)-s16(p+128+index);}
    int v[9]={d[0]+d[1],-d[0],-d[1],-d[2],d[2]+d[3],-d[3],-d[4],-d[5],d[4]+d[5]};
    for(u32 j=0;j<9;j++)w16(record+2*((s*3+plane)*9+j),(u16)v[j]);
   }
   for(u32 plane=0;plane<3;plane++)for(u32 j=0;j<8;j++){
    int before=s16(p+704+2*j);if(plane)before=wrap16(before+s16(p+704+16*plane+2*j));
    w16(record+864+16*plane+2*j,(u16)(s16(p+8632+16*plane+2*j)-before));
   }
   for(u32 i=0;i<14;i++){
    u8*q=record+912+576*i;cp(q,templates+576*r32(p+768+4*i),576);
    cp(q,p+832+516*i,516);w32(q+0x220,r32(p+832+516*i+512));
   }
   cp(record+8976,p+128,640);
  }
  cp(out+grid,bin_table(b,slot),1215);
  u8*dir=out+0x900+16*slot;w32(dir,NATIVE_PACK_VA+grid);w32(dir+4,NATIVE_PACK_VA+at);w32(dir+8,fnv(record,NATIVE_RUNTIME_RECORD));w32(dir+12,fnv(out+grid,1215));
  w32(out+0x8a8+8*slot,52+2*slot);w32(out+0x8ac+8*slot,53+2*slot);
  for(u32 i=0;i<14;i++)w32(out+0x100+(52+2*slot)*28+4*i,NATIVE_PACK_VA+at+912+576*i);
 }
 w32(out+64,sync_native_pack_crc(out,NATIVE_PACK_BYTES));return NATIVE_PACK_BYTES;
}
/* Revision 3 can still run a revision-2 file under the exact older rules.
 * Never promote its record or permit revision 3 on an older target. */
static int accepts_contract(u32 consumer,u32 package){
#ifdef A7CR_SD270
 return consumer==4&&package==4;
#elif defined(A7CR_SD260)
 return consumer==2&&package==2;
#else
 return consumer>=1&&consumer<=4&&(consumer==package||(consumer==3&&package==2));
#endif
}
#ifdef A7CR_SD_STRICT
/* An integer supplied by a caller is not an observed capability. Keep this
 * historical memory API callable, with no writes. Only the worker has a CP
 * snapshot bound to its independently rechecked capability descriptor. */
API int sync_cp_native_window_contract(u8*p,u32 n,const u8*b,u32 bn,const u8*templates,u32 tn,const u8*table_routes,u32 trn,u32 contract){
 return -90;
}
static int strict_apply_window(u8*p,u32 n,const u8*b,u32 bn,const u8*templates,u32 tn,const u8*table_routes,u32 trn,u32 contract){
#else
API int sync_cp_native_window_contract(u8*p,u32 n,const u8*b,u32 bn,const u8*templates,u32 tn,const u8*table_routes,u32 trn,u32 contract){
#endif
 if(n!=NATIVE_CP_BYTES||!eq(p,(const u8*)"A7L6",4)||r32(p+4)!=0x10006)return -88;
#ifdef A7CR_SD_STRICT
 /* The pack compiler below performs complete structural and revision checks
  * before changing any output. There is no LUT-only fallback in this build. */
 if(!accepts_contract(contract,package_contract(b)))return -90;
#else
 int valid=sync_validate(b,bn);if(valid)return valid;
 if(contract<1||contract>4||(r32(b+8)>=8&&!accepts_contract(contract,package_contract(b))))return -90;
 if(contract==4&&r32(b+8)!=9)return -90;
 if(contract>=2&&r32(b+8)<8){
  /* v6/v7 keep their native semantics. No leftover native pack or residual
   * binding may survive this transition; A7L6 carries their original grids. */
  sync_cp_window(p,LEGACY_CP_BYTES,b);zero(p+NATIVE_PACK_FILE-CP_WINDOW_FILE,NATIVE_PACK_BYTES);return n;
 }
#endif
 int status=sync_compile_native_pack(p+NATIVE_PACK_FILE-CP_WINDOW_FILE,NATIVE_PACK_BYTES,b,bn,templates,tn,table_routes,trn);
 if(status<0)return status;
 /* The compiler validates the entire package before changing either stage.
  * Legacy and explicit None compile mask=0/zero records, clearing old native
  * values in the same snapshot as the newly bound residual grids. */
#ifdef A7CR_SD_STRICT
 admitted_luts(p,LEGACY_CP_BYTES,bin_legacy(b));return n;
#else
 sync_cp_window(p,LEGACY_CP_BYTES,bin_legacy(b));return n;
#endif
}
API int sync_cp_native_window(u8*p,u32 n,const u8*b,u32 bn,const u8*templates,u32 tn,const u8*table_routes,u32 trn){
 return sync_cp_native_window_contract(p,n,b,bn,templates,tn,table_routes,trn,1);
}

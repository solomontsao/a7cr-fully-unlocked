"""DCP LookTable and ProfileToneCurve extraction, not an Adobe RAW renderer.

Adapted from QAQLeonard/a7c2-tools af4228d looktool/references.py. The reference
input here is colourimetric sRGB -> linear ProPhoto D50; no C2 or donor sensor
inverse/calibration is applied. See LICENSE-UPSTREAM.txt and NOTICE.md.
"""
import struct
import numpy as np
from scipy.interpolate import CubicSpline
from .color import rows,rgb_to_hsv,hsv_to_rgb,srgb_encode,srgb_decode,prophoto_to_srgb

_SIZES={1:1,2:1,3:2,4:4,5:8,6:1,7:1,8:2,9:4,10:8,11:4,12:8,13:4}
_CALIBRATION=(50721,50722,50723,50724,50725,50726,50727,50728,50729,50778,50779,
              50931,50932,50937,50938,50939,50964,50965,51107,52529,52530,52531,
              52532,52533,52534,52535,52537,52538)
_UNSUPPORTED_PROCESSING=(50730,50739,51109,51110,52525,52543,52544)
_APPLIED=(50940,50981,50982,51108)
_KNOWN_METADATA=(50706,50707,50708,50936,50941,50942,52526,52528,52552)
_VALIDATED=(52551,)

def tiff_tags(raw):
    if len(raw)<8 or raw[:2] not in (b'II',b'MM'):raise ValueError('DCP requires a classic TIFF header')
    endian='<' if raw[:2]==b'II' else '>'
    if struct.unpack_from(endian+'H',raw,2)[0] not in (42,0x4352):raise ValueError('Unsupported DCP/TIFF magic; BigTIFF is not supported')
    offset=struct.unpack_from(endian+'I',raw,4)[0]
    if offset<8 or offset+2>len(raw):raise ValueError('DCP IFD is outside the file')
    count=struct.unpack_from(endian+'H',raw,offset)[0]
    end=offset+2+12*count+4
    if count>4096 or end>len(raw):raise ValueError('DCP IFD is truncated or excessive')
    if struct.unpack_from(endian+'I',raw,end-4)[0]!=0:raise ValueError('Multiple DCP IFDs are unsupported; select a standalone camera profile')
    tags={}
    for i in range(count):
        start=offset+2+12*i;tag,kind,length,pointer=struct.unpack_from(endian+'HHII',raw,start)
        if tag in tags or kind not in _SIZES:raise ValueError('Duplicate DCP tag or unsupported TIFF type')
        size=length*_SIZES[kind];at=start+8 if size<=4 else pointer
        if at+size>len(raw) or (size>4 and (at<8 or (at<end and at+size>offset))):raise ValueError('DCP payload is outside the file or overlaps its IFD')
        tags[tag]=(kind,length,raw[at:at+size])
    return endian,tags


class DcpProfile:
    def __init__(self, raw):
        endian,tags=tiff_tags(raw);self.tags=tags
        dynamic_range={'present':52551 in tags,'range':'sdr','version':None,'hint_max_output_value':None}
        if 52551 in tags:
            kind,count,payload=tags[52551]
            if kind!=7 or count!=8:raise ValueError('DCP ProfileDynamicRange requires UNDEFINED data of exactly 8 bytes')
            # Match ExifTool's documented big-endian opaque-payload convention,
            # independent of TIFF. See NOTICE for the older SDK discrepancy.
            # Do not reinterpret unknown versions with the opposite byte order.
            version,intended,hint=struct.unpack('>HHf',payload)
            if version!=1:raise ValueError('Unsupported DCP ProfileDynamicRange version or payload byte order')
            if intended==1:raise ValueError('DCP ProfileDynamicRange declares HDR, which is unsupported: LookTable and tone-curve mathematics differ from SDR')
            if intended!=0:raise ValueError('Unsupported DCP ProfileDynamicRange mode')
            if not np.isfinite(hint) or hint>1:raise ValueError('Invalid SDR DCP ProfileDynamicRange maximum-output hint')
            dynamic_range.update(version=version,hint_max_output_value=float(hint),payload_byte_order='big-endian')
        def array(tag,kind,dtype):
            actual,count,payload=tags[tag]
            if actual!=kind:raise ValueError(f'Unexpected TIFF type for DCP tag {tag}')
            a=np.frombuffer(payload,dtype=endian+dtype).astype(np.float64)
            if len(a)!=count or not np.isfinite(a).all():raise ValueError(f'Invalid/nonfinite DCP tag {tag}')
            return a
        self.dims=None;self.table=None;self.encoding=0;self.effective_encoding=0
        if (50981 in tags)!=(50982 in tags):raise ValueError('DCP needs both LookTable dimensions and data')
        if 51108 in tags:
            encoding=array(51108,4,'u4')
            if encoding.shape!=(1,) or encoding[0] not in (0,1):raise ValueError('Unsupported DCP LookTable encoding')
            self.encoding=int(encoding[0])
        if 50981 in tags:
            dims=array(50981,4,'u4')
            if dims.shape!=(3,):raise ValueError('DCP LookTable needs three dimensions')
            nh,ns,nv=self.dims=tuple(int(x) for x in dims)
            if not (1<=nh<=360 and 2<=ns<=256 and 1<=nv<=256) or nh*ns*nv>5_000_000:raise ValueError('DCP LookTable dimensions exceed supported bounds')
            a=array(50982,11,'f4')
            if a.size!=nh*ns*nv*3:raise ValueError('DCP LookTable length does not match its dimensions')
            self.table=a.reshape(nv,nh,ns,3)
            if np.any(self.table[...,1:]<0):raise ValueError('DCP saturation/value scales must be nonnegative')
            if not np.allclose(self.table[:,:,0,2],1,rtol=0,atol=1e-6):raise ValueError('DCP zero-saturation entries require value scale 1')
            # The DNG specification makes value encoding inapplicable to a 2.5D
            # table. In particular it must not change the value scaling there.
            self.effective_encoding=self.encoding if nv>1 else 0
            self.table.setflags(write=False)
        elif 51108 in tags:
            raise ValueError('DCP LookTable encoding exists without a LookTable')
        if 50940 in tags:
            a=array(50940,11,'f4')
            if not 4<=a.size<=8192 or a.size%2:raise ValueError('Invalid DCP tone-curve length')
            curve=a.reshape(-1,2)
        else:curve=np.array([[0.,0.],[1.,1.]])
        if np.any((curve<0)|(curve>1)) or np.any(np.diff(curve[:,0])<=0) or np.any(np.diff(curve[:,1])<0):raise ValueError('DCP tone curve must be finite and monotone over 0..1')
        if not np.allclose(curve[[0,-1]],[[0,0],[1,1]],rtol=0,atol=1e-6):raise ValueError('DCP tone curve must start at (0,0) and end at (1,1)')
        curve=curve.copy();curve[0]=[0,0];curve[-1]=[1,1]
        if np.any(np.diff(curve[:,0])<=0):raise ValueError('DCP tone-curve abscissae collapse at an endpoint')
        self.curve=curve;self.spline=CubicSpline(curve[:,0],curve[:,1],bc_type='natural',extrapolate=False)
        critical=np.r_[curve[:,0],self.spline.derivative(2).roots(extrapolate=False)]
        critical=critical[np.isfinite(critical)&(critical>=0)&(critical<=1)]
        if self.spline.derivative()(critical).min() < -1e-7:
            raise ValueError('DCP natural tone spline is not monotone; its renderer needs separate review')
        if self.table is None and 50940 not in tags:raise ValueError('DCP contains no supported LookTable or ProfileToneCurve; camera calibration alone is not a transferable look')
        def label(tag):
            field=tags.get(tag)
            if not field or field[0]!=2:return ''
            return field[2].split(b'\0',1)[0].decode('utf-8',errors='replace')[:1024]
        self.metadata={'profile_name':label(50936),'camera_model':label(50708),
            'look_dimensions':list(self.dims) if self.dims else None,'tone_points':len(curve),
            'look_value_encoding':'srgb' if self.effective_encoding else 'linear',
            'stored_look_encoding':self.encoding,'encoding_ignored_for_2_5d':bool(self.encoding and self.dims and self.dims[2]==1),
            'applied_stages':[name for tag,name in [(50981,'ProfileLookTable'),(50940,'ProfileToneCurve')] if tag in tags],
            'ignored_calibration_tags':[x for x in _CALIBRATION if x in tags],
            'ignored_processing_tags':[x for x in _UNSUPPORTED_PROCESSING if x in tags],
            'observed_tag_ids':sorted(tags),
            'applied_tag_ids':sorted(set(tags)&set(_APPLIED)),
            'validated_tag_ids':sorted(set(tags)&set(_VALIDATED)),
            'unapplied_tag_ids':sorted(set(tags)-set(_APPLIED)-set(_VALIDATED)),
            'unknown_tag_ids':sorted(set(tags)-set(_APPLIED)-set(_VALIDATED)-set(_CALIBRATION)-set(_UNSUPPORTED_PROCESSING)-set(_KNOWN_METADATA)),
            'dynamic_range':dynamic_range,
            'working_space':'linear ProPhoto RGB D50',
            'reference_bridge':'colourimetric sRGB D65 to linear ProPhoto D50; not a camera inverse',
            'full_adobe_renderer':False}

    def lookup(self, hsv):
        a=rows(hsv)
        if self.table is None:return np.tile([0.,1.,1.],(len(a),1))
        nh,ns,nv=self.dims;h,s,v=a.T
        hs=(h%360)*nh/360;ss=np.clip(s,0,1)*(ns-1)
        vs=(srgb_encode(np.clip(v,0,1)) if self.effective_encoding else np.clip(v,0,1))*(nv-1)
        h0=np.floor(hs).astype(int)%nh;s0=np.minimum(ss.astype(int),ns-2)
        v0=np.minimum(vs.astype(int),nv-2) if nv>1 else np.zeros(len(a),dtype=int)
        hf,sf,vf=hs-np.floor(hs),ss-s0,vs-v0;result=np.zeros_like(a)
        for dh in (0,1):
            for ds in (0,1):
                for dv in ((0,1) if nv>1 else (0,)):
                    w=(hf if dh else 1-hf)*(sf if ds else 1-sf)*(vf if dv else 1-vf)
                    result+=self.table[v0+dv,(h0+dh)%nh,s0+ds]*w[:,None]
        return result

    def render_prophoto(self, rgb):
        rgb=np.clip(rows(rgb),0,1);hsv=rgb_to_hsv(rgb);delta=self.lookup(hsv)
        h=(hsv[:,0]+delta[:,0])%360;s=np.clip(hsv[:,1]*delta[:,1],0,1)
        v=hsv[:,2]*delta[:,2]
        if self.effective_encoding:v=srgb_decode(np.clip(srgb_encode(hsv[:,2])*delta[:,2],0,1))
        corrected=hsv_to_rgb(np.column_stack([h,s,np.clip(v,0,1)]))
        lo,hi=corrected.min(1),corrected.max(1)
        weight=np.divide(corrected-lo[:,None],(hi-lo)[:,None],out=np.zeros_like(corrected),where=(hi-lo)[:,None]>1e-12)
        linear=self.spline(lo)[:,None]+weight*(self.spline(hi)-self.spline(lo))[:,None]
        return linear

    def sample(self, srgb):
        linear=srgb_decode(rows(srgb))@np.linalg.inv(prophoto_to_srgb()).T
        after=self.render_prophoto(linear)
        return srgb_encode(after@prophoto_to_srgb().T)

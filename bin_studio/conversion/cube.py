"""Bounded CUBE reader: 1D, 3D and explicitly ranged Resolve shaper+3D.

Adobe Cube LUT 1.0 sample order (red fastest); tetrahedral interpolation for
3D and linear interpolation for 1D. No filename-based colour-space guessing.
"""
import io
import shlex
import re
import numpy as np
from .color import rows
from .fit import check_cancel

_NUMBER=re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$")

MAX_CUBE_3D_SIZE=129
MAX_CUBE_1D_SIZE=65536

class CubeProfile:
    def __init__(self, raw, *, cancelled=None):
        try:text=raw.decode('utf-8-sig')
        except UnicodeDecodeError as exc:raise ValueError('CUBE must be UTF-8 text') from exc
        headers={};values=None;used=0;expected=0;data_started=False
        sizes={};title=''
        for number,line in enumerate(io.StringIO(text),1):
            if number%1024==1:check_cancel(cancelled)
            if len(line)>4096:raise ValueError(f'CUBE line {number} is too long')
            try:words=shlex.split(line,comments=True,posix=True)
            except ValueError as exc:raise ValueError(f'CUBE line {number}: {exc}') from exc
            if not words:continue
            key=words[0]
            if key in ('TITLE','LUT_1D_SIZE','LUT_3D_SIZE','DOMAIN_MIN','DOMAIN_MAX','LUT_1D_INPUT_RANGE','LUT_3D_INPUT_RANGE'):
                if key in headers or data_started:raise ValueError(f'Duplicate or late CUBE header: {key}')
                headers[key]=words[1:]
                if key=='TITLE':
                    if len(words)!=2:raise ValueError('TITLE needs one quoted text value')
                    title=words[1]
                elif key.endswith('_SIZE'):
                    if len(words)!=2 or not words[1].isdigit():raise ValueError('CUBE size must be an integer')
                    n=int(words[1]);limit=MAX_CUBE_1D_SIZE if key=='LUT_1D_SIZE' else MAX_CUBE_3D_SIZE
                    if not 2<=n<=limit:raise ValueError(f'{key} must be in 2..{limit}')
                    sizes[key]=n
                else:
                    count=3 if key in ('DOMAIN_MIN','DOMAIN_MAX') else 2
                    if len(words)!=count+1:raise ValueError(f'{key} needs {count} finite values')
                    if not all(_NUMBER.fullmatch(w) for w in words[1:]):raise ValueError(f'Invalid numeric syntax in {key}')
                    try:a=np.array(words[1:],dtype=float)
                    except ValueError as exc:raise ValueError(f'Invalid {key}') from exc
                    if not np.isfinite(a).all() or np.any(np.abs(a)>1e6):raise ValueError(f'Invalid {key}')
                continue
            if len(words)!=3:raise ValueError(f'CUBE line {number}: expected an RGB row or supported header')
            if not data_started:
                if not sizes:raise ValueError('CUBE needs LUT_1D_SIZE or LUT_3D_SIZE before data')
                expected=sizes.get('LUT_1D_SIZE',0)+sizes.get('LUT_3D_SIZE',0)**3
                values=np.empty((expected,3),dtype=np.float64);data_started=True
            if used>=expected:raise ValueError('CUBE has more data rows than declared')
            if not all(_NUMBER.fullmatch(w) for w in words):raise ValueError(f'CUBE line {number}: invalid numeric syntax')
            try:row=np.array(words,dtype=float)
            except ValueError as exc:raise ValueError(f'CUBE line {number}: invalid RGB values') from exc
            if not np.isfinite(row).all() or np.any(np.abs(row)>1e6):raise ValueError(f'CUBE line {number}: nonfinite or excessive RGB values')
            values[used]=row;used+=1
        if values is None or used!=expected:raise ValueError(f'CUBE has {used} data rows; expected {expected or "a size header"}')
        combined=len(sizes)==2
        has_domain=bool({'DOMAIN_MIN','DOMAIN_MAX'}&headers.keys())
        has_range=bool({'LUT_1D_INPUT_RANGE','LUT_3D_INPUT_RANGE'}&headers.keys())
        if has_domain and (combined or has_range):raise ValueError('Do not mix DOMAIN with per-stage ranges or a combined shaper CUBE')
        for stage in ('1D','3D'):
            if f'LUT_{stage}_INPUT_RANGE' in headers and f'LUT_{stage}_SIZE' not in sizes:
                raise ValueError('CUBE range specifies a missing stage')
        self.minimum=np.array(headers.get('DOMAIN_MIN',[0,0,0]),dtype=float)
        self.maximum=np.array(headers.get('DOMAIN_MAX',[1,1,1]),dtype=float)
        self.stage_ranges={}
        for stage in ('1D','3D'):
            if f'LUT_{stage}_SIZE' not in sizes:continue
            rr=headers.get(f'LUT_{stage}_INPUT_RANGE')
            lo,hi=(np.full(3,float(rr[0])),np.full(3,float(rr[1]))) if rr is not None else (self.minimum.copy(),self.maximum.copy())
            if np.any(hi<=lo):raise ValueError('CUBE domain/range upper bounds must exceed lower bounds')
            self.stage_ranges[stage]=(lo,hi)
        n1=sizes.get('LUT_1D_SIZE',0);n3=sizes.get('LUT_3D_SIZE',0)
        self.one=values[:n1] if n1 else None
        self.three=values[n1:].reshape(n3,n3,n3,3) if n3 else None
        values.setflags(write=False)
        if self.one is not None:self.one.setflags(write=False)
        if self.three is not None:self.three.setflags(write=False)
        self.metadata={'title':title,'cube_1d_size':n1 or None,'cube_3d_size':n3 or None,
            'combined_shaper':combined,'interpolation':'tetrahedral-3d / linear-1d',
            'domain':{k:{'min':v[0].tolist(),'max':v[1].tolist()} for k,v in self.stage_ranges.items()},
            'stored_min':values.min(0).tolist(),'stored_max':values.max(0).tolist(),
            'input_output_spaces_not_encoded_in_cube':True}

    def sample(self, rgb):
        result=rows(rgb).copy()
        if self.one is not None:
            lo,hi=self.stage_ranges['1D'];n=len(self.one)
            at=np.clip((result-lo)/(hi-lo),0,1)*(n-1)
            low=np.minimum(at.astype(np.int64),n-2);f=at-low
            ch=np.arange(3)[None,:]
            result=self.one[low,ch]*(1-f)+self.one[low+1,ch]*f
        if self.three is not None:
            lo,hi=self.stage_ranges['3D'];n=len(self.three)
            at=np.clip((result-lo)/(hi-lo),0,1)*(n-1)
            low=np.minimum(at.astype(np.int64),n-2);f=at-low
            order=np.argsort(-f,axis=1,kind='stable')
            off1=np.zeros_like(low);off2=np.zeros_like(low)
            row=np.arange(len(low));off1[row,order[:,0]]=1;off2[:]=off1;off2[row,order[:,1]]=1
            def value(offset):
                pos=low+offset
                return self.three[pos[:,2],pos[:,1],pos[:,0]]
            a,b,c,d=value(0),value(off1),value(off2),value(1)
            ordered=np.take_along_axis(f,order,axis=1)
            result=a+(b-a)*ordered[:,0,None]+(c-b)*ordered[:,1,None]+(d-c)*ordered[:,2,None]
        return result

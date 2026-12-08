"""Explicit reference colour spaces, adapted from QAQLeonard/a7c2-tools.

Upstream af4228d38fb7aa0577d13b38fd986622dff9f009, looktool/color.py and
lutspaces.py; see LICENSE-UPSTREAM.txt. No camera calibration is implied.
"""
from functools import lru_cache
import numpy as np

SPACE_CHOICES = (
    ('srgb', 'sRGB / Sony ST 照片参考'),
    ('linear-srgb', '线性 sRGB / Rec.709'),
    ('rec709', 'Rec.709'),
    ('gamma24-rec709', 'Gamma 2.4 / Rec.709'),
    ('display-p3', 'Display P3'),
    ('adobe-rgb', 'Adobe RGB (1998)'),
    ('slog3-sgamut3cine', 'Sony S-Log3 / S-Gamut3.Cine'),
    ('slog3-sgamut3', 'Sony S-Log3 / S-Gamut3'),
)
_PROFILES = {
    'srgb': ('srgb', 'rec709'), 'linear-srgb': ('linear', 'rec709'),
    'rec709': ('rec709', 'rec709'), 'gamma24-rec709': ('gamma24', 'rec709'),
    'display-p3': ('srgb', 'p3'), 'adobe-rgb': ('adobe', 'adobe'),
    'slog3-sgamut3cine': ('slog3', 'sgamut3cine'),
    'slog3-sgamut3': ('slog3', 'sgamut3'),
}
_PRIMARIES = {
    'rec709': ((.64,.33),(.30,.60),(.15,.06)),
    'p3': ((.68,.32),(.265,.69),(.15,.06)),
    'adobe': ((.64,.33),(.21,.71),(.15,.06)),
    'sgamut3': ((.73,.28),(.14,.855),(.10,-.05)),
    'sgamut3cine': ((.766,.275),(.225,.8),(.089,-.087)),
}

def rows(values):
    a = np.asarray(values, dtype=np.float64)
    if a.ndim != 2 or a.shape[1] != 3 or not np.isfinite(a).all():
        raise ValueError('Expected finite Nx3 colour samples')
    return a


def srgb_encode(x):
    x=np.asarray(x,dtype=float)
    return np.where(x<=.0031308,12.92*x,1.055*np.maximum(x,0)**(1/2.4)-.055)


def srgb_decode(x):
    x=np.asarray(x,dtype=float)
    return np.where(x<=.04045,x/12.92,((np.maximum(x,0)+.055)/1.055)**2.4)


def rgb_xyz(primaries, white):
    def xyz(xy):
        x,y=xy
        return np.array([x/y,1,(1-x-y)/y])
    m=np.column_stack([xyz(p) for p in primaries])
    return m*np.linalg.solve(m,xyz(white))[None,:]


@lru_cache(maxsize=1)
def prophoto_to_srgb():
    bradford=np.array([[.8951,.2664,-.1614],[-.7502,1.7135,.0367],[.0389,-.0685,1.0296]])
    d50=np.array([.3457/.3585,1,(1-.3457-.3585)/.3585])
    d65=np.array([.3127/.3290,1,(1-.3127-.3290)/.3290])
    adapt=np.linalg.inv(bradford)@np.diag((bradford@d65)/(bradford@d50))@bradford
    pro=rgb_xyz([(.7347,.2653),(.1596,.8404),(.0366,.0001)],(.3457,.3585))
    srgb=rgb_xyz(_PRIMARIES['rec709'],(.3127,.3290))
    return np.linalg.inv(srgb)@adapt@pro


def rgb_to_hsv(rgb):
    a=rows(rgb);hi,lo=a.max(1),a.min(1);d=hi-lo
    h=np.zeros(len(a));idx=a.argmax(1)
    for ch,num,off in [(0,a[:,1]-a[:,2],0),(1,a[:,2]-a[:,0],2),(2,a[:,0]-a[:,1],4)]:
        keep=(idx==ch)&(d>1e-14);h[keep]=num[keep]/d[keep]+off
    s=np.divide(d,hi,out=np.zeros_like(d),where=hi>1e-14)
    return np.column_stack([(h*60)%360,s,hi])


def hsv_to_rgb(hsv):
    h,s,v=rows(hsv).T;h=(h%360)/60;sector=np.floor(h).astype(int);f=h-sector
    p,q,t=v*(1-s),v*(1-s*f),v*(1-s*(1-f))
    choices=np.stack([np.column_stack(x) for x in [(v,t,p),(q,v,p),(p,v,t),(p,q,v),(t,p,v),(v,p,q)]])
    return choices[sector,np.arange(len(h))]


def validate_space(key):
    if key not in _PROFILES: raise ValueError('Unsupported colour space: '+str(key))
    return key


@lru_cache(maxsize=8)
def _matrix(gamut):
    return rgb_xyz(_PRIMARIES[gamut],(.3127,.3290))


def _encode(v, curve):
    if curve=='linear':return v
    if curve=='srgb':return srgb_encode(v)
    if curve=='rec709':return np.where(v<.018,4.5*v,1.099*np.maximum(v,0)**.45-.099)
    if curve=='gamma24':return np.sign(v)*np.abs(v)**(1/2.4)
    if curve=='adobe':return np.sign(v)*np.abs(v)**(256/563)
    if curve=='slog3':return np.where(v>=.01125,(420+261.5*np.log10(np.maximum((v+.01)/.19,1e-30)))/1023,(95+v*(171.2102946929-95)/.01125)/1023)
    raise ValueError(curve)


def _decode(v, curve):
    if curve=='linear':return v
    if curve=='srgb':return srgb_decode(v)
    if curve=='rec709':return np.where(v<.081,v/4.5,((np.maximum(v,0)+.099)/1.099)**(1/.45))
    if curve=='gamma24':return np.sign(v)*np.abs(v)**2.4
    if curve=='adobe':return np.sign(v)*np.abs(v)**(563/256)
    if curve=='slog3':return np.where(v>=171.2102946929/1023,10**((v*1023-420)/261.5)*.19-.01,(v*1023-95)*.01125/(171.2102946929-95))
    raise ValueError(curve)


def convert_space(values, source='srgb', destination='srgb'):
    validate_space(source);validate_space(destination);values=rows(values)
    if source==destination:return values.copy()
    sc,sg=_PROFILES[source];dc,dg=_PROFILES[destination]
    with np.errstate(over='ignore',invalid='ignore'):
        linear=_decode(values,sc)
        if sg!=dg:linear=linear@np.linalg.solve(_matrix(dg),_matrix(sg)).T
        result=_encode(linear,dc)
    if not np.isfinite(result).all():raise ValueError('Colour-space conversion overflow; check LUT encoding and range')
    return result

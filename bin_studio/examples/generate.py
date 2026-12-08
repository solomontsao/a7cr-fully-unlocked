"""Original deterministic conversion fixtures, unrelated to commercial presets.

Generate with: python -m bin_studio.examples.generate NEW_OUTPUT_DIRECTORY
The output directory must not already exist. No camera or SD access.
"""
from __future__ import annotations
import argparse
import itertools
from pathlib import Path
import struct


def _cube(size, title, slope=(1.,1.,1.), lift=(0.,0.,0.)):
    lines=['# Original synthetic test fixture; input sRGB; output sRGB.',
           '# No camera calibration or photographic recommendation.',
           'TITLE "'+title+'"',f'LUT_3D_SIZE {size}','DOMAIN_MIN 0 0 0','DOMAIN_MAX 1 1 1']
    for b,g,r in itertools.product(range(size),repeat=3):
        rgb=(r/(size-1),g/(size-1),b/(size-1))
        lines.append(' '.join(format(slope[i]*rgb[i]+lift[i],'.10f') for i in range(3)))
    return ('\n'.join(lines)+'\n').encode('ascii')


def _dcp():
    # An appearance-only TIFF/DCP fixture: no donor/sensor matrices or RAW
    # calibration claims. Value-major, then hue, then saturation samples.
    look=[]
    for hue_shift in (-2.,1.,2.,-1.,-2.,1.):
        for saturation in (0.,.5,1.):
            look.extend((hue_shift*saturation,1+.04*saturation,1.))
    title=b'A7CR BIN Studio synthetic appearance\0'
    tags=[(50936,2,len(title),title),
          (50940,11,6,struct.pack('<6f',0.,0.,.5,.53,1.,1.)),
          (50981,4,3,struct.pack('<3I',6,3,1)),
          (50982,11,len(look),struct.pack('<%df'%len(look),*look)),
          (51108,4,1,struct.pack('<I',0))]
    result=bytearray(8+2+12*len(tags)+4)
    struct.pack_into('<2sHIH',result,0,b'II',0x4352,8,len(tags))
    for index,(tag,kind,count,payload) in enumerate(tags):
        entry=10+12*index
        struct.pack_into('<HHI',result,entry,tag,kind,count)
        if len(payload)<=4:
            result[entry+8:entry+12]=payload.ljust(4,b'\0')
        else:
            result.extend(bytes((-len(result))%4))
            struct.pack_into('<I',result,entry+8,len(result))
            result.extend(payload)
    return bytes(result)


def example_files():
    """Return all original sample bytes; no file access or optional libraries."""
    return {'identity.cube':_cube(2,'Synthetic identity'),
            'mild-warm.cube':_cube(9,'Synthetic mild warm',(.98,.99,.97),(.012,.004,.008)),
            'appearance-look-tone.dcp':_dcp()}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    args=parser.parse_args(argv)
    args.output.mkdir(parents=False,exist_ok=False)
    for name,raw in example_files().items():
        (args.output/name).write_bytes(raw)
    print('Generated three original synthetic fixtures in '+str(args.output))


if __name__=='__main__':main()

"""Decode a locally saved 32-byte A7CRIC02 diagnostic; never read a device."""
import argparse
import json
from pathlib import Path
import struct
import zlib

def inspect(path):
    data=Path(path).read_bytes()
    if len(data)!=32 or data[:8]!=b'A7CSYN02' or struct.unpack_from('<I',data,8)[0]!=2:
        raise ValueError('Not an A7CRIC02 32-byte result')
    if zlib.crc32(data[:28])!=struct.unpack_from('<I',data,28)[0]:
        raise ValueError('Result CRC mismatch')
    status,changed,count=struct.unpack_from('<iII',data,12)
    if count!=71 or changed>71:raise ValueError('Unexpected target count')
    return {'ok':status==0,'status':status,'changed':changed,'targets':count,
        'meaning':'File synchronization completed' if status==0 else 'Synchronization stopped; preserve files and journal for diagnosis',
        'camera_io':False,'ui_and_capture_acceptance':'not established by this record'}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('result',type=Path)
    print(json.dumps(inspect(parser.parse_args().result),indent=2))

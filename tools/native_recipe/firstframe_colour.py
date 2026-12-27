"""R2 six-slot delivery data and independent desktop accounting.

The optional local survey reads five ordinary application interfaces and the
same numerical permutation in three known test inputs. It never runs any
camera code, extracts a program, or infers receiver capabilities from a file.
"""
from __future__ import annotations

from collections import Counter
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryDirectory

from .continuity_isp_audit import CODES, PAYLOADS, SOURCE
from .continuity_isp_route_audit import validate_route
from tools.sd_lut.a7cr6 import table_decode
from tools.sd_lut.native_bin import NativeBIN

ROOT=Path(__file__).resolve().parents[2]
ARCHIVE=ROOT/'docs/validation/sd260-firstframe'
PACKAGE=ROOT/'docs/examples/sd260/A7CR6.BIN'
PREVIOUS=ROOT/'docs/validation/sd260-continuity/isp-route-pressure.json'
ORDER='7073168e25aad9fbb9c6924dad4ebdbd1ac187a7807ebdabbc04bfb47bb49bc1'
INPUTS={
    '211':'7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306',
    '253':'1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c',
    '270':'1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943',
}
AP='10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a'
EXPORTS=('appFw.so','libInfraAvbbc.so','libInfraInterchipDatatrans.so',
         'dataflowInfraFramework.so','libDmacController.so')
SEARCH={'table':'LUT|Lut|_lut|ColorTable|ColourTable|ActiveTable|ActiveBank',
        'gamma':'Gamma','isp_or_latch':'(?<![dD])(ISP|Isp)|Latch','reset':'Reset'}
SCOPE=dict(physical_completion=False,physical_reset=False,physical_consumption=False,
           camera_io=False,authorized_to_skip_upload=False,hardware_timing=False,installable=False)


def require(ok,why):
    if not ok:
        raise ValueError(why)


def sha(buf):
    return hashlib.sha256(buf).hexdigest()


def permutation():
    """5 by 9 by 9. Group slow, middle and fast coordinates by parity."""
    def key(i):
        z,yx=divmod(i,81)
        y,x=divmod(yx,9)
        return (z%2,y%2,x%2,z,y,x)
    dest=[0]*405
    for output,source in enumerate(sorted(range(405),key=key)):
        dest[source]=output
    require(sha(struct.pack('<405H',*dest))==ORDER,'Parity mapping')
    return tuple(dest)


def expand(raw,strength=0):
    """0 is the unscaled A7CR reference. 1..7 are experimental test variants."""
    require(type(strength) is int and 0<=strength<8,'Strength outside 0..7')
    planes=table_decode(raw)
    words=[0]*405
    for i,dest in enumerate(permutation()):
        for plane,shift in zip(planes,(22,12,2),strict=True):
            v=plane[i]
            if strength:
                v=v*strength//8
            words[dest]|=(v&127)<<shift
    return struct.pack('<405I',*words)


def grids(raw):
    doc=NativeBIN.parse(raw)
    require((doc.format_version,doc.native_contract)==(8,2),'Only v8 revision 2')
    return tuple(slot[0] for slot in doc.legacy.tables)


def review_bin(raw):
    """Derive six application-side table digests, including empty slots."""
    tables=grids(raw)
    return dict(format=8,revision=2,bin_sha256=sha(raw),mapping_sha256=ORDER,
                native_mask=NativeBIN.parse(raw).active_mask,
                slots=[dict(slot=i+1,grid_sha256=sha(g),payload_sha256=sha(expand(g)))
                       for i,g in enumerate(tables)],**SCOPE)


def sample():
    data=PACKAGE.read_bytes()
    require(sha(data)==SOURCE,'Sample changed')
    tables=grids(data)
    require(tuple(sha(expand(g)) for g in tables)==PAYLOADS,'Previous CPU evidence')
    return b''.join(tables)+b''.join(expand(g,l) for g in tables for l in range(8))


def inspect_local(extracted,cp253,cp270,reference):
    """Optional local corroboration. No original file content is returned."""
    from elftools.elf.elffile import ELFFile
    extracted=Path(extracted)
    names={}
    for name in EXPORTS:
        f=extracted/'cnflasha15/root/lib'/name
        with f.open('rb') as stream:
            section=ELFFile(stream).get_section_by_name('.dynsym')
            syms=[s.name for s in section.iter_symbols()
                  if s.entry.st_info.type=='STT_FUNC'
                  and s.entry.st_info.bind in ('STB_GLOBAL','STB_WEAK')
                  and s.entry.st_shndx!='SHN_UNDEF'
                  and s.entry.st_other.visibility in ('STV_DEFAULT','STV_PROTECTED')]
        groups={k:sorted(x for x in syms if re.search(pat,x)) for k,pat in SEARCH.items()}
        names[name]=dict(sha256=sha(f.read_bytes()),defined_dynamic_functions=len(syms),
                         matches={k:len(x) for k,x in groups.items()},
                         grouping_sha256=sha(json.dumps(groups,sort_keys=True).encode('ascii')))
    require(names['appFw.so']['sha256']==AP,'Expected Studio 2.11 AP')
    ordered=struct.pack('<405H',*permutation())
    cpu={}
    for version,path in [('211',extracted/'cnflasha8/root/cpapp-b.bin'),
                         ('253',Path(cp253)), ('270',Path(cp270))]:
        data=path.read_bytes()
        require(sha(data)==INPUTS[version],'Unexpected comparison input')
        # Location of the numeric grid permutation in the existing R2 oracle.
        observed=data[0xEC6A2C-0x108000:][:810]
        require(observed==ordered,'Grid layout differs')
        cpu[version]=dict(sha256=sha(data),mapping_sha256=sha(observed))
    upstream={name:sha((Path(reference)/'firmware/r5/cp'/name).read_bytes())
              for name in ('grid.c','receive.c','submit.c')}
    return dict(schema='sd260-firstframe-interface-1',inputs=cpu,interfaces=names,patterns=SEARCH,
                expanded=review_bin(PACKAGE.read_bytes()),
                r5_commit='a6dec4bce5acfb8f12c6cd87169fda7704564b2a',r5_sources=upstream,
                receiver_identity_established=False,**SCOPE)


# N = delegate a full transfer to the original controller. U = separately
# monitored upload. H = fresh hold through terminal. Each row is one slot.
EXPECTED={
    'absent': ('N'*17,0,0,0,0,0),
    'stable': ('NNNU'+'H'*13,1,0,0,0,0),
    'once': ('NNNUHHHHU'+'H'*8,2,0,1,0,0),
    'reset': ('NNNUHHHHU'+'H'*8,2,1,0,1,0),
    'every-loss': ('NNNUU'+'N'*12,0,0,2,0,0),
    'reset-edge': ('NNNUHHHHU'+'H'*8,2,1,0,1,1),
    'online': ('NNNNU'+'H'*12,1,0,0,0,0),
    'all': ('UUUU'+'H'*13,1,0,0,0,0),
    'photo': ('NNNUHHHHU'+'H'*8,2,0,1,0,0),
    'every-reset': ('NNNU'+'N'*13,0,2,0,13,0),
    'rotate': ('UUUU'+'H'*13,4,0,0,0,0),
    'force': ('NNNU'+'N'*13,0,0,1,0,0),
}
SOURCES=(
    'tools/native_recipe/firstframe_colour.c','tools/native_recipe/firstframe_colour.h',
    'tools/native_recipe/continuity_sink.c','tools/native_recipe/continuity_sink.h',
    'tools/native_recipe/continuity_isp.c','tools/native_recipe/continuity_isp.h',
    'tools/native_recipe/colour_receipt.h','tests/sd260_firstframe_colour.c',
)
BUILDS=('O0','O2','Os')
ARCHIVE_FILES=('colour-interfaces.json','colour-measurements.txt')
# Separate pin for the scope and exact numerical inputs of the optional survey.
INTERFACE_HASH='84862447a20583799a992597230f4de056a903cfff3e1759a2b0511bbebb0e38'


def dump(obj):
    return json.dumps(obj,indent=2,sort_keys=True,allow_nan=False)+'\n'


def accounting(measurements):
    """Reconcile each slot and compare both byte conventions."""
    rows=measurements.splitlines()
    original=validate_route(json.loads(PREVIOUS.read_bytes()))['cases']
    require(len(rows)==6*len(EXPECTED)+2,'Unexpected sample count')
    totals={name:Counter() for name in EXPECTED}
    for nr,row in enumerate(rows[:-2]):
        index,case=divmod(nr,len(EXPECTED))
        name=tuple(EXPECTED)[case]
        actions,reads,fences,losses,resets,retries=EXPECTED[name]
        u,h=actions.count('U'),actions.count('H')
        terminals=u+h
        queries=terminals+retries
        values=(index+1,name,actions,queries,u,reads,fences,terminals,losses,resets,
                retries,terminals)
        require(row==' '.join(map(str,values)),'Unexpected path, callback or order at row '+str(nr+1))
        raw=(17-h)*1620
        prior=raw+60*queries+32*u+1652*reads
        # Extra model messages: 28B terminal request, 36B reply, 4B observer
        # sample. One 32B statement and observer sample per checked barrier.
        # Include the initial sequence sample on every enabled session.
        extra=68*terminals+36*fences+4*int(name!='absent')
        totals[name].update(uses=17,uploads=17-h,original=17-h-u,guarded=u,holds=h,
                            queries=queries,readbacks=reads,fences=fences,terminals=terminals,
                            resets=resets,loss_events=losses,retries=retries,
                            write_bytes=raw,comparable_bytes=prior,additional_bytes=extra,
                            modeled_bytes=prior+extra)
    require(rows[-2]=='controls 2317 19','Fault coverage')
    require(rows[-1]=='histories 262144 1070488 406520 95856 79235','State coverage')
    for case,values in totals.items():
        values['saved_bytes']=totals['absent']['modeled_bytes']-values['modeled_bytes']
        if case in original:
            values['previous_bytes']=original[case]['total_bytes']
        require(values['original']+values['terminals']==102 and
                values['uploads']+values['holds']==102,'Consumption accounting')
    return {k:dict(v) for k,v in totals.items()}


def validate_interface(raw):
    require(sha(raw)==INTERFACE_HASH,'Interface report differs')
    record=json.loads(raw)
    require(record['expanded']==review_bin(PACKAGE.read_bytes()) and
            record['inputs']=={k:dict(sha256=v,mapping_sha256=ORDER) for k,v in INPUTS.items()} and
            record['patterns']==SEARCH and set(record['interfaces'])==set(EXPORTS) and
            record['interfaces']['appFw.so']['sha256']==AP,'Imaging inputs differ')
    total=Counter()
    count=0
    for entry in record['interfaces'].values():
        total.update(entry['matches'])
        count+=entry['defined_dynamic_functions']
    require(count==5487 and dict(total)==dict(table=0,gamma=3,isp_or_latch=0,reset=8),
            'Export coverage')
    return dict(records=count,files=len(EXPORTS),matches=dict(total),inputs=len(INPUTS),
                matched_table_digests=len(PAYLOADS),r5_commit=record['r5_commit'],
                receiver_identity_established=False)


def reference():
    interfaces,measured=((ARCHIVE/x).read_bytes() for x in ARCHIVE_FILES)
    return dict(schema='sd260-r2-colour-1',format=8,revision=2,source_bin=SOURCE,
                payloads=dict(zip(CODES,PAYLOADS,strict=True)),mapping_sha256=ORDER,
                source_sha256={k:sha((ROOT/k).read_bytes()) for k in SOURCES},
                fixture_sha256=sha(sample()),interfaces=validate_interface(interfaces),
                builds={k:sha(measured) for k in BUILDS},cases=accounting(measured.decode('ascii')),
                pressure_samples=72,negative_sessions=2317,other_sessions=19,
                histories=dict(sequences=262144,steps_per_history=6,native=1070488,
                               monitored_full=406520,held=95856,cancelled_retry=79235),
                software_events=True,scheduled_by_host=True,hardware_bandwidth=False,**SCOPE)


def review():
    """Public check. The original inputs and compiler are unnecessary here."""
    actual=reference()
    require(dump(actual).encode('ascii')==(ARCHIVE/'colour-summary.json').read_bytes(),
            'Colour result or bindings differ')
    return actual


def exercise(cc):
    """Build only authored, ordinary C components and replay the R2 samples."""
    runs={}
    with TemporaryDirectory(prefix='r2-colour-') as tmp:
        source=Path(tmp)/'inputs.bin'
        source.write_bytes(sample())
        for build in BUILDS:
            program=Path(tmp)/('colour-'+build)
            cmd=[cc,'-std=c11','-Wall','-Wextra','-Werror','-pedantic','-'+build,
                 *(str(ROOT/n) for n in SOURCES if n.endswith('.c')),'-o',str(program)]
            subprocess.run(cmd,check=True,timeout=90)
            data=subprocess.check_output([str(program),str(source)],timeout=90)
            accounting(data.decode('ascii'))
            runs[build]=data
    require(len(set(runs.values()))==1,'Compiler settings produced different results')
    return runs[BUILDS[0]]


def main():
    cli=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    mode=cli.add_mutually_exclusive_group()
    mode.add_argument('--bin',type=Path,help='Inspect one v8 revision 2 file on the host')
    mode.add_argument('--cc',help='Also rebuild and run the host C tests with this compiler')
    mode.add_argument('--local',nargs=4,type=Path,metavar=('EXTRACTED','CP253','CP270','R5'),
                      help='Optional numeric and public-symbol survey using pinned local inputs')
    args=cli.parse_args()
    if args.bin:
        result=review_bin(args.bin.read_bytes())
    else:
        result=review()
        if args.cc:
            require(exercise(args.cc)==(ARCHIVE/'colour-measurements.txt').read_bytes(),
                    'Replay differs')
        if args.local:
            validate_interface(dump(inspect_local(*args.local)).encode('ascii'))
    print(dump(result),end='')


if __name__=='__main__':
    main()

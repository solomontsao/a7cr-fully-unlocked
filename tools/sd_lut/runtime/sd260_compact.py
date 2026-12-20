"""Compose the existing guard and AP publisher with compact language names.

No firmware image is read or produced. The original sources stay unchanged.
The factory queues the complete callback compiled from this source. Its
capture service, identity and private storage have no device binding.
The inherited guard preserves both internal diagnostics but leaves the
optional SD log unchanged; it cannot cancel a blocked SDK operation.
"""
from hashlib import sha256
import re

from .sd260_guard import SOURCE, worker_source as guarded_source


LANGUAGES_SHA = '92462ff51c41db4fb654dcbfc83b5f08e041a88af9e46c50c996b9fb53a560bc'


def language_names():
    raw = (SOURCE/'languages.c').read_bytes()
    if sha256(raw).hexdigest() != LANGUAGES_SHA:
        raise ValueError('Unreviewed language name table')
    names = re.findall(r'^ "([a-z_]+\.uxc)",$', raw.decode('ascii'), re.MULTILINE)
    if len(names) != 68 or any(len(n) >= 42 for n in names):
        raise ValueError('Expected 68 bounded names')
    stems = []
    for i in range(0, 68, 2):
        match = re.fullmatch(r'string_([a-z]+)_horizontal\.uxc', names[i])
        if match is None or names[i+1] != 'string_'+match[1]+'_vertical.uxc':
            raise ValueError('Unexpected orientation pair')
        stems.append(match[1])
    if len(set(stems)) != 34:
        raise ValueError('Repeated language stem')
    return tuple(names), tuple(stems)


def storage():
    names, stems = language_names()
    data = b''.join(s.encode('ascii')+b'\0' for s in stems)
    offsets = []
    at = 0
    for stem in stems:
        offsets.append(at)
        at += len(stem)+1
    assert len(data)==at and at < 65536
    strings = 'string_', '_horizontal.uxc', '_vertical.uxc'
    return dict(original_bytes=68*42,stem_bytes=len(data),offset_bytes=2*len(offsets),
                shared_string_bytes=sum(len(s)+1 for s in strings),names=len(names),
                stem_hex=data.hex(),offsets=offsets)


def compact_path():
    table = storage()
    data = bytes.fromhex(table['stem_hex'])
    # Emit numeric bytes, so an input string cannot change the C program.
    decl = 'static const unsigned char compact_stems[]={' + ','.join(map(str,data)) + '};\n'
    decl += 'static const unsigned short compact_offsets[]={' + ','.join(map(str,table['offsets'])) + '};\n'
    return decl + '''
static void compact_append(char *out,u32 *pos,const char *src){
 while(*src)out[(*pos)++]=*src++;
}
static void path_for(u32 index,u32 kind,char*out){
 if(index==70&&kind){const char*p=kind==1?"/usr/share/app/.a7cr-sync2-cp.stage":"/usr/share/app/.a7cr-sync2-cp.back";cp((u8*)out,(const u8*)p,slen(p)+1);return;}
 u32 pos=0;compact_append(out,&pos,index==70?"/cp/":"/usr/share/app/");
 if(kind)out[pos++]='.';
 if(index<68){
  compact_append(out,&pos,"string_");
  compact_append(out,&pos,(const char*)compact_stems+compact_offsets[index/2]);
  compact_append(out,&pos,index&1?"_vertical.uxc":"_horizontal.uxc");
 }else{
  const char*name=index==68?"image_00_32_IPSX.uxc":index==69?"image_01_32_IPSX.uxc":"cpapp-b.bin";
  compact_append(out,&pos,name);
 }
 if(kind)compact_append(out,&pos,kind==1?".a7s2-stage":".a7s2-back");
 out[pos]=0;
}
'''


def worker_source(*, compact=True):
    if type(compact) is not bool:
        raise TypeError('compact must be boolean')
    text = guarded_source()
    def replace(old,new):
        nonlocal text
        if text.count(old)!=1:
            raise ValueError('Unexpected composition boundary')
        text=text.replace(old,new)
    language_names()  # Pin the same table in both builds.
    if compact:
        replace('extern __attribute__((visibility("hidden"))) const char a7cr_languages[68][42];','')
        begin=text.index('static void path_for(')
        end=text.index('static int transfer(',begin)
        replace(text[begin:end],compact_path())
    replace('__attribute__((section(".entry"))) void *a7cr_sync_entry(void *unused) {',
            'static __attribute__((noinline)) void *guarded_callback(void *unused) {')
    return text+'\n#include "sd260_compact.c"\n'

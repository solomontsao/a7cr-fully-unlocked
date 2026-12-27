"""One desktop link containing the delivery, colour, cleanup and batch APIs."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

from tools.native_recipe import firstframe_continuous as ledger

HERE=Path(__file__).resolve().parent
SRC=HERE.parent/'tools'/'native_recipe'
CC=shutil.which('clang' if os.name=='nt' else 'cc')
PARTS=('colour_handoff','continuity_isp','continuity_sink','firstframe_colour',
       'firstframe_budget','firstframe_drain','firstframe_batch','firstframe_notify',
       'firstframe_post','firstframe_progress','firstframe_stream_copy')


def playback():
    data=ledger.read(ledger.DOC)
    ledger.verify(data)
    rows=[]
    for name in ledger.R2:
        trial=data['records'][name]
        plan=trial['series']['schedule']
        prep=trial['taps']['preparation'][0]
        first=plan['offers'][0]
        bank=plan['banks'][-1]
        rows.append(' '.join(map(str,[*first,*bank[:6],prep['results'][-1]])))
    return '\n'.join(rows)+'\n'


class Link(unittest.TestCase):
    def test_all_application_objects(self):
        self.assertTrue(CC,'a C11 compiler is required')
        with tempfile.TemporaryDirectory(prefix='sd260-joint-') as d:
            root=Path(d)
            exe=root/('app.exe' if os.name=='nt' else 'app')
            flags=[CC,'-std=c11','-Wall','-Wextra','-Werror','-O2','-I',str(SRC)]
            objects=[]
            for part in ('firstframe_post','firstframe_progress'):
                target=root/(part+('-ap.obj' if os.name=='nt' else '-ap.o'))
                subprocess.run([*flags,'-DHANDOFF_AP=1','-c',str(SRC/(part+'.c')),
                                '-o',str(target)],check=True,cwd=root,timeout=60)
                objects.append(str(target))
            sources=[str(SRC/(s+'.c')) for s in PARTS]
            subprocess.run([*flags,*sources,*objects,str(HERE/'sd260_firstframe_link.c'),
                            '-o',str(exe)],check=True,cwd=root,timeout=120)
            data=playback()
            r=subprocess.run([str(exe)],input=data,capture_output=True,text=True,
                             cwd=root,check=True,timeout=30)
            self.assertEqual(r.stdout.strip(),'two cleanup-only records, two full copies, no receiver')
            first,second=data.splitlines(keepends=True)
            self.assertNotEqual(first,second)
            for bad in (first.rsplit(' ',1)[0]+' 1\n'+second, first+first,second+first,
                        second+second,data+first,first,first+'4294967296 '+second):
                with self.subTest(data=bad):
                    r=subprocess.run([str(exe)],input=bad,capture_output=True,text=True,
                                     cwd=root,timeout=30)
                    self.assertEqual(r.returncode,1)
                    self.assertIn('check failed',r.stderr)


if __name__=='__main__':
    unittest.main()

"""Public, standard-library checks. No device or local fixture is used."""
import json
import struct
import unittest
from collections import Counter

from tools.native_recipe import firstframe_colour as m
from tools.sd_lut.native_bin import build, NativeBIN


def histories():
    """Aggregate independent state counts without simulating receiver code.

    State on each channel is (exposure to losses, observed successes). 0, 1,
    2, 3 successes mean absent, uploaded, held once, or amortized. The input
    alphabet is the order in the C workload. Counts include repeated prefixes.
    """
    cumulative=Counter()
    states=Counter({(0, 0, ((1,1),(0,0))):1})
    for step in range(6):
        result=Counter()
        for (ch0,streak0,prior),freq in states.items():
            for op in range(8):
                ch=ch0^(op==3)
                streak=streak0
                banks=list(prior)
                if op in (4,6):
                    banks[ch]=(banks[ch][0],0)
                if op==5:
                    banks=[(0,0),(0,0)]
                debt,ok=banks[ch]
                revoked=op==7 and streak<2 and ok and debt<2
                if op==2 or revoked:
                    banks=[(d,0) for d,_ in banks]
                    streak=min(streak+1,2)
                    ok=0
                if streak==2 or debt==2 or (not ok and debt):
                    method='native'
                    banks[ch]=(debt,0)
                elif op==1 or not ok:
                    method='monitored_full'
                    banks[ch]=(debt+1,1)
                else:
                    method='held'
                    ok=min(ok+1,3)
                    if ok==3:
                        debt=streak=0
                    banks[ch]=(debt,ok)
                result[ch,streak,tuple(banks)]+=freq
                suffixes=8**(5-step)
                cumulative[method]+=freq*suffixes
                if revoked:
                    cumulative['cancelled_retry']+=freq*suffixes
        states=result
    return dict(sequences=sum(states.values()),steps_per_history=6,**cumulative)


class Colour(unittest.TestCase):
    def test_reference(self):
        result=m.review()
        self.assertEqual((result['format'],result['revision']),(8,2))
        self.assertEqual(result['negative_sessions'],2317)
        self.assertEqual(result['pressure_samples'],72)
        self.assertEqual(result['other_sessions'],19)
        self.assertEqual(result['histories'],histories())
        for k in (*m.SCOPE,'hardware_bandwidth'):
            self.assertIs(result[k],False)
        self.assertIs(result['interfaces']['receiver_identity_established'],False)

    def test_r2_slots(self):
        out=m.review_bin(m.PACKAGE.read_bytes())
        self.assertEqual(out['native_mask'],63)
        self.assertEqual([x['slot'] for x in out['slots']],list(range(1,7)))
        self.assertEqual(tuple(x['payload_sha256'] for x in out['slots']),m.PAYLOADS)
        reset=m.review_bin(m.PACKAGE.with_name('six-reset-r2.BIN').read_bytes())
        self.assertEqual(reset['native_mask'],0)
        self.assertEqual(len(reset['slots']),6)
        for row in (out,reset):
            for field in m.SCOPE:
                self.assertIs(row[field],False)

    def test_formats(self):
        sample=m.PACKAGE.read_bytes()
        old=NativeBIN.parse(sample).legacy.raw
        for revision in (1,3):
            valid=build(old,[None]*6,native_contract=revision)
            self.assertEqual(NativeBIN.parse(valid).native_contract,revision)
            with self.assertRaisesRegex(ValueError,'Only v8 revision 2'):
                m.review_bin(valid)
        for wrong in (old,sample[:-1],sample+b'X',sample[:-1]+bytes((sample[-1]^1,))):
            with self.assertRaises(ValueError):
                m.review_bin(wrong)

    def test_layout(self):
        order=[z*81+y*9+x for group in range(8) for z in range(group//4,5,2)
               for y in range(group//2%2,9,2) for x in range(group%2,9,2)]
        self.assertEqual([m.permutation()[i] for i in order],list(range(405)))
        for bad in (-1,8,'0',True,0.0,None):
            with self.assertRaises(ValueError):
                m.expand(bytes(1215),bad)
        for bad in (bytes(1214),bytes(1216),b'@'+bytes(1214),bytes(1214)+b'\xbf'):
            with self.assertRaises(ValueError):
                m.expand(bad)
        planes=bytes([0xc0])*405+bytes([0x3f])*405+bytes([0xff])*405
        for strength,red,green in ((0,64,63),(1,120,7),(7,72,55)):
            word=(red<<22)|(green<<12)|(127<<2)
            self.assertEqual(m.expand(planes,strength),struct.pack('<I',word)*405)

    def test_interface_pins(self):
        raw=(m.ARCHIVE/'colour-interfaces.json').read_bytes()
        report=m.validate_interface(raw)
        self.assertEqual(report['records'],5487)
        self.assertEqual(report['matches'],dict(table=0,isp_or_latch=0,gamma=3,reset=8))
        self.assertEqual(report['inputs'],3)
        obj=json.loads(raw)
        obj['physical_reset']=True
        with self.assertRaises(ValueError):
            m.validate_interface(m.dump(obj).encode('ascii'))

    def test_path_and_counts(self):
        raw=(m.ARCHIVE/'colour-measurements.txt').read_text(encoding='ascii')
        rows=raw.splitlines()
        data=m.accounting(raw)
        self.assertEqual(data['stable']['modeled_bytes'],59760)
        self.assertEqual(data['absent']['modeled_bytes'],165240)
        self.assertEqual(data['absent']['uploads']/data['stable']['uploads'],4.25)
        self.assertEqual(data['reset-edge']['retries'],6)
        for case,record in data.items():
            self.assertEqual(record['uploads']+record['holds'],102)
            self.assertEqual(record['original']+record['terminals'],102)
            self.assertEqual(record['queries'],record['terminals']+record['retries'])
            expected=(1620*record['uploads']+60*record['queries']+32*record['guarded']
                     +1652*record['readbacks']+68*record['terminals']+36*record['fences']
                     +24*(case!='absent'))
            self.assertEqual(record['modeled_bytes'],expected)
        with self.assertRaises(ValueError):
            m.accounting('\n'.join(rows[1:]))
        with self.assertRaises(ValueError):
            m.accounting('\n'.join([rows[1],rows[0],*rows[2:]]))
        for n in range(len(rows)):
            changed=rows.copy()
            changed[n]=changed[n][:-1]+'X'
            with self.assertRaises(ValueError):
                m.accounting('\n'.join(changed))


if __name__=='__main__':
    unittest.main()

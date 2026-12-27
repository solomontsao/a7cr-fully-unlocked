"""Cross-process measurement and independent arithmetic for a fixed R2 load."""
from hashlib import sha256
import json
import unittest

from tests import sd260_firstframe_bus as bus

# One slot. Include both directions. The estimate counts complete exchanges
# from their independently specified sizes, including the closing message.
def counted(*ops):
    n={0:0,2:12,3:4,4:60,5:1620,6:32,7:1652,8:64,9:4,10:32,11:1620,12:1620,13:1620,14:1620}
    body=sum(n[x] for x in ops)
    return body,body+34*len(ops)


class IsolatedReceiver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=bus.measure()
        cls.groups={case:[r for r in cls.report['rows'] if r['case']==case]
                    for case in bus.TRIALS}

    def test_every_replay_matches(self):
        self.assertEqual(self.report,json.loads(bus.DOC.read_bytes()))
        page=bus.DOC.with_name('timeline.html').read_text(encoding='utf-8')
        marker='<script id="data" type="application/json">'
        self.assertEqual(page.count(marker),1)
        embedded=json.loads(page.split(marker)[1].split('</script>')[0])
        self.assertEqual(embedded['traffic'],self.report)
        self.assertEqual(embedded['queues'],json.loads(bus.DOC.with_name('continuous.json').read_bytes()))
        self.assertIsNone(self.report['actual_isp_bytes'])
        self.assertEqual(len(self.report['rows']),54)
        for group in self.groups.values():
            self.assertEqual([r['slot'] for r in group],list(range(1,7)))
            self.assertEqual(len({tuple(str(v) for k,v in r.items() if k!='slot') for r in group}),1)
            for r in group:
                self.assertFalse(r['hardware_completion'] or r['camera_io'])

    def test_six_distinct_inputs(self):
        raw=bus.PACKAGE.read_bytes()
        inputs=[bus.planes.independent(raw,i)[1][-1620:] for i in range(1,7)]
        self.assertEqual(len({sha256(t).digest() for t in inputs}),6)
        self.assertTrue(all(len(t)==1620 and any(t) for t in inputs))

    def test_same_work_and_counting(self):
        forced=[2,11,12,13]+[14]*14+[0]
        pre=[2,3,11,3,12,3,13]
        upload=[3,4,5,6,8,9]
        first=[3,4,7,8,9]
        hold=[3,4,8,9]
        stable=pre+upload+first+12*hold+[0]
        lost=pre+upload+first+hold+upload+first+9*hold+[0]
        reset=pre+upload+first+hold+[3,10,9]+upload[1:]+first+9*hold+[0]
        for name,seq,paths,amount,frame_bytes in [
            ('forced',forced,'N'*17,27540,28198),
            ('stable',stable,'NNNU'+'H'*13,6480,12314),
            ('loss',lost,'NNNUHHU'+'H'*10,8100,15720),
            ('reset',reset,'NNNUHHU'+'H'*10,8100,15824)]:
            with self.subTest(case=name):
                for r in self.groups[name]:
                    self.assertEqual((r['business_bytes'],r['application_frame_bytes']),counted(*seq))
                    self.assertEqual((r['transactions'],r['paths']),(len(seq),paths))
                    self.assertEqual((r['transfer_bytes'],r['application_frame_bytes']),(amount,frame_bytes))
                    self.assertEqual((r['receiver_actions'],r['pending'],r['unconfirmed']),(17,0,0))
                    self.assertTrue(r['all_confirmed'])
                    self.assertEqual(r['readbacks'],paths.count('U'))
                    self.assertEqual(r['barriers'],int(name=='reset'))
                    self.assertEqual(r['resets'],int(name=='reset'))
                    self.assertEqual(r['losses'],int(name=='loss'))
        self.assertEqual([sum(r['application_frame_bytes'] for r in self.groups[x])
                          for x in ('forced','stable','reset','loss')],[169188,73884,94944,94320])

    def test_missing_or_changed_bank_never_consumed(self):
        for case in ('vanish','changed'):
            for r in self.groups[case]:
                self.assertEqual((r['paths'],r['receiver_actions'],r['pending']),('NNNUHH',6,1))
                self.assertEqual(r['receiver_refusals'],[8])
                self.assertFalse(r['all_confirmed'])

    def test_stale_completion_after_reset_and_bad_fence(self):
        for case,uploads,pending in [('old-completion',2,1),('bad-barrier',1,0)]:
            for r in self.groups[case]:
                self.assertEqual((r['paths'],r['receiver_actions'],r['pending']),('NNNUHH',6,pending))
                self.assertEqual((r['resets'],r['uploads'],r['barriers']),(1,uploads,1))
                self.assertFalse(r['all_confirmed'])

    def test_unconfirmed_terminal_must_not_retry(self):
        for r in self.groups['old-end']:
            self.assertEqual((r['receiver_actions'],r['paths'],r['unconfirmed']),(7,'NNNUHH',1))
            self.assertFalse(r['all_confirmed'])
            self.assertEqual(r['uploads'],1)


if __name__=='__main__':
    unittest.main()

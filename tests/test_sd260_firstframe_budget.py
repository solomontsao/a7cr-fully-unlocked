"""Independent checks of the host recovery budget. Standard library only."""
import unittest

from tools.native_recipe import firstframe_budget as m


class Budget(unittest.TestCase):
    def test_reconcile(self):
        data = m.review()
        self.assertEqual((data['format'], data['revision']), (8,2))
        self.assertEqual(len(data['cases']),12)
        for name,group in data['cases'].items():
            for row in group.values():
                with self.subTest(name=name,mode=row['end_state']):
                    self.assertEqual(row['queries'], row['consumed']+row['retries'])
                    self.assertEqual(row['terminals'], row['consumed'])
                    self.assertEqual(row['consumed'], row['holds']+row['completions'])
                    self.assertEqual(row['writes']+row['holds'], row['width']*row['publications'])
                    total = 405*4*row['writes'] + 60*row['queries'] + 32*row['completions']
                    total += 1652*row['readbacks'] + 36*row['fences'] + 68*row['terminals']
                    total += row['confirmation_bytes'] + 4*('unavailable' not in name)
                    self.assertEqual(row['modeled_bytes'],total)
        self.assertEqual(len(set(data['compiler_outputs'].values())),1)

    def test_no_provider(self):
        data = m.review()['cases']
        for case in ('unavailable','long-unavailable'):
            for row in data[case].values():
                self.assertEqual(row['writes'],row['width'])
                self.assertEqual(row['modeled_bytes'],row['width']*1620)
                for field in ('holds','queries','completions','readbacks',
                              'fences','terminals','confirmation_bytes','consumed'):
                    self.assertEqual(row[field],0)
        self.assertEqual(data['long']['optional']['modeled_bytes'],532072)
        self.assertEqual(data['long-unavailable']['optional']['modeled_bytes'],6635520)
        self.assertEqual(data['long']['optional']['writes'],4)

    def test_counterfactuals(self):
        cases = m.review()['cases']
        expected = {
            'stable': (9960,9960), 'early': (29452,29464), 'two': (29488,29464),
            'paid': (13360,13360), 'loss': (27864,27864),
            'long-storm': (7052188,7052164), 'long-recovered': (2568232,7052164),
            'long-checked': (2568232,2568256), 'long-cycles': (5043716,5046788),
        }
        for name,pair in expected.items():
            with self.subTest(case=name):
                self.assertEqual(tuple(cases[name][s]['modeled_bytes']
                                       for s in ('controller','optional')),pair)
        self.assertEqual(cases['long-cycles']['optional']['confirmation_bytes'],128*2*12)
        self.assertEqual(cases['long-cycles']['optional']['retries'],128)
        self.assertEqual(cases['long-storm']['optional']['resets'],512)
        self.assertEqual(cases['long-checked']['optional']['consumed'],
                         cases['long-recovered']['controller']['consumed'])

    def test_controls_and_scope(self):
        data = m.review()
        c = data['controls']
        self.assertEqual(c['split_attempts'], 7*1652)
        self.assertEqual(c['split_attempts'], c['rejects']['split']+c['split_success'])
        self.assertEqual(c['stops'], 10160)
        self.assertEqual(c['stops'],sum(c['rejects'].values()))
        self.assertEqual(c['rejects']['ambiguous_after_action'],109)
        self.assertEqual(c['rejects']['checked_reentry'],18)
        for k in ('camera_io','platform_provider','physical_completion','physical_reset',
                  'hardware_bandwidth','authorized_to_skip_upload','installable','timing_bound'):
            self.assertIs(data[k],False)
            with self.subTest(scope=k), self.assertRaises(ValueError):
                m.validate(m.dump(dict(data,**{k:True})).encode('ascii'))
        with self.assertRaises(ValueError):
            m.plan('unknown',True)
        with self.assertRaises(ValueError):
            m.plan('unavailable',1)

    def test_corruption(self):
        data = m.review()
        data['cases']['early']['optional']['confirmation_bytes'] = 0
        with self.assertRaises(ValueError):
            m.validate(m.dump(data).encode('ascii'))
        with self.assertRaises(ValueError):
            m.validate(m.RECORD.read_bytes()[:-1])


if __name__ == '__main__':
    unittest.main()

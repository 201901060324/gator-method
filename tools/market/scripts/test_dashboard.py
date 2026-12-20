import unittest
import build_dashboard as view


class DashboardTests(unittest.TestCase):
    def test_future_independence(self):
        prices=[[100+i]*4 for i in range(22)]
        args=[10]*22
        before=view.features(prices,args,20)
        self.assertEqual(before,[round(500/115,6),20.0,0.0,before[3],0.0,0.0,1.0])
        prices[21]=[1]*4
        args[21]=None
        self.assertEqual(view.features(prices,args,20),before)

    def test_missing_values(self):
        p=[[100]*4 for _ in range(21)]
        self.assertIsNone(view.features(p,[1]*21,19))
        self.assertIsNone(view.features(p,[1]*20+[None],20)[-1])
        p[2][2]=None
        self.assertIsNone(view.features(p,[1]*21,20))

    def test_merge(self):
        d={('2015-01-05',c):(100,1) for c in view.CODES}
        self.assertEqual(view.merge(d,d),d)
        for partial in [{}, {**d, ('2015-01-05',view.CODES[0]):(99,1)}]:
            with self.assertRaises(ValueError):
                view.merge(d,partial)

    def test_safe_embedded_data(self):
        text=view.html({'sample':'</script><b>hello</b>'})
        self.assertNotIn('</script><b>hello',text)
        self.assertNotIn('@@DATA@@',text)

    def test_dates(self):
        if not view.EXT.exists():
            self.skipTest('仅本地有增量日线时执行')
        dates,p,a=view.dataset(view.EXT.read_text(encoding='utf-8'))
        self.assertEqual(dates,sorted(set(dates)))
        self.assertEqual(len(dates),len(a))
        self.assertTrue(all(p[-1]))
        self.assertTrue(any(x is None for x in a))


if __name__=='__main__':
    unittest.main()

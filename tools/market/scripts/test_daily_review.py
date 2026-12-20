"""收盘复盘测试。全程不联网。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily_review as dr
import review_market as md

DAY = '2026-12-18'


def snapshot():
    return dict(date=DAY, previous='2026-12-17', environment=dict(label=dr.UNKNOWN),
                changes={'sh000001': [0, -2.01]}, source='测试',
                warnings=[], calendar_checked=True)


def observation(**kw):
    return dict(date=DAY, source='测试', **kw)


class Rules(unittest.TestCase):
    def test_no_data(self):
        r = dr.evaluate(snapshot())
        self.assertEqual((r['confirmed'], r['possible']), (0, 5))
        self.assertEqual(r['ice'], dr.UNKNOWN)
        self.assertEqual(r['thresholds'], {'3': dr.UNKNOWN, '4': dr.UNKNOWN})

    def test_boundary_ice(self):
        snap = snapshot()
        obs = observation(micro_pct=-3, limit_down=31)
        self.assertEqual(dr.evaluate(snap, obs)['ice'], dr.YES)
        for field, v in [('micro_pct', -2.99), ('limit_down', 30)]:
            self.assertEqual(dr.evaluate(snap, {**obs, field:v})['ice'], dr.NO)
        snap['changes'][md.SH][1] = -2
        self.assertEqual(dr.evaluate(snap)['ice'], dr.NO)

    def test_unknown_not_zero(self):
        r = dr.evaluate(snapshot(), observation(broker_limit_up=1, resonance=True,
                                                 inflow='gradual', leader_spillover=False))
        self.assertEqual((r['confirmed'], r['possible']), (3,4))
        self.assertEqual(r['thresholds'], {'3': dr.YES, '4': dr.UNKNOWN})
        self.assertEqual(dr.evaluate(snapshot(), observation(inflow='pulse'))['possible'], 4)
        self.assertEqual(dr.evaluate(snapshot(), observation(inflow='unclear'))['possible'], 5)

    def test_thresholds(self):
        for lower in range(6):
            for upper in range(lower, 6):
                for k in (3, 4):
                    outcomes = {i >= k for i in range(lower, upper+1)}
                    expected = dr.UNKNOWN if len(outcomes)==2 else dr.state(outcomes.pop())
                    self.assertEqual(dr.threshold(lower, upper, k), expected)

    def test_basis(self):
        obs = dict(contract='IF测试', start=['10:00', 4000, 3970], end=['10:30', 4030, 4010])
        for spot, future, expected in [(4030,4010,dr.YES), (4010,3975,dr.NO), (3960,3959,dr.UNKNOWN)]:
            obs['end'][1:] = [spot, future]
            r = dr.evaluate(snapshot(), observation(basis_interval=obs))
            self.assertEqual(r['signals'][-1]['status'], expected)
        obs['end'][0]='09:59'
        with self.assertRaises(ValueError):
            dr.basis_interval(obs)

    def test_no_proxy(self):
        s = snapshot()
        s['changes'].update(sz399006=[5,-2], sh000300=[4,0], cs932000=[1,0], hkHSI=[3,-2])
        r = dr.evaluate(s)
        self.assertTrue(all(g['narrower'] for g in r['gaps']))
        self.assertEqual(r['signals'][0]['status'],dr.UNKNOWN)

    def test_validation(self):
        for bad in [dict(date=DAY), observation(resonance=0), observation(micro_pct=float('nan')),
                    observation(unknown=1), observation(broker_limit_up=True),
                    observation(limit_down=-1), observation(inflow='guess'),
                    {**observation(), 'date':'2026-12-17'}]:
            with self.assertRaises(ValueError):
                dr.evaluate(snapshot(), bad)
        with self.assertRaises(ValueError):
            dr.evaluate(dict(snapshot(), limit_down=10), observation(limit_down=12))

    def test_case(self):
        example = Path(__file__).resolve().parents[1]/'examples/review-2024-11-18.json'
        obs = json.loads(example.read_text(encoding='utf-8'))
        r = dr.evaluate(dict(snapshot(), date=obs['date']), obs)
        self.assertEqual(r['possible'],0)
        self.assertTrue(r['retrospective'])
        self.assertIn('事后套用',dr.render(r))


class Market(unittest.TestCase):
    sector = '证券Ⅱ (2 只)\n| code | name |\n| sh600001 | A |\n| sh600002 | B |'
    board = f'({DAY}) 共 1 只\n| code | LimitUpDays | TradeDate |\n| sh600001 | 1 | 20261218 |'

    def test_overlap(self):
        self.assertEqual(md.brokers(self.sector,self.board,DAY,1)['broker_limit_up'],1)
        other = self.board.replace('600001','600003')
        self.assertEqual(md.brokers(self.sector,other,DAY,1)['broker_limit_up'],0)

    def test_partial(self):
        for sec, rank, total in [(self.sector,self.board,2),(self.sector.replace('2 只','3 只'),self.board,1),
                                 (self.sector,self.board.replace('20261218','20261217'),1)]:
            with self.assertRaises(ValueError):
                md.brokers(sec, rank, DAY, total)

    def test_breadth(self):
        text = f'数据日期 `{DAY}`\n| indicator | value |\n| A股跌停股票数 | 0 |'
        self.assertEqual(md.breadth(text, DAY), 0)
        with self.assertRaises(ValueError):
            md.breadth(text, '2026-12-17')
        with self.assertRaises(ValueError):
            md.breadth('| downLimitCount | upLimitCount |\n| 22 | 57 |', DAY)

    def test_quote_timestamp(self):
        with patch.object(md,'westock',return_value='| code | time | price | prev_close |\n| hkHSI | 2026-12-17 | 101 | 100 |'):
            with self.assertRaises(ValueError):
                md.quote_change('hkHSI',DAY)

    def test_asof(self):
        data = {k: [dict(date='2026-09-'+d,last=i+1) for i,d in enumerate(['22','23','24','28'])]
                for k in md.bt.NAMES}
        row = md.index_snapshot(data,'2026-09-24')
        self.assertEqual(row['environment']['end'],'2026-09-24')
        self.assertEqual(row['changes'][md.SH][1],50)
        with self.assertRaises(ValueError):
            md.index_snapshot(data,'2026-09-25')
        data[md.SH].pop(1)
        with self.assertRaises(ValueError):
            md.index_snapshot(data,'2026-09-28')

    def test_preserve_cache(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(md,'CACHE',Path(tmp)):
            old=dict(snapshot(),limit_down=20,breadth_version=2)
            md.save(old)
            with self.assertRaises(ValueError):
                md.save(snapshot())
            self.assertEqual(md.offline(DAY),old)


if __name__ == '__main__':
    unittest.main()

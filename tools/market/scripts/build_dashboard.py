#!/usr/bin/env python3
"""生成无服务器、无外部依赖的本地市场复盘页。默认仅使用本地数据。"""
import argparse
import csv
from datetime import date, timedelta, datetime, timezone
import json
from math import isfinite
from pathlib import Path
from statistics import pstdev, mean
from tempfile import NamedTemporaryFile

import backtest_env as bt
import daily_review as review
import review_market as market
import is_trading_day as calendar

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'
EXT = ROOT / '.cache/gator-index-extension.txt'
CODES = ('sh000001','sz399006','sh000300','sh000852')
LABELS = ['上证指数','创业板指','沪深300','中证1000']


def parse_quotes(text):
    data = {}
    for row in market.table(text, {'code','date','last','amount'}):
        if row['code'] not in CODES:
            continue
        key = row['date'], row['code']
        date.fromisoformat(key[0])
        if key in data:
            raise ValueError(f'重复日线 {key}')
        price = float(row['last'])
        if not isfinite(price) or price <= 0:
            raise ValueError(f'无效收盘价 {key}')
        try:
            amount = float(row['amount'])
        except ValueError:
            amount = 0
        data[key] = (price, amount if isfinite(amount) and amount > 0 else None)
    return data


def merge(source, update):
    overlap = source.keys() & update.keys()
    if source and not all(any(k[1] == code for k in overlap) for code in CODES):
        raise ValueError('四指数必须均有重叠日期才能拼接')
    for key in overlap:
        if abs(source[key][0]-update[key][0]) > .001:
            raise ValueError(f'重叠收盘不一致 {key}')
    return {**source, **update}


def extension(day):
    if not calendar.check(day)['trading']:
        raise ValueError('请选择已收盘交易日')
    now = datetime.now(timezone(timedelta(hours=8)))
    if day > now.date() or (day == now.date() and now.hour < 17):
        raise ValueError('请在指定交易日北京时间 17 点后更新')
    start = date.fromisoformat(bt.FETCH[-1][1]) - timedelta(days=20)
    lines = []
    while start <= day:
        end = min(start+timedelta(days=175),day)
        raw = market.westock('kline', bt.CODES, '--period','day','--start',str(start),'--end',str(end))
        if not parse_quotes(raw):
            raise ValueError('没有取得新的指数数据')
        lines.extend(row for row in raw.splitlines() if row.startswith('|'))
        start = end + timedelta(days=1)
    return '\n'.join(lines)+'\n'


def dataset(extra):
    quotes = {}
    for a,b in bt.FETCH:
        segment = parse_quotes(bt.fetch(a,b,offline=True))
        if quotes.keys() & segment.keys():
            raise ValueError('原始行情文件日期范围重复')
        quotes.update(segment)
    if extra:
        quotes = merge(quotes, parse_quotes(extra))
    dates = sorted(day for day,code in quotes if code==CODES[0])
    if len(dates)<62 or any(bt.days(a,b)>bt.DAY_GAP for a,b in zip(dates,dates[1:])):
        raise ValueError('指数日历为空或有长时间断档')
    days = set(dates)
    for year in calendar.HOLIDAYS:
        d = max(date(year,1,1),date.fromisoformat(dates[0]))
        while d.year==year and str(d)<=dates[-1]:
            if calendar.check(d)['trading'] != (str(d) in days):
                raise ValueError(f'日线与交易日历不符 {d}')
            d += timedelta(days=1)
    prices = [[quotes.get((day,c),(None,None))[0] for c in CODES] for day in dates]
    amounts = [quotes[day,CODES[0]][1] for day in dates]
    if not all(prices[-1]):
        raise ValueError('末日四个指数未齐')
    return dates, prices, amounts


def features(prices, amounts, i):
    if i<20 or any(None in row for row in prices[i-20:i+1]):
        return None
    def ret(k, n):
        return (prices[i][k]/prices[i-n][k]-1)*100
    close = [p[0] for p in prices[i-20:i+1]]
    draw = (close[-1]/max(close)-1)*100
    vol = pstdev([(b/a-1)*100 for a,b in zip(close,close[1:])])
    values = [ret(0,5),ret(0,20),draw,vol,ret(1,5)-ret(0,5),ret(2,5)-ret(3,5)]
    money = amounts[i-19:i+1]
    ratio = mean(money[-5:])/mean(money) if all(money) else None
    return [round(x,6) for x in values]+[round(ratio,6) if ratio is not None else None]


def titles():
    # 仅本地公开对齐表标题和可靠本人来源标题。周末文章不倒贴到前一交易日。
    by_day = {}
    path = ROOT.parents[1] / '05-行情对齐/alignment.csv'
    if path.exists():
        with path.open(encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                if r['文章日期']==r['交易日']:
                    by_day.setdefault(r['交易日'], []).append(r['标题'])
    authored = {}
    with (ROOT/'titles.csv').open(encoding='utf-8') as f:
        for row in csv.DictReader(f):
            authored.setdefault(row['文章日期'], []).append(row['标题'])
    by_day.update(authored)
    return {d:{'names':list(dict.fromkeys(t)),'verified':d in authored}
            for d,t in by_day.items()}


def snapshots(days, prices, inputs):
    index = {d:i for i,d in enumerate(days)}
    output = {}
    for f in sorted(market.CACHE.glob('????-??-??.json')):
        d = f.stem
        if d not in index:
            continue
        p = inputs / f.name if inputs else None
        report = review.run_review(d, False, p if p and p.exists() else None)
        s = report['market']
        i = index[d]
        if i<1 or s['previous'] != days[i-1]:
            raise ValueError(f'{d} 前一交易日不一致')
        for k,code in enumerate(CODES):
            v = s['changes'][code][-1]
            if v is not None and abs(v-market.pct(prices[i][k],prices[i-1][k]))>.0001:
                raise ValueError(f'{d} 快照与日线不一致')
        report.pop('observations',None)
        output[d] = report
    return output


def html(model):
    encoded = json.dumps(model,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<','\\u003c')
    template = (WEB/'dashboard.html').read_text(encoding='utf-8')
    for name in ['dashboard.css','similarity.js','dashboard.js']:
        template=template.replace('@@'+name+'@@',(WEB/name).read_text(encoding='utf-8'))
    return template.replace('@@DATA@@',encoded)


def write(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(mode='w',dir=path.parent,delete=False,encoding='utf-8') as f:
        f.write(text)
    Path(f.name).replace(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--through',type=date.fromisoformat,help='联网更新四个指数至指定交易日')
    ap.add_argument('--inputs',type=Path,help='同日补录目录')
    ap.add_argument('--out',type=Path,default=ROOT/'市场观察站.html')
    args=ap.parse_args()
    if args.inputs and not args.inputs.is_dir():
        ap.error('补录目录不存在')
    if args.out.suffix.lower()!='.html' or args.out.resolve()==(WEB/'dashboard.html').resolve():
        ap.error('请另选 HTML 输出文件')
    if args.through:
        # 首次构建时获取基础日线，后续优先复用本地缓存。
        for a, b in bt.FETCH:
            bt.fetch(a, b)
    extra = EXT.read_text(encoding='utf-8') if EXT.exists() else ''
    if args.through:
        if extra and max(k[0] for k in parse_quotes(extra))>str(args.through):
            ap.error('更新日期早于已保存数据，未执行回退')
        extra = extension(args.through)
    dates,prices,amounts = dataset(extra)
    if args.through and dates[-1]!=str(args.through):
        ap.error('未取得指定日收盘')
    model = dict(dates=dates, prices=prices, labels=LABELS, codes=CODES,
                 features=[features(prices,amounts,i) for i in range(len(dates))],
                 reviews=snapshots(dates,prices,args.inputs), titles=titles())
    result=html(model)
    if args.through:
        write(EXT,extra)
    write(args.out,result)
    print(f"{dates[0]} ~ {dates[-1]} · {len(dates)} 个交易日 · {len(model['reviews'])} 份复盘 · {args.out}")


if __name__=='__main__':
    main()

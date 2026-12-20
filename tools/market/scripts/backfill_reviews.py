#!/usr/bin/env python3
"""按本地日历和四指数日线补齐收盘快照，默认仅列出缺口。"""
import argparse
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
import time

import build_dashboard as dashboard
import review_market as market

CN = timezone(timedelta(hours=8))


def plan(start, end, dates, cache, now):
    if start > end or start.isoformat() < dates[0] or end.isoformat() > dates[-1]:
        raise ValueError('请按先后顺序指定本地日线范围内的日期')
    if end > now.date() or (end == now.date() and now.hour < 17):
        raise ValueError('仅支持已收盘交易日，当天请在北京时间 17 点后补录')
    known = set(dates)
    missing = []
    day = start
    while day <= end:
        info = market.calendar.check(day)
        if not info['calendar_covered'] or info['trading'] != (str(day) in known):
            raise ValueError(f'{day} 缺少可靠的交易日历或日线')
        if info['trading'] and not (cache / f'{day}.json').exists():
            missing.append(str(day))
        day += timedelta(days=1)
    return missing


def fill(snap, quote, query):
    day = snap['date']
    for code, label in [('cs932000', '中证2000'), ('hkHSI', '恒生指数')]:
        try:
            snap['changes'][code] = [quote(code, d) for d in (snap['previous'], day)]
        except ValueError:
            snap['warnings'].append(f'{label} 两日报价不可用')
    market.add_breadth(snap, query)
    snap['source'] = 'WeStock 本地历史日线和指定交易日行情（事后补录）'
    snap['retrieved_at'] = datetime.now(CN).isoformat(timespec='seconds')
    return snap


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('start', type=date.fromisoformat)
    parser.add_argument('end', type=date.fromisoformat)
    parser.add_argument('--online', action='store_true', help='查指定日期公开行情并保存缺少的快照')
    args = parser.parse_args()
    ext = dashboard.EXT
    dates, prices, _ = dashboard.dataset(ext.read_text(encoding='utf-8') if ext.exists() else '')
    days = plan(args.start, args.end, dates, market.CACHE, datetime.now(CN))
    print(f'缺少 {len(days)} 份快照', *days)
    if not days or not args.online:
        return
    since = str(args.start - timedelta(days=200))
    data = {code: [dict(date=d, last=p[j]) for d,p in zip(dates,prices)
                   if since <= d <= days[-1] and p[j] is not None]
            for j, code in enumerate(dashboard.CODES)}
    quote = lru_cache(maxsize=8)(market.quote_change)
    failures = 0
    for day in days:
        snap = market.index_snapshot(data, day)
        if any(None in pair for pair in snap['changes'].values()) or 'direction_pct' not in snap['environment']:
            raise ValueError(f'{day} 指数历史覆盖不足')
        started = time.monotonic()
        fill(snap, quote, market.westock)
        if len(snap['warnings']) == 4:
            time.sleep(15)
            failures += 1
            print(day, '全部查询失败，跳过')
            if failures >= 3:
                raise ValueError('连续三天查询失败，已暂停，请检查行情服务')
            continue
        failures = 0
        if not (market.CACHE / f'{day}.json').exists():
            market.save(snap)
            print(day, snap.get('limit_down'), snap.get('broker_limit_up'), *snap['warnings'])
        time.sleep(max(0, 4.8 - (time.monotonic() - started)))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""六个历史区间的事件统计。用 --offline 只读本地缓存，--out 写出与公开版相同的报告。"""

from collections import Counter
from datetime import date
from pathlib import Path
from statistics import mean
import argparse
import math
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WESTOCK = os.path.expanduser("~/.local/bin/westock")
CACHE = os.path.join(ROOT, ".cache")
CODES = "sh000001,sz399006,sh000300,sh000852"

NAMES = {"sh000001": "上证", "sz399006": "创业板", "sh000300": "沪深300", "sh000852": "中证1000"}
ENV_LABEL = {
    "TREND": "增量全面市", "STRUCT_UP": "结构慢牛", "STRUCT_FLAT": "存量结构震荡",
    "BEAR": "熊市", "MIXED": "混沌",
}

WINDOWS = [
    ("2014-07~2015-06 牛市主升", "2014-07-01", "2015-06-12"),
    ("2015 全年(牛+股灾)", "2015-01-01", "2015-12-31"),
    ("2018 单边熊", "2018-01-01", "2018-12-31"),
    ("2021 结构分化", "2021-01-01", "2021-12-31"),
    ("2022 风格切换熊", "2022-01-01", "2022-12-31"),
    ("2026 结构慢牛(标定组)", "2026-01-01", "2026-09-29"),
]
# 环境分类需要窗口之前的样本，多拉两年做前置
FETCH = [("2013-01-01", "2016-12-31"), ("2017-01-01", "2023-12-31"), ("2024-01-01", "2026-09-29")]


# 长假期间可以没有交易周。异常长的空档不能充当相邻两个交易日或相邻两周。
DAY_GAP, WEEK_GAP = 12, 16


def days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def fetch(start, end, force=False, period="day", offline=False):
    path = Path(CACHE) / f"kline_{period}_{start}_{end}.txt"
    if path.exists() and not force:
        return path.read_text(encoding="utf-8")
    if offline:
        raise FileNotFoundError(f"离线模式缺少 {path.name}")
    result = subprocess.run(
        [WESTOCK, "kline", CODES, "--period", period, "--start", start, "--end", end],
        capture_output=True, text=True, timeout=180, check=True)
    rows = parse(result.stdout)
    if not all(rows.get(code) for code in NAMES):
        raise ValueError(f"{path.name} 返回的指数不全，未覆盖原缓存")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.stdout, encoding="utf-8")
    return result.stdout


def parse(*texts):
    """索引不重复，价格必须有效。换手无法取得时仍可使用该行收盘价。"""
    data = {code: [] for code in NAMES}
    for text in texts:
        for line in text.splitlines():
            cells = [x.strip() for x in line.strip().strip('|').split('|')]
            if cells[0] not in data:
                continue
            code, day = cells[:2]
            date.fromisoformat(day)
            close = float(cells[3])
            if not math.isfinite(close) or close <= 0:
                raise ValueError(f"{code} {day} 收盘价无效")
            try:
                ex = float(cells[8])
            except (IndexError, ValueError):
                ex = None
            data[code].append(dict(date=day, last=close, ex=ex))
    for code, rows in data.items():
        rows.sort(key=lambda row: row['date'])
        if len({row['date'] for row in rows}) != len(rows):
            raise ValueError(f"{code} 出现重复日期")
    return data


def to_weeks(daily):
    """同一 ISO 交易周取最后一个收盘。末周须有下周记录或以周五结束。"""
    weeks = []
    previous = None
    for row in daily:
        key = date.fromisoformat(row['date']).isocalendar()[:2]
        if key != previous:
            weeks.append(row)
            previous = key
        else:
            weeks[-1] = row
    if weeks and date.fromisoformat(weeks[-1]['date']).weekday() < 4:
        weeks.pop()
    return [dict(date=r['date'], last=r['last']) for r in weeks]


def prepare(data, raw_weeks):
    """上证日历对齐。周价格取日线，周换手只接受同日期且收盘一致的原始周线。"""
    sh = data['sh000001']
    dates = [r['date'] for r in sh]
    if (not dates or days(FETCH[0][0], dates[0]) > DAY_GAP
            or days(dates[-1], FETCH[-1][1]) > DAY_GAP
            or any(days(a, b) > DAY_GAP for a, b in zip(dates, dates[1:]))):
        raise ValueError("上证日历存在过长缺口，请检查日线覆盖范围")
    weeks = to_weeks(sh)
    daily, weekly = {}, {}
    for code in NAMES:
        prices = {r['date']: r['last'] for r in data[code]}
        quotes = {r['date']: r for r in raw_weeks[code]}
        daily[code] = []
        prev = None
        for day in dates:
            price = prices.get(day)
            change = (price / prev - 1) * 100 if prev and price else None
            daily[code].append(dict(date=day, last=price, chg=change))
            prev = price
        weekly[code] = []
        for week in weeks:
            day = week['date']
            price = prices.get(day)
            quote = quotes.get(day)
            ex = quote['ex'] if quote else None
            if not (price and ex and math.isfinite(ex) and ex > 0
                    and abs(quote['last'] - price) <= 0.02):
                ex = None
            weekly[code].append(dict(date=day, last=price, ex=ex))
    return daily, weekly


def classify_env(weeks300, weeks1000, lookback=20):
    """20 个周收益需要 21 个周收盘。两指数使用相同的交易周。"""
    other = {r['date']: r['last'] for r in weeks1000}
    result = []
    for i in range(lookback, len(weeks300)):
        window = weeks300[i-lookback:i+1]
        a = [r['last'] for r in window]
        b = [other.get(r['date']) for r in window]
        day = window[-1]['date']
        if (not all(a + b) or any(days(x['date'], y['date']) > WEEK_GAP
                                  for x, y in zip(window, window[1:]))):
            result.append((day, None, None, None))
            continue
        direction = ((a[-1] / a[0] - 1) + (b[-1] / b[0] - 1)) * 50
        opposite = sum((a[j]-a[j-1]) * (b[j]-b[j-1]) < 0
                       for j in range(1, len(a))) / lookback
        up = sum(x < y for x, y in zip(a, a[1:])) / lookback
        if direction <= -10 + 1e-10:
            env = "BEAR"
        elif direction >= 10 - 1e-10:
            env = "TREND" if up >= 0.60 else "STRUCT_UP"
        else:
            env = "STRUCT_FLAT" if opposite > 0.28 else "MIXED"
        result.append((day, env, direction, opposite))
    return result


def env_at(sequence, day):
    for end, env, _, _ in reversed(sequence):
        if end <= day:
            return env if days(end, day) <= WEEK_GAP else None
    return None


def zigzag(rows, th=0.08):
    """无方向时同时维护高低点。只返回起点和终点均已确认的波段。"""
    if not rows:
        return []
    high = low = rows[0]
    trend = 0
    pivots = []
    for row in rows[1:]:
        price = row['last']
        if price > high['last']:
            high = row
        if price < low['last']:
            low = row
        if trend <= 0 and price >= low['last'] * (1 + th) - 1e-10:
            pivots.append(low)
            high, trend = row, 1
        elif trend >= 0 and price <= high['last'] * (1 - th) + 1e-10:
            pivots.append(high)
            low, trend = row, -1
    return [(a['date'], b['date'], (b['last']/a['last']-1)*100)
            for a, b in zip(pivots, pivots[1:])]


def forward_prices(rows, i, horizon):
    """事件所属区间只限制 i，未来价格从完整日历取得。"""
    sample = rows[i:i+horizon+1]
    if len(sample) != horizon+1 or any(r['last'] is None for r in sample):
        return None
    return [r['last'] for r in sample]


def drawdowns(prices):
    """返回相对事件周的最低变化和含事件周的峰谷最大回撤。"""
    high = prices[0]
    worst = 0
    for price in prices[1:]:
        high = max(high, price)
        worst = min(worst, price/high - 1)
    return (min(prices[1:])/prices[0]-1)*100, worst*100


def turnover_signal(rows, i):
    if i < 60:
        return None
    values = [r['ex'] for r in rows[i-60:i+1]]
    if None in values:
        return None
    return values[-1] > sorted(values[:-1])[54]


def price_signal(a, b, signal):
    if a is None or b is None:
        return None
    if signal == 'S1':
        return a >= 2 and b >= 3
    if signal == 'S3':
        return a <= -2 and b <= -4
    if signal == 'S4':
        return abs(a-b) >= 2
    raise ValueError(signal)


def signal_table(rows, flags, envs, horizon):
    """同时显示同环境所有可评估日期的均值。缺输入、缺环境和右删失分别计数。"""
    yield '| 区间 | 环境 | 有效事件 | 事件均值 | 上涨占比 | 同环境均值 | 基准样本 |'
    yield '|---|---|---:|---:|---:|---:|---:|'
    notes = []
    for name, start, end in WINDOWS:
        groups = {}
        missing = unknown = short = 0
        for i, row in enumerate(rows):
            day = row['date']
            if not start <= day <= end:
                continue
            if flags[i] is None:
                missing += 1
                continue
            env = envs[day]
            if env is None:
                unknown += 1
                continue
            prices = forward_prices(rows, i, horizon)
            if not prices:
                short += int(flags[i])
                continue
            value = (prices[-1]/prices[0]-1)*100
            events, baseline = groups.setdefault(env, ([], []))
            baseline.append(value)
            if flags[i]:
                events.append(value)
        any_events = False
        for env, (events, baseline) in groups.items():
            if not events:
                continue
            any_events = True
            positive = sum(v > 0 for v in events) / len(events)
            yield (f'| {name} | {ENV_LABEL[env]} | {len(events)} | {mean(events):+.2f}% '
                   f'| {positive:.1%} | {mean(baseline):+.2f}% | {len(baseline)} |')
        if not any_events:
            status = '无可用样本' if not groups else '无有效事件'
            yield f'| {name} | {status} | — | — | — | — | — |'
        if missing or unknown or short:
            notes.append(f'{name} 缺输入 {missing} 期，缺环境 {unknown} 期，后续不足 {short} 次触发')
    if notes:
        yield ''
        yield '排除记录（按区间）'
        yield ''
        yield from ('- ' + n for n in notes)


def peak_table(weekly):
    yield '| 区间 | 指数 | 有效换手周 | 已观测峰值 | 峰值周 | 8 周内最低变化 | 最大回撤 |'
    yield '|---|---|---:|---:|---|---:|---:|'
    for name, start, end in WINDOWS:
        for code in ['sh000001', 'sz399006', 'sh000852']:
            rows = weekly[code]
            indices = [i for i, r in enumerate(rows) if start <= r['date'] <= end]
            valid = [i for i in indices if rows[i]['ex'] is not None]
            prefix = f'| {name} | {NAMES[code]} | {len(valid)}/{len(indices)} |'
            if not valid:
                yield prefix + ' 数据不足 | — | — | — |'
                continue
            k = max(valid, key=lambda i: rows[i]['ex'])
            peak = rows[k]
            prices = forward_prices(rows, k, 8)
            prefix += f" {peak['ex']:.2f}% | {peak['date']} |"
            if not prices:
                yield prefix + ' 数据不足 | — |'
                continue
            low, worst = drawdowns(prices)
            yield prefix + f' {low:+.1f}% | {worst:.1f}% |'


def report(data, raw_weeks):
    daily, weekly = prepare(data, raw_weeks)
    sh, wsh = daily['sh000001'], weekly['sh000001']
    sequence = classify_env(weekly['sh000300'], weekly['sh000852'])
    envs = {r['date']: env_at(sequence, r['date']) for r in sh}
    lines = [
        '# 跨时代回测 · 四类信号的历史表现', '',
        f"样本来自 westock 本地缓存。日线截至 {sh[-1]['date']}，完整交易周截至 {wsh[-1]['date']}。",
        '',
        '**阅读提示**　表中统计的是事件发生后上证指数的变化。部分组只有一两次触发，'
        '区间和持有期也有重叠，不能把各行相加当作独立样本。未计交易成本，也未做样本外验证。', '',
        '## 数据覆盖与修订', '',
        '- 按上证日期对齐。日涨跌幅要求当日和上个交易日都有价格。按自然周末次交易收盘聚合周线，'
        '剔除末尾尚未确认结束的周。未用外部交易日历核验四个指数同时缺失的日期。',
        '- 旧版周线在 2016 年底至 2018 年 11 月间断档。本版从日线恢复价格，'
        '周换手只用日期和收盘核对通过的正值，不插补。涨跌停家数、两融余额未纳入。',
        '- 修订了 20 周收益的起点、波段初始化和后续观察期。旧版对分类器和三波规律的确定性结论已撤回。', '',
        '| 指数 | 缺少日收盘 | 可用周收盘 | 可用周换手 |',
        '|---|---:|---:|---:|',
    ]
    for code, name in NAMES.items():
        missing = sum(r['last'] is None for r in daily[code])
        closes = sum(r['last'] is not None for r in weekly[code])
        rates = sum(r['ex'] is not None for r in weekly[code])
        lines.append(f'| {name} | {missing}/{len(sh)} | {closes}/{len(wsh)} | {rates}/{len(wsh)} |')
    lines.extend(['', '## A　每个区间的市场环境', '',
                  '用 21 个周收盘计算 20 周收益。沪深 300 和中证 1000 的平均累计涨幅达到 10% 时，'
                  '按沪深 300 上涨周占比是否达到 60% 分为增量全面市和结构慢牛。'
                  '平均跌幅达到 10% 记熊市。其余按两指数反向周比例是否超过 28% 分为存量结构震荡和混沌。'
                  '日信号只使用截至当日收盘已结束的交易周。区间名称沿用原研究标签。', '',
                  '| 区间 | 有效周 / 总周 | 环境分布 | 平均 20 周变化 | 平均反向周占比 |',
                  '|---|---:|---|---:|---:|'])
    for name, start, end in WINDOWS:
        seg = [x for x in sequence if start <= x[0] <= end and x[1]]
        total = sum(start <= w['date'] <= end for w in wsh)
        if not seg:
            lines.append(f'| {name} | 0/{total} | 数据不足 | — | — |')
            continue
        counts = Counter(x[1] for x in seg)
        dist = '、'.join(f'{ENV_LABEL[k]} {v}' for k, v in counts.most_common())
        lines.append(f'| {name} | {len(seg)}/{total} | {dist} | {mean(x[2] for x in seg):+.1f}% '
                     f'| {mean(x[3] for x in seg):.1%} |')
    lines.extend(['', '## B　触发后与同环境基准的比较', '',
                  '从触发日或触发周的收盘算到指定期末。上涨占比为期末高于起点的比例。'
                  '基准取同一区间、同一环境、输入和后续价格齐全的全部日期，包含触发日。'
                  '区间只限制事件日期，后续行情可以跨出区间。没有有效事件的环境不单列。'])
    for signal, desc, n in [
        ('S1', '共振阳线 · 上证涨幅 ≥ 2% 且创业板涨幅 ≥ 3%，观察 10 个交易日', 10),
        ('S2', '天量 · 上证周换手超过此前 60 个交易周中从低到高第 55 个值，观察 8 周', 8),
        ('S3', '超跌 · 上证跌幅 ≥ 2% 且创业板跌幅 ≥ 4%，观察 5 个交易日', 5),
        ('S4', '大小票背离 · 沪深 300 与中证 1000 涨跌幅相差至少 2 个百分点，观察 10 个交易日', 10),
    ]:
        if signal == 'S2':
            rows = wsh
            flags = [turnover_signal(rows, i) for i in range(len(rows))]
        else:
            rows = sh
            left, right = ('sh000300', 'sh000852') if signal == 'S4' else ('sh000001', 'sz399006')
            flags = [price_signal(a['chg'], b['chg'], signal)
                     for a, b in zip(daily[left], daily[right])]
        lines.extend(['', f'### {signal}　{desc}', ''])
        lines.extend(signal_table(rows, flags, envs, n))
    lines.extend(['', '## C　已确认的上涨波段', '',
                  '按周收盘识别 8% 转折。高点需要随后至少回落 8% 才确认，'
                  '区间末尾未经确认的走势不计入。转折只能事后识别。', '',
                  '| 区间 | 指数 | 已确认上涨段 |', '|---|---|---|'])
    for name, start, end in WINDOWS:
        for code in ['sh000001', 'sz399006']:
            rows = [r for r in weekly[code] if start <= r['date'] <= end]
            if not rows or any(r['last'] is None for r in rows):
                label = '数据不足'
            else:
                label = ' → '.join(f'{v:+.1f}%' for _, _, v in zigzag(rows) if v > 0) or '无已确认上涨段'
            lines.append(f'| {name} | {NAMES[code]} | {label} |')
    lines.extend(['', '## D　已观测换手峰值之后的 8 周', '',
                  '峰值取区间内有数据的最高周换手，同值取最早一周。覆盖不全时无法确认全区间峰值。'
                  '最低变化以峰值周收盘为起点，最大回撤按峰值周至随后 8 周的周收盘逐次跟踪前高。'
                  '只有完整 8 周才计算。峰值为事后选择，重复事件只能算一次。', ''])
    lines.extend(peak_table(weekly))
    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--force', action='store_true', help='重新请求行情')
    mode.add_argument('--offline', action='store_true', help='仅使用已有缓存')
    ap.add_argument('--out', type=Path, help='另存 Markdown')
    args = ap.parse_args()
    def load(period):
        return parse(*(fetch(s, e, args.force, period, args.offline) for s, e in FETCH))
    result = report(load('day'), load('week'))
    if args.out:
        args.out.write_text(result, encoding='utf-8')
    print(result, end='')


if __name__ == '__main__':
    main()

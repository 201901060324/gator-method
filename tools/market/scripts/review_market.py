"""收盘复盘的行情适配层。只读取指数、市场广度和行业成分，不调用交易接口。"""
import json
import math
import os
import re
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

import backtest_env as bt
import is_trading_day as calendar

CACHE = Path(bt.CACHE) / 'reviews'
SH = 'sh000001'
D = timedelta(days=1)


def westock(*args):
    # 供应商出错时可能打印带查询参数的 URL。只返回结构化字段，不保存原始错误。
    try:
        r = subprocess.run([bt.WESTOCK, *args], capture_output=True, text=True,
                           timeout=35, check=True)
    except (OSError, subprocess.SubprocessError):
        raise ValueError('WeStock 调用失败，请检查本机程序和网络') from None
    if not r.stdout.strip() or '[HTTP_ERROR]' in r.stdout:
        raise ValueError('WeStock 未返回可用数据')
    return r.stdout


def table(text, required):
    fields = None
    for line in text.splitlines():
        if not line.startswith('|'):
            continue
        cells = [x.strip() for x in line.strip().strip('|').split('|')]
        if required.issubset(cells):
            fields = cells
        elif fields and cells[0].startswith('---'):
            continue
        elif fields and len(fields) == len(cells):
            yield dict(zip(fields, cells))
        elif fields:
            return


def breadth(text, day):
    """无日期的 changedist 在历史回放中可能返回最近收盘，禁止拿来补历史。"""
    marker = re.search(r'数据日期\s*`(\d{4}-\d{2}-\d{2})`', text)
    if not marker or marker[1] != day:
        raise ValueError('市场分布缺少指定日标记')
    pairs = {r['indicator']: r['value'] for r in table(text, {'indicator', 'value'})}
    value = pairs.get('A股跌停股票数', '')
    if not value.isdigit():
        raise ValueError('缺少指定日期的跌停统计')
    return int(value)


def limit_list(ranking, day, field):
    expected = re.search(r'共\s*(\d+)\s*只', ranking)
    if not expected or f'({day})' not in ranking:
        raise ValueError('榜单标题缺少明确日期或总数')
    codes = set()
    for r in table(ranking, {'code', 'TradeDate', field}):
        if (r['TradeDate'] != day.replace('-', '') or int(r[field]) < 1
                or not re.fullmatch(r'(sh|sz|bj)\d{6}', r['code']) or r['code'] in codes):
            raise ValueError('榜单行日期、代码或连板数异常')
        codes.add(r['code'])
    if len(codes) != int(expected[1]):
        raise ValueError('榜单条数不符')
    return codes


def brokers(sector, ranking, day, total=None):
    count = re.search(r'证券Ⅱ.*?\(\s*(\d+)\s*只\)', sector)
    members = {r['code'] for r in table(sector, {'code', 'name'})}
    if (not count or not members or len(members) != int(count[1])
            or not all(re.fullmatch(r'(sh|sz)\d{6}', x) for x in members)):
        raise ValueError('证券板块成分不完整')
    hits = {code for code in limit_list(ranking, day, 'LimitUpDays') if code.startswith(('sh','sz'))}
    if total is not None and total != len(hits):
        raise ValueError('涨停数不符')
    return {'broker_limit_up': len(members & hits), 'broker_total': len(members),
            'limit_up': len(hits)}


def add_breadth(snap, query=None):
    """跌停用两份带日期的数据交叉核对。券商按当日完整涨停明细与成分交集计算。"""
    query = query or westock
    day = snap['date']
    for key in ('limit_up', 'limit_down', 'broker_total', 'broker_limit_up'):
        snap.pop(key, None)
    snap['breadth_version'] = 2
    try:
        total = breadth(query('market-overview', '--type', 'updown', '--date', day), day)
        ranking = query('screen', 'ranking', '--type', 'limitdn_days', '--date', day,
                        '--limit', str(max(total, 200)))
        down = limit_list(ranking, day, 'LimitDnDays')
        if len(down) != total:
            raise ValueError('跌停明细与市场总览不符')
        snap['limit_down'] = sum(code.startswith(('sh','sz')) for code in down)
    except ValueError:
        snap['warnings'].append('跌停明细和带日期的市场总览未通过核对，跌停家数留空')
    try:
        members = query('sector', 'constituent', 'pt01801193', '--date', day)
        rank = query('screen', 'ranking', '--type', 'limitup_days', '--date', day, '--limit', '500')
        snap.update(brokers(members, rank, day))
    except ValueError:
        snap['warnings'].append('证券成分或涨停榜不完整，未判为零家')


def pct(last, prior):
    if not (last and prior and min(last, prior) > 0 and math.isfinite(last) and math.isfinite(prior)):
        raise ValueError('无有效收盘')
    return round((last / prior - 1) * 100, 8)


def quote_change(code, day):
    rows = table(westock('quote', code, '--date', day), {'code', 'time', 'price', 'prev_close'})
    row = next((r for r in rows if r['code'] == code and r['time'][:10] == day), None)
    if not row:
        raise ValueError('历史报价日期不匹配')
    return pct(float(row['price']), float(row['prev_close']))


def index_snapshot(data, day):
    target = date.fromisoformat(day)
    prices = {code: {r['date']: r['last'] for r in rows if r['date'] <= day}
              for code, rows in data.items()}
    dates = sorted(prices[SH])
    if not dates or dates[-1] != day:
        raise ValueError('指定日缺少上证收盘，未回退其他日期。可用 --refresh 获取指定交易日行情')
    if len(dates) < 3 or any(bt.days(a, b) > bt.DAY_GAP for a, b in zip(dates, dates[1:])):
        raise ValueError('上证日线覆盖不足或断档')
    covered = calendar.check(target)['calendar_covered']
    if covered:
        stamp = max(date.fromisoformat(dates[0]), target - 180*D)
        while stamp <= target:
            if calendar.check(stamp)['trading'] != (stamp.isoformat() in prices[SH]):
                raise ValueError(f'{stamp} 与本地休市日历不一致')
            stamp += D
    weekly = bt.to_weeks([{'date': d, 'last': prices[SH][d]} for d in dates])
    # 周五休假时，仅凭已维护的交易日历确认提前结束的一周。
    if covered and target.weekday() < 4 and all(
            not calendar.check(target+i*D)['trading'] for i in range(1, 5-target.weekday())):
        weekly.append({'date': day})
    def week_rows(code):
        return [dict(date=r['date'], last=prices[code].get(r['date'])) for r in weekly[-21:]]
    seq = bt.classify_env(week_rows('sh000300'), week_rows('sh000852'))
    env = {'label': '数据不足', 'end': weekly[-1]['date'] if weekly else None}
    if bt.env_at(seq, day):
        end, key, direction, opposite = seq[-1]
        env.update(label=bt.ENV_LABEL[key], direction_pct=round(direction, 4),
                   opposite_pct=round(opposite*100, 4))
    changes = {}
    for code, series in prices.items():
        changes[code] = [pct(series[b], series[a]) if a in series and b in series else None
                         for a, b in zip(dates[-3:-1], dates[-2:])]
    return {'date': day, 'previous': dates[-2], 'environment': env, 'changes': changes,
            'calendar_checked': covered, 'warnings': []}


def refresh(day):
    target = date.fromisoformat(day)
    local = datetime.now(timezone(timedelta(hours=8)))
    if target > local.date() or (target == local.date() and local.hour < 17):
        raise ValueError('仅支持已结束的交易日，当日数据请在北京时间 17 点后获取')
    if not calendar.check(target)['trading']:
        raise ValueError('指定日期休市')
    text = westock('kline', bt.CODES, '--period', 'day', '--start', str(target-190*D), '--end', day)
    snap = index_snapshot(bt.parse(text), day)
    if any(None in pair for pair in snap['changes'].values()) or 'direction_pct' not in snap['environment']:
        raise ValueError('指数历史覆盖不足，未保存新快照')
    snap['source'] = 'WeStock 指定日期收盘行情'
    snap['retrieved_at'] = local.isoformat(timespec='seconds')
    for code, label in [('cs932000', '中证2000'), ('hkHSI', '恒生指数')]:
        try:
            snap['changes'][code] = [quote_change(code, d) for d in (snap['previous'], day)]
        except ValueError:
            snap['warnings'].append(f'{label} 两日报价不可用')
    add_breadth(snap)
    return snap


def save(snap):
    dest = CACHE / (snap['date'] + '.json')
    if dest.exists():
        old = json.loads(dest.read_text(encoding='utf-8'))
        if (not old['changes'].keys() <= snap['changes'].keys()
                or any(k in old and k not in snap for k in ('limit_down', 'broker_limit_up'))):
            raise ValueError('新快照字段减少，保留原快照。去掉 --refresh 可复用旧数据')
    CACHE.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode='w', dir=CACHE, delete=False, encoding='utf-8') as tmp:
        json.dump(snap, tmp, ensure_ascii=False, indent=2, allow_nan=False)
    os.replace(tmp.name, dest)


def offline(day):
    dest = CACHE / (day + '.json')
    if dest.exists():
        snap = json.loads(dest.read_text(encoding='utf-8'))
        if snap['date'] != day:
            raise ValueError('快照日期不符')
        if snap.get('breadth_version') != 2 and 'limit_down' in snap:
            snap.pop('limit_down')
            snap['warnings'].append('旧快照未核对跌停数据日期，已忽略该数值。可用 --refresh 重取')
        return snap
    target = date.fromisoformat(day)
    texts = [bt.fetch(a, b, offline=True) for a, b in bt.FETCH
             if a <= day and b >= str(target-190*D)]
    if not texts:
        raise ValueError('没有指定日期的离线快照，请使用 --refresh')
    snap = index_snapshot(bt.parse(*texts), day)
    snap['source'] = '本地 WeStock 历史日线缓存'
    return snap

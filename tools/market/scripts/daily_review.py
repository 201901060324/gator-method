#!/usr/bin/env python3
"""按收盘日复核历史规则，默认离线。--refresh 仅获取指定日期的公开行情。"""
import argparse
from datetime import date
import json
import math
from pathlib import Path

import review_market as market

YES, NO, UNKNOWN = '满足', '不满足', '数据不足'
FIELDS = {
    'resonance': '盘中三组指数是否共振',
    'leader_spillover': '领涨板块是否带动其他板块',
    'broker_limit_up': '券商收盘涨停家数',
    'inflow': '分时资金形态',
    'basis_narrowed_on_rise': '上涨途中同合约基差是否收窄',
    'micro_pct': '微盘股指数当日涨跌幅（%）',
    'limit_down': '沪深跌停家数',
}
FLOW = {'gradual': '增量资金温和持续放大', 'pulse': '脉冲式放量', 'absent': '未见短线增量',
        'unclear': '分时资金归因不清'}
PAIRS = [('上证 / 创业板', 'sh000001', 'sz399006'),
         ('沪深300 / 中证2000', 'sh000300', 'cs932000'),
         ('上证 / 恒生指数', 'sh000001', 'hkHSI')]


def validate(obs, day):
    if not isinstance(obs, dict) or obs.get('date') != day:
        raise ValueError('观察记录日期必须与指定交易日一致')
    extra = set(obs) - set(FIELDS) - {'date', 'source', 'basis_interval'}
    if extra:
        raise ValueError('未知字段 ' + ', '.join(sorted(extra)))
    if not isinstance(obs.get('source'), str) or not obs['source'].strip():
        raise ValueError('请填写观察记录来源 source')
    if obs.get('basis_interval') is not None:
        if obs.get('basis_narrowed_on_rise') is not None:
            raise ValueError('基差区间与人工结论只能填写一种')
        basis_interval(obs['basis_interval'])
    for key in FIELDS:
        val = obs.get(key)
        if val is None:
            continue
        if key in ('broker_limit_up', 'limit_down'):
            ok = type(val) is int and val >= 0
        elif key == 'micro_pct':
            ok = type(val) in (int, float) and -100 <= val and math.isfinite(val)
        elif key == 'inflow':
            ok = isinstance(val, str) and val in FLOW
        else:
            ok = type(val) is bool
        if not ok:
            raise ValueError(f'{key} 的值或单位无效')


def basis_interval(interval):
    """补录同一合约、同日同步采样的两个时点。以基差绝对值为差距。"""
    from datetime import time
    if not isinstance(interval, dict) or set(interval) != {'contract', 'start', 'end'}:
        raise ValueError('基差输入需含 contract、start、end')
    if not isinstance(interval['contract'], str) or not interval['contract'].strip():
        raise ValueError('请注明合约')
    def point(row):
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError('请依次填写时间、现货、期货')
        clock, spot, future = row
        if not all(type(x) in (int, float) and math.isfinite(x) and x > 0 for x in (spot, future)):
            raise ValueError('指数及期货报价必须为正数')
        return time.fromisoformat(clock), spot, round(abs(future-spot), 8)
    t1, s1, a = point(interval['start'])
    t2, s2, b = point(interval['end'])
    if t2 <= t1:
        raise ValueError('基差采样时间应递增')
    if s2 <= s1:
        return None, '所选时段现货未上涨，需补上涨时段'
    return b < a, f"{interval['contract']} 现货 {s1} → {s2}，基差绝对值 {a:g} → {b:g} 点"


def state(flag):
    return UNKNOWN if flag is None else (YES if flag else NO)


def threshold(lower, upper, k):
    return YES if lower >= k else NO if upper < k else UNKNOWN


def gaps(changes):
    rows = []
    for label, a, b in PAIRS:
        left, right = changes.get(a, [None, None]), changes.get(b, [None, None])
        pair = [round(abs(x-y), 8) if x is not None and y is not None else None
                for x, y in zip(left, right)]
        rows.append(dict(name=label, previous=pair[0], current=pair[1],
                         narrower=None if None in pair else pair[1] < pair[0]))
    return rows


def evaluate(snap, obs=None):
    day = snap['date']
    if obs is not None:
        validate(obs, day)
    obs = obs or {}
    def get(key):
        if obs.get(key) is not None:
            if snap.get(key) is not None and snap[key] != obs[key]:
                raise ValueError(f'{key} 和快照冲突，请先核对来源')
            return obs[key]
        return snap.get(key)

    signals = []
    def add(key, flag, yes, no, missing):
        origin = '行情' if snap.get(key) is not None else '观察记录' if obs.get(key) is not None else '待补'
        signals.append(dict(id=key, name=FIELDS[key], status=state(flag), origin=origin,
                            reason=missing if flag is None else yes if flag else no))

    add('resonance', get('resonance'), '盘中共振', '盘中未共振', '需核对盘中走势，收盘差距仅供对照')
    add('leader_spillover', get('leader_spillover'), '领涨有扩散', '未见有效扩散', '需核对领涨板块和跟涨范围')
    brokers = get('broker_limit_up')
    coverage = f"（样本 {snap['broker_total']} 家）" if 'broker_total' in snap else ''
    add('broker_limit_up', None if brokers is None else brokers > 0,
        f'{brokers} 家涨停{coverage}', f'0 家涨停{coverage}', '缺完整券商涨停统计')
    flow = get('inflow')
    add('inflow', None if flow in (None, 'unclear') else flow == 'gradual',
        FLOW['gradual'], FLOW.get(flow), FLOW.get(flow, '需核对分时量能及外资、游资动向'))
    add('basis_narrowed_on_rise', get('basis_narrowed_on_rise'), '上涨时收窄', '未在上涨时收窄',
        '缺同一上涨时段的期现数据')
    if obs.get('basis_interval') is not None:
        flag, reason = basis_interval(obs['basis_interval'])
        signals[-1].update(status=state(flag), reason=reason, origin='观察记录计算')
    lower = sum(x['status'] == YES for x in signals)
    upper = lower + sum(x['status'] == UNKNOWN for x in signals)
    sh = snap['changes'][market.SH][1]
    micro, limit = get('micro_pct'), get('limit_down')
    cold = []
    for key, label, value, test in [
            ('micro_pct', '微盘股涨跌幅 ≤ −3%', micro, lambda x: x <= -3),
            ('limit_down', '沪深跌停家数 > 30', limit, lambda x: x > 30),
            ('sh_pct', '上证涨跌幅 < −2%', sh, lambda x: x < -2)]:
        cold.append(dict(id=key, name=label, value=value,
                         origin='待补' if value is None else '行情' if key == 'sh_pct' or key in snap else '观察记录',
                         status=state(None if value is None else test(value))))
    values = [r['status'] for r in cold]
    ice = NO if NO in values else UNKNOWN if UNKNOWN in values else YES
    return dict(version='1.1', date=day, market=snap, observations=obs, observation_source=obs.get('source'),
                signals=signals, confirmed=lower, possible=upper,
                thresholds={str(k): threshold(lower, upper, k) for k in (3, 4)},
                gaps=gaps(snap['changes']), ice=ice, ice_conditions=cold,
                evidence={'signals': '规则第 1 章 · 2024-11-18《止跌的5个信号》',
                          'ice': '规则第 1 章 · 2026-09-24《跌多少才会止跌？》',
                          'environment': 'backtest_env.classify_env · 20 周历史分类'},
                retrospective=day < '2026-09-24')


def render(r):
    snap, env = r['market'], r['market']['environment']
    lo, hi = r['confirmed'], r['possible']
    pending = [s['name'] for s in r['signals'] if s['status'] == UNKNOWN]
    lines = [
        f"# 收盘复盘 · {r['date']}", '',
        f"**止跌信号**　已满足 {lo} 项，未满足 {5-hi} 项，待核 {hi-lo} 项。"
        f"历史三项门槛为「{r['thresholds']['3']}」，四项门槛为「{r['thresholds']['4']}」。", '',
        f"**单日情绪冰点**　{r['ice']}。**20 周环境分类**　{env['label']}。", '',
        '## 止跌五信号', '', '| 观察项 | 判断 | 依据 | 来源 |', '|---|---|---|---|']
    for s in r['signals']:
        lines.append(f"| {s['name']} | {s['status']} | {s['reason']} | {s['origin']} |")
    lines.extend(['', f"满足项数范围为 {lo} 至 {hi} 项。未知项分别按全不满足和全满足计算上下限。"
                  if pending else '五项均有记录。', '',
                  '### 指数差距对照', '',
                  f"| 日涨跌幅绝对差（百分点） | {snap['previous']} | {r['date']} | 变化 |",
                  '|---|---:|---:|---|'])
    for g in r['gaps']:
        a, b = g['previous'], g['current']
        change = '缺数据' if None in (a, b) else '收窄' if b < a else '扩大' if b > a else '持平'
        def number(v):
            return '—' if v is None else f'{v:.3f}'
        lines.append(f"| {g['name']} | {number(a)} | {number(b)} | {change} |")
    lines.extend(['', '上证和恒生指数用于对照两地市场。两地收盘时间不同，收盘差距不参与盘中共振计分。', '',
                  '## 单日情绪冰点', '', '| 条件 | 实际值 | 判断 | 来源 |', '|---|---:|---|---|'])
    for c in r['ice_conditions']:
        v = c['value']
        text = '—' if v is None else f'{v} 家' if c['id'] == 'limit_down' else f'{v:+.4f}%'
        lines.append(f"| {c['name']} | {text} | {c['status']} | {c['origin']} |")
    lines.extend(['', '三项须同时满足。任一条件明确不满足即可排除，其余情形若缺数据则保留未知。', '',
                  '## 环境与数据范围', ''])
    if 'direction_pct' in env:
        lines.append(f"截至 {env['end']} 的 20 个完整交易周，沪深 300 与中证 1000 的平均累计变化为"
                     f" {env['direction_pct']:+.2f}%，反向周占比为 {env['opposite_pct']:.1f}%。")
    else:
        lines.append('缺少连续的 21 个周收盘，环境暂无法分类。')
    lines.extend(['', f"- {snap['source']}，只使用截至指定日期的行情。"])
    if 'retrieved_at' in snap:
        lines.append('- 采集时间 ' + snap['retrieved_at'])
    if snap.get('breadth_version') == 2 and 'limit_down' in snap:
        lines.append('- 跌停家数按指定交易日的跌停明细和市场总览核对，未使用无日期的涨跌分布。')
    if 'broker_total' in snap:
        lines.append(f"- 申万证券Ⅱ成分与沪深涨停榜交叉核对，榜单共 {snap['limit_up']} 家。")
    if not snap['calendar_checked']:
        lines.append('- 该年休市日历未配置，交易日按上证日线推定。')
    if r['observation_source']:
        lines.append('- 观察记录来源为 ' + ' '.join(r['observation_source'].splitlines()))
    lines.extend('- ' + msg for msg in snap['warnings'])
    lines.extend(['- ' + v for v in r['evidence'].values()])
    if r['date'] < '2024-11-18':
        lines.append('- 复盘日早于五信号材料日期，五项结果仅用于历史演示。')
    if r['retrospective']:
        lines.append('- 复盘日早于冰点规则的材料日期，属于事后套用，不能计作当时预测。')
    lines.extend(['', '本页用于核对历史规则。环境标签来自项目分类器，未验证交易效果，不构成投资建议。'])
    return '\n'.join(lines) + '\n'


def run_review(day, refresh=False, input_path=None):
    """日报、周报与命令行共用同一计算入口。"""
    obs = None
    if input_path:
        obs = json.loads(Path(input_path).read_text(encoding='utf-8'))
        validate(obs, day)
    snap = market.refresh(day) if refresh else market.offline(day)
    result = evaluate(snap, obs)
    if refresh:
        market.save(snap)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('day', type=date.fromisoformat, help='交易日 YYYY-MM-DD')
    ap.add_argument('--refresh', action='store_true', help='从本机 WeStock 获取收盘数据并缓存')
    ap.add_argument('--input', type=Path, help='同日补充观察记录 JSON')
    ap.add_argument('--json', action='store_true', help='输出结构化计算结果')
    ap.add_argument('--out', type=Path, help='将结果写入指定文件')
    args = ap.parse_args()
    day = str(args.day)
    try:
        if args.out and Path(market.bt.CACHE).resolve() in args.out.resolve().parents:
            raise ValueError('报告请保存在行情缓存目录之外')
        if args.input and args.out and args.input.resolve() == args.out.resolve():
            raise ValueError('结果和观察记录不能使用同一个路径')
        result = run_review(day, args.refresh, args.input)
        output = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)+'\n' if args.json else render(result)
        if args.out:
            args.out.write_text(output, encoding='utf-8')
        else:
            print(output, end='')
    except (ValueError, OSError, KeyError, TypeError, OverflowError) as exc:
        ap.error(str(exc))


if __name__ == '__main__':
    main()

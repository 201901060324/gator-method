#!/usr/bin/env python3
"""A 股交易日判断。

用途：定时任务在抓取/提炼前先跑一次，非交易日直接跳过，避免节假日空跑。

用法:
    python3 is_trading_day.py             # 判断今天
    python3 is_trading_day.py 2026-10-05  # 判断指定日期
    python3 is_trading_day.py --json      # 输出 JSON（便于脚本解析）

退出码:
    0 = 交易日
    1 = 非交易日（周末 / 法定休市）
    2 = 该年份的休市日历尚未录入（仅按周末判断，结果不可靠，需更新 HOLIDAYS）
"""

import json
import sys
from datetime import date, datetime

# ---------------------------------------------------------------------------
# A 股休市日历（法定节假日，闭区间，含首尾两天）
# 数据源：沪深北交易所《关于 2026 年部分节假日休市安排的通知》（上证公告〔2025〕45 号，2025-12-22）
# 维护注意：新一年的安排通常在前一年 11~12 月发布，届时把整年区间补进对应年份即可。
# ---------------------------------------------------------------------------
HOLIDAYS = {
    2026: [
        ("2026-01-01", "2026-01-03", "元旦"),
        ("2026-02-15", "2026-02-23", "春节"),
        ("2026-04-04", "2026-04-06", "清明节"),
        ("2026-05-01", "2026-05-05", "劳动节"),
        ("2026-06-19", "2026-06-21", "端午节"),
        ("2026-09-25", "2026-09-27", "中秋节"),
        ("2026-10-01", "2026-10-07", "国庆节"),
    ],
}

WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _parse(d: str) -> date:
    return datetime.strptime(d, "%Y-%m-%d").date()


def check(day: date) -> dict:
    """返回判断结果字典。"""
    result = {
        "date": day.isoformat(),
        "weekday": WEEKDAY_CN[day.weekday()],
        "trading": False,
        "reason": "",
        "holiday": None,
        "calendar_covered": day.year in HOLIDAYS,
    }

    # 1) 周末（含调休上班日——调休上班但股市仍休市，故一律按非交易日处理）
    if day.weekday() >= 5:
        result["reason"] = "周末休市"
        return result

    # 2) 法定节假日区间
    for start, end, name in HOLIDAYS.get(day.year, []):
        if _parse(start) <= day <= _parse(end):
            result["holiday"] = name
            result["reason"] = f"{name}休市（{start} ~ {end}）"
            return result

    # 3) 其余为交易日；但若该年份日历尚未录入，结果不可靠
    result["trading"] = True
    if not result["calendar_covered"]:
        result["reason"] = f"工作日，但 {day.year} 年休市日历未录入，判断可能不准"
    else:
        result["reason"] = "交易日"
    return result


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--json"]
    as_json = "--json" in sys.argv[1:]

    if args:
        try:
            day = _parse(args[0])
        except ValueError:
            print(f"日期格式错误，应为 YYYY-MM-DD：{args[0]}", file=sys.stderr)
            return 2
    else:
        day = date.today()

    r = check(day)

    if as_json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        flag = "交易日" if r["trading"] else "非交易日"
        print(f"{r['date']}（{r['weekday']}） {flag} —— {r['reason']}")
        if not r["calendar_covered"]:
            print(
                f"⚠️ 未录入 {day.year} 年休市日历，请更新脚本内 HOLIDAYS 后重试。",
                file=sys.stderr,
            )

    if not r["calendar_covered"]:
        return 2
    return 0 if r["trading"] else 1


if __name__ == "__main__":
    sys.exit(main())

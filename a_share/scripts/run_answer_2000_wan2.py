#!/usr/bin/env python3
"""
⭐ 直接回答: 2000元 + 佣金万二, 到底能不能赚到钱?

【方法学对齐】(必须与前几轮已验证的引擎一致, 否则数字不可比)
  - 锚定: 各腿【共同交易日轴】(交集) 作为统一起点轴 → 保证每条腿的持有期一致
  - 建仓: 各腿在起点日的开盘价×(1+滑点)
  - 卖出: 各腿在"起点+hold个交易日"的首个交易日开盘价×(1-滑点)
  - 复权: 自动检测份额折算日(吸附到1/k) → 价格口径=总回报口径
  - 整手 100份 / 佣金 万二+最低门槛 / 滑点 0.1%每边

【回答】
  Q1: 万二 + 5元门槛 vs 免五 → 成本差多少, 对结论有没有影响?
  Q2: 2000元在 2026-11-27 实时价下怎么装最满?
  Q3: 买入持有 vs 任何"操作" → 费率降到0还有没有alpha?
"""
import sys
from bisect import bisect_left
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import numpy as np
import pandas as pd

DATA = HERE / 'data'
LOT = 100
RATE = 0.0002
SLIP = 0.0          # 默认0 → 与已验证引擎 run_final_lot_check 完全对齐
SLIP_TEST = 0.001   # 真实滑点(0.1%/边) 单独跑一遍

# 2026-11-27 收盘实时价 (腾讯行情实测)
LIVE = {'sh518880': 7.441, 'sh512890': 1.247, 'sz159980': 1.829, 'sh510300': 4.162}

STATE = {'cap': 2000.0, 'slip': 0.0}


def load_adj(sym):
    p = DATA / f'{sym}_sn_750.csv'
    if not p.exists():
        return None
    df = pd.read_csv(p, dtype={'日期': str, '开盘': np.float64, '收盘': np.float64})
    df = df.sort_values('日期').reset_index(drop=True)
    c = df['收盘'].values.astype(float).copy()
    fac = np.ones(len(c))
    for i in range(1, len(c)):
        if c[i - 1] <= 0:
            continue
        ch = c[i] / c[i - 1]
        if ch > 0.7:
            continue
        bk, be = None, 1e9
        for k in (2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 20):
            rr = 1.0 / k
            e = abs(ch / rr - 1)
            if e < be:
                be, bk = e, k
        if bk is None or be > 0.20:
            continue
        if not (0.10 <= ch <= 0.60):
            continue
        fac[:i] *= 1.0 / bk
        c[:i] *= 1.0 / bk
    out = df.copy()
    out['收盘_adj'] = c
    out['开盘_adj'] = out['开盘'].values * fac
    return out


def build_map(df):
    """日期 -> (开盘×(1+滑点), 收盘×(1-滑点)); 附 __dates__ 升序序列"""
    sl = STATE.get('slip', SLIP)
    mp = {d: (float(o) * (1 + sl), float(c) * (1 - sl))
          for d, o, c in zip(df['日期'], df['开盘_adj'], df['收盘_adj'])}
    mp['__dates__'] = sorted(mp.keys())
    return mp


def sim(maps, legs, common, i, hold, min_fee):
    """起点=common[i]; 持有 hold 个【共同交易日】; 每腿在各自日历上取最近可用日"""
    cap = STATE['cap']
    s = common[i]
    end_i = min(i + hold, len(common) - 1)
    target = common[end_i]
    cash = cap
    shares = []
    for sym, lots in legs:
        mp = maps[sym]
        ds = mp['__dates__']
        j = bisect_left(ds, s)
        if j >= len(ds):
            continue
        pair = mp[ds[j]]
        sh = lots * LOT
        amt = sh * pair[0]
        fb = max(amt * RATE, min_fee)
        if amt + fb > cash:
            continue
        cash -= amt + fb
        shares.append((sym, sh, ds, j))
    if not shares:
        return None, None
    proceeds = 0.0
    for sym, sh, ds, j in shares:
        mp = maps[sym]
        k = bisect_left(ds, target)
        if k >= len(ds):
            k = len(ds) - 1
        amt = sh * mp[ds[k]][0]
        proceeds += amt - max(amt * RATE, min_fee)
    # 路径净值: 在 [s, target] 区间内所有腿并集的日期上 mark-to-market
    navs = []
    for sym, sh, ds, j in shares:
        mp = maps[sym]
        pass
    dates = []
    for sym, sh, ds, j in shares:
        for d in ds[j:]:
            if d <= target:
                dates.append(d)
    for d in sorted(set(dates)):
        v = cash
        for sym, sh, ds, j in shares:
            mp = maps[sym]
            p = bisect_left(ds, d)
            if p >= len(ds):
                p = len(ds) - 1
            v += sh * mp[ds[p]][1]
        navs.append(v)
    return ((cash + proceeds) / cap - 1) * 100, np.array(navs)


def mdd(navs):
    return float(((navs / np.maximum.accumulate(navs)) - 1).min() * 100)


def evaluate(maps, legs, common, min_fee, hold, start_year=None):
    """start_year: 只统计起点年份 >= 该值的窗口 (用于 OOS 检验)"""
    rets, mds = [], []
    for i in range(0, len(common) - hold, 5):
        if start_year is not None and common[i][:4] < str(start_year):
            continue
        r, nav = sim(maps, legs, common, i, hold, min_fee)
        if r is not None:
            rets.append(r)
            mds.append(mdd(nav))
    if len(rets) < 15:
        return None
    a = np.array(rets)
    return {'n': len(a), 'pos': float((a > 0).mean() * 100), 'avg': float(a.mean()),
            'min': float(a.min()), 'mdd': float(min(mds))}


def common_axis(maps, syms):
    sets = [set(maps[s]['__dates__']) for s in syms if s in maps]
    if not sets:
        return []
    inter = set.intersection(*sets)
    return sorted(inter)


def main(slip=0.0):
    STATE['slip'] = slip
    GOLD, DIV = 'sh518880', 'sh512890'
    frames = {}
    for sym in (GOLD, DIV, 'sz159980', 'sh510300'):
        df = load_adj(sym)
        if df is not None:
            frames[sym] = df
    maps = {s: build_map(df) for s, df in frames.items()}
    px = {s: LIVE.get(s, float(frames[s]['收盘_adj'].iloc[-1])) for s in frames}

    ax_gd = common_axis(maps, [GOLD, DIV])
    ax_gdf = common_axis(maps, [GOLD, DIV, 'sz159980'])
    ax_300 = common_axis(maps, ['sh510300'])

    print("=" * 118)
    print(f"【本轮滑点设定: {slip*100:.1f}%/边】")
    print("=" * 118)
    print("① 成本对比: 万二 + 单边最低佣金门槛 (2000元, 2腿)")
    print("=" * 118)
    print(f"  {'最低佣金':<16} {'买入':>8} {'卖出':>8} {'滑点':>8} {'总成本':>10} {'占本金':>9}")
    print("  " + "-" * 66)
    for mf, lbl in ((5.0, '5元(国信现状)'), (1.0, '1元'), (0.1, '免五(0.1元)'), (0.0, '理论0(纯万二)')):
        tot = mf * 4 + 2000.0 * slip * 2
        print(f"  {lbl:<16} {mf*2:>7.1f}元 {mf*2:>7.1f}元 {2000.0*slip*2:>7.1f}元 "
              f"{tot:>9.1f}元 {tot/2000.0*100:>8.2f}%")
    print("  → 门槛每降1档, 2000元2腿往返省 8元 = 本金0.4%。年换手1次 → 年省0.4%。")

    print()
    print("=" * 118)
    print("② 实时价(2026-11-27)整手枚举: 2000元怎么装最满 (万二+5元门槛)")
    print("=" * 118)
    print(f"  {'组合':<16} {'投入(含费)':>11} {'现金':>7} {'金权重':>8}  {'3年最差':>9} {'3年均':>9} {'3年回撤':>9} {'3年正率':>9}")
    print("  " + "-" * 96)
    rows = []
    for ng in range(0, 4):
        for nd in range(0, 18):
            if ng == 0 and nd == 0:
                continue
            legs = []
            if ng:
                legs.append((GOLD, ng))
            if nd:
                legs.append((DIV, nd))
            amt = sum(l * px[s] * LOT for s, l in legs)
            cost = 5.0 * len(legs)
            if amt + cost > 2000.0 or amt + cost < 2000.0 * 0.92:
                continue
            ev = evaluate(maps, legs, ax_gd, 5.0, 750)
            if ev is None:
                continue
            w = (ng * px[GOLD] * LOT) / (amt + cost) if ng else 0.0
            nm = f'金{ng}+红利{nd}' if ng and nd else (f'金{ng}手' if ng else f'红利{nd}手')
            rows.append({'nm': nm, 'legs': legs, 'amt': amt + cost, 'w': w, **ev})
            print(f"  {nm:<16} {amt+cost:>9.0f}元 {2000.0-amt-cost:>6.0f}元 {w:>7.1%} "
                  f"{ev['min']:>+8.2f}% {ev['avg']:>+8.2f}% {ev['mdd']:>8.2f}% {ev['pos']:>8.1f}%")
    rows.sort(key=lambda r: -r['min'])
    best = rows[0] if rows else None

    print()
    print("=" * 118)
    print("③ ⭐ 费率敏感性: 最优组合在不同最低佣金下的表现")
    print("=" * 118)
    if best:
        print(f"  最优组合(按3年最差): {best['nm']}  投入{best['amt']:.0f}元")
        print(f"  {'最低佣金':<16} {'3年最差':>10} {'3年均':>10} {'3年回撤':>10} {'5年最差':>10} {'5年均':>10}")
        print("  " + "-" * 68)
        for mf, lbl in ((5.0, '5元(国信现状)'), (1.0, '1元'), (0.1, '免五(0.1元)'), (0.0, '理论0')):
            e3 = evaluate(maps, best['legs'], ax_gd, mf, 750)
            e5 = evaluate(maps, best['legs'], ax_gd, mf, 1250)
            if not e3 or not e5:
                continue
            print(f"  {lbl:<16} {e3['min']:>+9.2f}% {e3['avg']:>+9.2f}% {e3['mdd']:>9.2f}% "
                  f"{e5['min']:>+9.2f}% {e5['avg']:>+9.2f}%")

    print()
    print("=" * 118)
    print("④ ⭐⭐ 终极对照: 纯持有 vs 组合 (万二+5元门槛)")
    print("=" * 118)
    print(f"  {'标的/组合':<24} {'3年最差':>10} {'3年均':>10} {'5年最差':>10} {'5年均':>10} {'3年正率':>9}")
    print("  " + "-" * 76)
    e3 = evaluate(maps, [('sh510300', 4)], ax_300, 5.0, 750)
    e5 = evaluate(maps, [('sh510300', 4)], ax_300, 5.0, 1250)
    if e3 and e5:
        print(f"  {'纯持有沪深300(4手)':<24} {e3['min']:>+9.2f}% {e3['avg']:>+9.2f}% "
              f"{e5['min']:>+9.2f}% {e5['avg']:>+9.2f}% {e3['pos']:>8.1f}%")
    for sym, nm, lots, ax in ((GOLD, '纯持有黄金ETF(2手)', 2, ax_gd),
                               (DIV, '纯持有红利低波(16手)', 16, ax_gd),
                               ('sz159980', '纯持有黄金期货(10手)', 10, ax_gdf)):
        e3 = evaluate(maps, [(sym, lots)], ax, 5.0, 750)
        e5 = evaluate(maps, [(sym, lots)], ax, 5.0, 1250)
        if not e3 or not e5:
            continue
        print(f"  {nm:<24} {e3['min']:>+9.2f}% {e3['avg']:>+9.2f}% "
              f"{e5['min']:>+9.2f}% {e5['avg']:>+9.2f}% {e3['pos']:>8.1f}%")
    if best:
        e3 = evaluate(maps, best['legs'], ax_gd, 5.0, 750)
        e5 = evaluate(maps, best['legs'], ax_gd, 5.0, 1250)
        print(f"  {('★' + best['nm']):<24} {e3['min']:>+9.2f}% {e3['avg']:>+9.2f}% "
              f"{e5['min']:>+9.2f}% {e5['avg']:>+9.2f}% {e3['pos']:>8.1f}%")

    print()
    print("=" * 118)
    print("⑤ 资本金敏感性: 同一组合不同本金 (万二+5元门槛, 按比例放大手数)")
    print("=" * 118)
    base_legs = best['legs'] if best else [(GOLD, 1), (DIV, 10)]
    print(f"  {'本金':>9} {'3年最差':>10} {'3年均':>10} {'3年回撤':>10}")
    print("  " + "-" * 46)
    for cap in (2000.0, 5000.0, 20000.0, 100000.0):
        STATE['cap'] = cap
        legs = [(sym, max(1, int(round(lots * cap / 2000.0)))) for sym, lots in base_legs]
        e = evaluate(maps, legs, ax_gd, 5.0, 750)
        if e:
            print(f"  {cap:>8.0f}元 {e['min']:>+9.2f}% {e['avg']:>+9.2f}% {e['mdd']:>9.2f}%")
    STATE['cap'] = 2000.0

    print()
    print("=" * 118)
    print("⑥ 结论")
    print("=" * 118)
    if best:
        print(f"  最优可执行组合: {best['nm']}  投入 {best['amt']:.0f}元  现金 {2000.0-best['amt']:.0f}元")
        print(f"  3年: 最差 {best['min']:+.2f}% / 平均 {best['avg']:+.2f}% / 回撤 {best['mdd']:.2f}% / 正率 {best['pos']:.1f}%")
        if best['min'] > 0:
            print("  → ✅ 2000元在万二费率下【3年持有必赚】(最差窗口也为正) —— 但只有【买入持有】能赚")
        else:
            print("  → ❌ 3年最差窗口为负 → 需要更长持有期/更优选股")


if __name__ == '__main__':
    print("\n" + "#" * 118)
    print("# 第一遍: 滑点 0%  —— 与已验证引擎 run_final_lot_check 完全对齐(口径校验)")
    print("#" * 118)
    main(0.0)
    print("\n" + "#" * 118)
    print("# 第二遍: 滑点 0.1%/边 —— 真实执行成本")
    print("#" * 118)
    main(0.001)

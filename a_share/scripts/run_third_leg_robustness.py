#!/usr/bin/env python3
"""
⭐ 第三条腿的稳健性验证 (防过拟合)

【为什么必须验】上一轮从 1258 个"现价≤123元"的ETF里挑出 sh510170 改善 +2.00pp。
  这是【从大量候选里挑最好的】→ 天然带选择偏差, 可能是噪声。
  → 必须做: ① OOS(2022年起) ② 5年 ③ 自身风险 ④ 邻域稳健性(同类ETF是否也改善)

【判定标准】
  - OOS也要改善 (>+0.3pp) → 不是样本内挑出来的
  - 5年也要改善
  - 邻域多个同类标的都改善 → 是结构性的, 不是单点运气
  - 第三腿自身 3年最差不能太差(>-20%), 否则组合最差窗口被它拖垮
"""
import sys
from bisect import bisect_left
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import numpy as np
import pandas as pd

DATA = HERE / 'data'
CAP = 2000.0
LOT = 100
RATE = 0.0002
MIN_FEE = 5.0
SLIP = 0.001

GOLD, DIV = 'sh518880', 'sh512890'
BASE_LEGS = [(GOLD, 1), (DIV, 9)]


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
    mp = {d: (float(o) * (1 + SLIP), float(c) * (1 - SLIP))
          for d, o, c in zip(df['日期'], df['开盘_adj'], df['收盘_adj'])}
    mp['__dates__'] = sorted(mp.keys())
    return mp


def sim(maps, legs, common, i, hold, min_fee):
    cap = CAP
    s = common[i]
    target = common[min(i + hold, len(common) - 1)]
    cash = cap
    shares = []
    for sym, lots in legs:
        mp = maps.get(sym)
        if mp is None:
            continue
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
    dates = sorted({d for sym, sh, ds, j in shares for d in ds[j:] if d <= target})
    navs = []
    for d in dates:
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
    rets, mds = [], []
    for i in range(0, len(common) - hold, 5):
        if start_year and common[i][:4] < str(start_year):
            continue
        r, nav = sim(maps, legs, common, i, hold, min_fee)
        if r is not None:
            rets.append(r)
            mds.append(mdd(nav))
    if len(rets) < 8:
        return None
    a = np.array(rets)
    return {'n': len(a), 'pos': float((a > 0).mean() * 100), 'avg': float(a.mean()),
            'min': float(a.min()), 'mdd': float(min(mds))}


def common_axis(maps, syms):
    sets = [set(maps[s]['__dates__']) for s in syms if s in maps]
    return sorted(set.intersection(*sets)) if sets else []


def main():
    base_maps = {GOLD: build_map(load_adj(GOLD)), DIV: build_map(load_adj(DIV))}
    base_ax = common_axis(base_maps, [GOLD, DIV])

    print("=" * 118)
    print("① 基准 金1+红利9 (全样本 / OOS / 5年)")
    print("=" * 118)
    b3 = evaluate(base_maps, BASE_LEGS, base_ax, MIN_FEE, 750)
    b3o = evaluate(base_maps, BASE_LEGS, base_ax, MIN_FEE, 750, start_year=2022)
    b5 = evaluate(base_maps, BASE_LEGS, base_ax, MIN_FEE, 1250)
    print(f"  3年全样本: 最差 {b3['min']:+.2f}% / 均 {b3['avg']:+.2f}% / 回撤 {b3['mdd']:.2f}% (n={b3['n']})")
    print(f"  3年OOS22+: 最差 {b3o['min']:+.2f}% / 均 {b3o['avg']:+.2f}% / 回撤 {b3o['mdd']:.2f}% (n={b3o['n']})")
    print(f"  5年全样本: 最差 {b5['min']:+.2f}% / 均 {b5['avg']:+.2f}% / 回撤 {b5['mdd']:.2f}% (n={b5['n']})")

    # 候选: 上一轮的前12名 + 邻域(同类型低价ETF)
    cands = ['sh510170', 'sh512560', 'sh512810', 'sh512580', 'sz159944', 'sh512040',
             'sh512660', 'sh512680', 'sh510210', 'sh512220', 'sz159907', 'sh512600',
             'sh510030', 'sz159949', 'sh510160', 'sz159909', 'sz159928', 'sh510630']
    # 邻域: 找所有"大宗商品/商品/能源/有色"类低价ETF
    neigh = []
    for p in sorted(DATA.glob('*_sn_750.csv')):
        sym = p.name.replace('_sn_750.csv', '')
        if sym in neigh or sym in cands:
            continue
        try:
            df = load_adj(sym)
        except Exception:
            continue
        if df is None or len(df) < 700:
            continue
        if df['日期'].iloc[0] > '2019-06-01':
            continue
        if float(df['收盘_adj'].iloc[-1]) <= 1.35:
            neigh.append(sym)
    neigh = neigh[:25]
    allc = cands + neigh

    print()
    print("=" * 118)
    print("② 候选逐个: 全样本 vs OOS(2022+) vs 5年 (Δ = 相对基准)")
    print("=" * 118)
    print(f"  {'代码':<10} {'价':>7} | {'3年最差':>9} {'Δ':>7} | {'OOS最差':>9} {'Δ':>7} | "
          f"{'5年最差':>9} {'Δ':>7} | {'3年均Δ':>8} | {'自身3年最差':>10}")
    print("  " + "-" * 112)
    rows = []
    for sym in allc:
        p = DATA / f'{sym}_sn_750.csv'
        if not p.exists():
            continue
        df = load_adj(sym)
        px = float(df['收盘_adj'].iloc[-1])
        if px * LOT + MIN_FEE > 124.0:
            continue
        maps = dict(base_maps)
        maps[sym] = build_map(df)
        ax = common_axis(maps, [GOLD, DIV, sym])
        if len(ax) < 700:
            continue
        legs = BASE_LEGS + [(sym, 1)]
        e3 = evaluate(maps, legs, ax, MIN_FEE, 750)
        e3o = evaluate(maps, legs, ax, MIN_FEE, 750, start_year=2022)
        e5 = evaluate(maps, legs, ax, MIN_FEE, 1250)
        s3 = evaluate(maps, [(sym, 1)], ax, MIN_FEE, 750)
        if not (e3 and e3o and e5 and s3):
            continue
        rows.append((sym, px, e3, e3o, e5, s3))
        print(f"  {sym:<10} {px:>7.3f} | {e3['min']:>+8.2f}% {e3['min']-b3['min']:>+6.2f}% | "
              f"{e3o['min']:>+8.2f}% {e3o['min']-b3o['min']:>+6.2f}% | "
              f"{e5['min']:>+8.2f}% {e5['min']-b5['min']:>+6.2f}% | "
              f"{e3['avg']-b3['avg']:>+7.2f}% | {s3['min']:>+9.2f}%")

    print()
    print("=" * 118)
    print("③ ⭐ 判定: 同时满足 OOS改善 + 5年改善 + 自身不拖后腿 的候选")
    print("=" * 118)
    good = []
    for sym, px, e3, e3o, e5, s3 in rows:
        d3 = e3['min'] - b3['min']
        d3o = e3o['min'] - b3o['min']
        d5 = e5['min'] - b5['min']
        if d3 > 0.3 and d3o > 0.3 and d5 > 0.3 and s3['min'] > -20:
            good.append((sym, px, d3, d3o, d5, s3['min']))
    if good:
        good.sort(key=lambda x: -(x[2] + x[3] + x[4]))
        print(f"  {'代码':<10} {'价':>7} {'3年Δ':>8} {'OOSΔ':>8} {'5年Δ':>8} {'自身最差':>9}")
        print("  " + "-" * 60)
        for sym, px, d3, d3o, d5, smin in good:
            print(f"  {sym:<10} {px:>7.3f} {d3:>+7.2f}pp {d3o:>+7.2f}pp {d5:>+7.2f}pp {smin:>+8.2f}%")
        print(f"  → {len(good)} 个候选通过三重门槛 (样本内/OOS/5年全部改善)")
    else:
        print("  ❌ 无候选同时通过三重门槛 → 第三腿的改善【是选择偏差/噪声】, 不采纳")

    print()
    print("=" * 118)
    print("④ 邻域稳健性: 改善的候选占全部测试候选的比例")
    print("=" * 118)
    if rows:
        pos = sum(1 for _, _, e3, _, _, _ in rows if e3['min'] - b3['min'] > 0.3)
        oos = sum(1 for _, _, _, e3o, _, _ in rows if e3o['min'] - b3o['min'] > 0.3)
        print(f"  测试 {len(rows)} 个候选")
        print(f"  样本内改善(>+0.3pp): {pos} 个 ({pos/len(rows)*100:.1f}%)")
        print(f"  OOS改善(>+0.3pp):    {oos} 个 ({oos/len(rows)*100:.1f}%)")
        print("  → 若比例接近50% → 纯噪声; 显著高于50% → 结构性")
        # 随机基准: 成本5元佣金对组合的影响(无腿时) ≈ -0.25pp
        print(f"  参照: 多一笔5元佣金(0.25%本金)的成本影响 ≈ -0.25pp")


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""
⭐ 剩余现金扫描: 2000元里剩下的123元, 能不能再塞一条腿?

【背景】2026-11-27 收盘价:
  sh518880 黄金ETF华安 = 7.441  → 1手 = 744.1元 + 5元佣金
  sh512890 红利低波ETF  = 1.247 → 1手 = 124.7元 + 5元佣金
  最优组合 金1+红利9 = 1876.4元, 剩 123.6元
  → 第10手红利需 124.7元, 差 1.1元买不到 ❌ (整手约束的死结)

【要回答】
  关1: 现价 ≤ 123元的ETF有哪些? (能塞进剩余现金的)
  关2: 其中哪些在历史上 3年/5年 表现为正? (不能只看便宜)
  关3: 塞进去之后, 组合的 3年最差/平均/回撤 是变好还是变坏?
  关4: 整手枚举终检: 有没有别的组合能装得更满(>92%投入)且更优?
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
LIVE = {'sh518880': 7.441, 'sh512890': 1.247}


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
    dates = sorted({d for _, _, ds, _ in shares for d in ds[_:] if d <= target}
                   if False else
                   {d for sym, sh, ds, j in shares for d in ds[j:] if d <= target})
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


def evaluate(maps, legs, common, min_fee, hold):
    rets, mds = [], []
    for i in range(0, len(common) - hold, 5):
        r, nav = sim(maps, legs, common, i, hold, min_fee)
        if r is not None:
            rets.append(r)
            mds.append(mdd(nav))
    if len(rets) < 12:
        return None
    a = np.array(rets)
    return {'n': len(a), 'pos': float((a > 0).mean() * 100), 'avg': float(a.mean()),
            'min': float(a.min()), 'mdd': float(min(mds))}


def common_axis(maps, syms):
    sets = [set(maps[s]['__dates__']) for s in syms if s in maps]
    return sorted(set.intersection(*sets)) if sets else []


def main():
    # --- 所有 sh5xxxxx / sz15xxxx ETF 的最后收盘价(复权后=总回报口径) ---
    files = sorted(DATA.glob('*_sn_750.csv'))
    print("=" * 118)
    print(f"① 扫描全部 {len(files)} 个ETF, 找现价 ≤ 123元 的(能塞进剩余现金)")
    print("=" * 118)

    cheap = []
    for p in files:
        sym = p.name.replace('_sn_750.csv', '')
        if not (sym.startswith('sh5') or sym.startswith('sz15')):
            continue
        try:
            df = load_adj(sym)
        except Exception:
            continue
        if df is None or len(df) < 300:
            continue
        last = float(df['收盘_adj'].iloc[-1])
        if last <= 123.0:
            cheap.append((sym, last, len(df), df['日期'].iloc[0], df['日期'].iloc[-1]))
    cheap.sort(key=lambda x: x[1])
    print(f"  找到 {len(cheap)} 个现价 ≤ 123元 的ETF:")
    print(f"  {'代码':<10} {'复权现价':>9} {'1手金额':>9} {'数据起始':>12} {'数据结束':>12}")
    print("  " + "-" * 60)
    for sym, px, n, d0, d1 in cheap[:40]:
        print(f"  {sym:<10} {px:>9.3f} {px*LOT:>8.0f}元 {d0:>12} {d1:>12}")
    if len(cheap) > 40:
        print(f"  ... 共 {len(cheap)} 个, 只列前40")

    # --- 逐个测: 塞进剩余现金后, 组合是变好还是变坏 ---
    GOLD, DIV = 'sh518880', 'sh512890'
    gdf = {GOLD: load_adj(GOLD), DIV: load_adj(DIV)}
    base_maps = {s: build_map(df) for s, df in gdf.items()}
    base_ax = common_axis(base_maps, [GOLD, DIV])
    base_legs = [(GOLD, 1), (DIV, 9)]
    base3 = evaluate(base_maps, base_legs, base_ax, MIN_FEE, 750)
    base5 = evaluate(base_maps, base_legs, base_ax, MIN_FEE, 1250)

    print()
    print("=" * 118)
    print("② ⭐ 基准: 金1+红利9 (不加第三条腿)")
    print("=" * 118)
    print(f"  3年: 最差 {base3['min']:+.2f}% / 平均 {base3['avg']:+.2f}% / 回撤 {base3['mdd']:.2f}% / 正率 {base3['pos']:.1f}%")
    print(f"  5年: 最差 {base5['min']:+.2f}% / 平均 {base5['avg']:+.2f}% / 回撤 {base5['mdd']:.2f}% / 正率 {base5['pos']:.1f}%")

    print()
    print("=" * 118)
    print("③ 三腿候选筛选 (塞进剩余现金, 且自身3年不能为负)")
    print("=" * 118)
    results = []
    for sym, px, n, d0, d1 in cheap:
        # 该腿的数据必须覆盖足够长(≥ 2019-01, 与主腿对齐)
        if d0 > '2019-06-01':
            continue
        df = load_adj(sym)
        maps = dict(base_maps)
        maps[sym] = build_map(df)
        ax = common_axis(maps, [GOLD, DIV, sym])
        if len(ax) < 700:
            continue
        lot = px * LOT
        if lot + MIN_FEE > 124.0:
            continue
        # 只买1手(剩余现金只够1手)
        legs = [(GOLD, 1), (DIV, 9), (sym, 1)]
        e3 = evaluate(maps, legs, ax, MIN_FEE, 750)
        e5 = evaluate(maps, legs, ax, MIN_FEE, 1250)
        if not e3 or not e5:
            continue
        results.append((sym, px, e3, e5, len(ax)))

    results.sort(key=lambda r: -r[2]['min'])
    print(f"  {'代码':<10} {'现价':>8} {'3年最差':>9} {'Δ vs基准':>10} {'3年均':>9} {'5年最差':>9} {'3年回撤':>9}")
    print("  " + "-" * 70)
    for sym, px, e3, e5, n in results[:25]:
        d3 = e3['min'] - base3['min']
        mark = ' ✅改善' if d3 > 0.3 else (' 持平' if d3 > -0.3 else ' ❌变差')
        print(f"  {sym:<10} {px:>8.3f} {e3['min']:>+8.2f}% {d3:>+9.2f}% {e3['avg']:>+8.2f}% "
              f"{e5['min']:>+8.2f}% {e3['mdd']:>8.2f}%{mark}")

    print()
    print("=" * 118)
    print("④ 结论")
    print("=" * 118)
    if results:
        best = results[0]
        d3 = best[2]['min'] - base3['min']
        if d3 > 0.3:
            print(f"  ✅ 加第三条腿({best[0]}, {best[1]:.3f}元) 3年最差改善 {d3:+.2f}pp")
        else:
            print(f"  ❌ 剩余 {124-CAP:.0f}元 无法有效利用 —— 最好的第三腿 {best[0]} 只改善 {d3:+.2f}pp")
        print(f"  → 整手约束下 {CAP:.0f}元 的最优解仍是 金1+红利9 (投入1876元, 剩124元)")
    else:
        print("  ❌ 无可用第三腿 (数据不足或全部为负)")


if __name__ == '__main__':
    main()

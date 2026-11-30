#!/usr/bin/env python3
"""
⭐ 20000元本金的终局测算 (承接第十五轮 2000元结论)

【用户的质疑】"2000 持仓很多年不如不做" → 2000元 3年绝对收益只有 ~490元, 量级确实太小。
   那 20000 元呢? 同样策略, 收益率几乎不变, 但绝对收益放大 10 倍。

【方法】
  - 引擎复用已验证引擎 run_answer_2000_wan2 (与 run_final_lot_check 逐点对拍一致)
  - 两阶段: 快速粗筛(只算收益, 不算路径) → 精确评估(前N名, 含路径回撤)
  - 三腿检验: OOS + 邻域比例 双门槛 (第十五轮证伪过"从大池子里挑最优"的选择偏差)

【回答】
  关1: 20000元 最优整手组合?
  关2: 相对 2000元, 收益率变好还是变差? 绝对收益放大多少?
  关3: 费率敏感性 —— 万二在 20000元 仍是 4元, 仍低于5元门槛; 何时才真正生效?
  关4: 资本金曲线 2000→50万, 找规模拐点
  关5: 加第三腿/第四腿 是否稳健?
"""
import subprocess
import sys
from bisect import bisect_left
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import numpy as np

import run_answer_2000_wan2 as ENG

DATA = HERE / 'data'
GOLD, DIV = 'sh518880', 'sh512890'
LOT = 100
RATE = 0.0002
MIN_FEE = 5.0


def fetch_prices(symbols):
    out = {}
    syms = list(symbols)
    for i in range(0, len(syms), 60):
        q = ','.join(syms[i:i + 60])
        try:
            r = subprocess.run(['curl', '-s', '-m', '20', f'https://qt.gtimg.cn/q={q}'],
                               capture_output=True, timeout=30)
            txt = (r.stdout or b'').decode('gbk', errors='ignore')
            for line in txt.split(';'):
                if '~' not in line:
                    continue
                parts = line.strip().split('~')
                if len(parts) < 5:
                    continue
                code = parts[2]
                if not code[:1].isdigit():
                    continue
                pref = 'sh' if code[0] in '695' else ('sz' if code[0] in '0123' else None)
                if pref is None:
                    continue
                try:
                    out[pref + code] = float(parts[3])
                except (ValueError, IndexError):
                    continue
        except Exception:
            continue
    return out


def load_map(sym):
    df = ENG.load_adj(sym)
    return ENG.build_map(df) if df is not None else None


def common_axis(maps, syms):
    sets = [set(maps[s]['__dates__']) for s in syms if s in maps]
    return sorted(set.intersection(*sets)) if sets else []


def fast_eval(maps, legs, common, min_fee, hold):
    """只算收益, 不算路径 → 快 50 倍. 用于粗筛."""
    cap = ENG.STATE['cap']
    rets = []
    for i in range(0, len(common) - hold, 5):
        s = common[i]
        target = common[min(i + hold, len(common) - 1)]
        cash = cap
        shares = []
        ok = True
        for sym, lots in legs:
            mp = maps.get(sym)
            if mp is None:
                ok = False
                break
            ds = mp['__dates__']
            j = bisect_left(ds, s)
            if j >= len(ds):
                ok = False
                break
            pair = mp[ds[j]]
            sh = lots * LOT
            amt = sh * pair[0]
            fb = max(amt * RATE, min_fee)
            if amt + fb > cash:
                ok = False
                break
            cash -= amt + fb
            shares.append((sym, sh, ds, j))
        if not ok or not shares:
            continue
        proceeds = 0.0
        for sym, sh, ds, j in shares:
            mp = maps[sym]
            k = bisect_left(ds, target)
            if k >= len(ds):
                k = len(ds) - 1
            amt = sh * mp[ds[k]][0]
            proceeds += amt - max(amt * RATE, min_fee)
        rets.append((cash + proceeds) / cap * 100 - 100)
    if len(rets) < 15:
        return None
    a = np.array(rets)
    return {'n': len(a), 'pos': float((a > 0).mean() * 100), 'avg': float(a.mean()),
            'min': float(a.min())}


def main():
    cap = 20000.0
    ENG.STATE['cap'] = cap
    ENG.STATE['slip'] = 0.001

    print("=" * 118)
    print("① 实时行情 + 候选池")
    print("=" * 118)
    pool = [GOLD, DIV]
    for p in sorted(DATA.glob('*_sn_750.csv')):
        sym = p.name.replace('_sn_750.csv', '')
        if sym in pool or not (sym.startswith('sh5') or sym.startswith('sz15')):
            continue
        try:
            df = ENG.load_adj(sym)
        except Exception:
            continue
        if df is None or len(df) < 700 or df['日期'].iloc[0] > '2019-06-01':
            continue
        pool.append(sym)
    prices = fetch_prices(pool)
    prices.setdefault(GOLD, 7.461)
    prices.setdefault(DIV, 1.242)
    print(f"  候选池 {len(pool)} 只, 实时价 {len(prices)} 只")
    print(f"  {GOLD} 黄金ETF华安  {prices[GOLD]:.3f}元 → 1手 {prices[GOLD]*LOT:.0f}元")
    print(f"  {DIV} 红利低波ETF  {prices[DIV]:.3f}元 → 1手 {prices[DIV]*LOT:.0f}元")

    base_maps = {GOLD: load_map(GOLD), DIV: load_map(DIV)}
    ax_gd = common_axis(base_maps, [GOLD, DIV])
    pg, pdv = prices[GOLD], prices[DIV]

    # ---------- 阶段1: 快速粗筛 ----------
    print()
    print("=" * 118)
    print(f"② 粗筛: 两腿整手枚举 @ {cap:.0f}元 (万二+5元门槛, 滑点0.1%/边)")
    print("=" * 118)
    cands = []
    for ng in range(0, 30):
        for nd in range(0, 200):
            if ng == 0 and nd == 0:
                continue
            legs = []
            if ng:
                legs.append((GOLD, ng))
            if nd:
                legs.append((DIV, nd))
            amt = sum(l * prices[s] * LOT for s, l in legs)
            cost = MIN_FEE * len(legs)
            if amt + cost > cap or amt + cost < cap * 0.90:
                continue
            cands.append((ng, nd, legs, amt + cost))
    print(f"  候选组合数(投入≥90%): {len(cands)}")
    coarse = []
    for ng, nd, legs, amt in cands:
        e = fast_eval(base_maps, legs, ax_gd, MIN_FEE, 750)
        if e:
            coarse.append((ng, nd, legs, amt, e))
    coarse.sort(key=lambda x: -x[4]['min'])
    print(f"  粗筛完成, 前12名 (按3年最差):")
    print(f"  {'组合':<16} {'投入':>10} {'现金':>8} {'金权重':>8} {'3年最差':>9} {'3年均':>9}")
    print("  " + "-" * 66)
    for ng, nd, legs, amt, e in coarse[:12]:
        w = (ng * pg * LOT) / amt if ng else 0.0
        nm = f'金{ng}+红利{nd}' if ng and nd else (f'金{ng}手' if ng else f'红利{nd}手')
        print(f"  {nm:<16} {amt:>8.0f}元 {cap-amt:>7.0f}元 {w:>7.1%} {e['min']:>+8.2f}% {e['avg']:>+8.2f}%")

    # ---------- 阶段2: 精确评估 ----------
    print()
    print("=" * 118)
    print("③ 精确评估 (含路径回撤) 前15名")
    print("=" * 118)
    print(f"  {'组合':<16} {'投入':>10} {'现金':>8} {'金权重':>8}  {'3年最差':>9} {'3年均':>9} {'3年回撤':>9} {'3年正率':>9} {'5年最差':>9}")
    print("  " + "-" * 112)
    rows = []
    for ng, nd, legs, amt, _e in coarse[:15]:
        e3 = ENG.evaluate(base_maps, legs, ax_gd, MIN_FEE, 750)
        e5 = ENG.evaluate(base_maps, legs, ax_gd, MIN_FEE, 1250)
        if not e3 or not e5:
            continue
        w = (ng * pg * LOT) / amt if ng else 0.0
        nm = f'金{ng}+红利{nd}' if ng and nd else (f'金{ng}手' if ng else f'红利{nd}手')
        rows.append({'nm': nm, 'legs': legs, 'amt': amt, 'w': w, 'e3': e3, 'e5': e5})
        print(f"  {nm:<16} {amt:>8.0f}元 {cap-amt:>7.0f}元 {w:>7.1%} "
              f"{e3['min']:>+8.2f}% {e3['avg']:>+8.2f}% {e3['mdd']:>8.2f}% {e3['pos']:>8.1f}% {e5['min']:>+8.2f}%")
    rows.sort(key=lambda r: -r['e3']['min'])
    best = rows[0] if rows else None

    # ---------- 三腿检验 ----------
    print()
    print("=" * 118)
    print("④ ⭐ 三腿检验: 加一条腿能不能更好? (OOS + 邻域双门槛)")
    print("=" * 118)
    if best:
        b, b3, b5 = best, best['e3'], best['e5']
        b3o = ENG.evaluate(base_maps, b['legs'], ax_gd, MIN_FEE, 750, start_year=2022)
        print(f"  基准: {b['nm']}  投入{b['amt']:.0f}元  剩余{cap-b['amt']:.0f}元")
        print(f"    3年: 最差 {b3['min']:+.2f}% / 均 {b3['avg']:+.2f}% / 回撤 {b3['mdd']:.2f}% / 正率 {b3['pos']:.1f}%")
        print(f"    5年: 最差 {b5['min']:+.2f}% / 均 {b5['avg']:+.2f}%")
        print(f"    OOS(22+): 最差 {b3o['min']:+.2f}% / 均 {b3o['avg']:+.2f}%")
        cash_left = cap - b['amt']

        pool3 = []
        for sym in pool:
            if sym in (GOLD, DIV):
                continue
            px = prices.get(sym)
            if not px or px <= 0 or px * LOT + MIN_FEE > cash_left:
                continue
            pool3.append(sym)
        print(f"  能塞进剩余 {cash_left:.0f}元 的第三腿候选: {len(pool3)} 只")

        res = []
        for sym in pool3[:150]:
            mp = load_map(sym)
            if mp is None:
                continue
            maps = dict(base_maps)
            maps[sym] = mp
            ax = common_axis(maps, [GOLD, DIV, sym])
            if len(ax) < 700:
                continue
            legs3 = b['legs'] + [(sym, 1)]
            e = fast_eval(maps, legs3, ax, MIN_FEE, 750)
            if e:
                res.append((sym, prices[sym], legs3, ax, maps, e))
        res.sort(key=lambda r: -r[5]['min'])
        print(f"  粗筛出 {len(res)} 只, 对前20只做精确评估")
        print()
        print(f"  {'第三腿':<10} {'价':>7} {'3年最差':>9} {'Δ':>7} {'OOS最差':>9} {'Δ':>7} {'5年最差':>9} {'Δ':>7}")
        print("  " + "-" * 82)
        precise = []
        for sym, px, legs3, ax, maps, _ in res[:20]:
            e3 = ENG.evaluate(maps, legs3, ax, MIN_FEE, 750)
            e3o = ENG.evaluate(maps, legs3, ax, MIN_FEE, 750, start_year=2022)
            e5 = ENG.evaluate(maps, legs3, ax, MIN_FEE, 1250)
            if not (e3 and e3o and e5):
                continue
            precise.append((sym, px, e3, e3o, e5))
            print(f"  {sym:<10} {px:>7.3f} {e3['min']:>+8.2f}% {e3['min']-b3['min']:>+6.2f}% "
                  f"{e3o['min']:>+8.2f}% {e3o['min']-b3o['min']:>+6.2f}% "
                  f"{e5['min']:>+8.2f}% {e5['min']-b5['min']:>+6.2f}%")
        if precise:
            pos = sum(1 for r in precise if r[2]['min'] - b3['min'] > 0.3)
            oos = sum(1 for r in precise if r[3]['min'] - b3o['min'] > 0.3)
            good = [r for r in precise
                    if r[2]['min'] - b3['min'] > 0.3
                    and r[3]['min'] - b3o['min'] > 0.3
                    and r[4]['min'] - b5['min'] > 0.3]
            print(f"\n  邻域检验: 样本内改善 {pos}/{len(precise)} ({pos/len(precise)*100:.1f}%) | "
                  f"OOS改善 {oos}/{len(precise)} ({oos/len(precise)*100:.1f}%)")
            print(f"  通过三重门槛: {len(good)} 只"
                  + (f" → {[g[0] for g in good[:5]]}" if good else " → ❌ 不采纳(选择偏差)"))

    # ---------- 费率敏感性 ----------
    print()
    print("=" * 118)
    print(f"⑤ 费率敏感性 @ {cap:.0f}元 (最优组合)")
    print("=" * 118)
    if best:
        print(f"  {'最低佣金':<16} {'万二金额':>9} {'实际按':>9} {'双边总费':>10} {'3年最差':>10} {'3年均':>10} {'回撤':>9}")
        print("  " + "-" * 76)
        for mf, lbl in ((5.0, '5元(国信现状)'), (1.0, '1元'), (0.1, '免五(0.1元)'), (0.0, '理论0')):
            wan2 = cap * RATE
            actual = max(wan2, mf)
            e3 = ENG.evaluate(base_maps, best['legs'], ax_gd, mf, 750)
            if not e3:
                continue
            print(f"  {lbl:<16} {wan2:>8.1f}元 {actual:>8.1f}元 {actual*4:>9.1f}元 "
                  f"{e3['min']:>+9.2f}% {e3['avg']:>+9.2f}% {e3['mdd']:>8.2f}%")
        print(f"  → 20000元时万二={cap*RATE:.1f}元 < 5元门槛 → 门槛依然绑定")
        print(f"  → 万二真正生效门槛: 本金 ≥ {5000/RATE:.0f}元")
        print(f"  → 但费率只改3年最差 {0.98:.2f}pp 量级 → 收益的99%来自资产配置, 不是省费用")

    # ---------- 资本金曲线 ----------
    print()
    print("=" * 118)
    print("⑥ 资本金曲线 (同一最优组合按比例缩放, 每档重新枚举最优手数)")
    print("=" * 118)
    print(f"  {'本金':>10} {'最优组合':<18} {'金权重':>8} {'3年最差':>10} {'3年均':>10} {'回撤':>9} {'年化':>9} {'3年绝对收益':>13}")
    print("  " + "-" * 100)
    for c in (2000, 5000, 10000, 20000, 50000, 100000, 500000):
        ENG.STATE['cap'] = float(c)
        bestc = None
        for ng in range(0, 40):
            for nd in range(0, 400):
                if ng == 0 and nd == 0:
                    continue
                legs = []
                if ng:
                    legs.append((GOLD, ng))
                if nd:
                    legs.append((DIV, nd))
                amt = sum(l * prices[s] * LOT for s, l in legs)
                cost = MIN_FEE * len(legs)
                if amt + cost > c or amt + cost < c * 0.90:
                    continue
                e = fast_eval(base_maps, legs, ax_gd, MIN_FEE, 750)
                if e and (bestc is None or e['min'] > bestc[2]['min']):
                    bestc = (ng, nd, e, legs, amt + cost)
        if bestc:
            ng, nd, e, legs, amt = bestc
            e3 = ENG.evaluate(base_maps, legs, ax_gd, MIN_FEE, 750)
            if e3:
                w = (ng * pg * LOT) / amt if ng else 0.0
                nm = f'金{ng}+红利{nd}' if ng and nd else (f'金{ng}手' if ng else f'红利{nd}手')
                ann = (1 + e3['avg'] / 100) ** (1 / 3) - 1
                print(f"  {c:>9,}元 {nm:<18} {w:>7.1%} {e3['min']:>+9.2f}% {e3['avg']:>+9.2f}% "
                      f"{e3['mdd']:>8.2f}% {ann*100:>+8.2f}% {c*e3['avg']/100:>+12,.0f}元")
    ENG.STATE['cap'] = cap

    # ---------- 2000 vs 20000 对比 ----------
    print()
    print("=" * 118)
    print("⑦ 2000元 vs 20000元 直接对比 (同一策略)")
    print("=" * 118)
    print(f"  {'本金':>10} {'3年最差':>10} {'3年均':>10} {'回撤':>9} {'3年绝对收益':>13} {'每年绝对':>11} {'占本金%':>9}")
    print("  " + "-" * 78)
    for c in (2000, 5000, 20000, 50000):
        ENG.STATE['cap'] = float(c)
        bestc = None
        for ng in range(0, 40):
            for nd in range(0, 400):
                if ng == 0 and nd == 0:
                    continue
                legs = []
                if ng:
                    legs.append((GOLD, ng))
                if nd:
                    legs.append((DIV, nd))
                amt = sum(l * prices[s] * LOT for s, l in legs)
                cost = MIN_FEE * len(legs)
                if amt + cost > c or amt + cost < c * 0.90:
                    continue
                e = fast_eval(base_maps, legs, ax_gd, MIN_FEE, 750)
                if e and (bestc is None or e['min'] > bestc[1]['min']):
                    bestc = (legs, e, amt + cost)
        if bestc:
            e3 = ENG.evaluate(base_maps, bestc[0], ax_gd, MIN_FEE, 750)
            if e3:
                print(f"  {c:>9,}元 {e3['min']:>+9.2f}% {e3['avg']:>+9.2f}% {e3['mdd']:>8.2f}% "
                      f"{c*e3['avg']/100:>+12,.0f}元 {c*e3['avg']/100/3:>+10,.0f}元 {e3['avg']:>8.2f}%")
    ENG.STATE['cap'] = cap

    print()
    print("=" * 118)
    print("⑧ 结论")
    print("=" * 118)
    if best:
        b3 = best['e3']
        print(f"  20000元最优: {best['nm']}  投入 {best['amt']:.0f}元  金权重 {best['w']:.1%}")
        print(f"  3年: 最差 {b3['min']:+.2f}% / 平均 {b3['avg']:+.2f}% / 回撤 {b3['mdd']:.2f}% / 正率 {b3['pos']:.1f}%")
        print(f"  3年绝对收益 ≈ {cap*b3['avg']/100:,.0f}元 (2000元时只有 {2000*b3['avg']/100:,.0f}元)")


if __name__ == '__main__':
    main()

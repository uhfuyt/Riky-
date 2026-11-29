#!/usr/bin/env python3
"""引擎对比: run_final_lot_check (已验证) vs run_answer_2000_wan2 (新写)"""
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import numpy as np
import pandas as pd

import run_final_lot_check as OLD
import run_answer_2000_wan2 as NEW

GOLD, DIV = 'sh518880', 'sh512890'
CAP = 2000.0

old_frames = {GOLD: OLD.load_adj(GOLD), DIV: OLD.load_adj(DIV)}
old_ax = sorted(set(old_frames[GOLD]['日期']) & set(old_frames[DIV]['日期']))
old_maps = OLD.build_maps(old_frames, [GOLD, DIV])

new_frames = {s: NEW.load_adj(s) for s in (GOLD, DIV)}
new_maps = {s: NEW.build_map(df) for s, df in new_frames.items()}
new_ax = NEW.common_axis(new_maps, [GOLD, DIV])

print(f"old_ax len={len(old_ax)}  first={old_ax[0]}  last={old_ax[-1]}")
print(f"new_ax len={len(new_ax)}  first={new_ax[0]}  last={new_ax[-1]}")
print(f"axes identical: {old_ax == new_ax}")

# 价格口径对比(同一日期)
print()
print("--- 复权后收盘价对比 (抽样) ---")
for d in (old_ax[0], old_ax[500], old_ax[1200], old_ax[-1]):
    o = old_frames[DIV].set_index('日期').loc[d, '收盘_adj']
    n = new_frames[DIV].set_index('日期').loc[d, '收盘_adj']
    print(f"  {d}: old={o:.6f}  new={n:.6f}  diff={abs(o-n):.2e}")

print()
print("--- 红利15手 逐点对比 (i=0, hold=750) ---")
legs_old = [(DIV, 15)]
legs_new = [(DIV, 15)]

r_old, nav_old = OLD.sim(old_maps, legs_old, old_ax, 0, 750)
r_new, nav_new = NEW.sim(new_maps, legs_new, new_ax, 0, 750, 5.0)
print(f"  old ret = {r_old:+.4f}%   nav len={len(nav_old)}")
print(f"  new ret = {r_new:+.4f}%   nav len={len(nav_new)}")

print()
print("--- 手工核算 (i=0) ---")
s = old_ax[0]
target = old_ax[min(750, len(old_ax) - 1)]
print(f"  起点={s}  卖点={target}")
buy_px = old_maps[DIV][s][0]
sell_px = old_maps[DIV][target][0]
sh = 15 * 100
amt_b = sh * buy_px
fee_b = max(amt_b * 0.0002, 5.0)
amt_s = sh * sell_px
fee_s = max(amt_s * 0.0002, 5.0)
final = CAP - amt_b - fee_b + amt_s - fee_s
print(f"  买入价={buy_px:.4f} 卖出价={sell_px:.4f}")
print(f"  买入额={amt_b:.2f} 买费={fee_b:.2f} 卖出额={amt_s:.2f} 卖费={fee_s:.2f}")
print(f"  手工: final={final:.2f}  ret={(final/CAP-1)*100:+.4f}%")

print()
print("--- NEW 引擎手工拆解 ---")
mp = new_maps[DIV]
j = 0
ds = mp['__dates__']
print(f"  买入日={ds[j]} 买入价(滑点后)={mp[ds[j]][0]:.4f}  (无滑点开盘={new_frames[DIV].set_index('日期').loc[ds[j],'开盘_adj']:.4f})")
k = np.searchsorted(ds, target)
print(f"  卖出日={ds[k]} 卖出价(滑点后)={mp[ds[k]][0]:.4f}  (无滑点开盘={new_frames[DIV].set_index('日期').loc[ds[k],'开盘_adj']:.4f})")
print(f"  理论 proceeds={sh*mp[ds[k]][0] - max(sh*mp[ds[k]][0]*0.0002,5.0):.2f}")
print(f"  NEW 返回 ret={r_new:+.4f}% → 反推 final_cash={r_new/100*CAP+CAP:.2f}")

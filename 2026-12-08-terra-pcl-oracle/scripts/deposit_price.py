# Recomputes the price a deposit recorded under PCL 1.2.17 (the ratio of the deposit's leftovers),
# from the pool's state in the block before. Only valid when the deposit was the block's first action
# on the pool. 
from decimal import Decimal as mpf, getcontext
from chain import *
getcontext().prec = 60

def calc_d(x, amp, gamma):
    def f(d):
        k0 = x[0] * x[1] * 4 / d ** 2
        k = amp * gamma ** 2 * k0 / (gamma + 1 - k0) ** 2
        return k * d * (x[0] + x[1]) + x[0] * x[1] - k * d ** 2 - (d / 2) ** 2
    lo, hi = 2 * (x[0] * x[1]).sqrt(), x[0] + x[1]
    assert f(lo) * f(hi) <= 0
    for _ in range(200):
        mid = (lo + hi) / 2
        if f(lo) * f(mid) <= 0: hi = mid
        else: lo = mid
    return (lo + hi) / 2

def fee(xp, p):
    k = xp[0] * xp[1] * 4 / (xp[0] + xp[1]) ** 2
    k = p["fee_gamma"] / (p["fee_gamma"] + 1 - k)
    return k * p["mid_fee"] + (1 - k) * p["out_fee"]

def deposit_price(pool, height, deposits):
    cfg = raw(pool, "config", height - 1)
    ps = cfg["pool_state"]
    scale = mpf(ps["price_state"]["price_scale"])
    amp, gamma = mpf(ps["future"]["amp"]), mpf(ps["future"]["gamma"])
    p = {k: mpf(cfg["pool_params"][k]) for k in ("mid_fee", "out_fee", "fee_gamma")}
    st = smart(pool, {"pool": {}}, height - 1)
    bal = [mpf(a["amount"]) / 10 ** 6 for a in st["assets"]]
    total = mpf(st["total_share"]) / 10 ** 6
    dep = [mpf(d) / 10 ** 6 for d in deposits]
    old_xp = [bal[0], bal[1] * scale]
    new_xp = [bal[0] + dep[0], (bal[1] + dep[1]) * scale]
    share = total * calc_d(new_xp, amp, gamma) / calc_d(old_xp, amp, gamma) - total
    idep = [dep[0], dep[1] * scale]
    avg = (idep[0] + idep[1]) / 2
    share *= 1 - abs(idep[0] - avg) * fee(new_xp, p) / (idep[0] + idep[1])
    ratio = share / (total + share)
    diffs = [abs(dep[0] - new_xp[0] * ratio), abs(dep[1] - new_xp[1] * ratio / scale)]
    return diffs, diffs[0] / diffs[1]

CASES = [
    ("LUNA/arbLUNA", 24106082, (25000000000, 4844110487)),
    ("ampLUNA/arbLUNA", 24106082, (11988000000, 15254751761)),
    ("LUNA/ampLUNA", 24106082, (30000000000, 7386410671)),
    ("LUNA/ampLUNA", 24107276, (30000000000, 7359805192)),
]
for name, h, dep in CASES:
    diffs, price = deposit_price(POOLS[name], h, dep)
    print(f"{name:16} height {h}: leftovers {float(diffs[0]):.6f} and {float(diffs[1]):.9f} -> recorded price {float(price):,.2f}")

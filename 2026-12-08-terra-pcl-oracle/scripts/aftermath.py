# When the damaged pools' oracles returned to market and their price scales stopped moving.
from chain import *
def block_time(h):
    return get(f"/cosmos/base/tendermint/v1beta1/blocks/{h}")["block"]["header"]["time"][:19]
for name in ("LUNA/arbLUNA", "ampLUNA/arbLUNA"):
    pool = POOLS[name]
    state = lambda h: raw(pool, "config", h)["pool_state"]["price_state"]
    final = state(END_HEIGHT)
    lo, hi = 24107667, END_HEIGHT  # last attacker swap .. upgrade
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if state(mid)["price_scale"] == final["price_scale"]: hi = mid
        else: lo = mid
    s = state(hi)
    print(f"{name}: price scale reached its final {float(final['price_scale']):.4f} at height {hi} ({block_time(hi)} UTC); oracle then {float(s['oracle_price']):.4f}, at the upgrade {float(final['oracle_price']):.4f}")

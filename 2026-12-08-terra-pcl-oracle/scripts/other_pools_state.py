# Price state of the other PCL pools the attacker touched, right before and after each of their transactions.
import json
from chain import *
touched = json.load(open("data/pools_touched.json"))
DAMAGED = {POOLS["LUNA/arbLUNA"], POOLS["ampLUNA/arbLUNA"]}
for pool, d in touched.items():
    if d["type"] != {"custom": "concentrated"} or pool in DAMAGED: continue
    print(f"\n{pool[:16]} {d['assets']}")
    for k in d["txs"]:
        h = int(k.split("@")[1])
        for hh in (h - 1, h):
            c = raw(pool, "config", hh)["pool_state"]["price_state"]
            print(f"   {k:20} {'before' if hh < h else 'after '} last {float(c['last_price']):>12.6g} oracle {float(c['oracle_price']):>12.6g} scale {float(c['price_scale']):>12.6g} xcp_real {float(c['xcp_profit_real']):.6f}")

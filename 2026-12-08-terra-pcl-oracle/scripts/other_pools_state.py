# Price state of the other PCL pools the attacker touched, at the end of the block before each of their transactions and at the end of its block.
import json
from chain import *
touched = json.load(open("data/pools_touched.json"))
out = open("data/other_pools_state.txt", "w")
DAMAGED = {POOLS["LUNA/arbLUNA"], POOLS["ampLUNA/arbLUNA"]}
for pool, d in touched.items():
    if d["type"] != {"custom": "concentrated"} or pool in DAMAGED: continue
    line = f"\n{pool[:16]} {d['assets']}"; print(line); out.write(line + "\n")
    for k in d["txs"]:
        h = int(k.split("@")[1])
        for hh in (h - 1, h):
            c = raw(pool, "config", hh)["pool_state"]["price_state"]
            line = f"   {k:20} {'before' if hh < h else 'after '} last {float(c['last_price']):>12.6g} oracle {float(c['oracle_price']):>12.6g} scale {float(c['price_scale']):>12.6g} xcp_real {float(c['xcp_profit_real']):.6f}"; print(line); out.write(line + "\n")

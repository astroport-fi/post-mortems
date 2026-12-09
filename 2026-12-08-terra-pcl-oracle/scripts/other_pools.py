# Every pool the attacker touched, what they did there, and whether its price state was disturbed.
import json, collections
from chain import *
txs = json.load(open("data/txs.json"))
ME = {WALLET, PROXY}
touched = collections.defaultdict(lambda: collections.defaultdict(list))
for t in txs:
    if t["code"]: continue
    for e in t["events"]:
        if e["type"] != "wasm": continue
        a = {x["key"]: x["value"] for x in e["attributes"]}
        act = a.get("action")
        if act in ("swap", "provide_liquidity", "withdraw_liquidity") and (a.get("sender") in ME or a.get("receiver") in ME or act == "withdraw_liquidity"):
            touched[a["_contract_address"]][t["txhash"][:8] + "@" + t["height"]].append(act)
info = {}
for pool in touched:
    pair = smart(pool, {"pair": {}})
    names = []
    for ai in pair["asset_infos"]:
        if "native_token" in ai: names.append(ai["native_token"]["denom"][-10:])
        else:
            try: names.append(smart(ai["token"]["contract_addr"], {"token_info": {}})["symbol"])
            except Exception: names.append(ai["token"]["contract_addr"][:12])
    info[pool] = (names, pair["pair_type"])
    print(f"\n{pool} {names} {pair['pair_type']}")
    for k, acts in touched[pool].items():
        print("  ", k, dict(collections.Counter(acts)))
json.dump({p: {"assets": info[p][0], "type": info[p][1], "txs": {k: v for k, v in d.items()}} for p, d in touched.items()}, open("data/pools_touched.json", "w"), indent=1)

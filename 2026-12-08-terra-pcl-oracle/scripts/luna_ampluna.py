# Why the deposit-and-withdraw on LUNA/ampLUNA left no planted price: every action on the pool in the
# blocks of the three attempts, in execution order, with the price each one recorded.
import json, urllib.parse
from chain import *
POOL = POOLS["LUNA/ampLUNA"]
RPC = "https://terra-rpc.polkachu.com"
def rpc(path):
    return json.load(urllib.request.urlopen(urllib.request.Request(RPC + path, headers={"User-Agent": "curl/8"}), timeout=60))["result"]
for h in (24106082, 24106884, 24107276):
    res = rpc(f"/tx_search?query=%22tx.height%3D{h}%22&per_page=100&order_by=%22asc%22")
    print(f"\nheight {h}: {res['total_count']} txs")
    before = raw(POOL, "config", h - 1)["pool_state"]["price_state"]
    after = raw(POOL, "config", h)["pool_state"]["price_state"]
    print(f"  last_price before block {float(before['last_price']):.6f}, after block {float(after['last_price']):.6f}")
    for t in sorted(res["txs"], key=lambda t: t["index"]):
        acts = []
        for e in t["tx_result"]["events"]:
            if e["type"] != "wasm": continue
            a = {x["key"]: x["value"] for x in e["attributes"]}
            if a.get("_contract_address") != POOL: continue
            act = a.get("action")
            if act == "swap":
                acts.append(f"swap by {a['sender'][:14]}: {int(a['offer_amount'])/1e6:,.2f} {'LUNA' if a['offer_asset']=='uluna' else 'ampLUNA'} -> {int(a['return_amount'])/1e6:,.2f}")
            elif act in ("provide_liquidity", "withdraw_liquidity"):
                acts.append(f"{act} by {a.get('sender','')[:14]}")
        if acts:
            print(f"  tx index {t['index']} {t['hash'][:8]}:")
            for x in acts: print("     ", x)

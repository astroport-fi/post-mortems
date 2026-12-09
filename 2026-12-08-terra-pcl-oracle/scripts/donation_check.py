# Were tokens sent to the damaged pools outside swaps and liquidity events? Rebuilds each pool's
# balances from its swap, provide and withdraw events and compares them with the real balances,
# in raw token units. A direct transfer ("donation") would leave the real balance higher.
import re, urllib.parse
from chain import *
ASSETS = {"LUNA/arbLUNA": ("uluna", CW20["arbLUNA"]), "ampLUNA/arbLUNA": (CW20["ampLUNA"], CW20["arbLUNA"])}

def search(q):
    out, page = [], 1
    while True:
        d = get(f"/cosmos/tx/v1beta1/txs?query={urllib.parse.quote(q)}&limit=100&page={page}&order_by=ORDER_BY_ASC")
        out += d.get("tx_responses", [])
        if not d.get("tx_responses") or len(out) >= int(d.get("total", 0)): return out
        page += 1

def amounts(text):
    return {d: int(a) for a, d in re.findall(r"(\d+)([a-z0-9/]+)", text)}

for name, assets in ASSETS.items():
    pool = POOLS[name]
    bal = {a["info"].get("native_token", {}).get("denom") or a["info"]["token"]["contract_addr"]: int(a["amount"])
           for a in smart(pool, {"pool": {}}, START_HEIGHT)["assets"]}
    for t in search(f"wasm._contract_address='{pool}' AND tx.height>{START_HEIGHT} AND tx.height<={END_HEIGHT}"):
        for e in t["events"]:
            if e["type"] != "wasm": continue
            a = {x["key"]: x["value"] for x in e["attributes"]}
            if a.get("_contract_address") != pool: continue
            if a.get("action") == "swap":
                bal[a["offer_asset"]] += int(a["offer_amount"])
                bal[a["ask_asset"]] -= int(a["return_amount"]) + int(a.get("maker_fee_amount", 0))
            elif a.get("action") == "provide_liquidity":
                for d, x in amounts(a["assets"]).items(): bal[d] += x
            elif a.get("action") == "withdraw_liquidity":
                for d, x in amounts(a["refund_assets"]).items(): bal[d] -= x
    real = {a["info"].get("native_token", {}).get("denom") or a["info"]["token"]["contract_addr"]: int(a["amount"])
            for a in smart(pool, {"pool": {}}, END_HEIGHT)["assets"]}
    print(name)
    for d in assets:
        print(f"   {d[:16]:16} rebuilt from events {bal[d]:>18,}   real {real[d]:>18,}   unexplained {real[d] - bal[d]:+,}")

# Every swap and liquidity event on the two damaged pools from the first plant to now, valued in LUNA
# at the pre-attack hub exchange rates. Swaps' net take is the LPs' loss; it's grouped by sender.
import collections, urllib.parse
from chain import *
START = 24106082
ARB_RATE, AMP_RATE = 3.172737, 2.510187  # hub rates at 24106081, recomputed below
st = json.load(open("data/pool_states.json"))
ARB_RATE, AMP_RATE = st[0]["arb_rate"], st[0]["amp_rate"]
VALUE = {"uluna": 1.0, CW20["arbLUNA"]: ARB_RATE, CW20["ampLUNA"]: AMP_RATE}
def search(q):
    out, page = [], 1
    while True:
        d = get(f"/cosmos/tx/v1beta1/txs?query={urllib.parse.quote(q)}&limit=100&page={page}&order_by=ORDER_BY_ASC")
        out += d.get("tx_responses", [])
        if not d.get("tx_responses") or len(out) >= int(d.get("total", 0)): return out
        page += 1
rows = []
for name in ("LUNA/arbLUNA", "ampLUNA/arbLUNA"):
    pool = POOLS[name]
    txs = search(f"wasm._contract_address='{pool}' AND tx.height>={START}")
    print(name, "txs", len(txs))
    for t in txs:
        for e in t["events"]:
            if e["type"] != "wasm": continue
            a = {x["key"]: x["value"] for x in e["attributes"]}
            if a.get("_contract_address") != pool: continue
            act = a.get("action")
            if act == "swap":
                vin = int(a["offer_amount"]) * VALUE[a["offer_asset"]] / 1e6
                vout = int(a["return_amount"]) * VALUE[a["ask_asset"]] / 1e6
                rows.append(dict(pool=name, height=int(t["height"]), time=t["timestamp"], tx=t["txhash"], action="swap",
                                 sender=a["sender"], value_in=vin, value_out=vout, take=vout - vin,
                                 maker_fee=int(a.get("maker_fee_amount", 0)) * VALUE[a["ask_asset"]] / 1e6))
            elif act in ("provide_liquidity", "withdraw_liquidity"):
                rows.append(dict(pool=name, height=int(t["height"]), time=t["timestamp"], tx=t["txhash"], action=act,
                                 sender=a.get("sender", ""), detail={k: v for k, v in a.items() if k in ("assets", "share", "refund_assets", "withdrawn_share")}))
json.dump(rows, open("data/pool_flows.json", "w"), indent=1)
take = collections.defaultdict(float); n = collections.Counter()
for r in rows:
    if r["action"] == "swap":
        take[(r["pool"], r["sender"])] += r["take"]; n[(r["pool"], r["sender"])] += 1
print("\nnet LUNA taken by swaps, by pool and sender (top):")
for (p, s), v in sorted(take.items(), key=lambda x: -x[1])[:15]:
    print(f"  {p:16} {s} {v:>14,.1f} LUNA over {n[(p, s)]} swaps")
for p in ("LUNA/arbLUNA", "ampLUNA/arbLUNA"):
    print(p, "total net taken by all swaps:", f"{sum(v for (pp, s), v in take.items() if pp == p):,.1f}", "LUNA")
print("\nliquidity events:")
for r in rows:
    if r["action"] != "swap": print(" ", r["pool"], r["height"], r["time"], r["action"], r["sender"][:20], r["detail"])

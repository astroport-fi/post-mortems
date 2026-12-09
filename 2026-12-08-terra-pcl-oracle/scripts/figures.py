# Per-share values, the attacker's external transfers, and the oracle and price-scale checks.
# The LP loss and its split are in loss.py.
import json, collections
from chain import *
ps = json.load(open("data/pool_states.json"))
st = ps["steps"]
ARB, AMP = st[0]["arb_rate"], st[0]["amp_rate"]
VAL = {"LUNA/arbLUNA": (1.0, ARB), "ampLUNA/arbLUNA": (AMP, ARB)}
LUNA_USD = 100 / ps["luna_per_100_usdc"]
print(f"reference: arbLUNA {ARB:.6f} LUNA, ampLUNA {AMP:.6f} LUNA, LUNA ${LUNA_USD:.5f}")
for name, (v0, v1) in VAL.items():
    per = []
    for row in (st[0], st[3], st[-1]):
        p = row["pools"][name]
        per.append((p["balances"][0] * v0 + p["balances"][1] * v1) / p["lp"])
    print(f"{name}: value per LP {per[0]:.4f} -> after the extraction {per[1]:.4f} ({per[1]/per[0]-1:+.1%}) -> before the upgrade {per[2]:.4f} ({per[2]/per[0]-1:+.1%})")

# Transfers between the attacker's wallet and outside addresses: bank sends, and the IBC receive.
net = collections.Counter()
for t in json.load(open("data/txs.json")):
    if t["code"]: continue
    msgs = t["tx"]["body"]["messages"]
    if any(m["@type"].endswith("MsgSend") for m in msgs):
        for m in msgs:
            for c in m["amount"]:
                net[c["denom"]] += int(c["amount"]) * (1 if m["to_address"] == WALLET else -1)
    elif any(m["@type"].endswith("MsgRecvPacket") for m in msgs):
        for e in t["events"]:
            a = {x["key"]: x["value"] for x in e["attributes"]}
            if e["type"] == "transfer" and a.get("recipient") == WALLET:
                amount, denom = a["amount"][:len(a["amount"]) - len(a["amount"].lstrip("0123456789"))], a["amount"].lstrip("0123456789")
                net[denom] += int(amount)
print(f"attacker's external transfers, net: {-net[USDC]/1e6:,.6f} USDC received, {net['uluna']/1e6:,.6f} LUNA spent (${net['uluna']/1e6*LUNA_USD:,.2f})")

# The oracle after the wait, and the price scale after n repeg steps of 10% each.
HALF_LIFE = 600
for name, wait, steps in (("LUNA/arbLUNA", 3674, (7, 8)), ("ampLUNA/arbLUNA", 3674, (30, 31))):
    before, planted, after = (row["pools"][name] for row in (st[0], st[1], st[3]))
    alpha = 0.5 ** (wait / HALF_LIFE)
    oracle = float(planted["last_price"]) * (1 - alpha) + float(planted["oracle_price"]) * alpha
    print(f"{name}: planted {float(planted['last_price']):,.2f}; oracle after {wait} s {oracle:,.2f} (on chain {float(after['oracle_price']):,.2f})")
    for n in steps:
        scale = oracle * (1 - 0.9 ** n) + float(before["price_scale"]) * 0.9 ** n
        print(f"   price scale after {n} steps: {scale:,.1f}" + (f" (on chain {float(after['price_scale']):,.1f})" if n == steps[-1] else ""))

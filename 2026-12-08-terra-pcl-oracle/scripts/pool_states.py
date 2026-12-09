# Pool balances, LP supply and price state at each step of the attack.
from chain import *
HUB_ARB = "terra1r9gls56glvuc4jedsvc3uwh6vj95mqm9efc7hnweqxa2nlme5cyqxygy5m"
HUB_AMP = "terra10788fkzah89xrdm27zkj5yvhj9x3494lxawzm5qq3vvxcqz2yzaqyd3enk"
STEPS = [
    (24106081, "before plant #1"), (24106082, "after plant #1 (16FCD657)"),
    (24106716, "before extraction #1"), (24106717, "after extraction #1 (9785BA2E)"),
    (24106883, "before plant #2"), (24106884, "after plant #2 (935CD192)"),
    (24107275, "before plant #3"), (24107276, "after plant #3 (5F1E8206)"),
    (24107335, "before extraction #3"), (24107336, "after extraction #3 (AD7C9A27)"),
    (24107667, "after cash-out swaps (5F748880)"),
]
STEPS.append((END_HEIGHT, "before the upgrade"))
usdc_quote = smart(POOLS["LUNA/USDC"], {"simulation": {"offer_asset": {"info": {"native_token": {"denom": USDC}}, "amount": "100000000"}}}, START_HEIGHT)
luna_per_100_usdc = (int(usdc_quote["return_amount"]) + int(usdc_quote["commission_amount"])) / 1e6
print("fee-free quote for 100 USDC at", START_HEIGHT, ":", luna_per_100_usdc, "LUNA")
out = []
for h, label in STEPS:
    row = {"height": h, "label": label,
           "arb_rate": float(smart(HUB_ARB, {"state": {}}, h)["exchange_rate"]),
           "amp_rate": float(smart(HUB_AMP, {"state": {}}, h)["exchange_rate"]), "pools": {}}
    for name in ("LUNA/arbLUNA", "ampLUNA/arbLUNA", "LUNA/ampLUNA"):
        a = POOLS[name]
        p = smart(a, {"pool": {}}, h)
        ps = raw(a, "config", h)["pool_state"]["price_state"]
        row["pools"][name] = {"balances": [int(x["amount"]) for x in p["assets"]], "lp": int(p["total_share"]),
                              **{k: ps[k] for k in ("oracle_price", "last_price", "price_scale", "xcp_profit", "xcp_profit_real", "last_price_update")}}
    out.append(row)
    print(h, label, "arb", round(row["arb_rate"], 5), "amp", round(row["amp_rate"], 5))
    for n, v in row["pools"].items():
        print(f"   {n:16} bal {v['balances'][0]/1e6:>12.2f} {v['balances'][1]/1e6:>12.2f} lp {v['lp']/1e6:>12.2f} last {float(v['last_price']):>14.6g} oracle {float(v['oracle_price']):>12.6g} scale {float(v['price_scale']):>12.6g} xcp_real {float(v['xcp_profit_real']):.5f} xcp {float(v['xcp_profit']):.5f}")
json.dump({"luna_per_100_usdc": luna_per_100_usdc, "steps": out}, open("data/pool_states.json", "w"), indent=1)

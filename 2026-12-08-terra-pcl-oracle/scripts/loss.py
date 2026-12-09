# Liquidity providers' loss on the two damaged pools, computed two independent ways, valued at the
# pre-attack redemption rates. The attacker's own deposit-and-withdraw rounds left value in the pools,
# which went to the other LPs, so it is subtracted in both.
#   A. pool value before + deposits - withdrawals - pool value now - value the attacker's rounds left
#   B. value swaps took + maker fees that left the pools - value the attacker's rounds left
import json, re, collections
from chain import *
st = json.load(open("data/pool_states.json"))
flows = json.load(open("data/pool_flows.json"))
ARB, AMP = st[0]["arb_rate"], st[0]["amp_rate"]
VAL = {"uluna": 1.0, CW20["arbLUNA"]: ARB, CW20["ampLUNA"]: AMP}
ASSETS = {"LUNA/arbLUNA": ("uluna", CW20["arbLUNA"]), "ampLUNA/arbLUNA": (CW20["ampLUNA"], CW20["arbLUNA"])}
LUNA_USD = 100 / 3797.808306
ATT = {PROXY, WALLET}

def value_of(text):
    return sum(int(a) * VAL[d] / 1e6 for a, d in re.findall(r"(\d+)([a-z0-9/]+)", text))

end_height = int(get("/cosmos/base/tendermint/v1beta1/blocks/latest")["block"]["header"]["height"])
tot = collections.Counter()
for name, (d0, d1) in ASSETS.items():
    before = st[0]["pools"][name]["balances"]
    after = [int(x["amount"]) for x in smart(POOLS[name], {"pool": {}}, end_height)["assets"]]
    v = lambda b: (b[0] * VAL[d0] + b[1] * VAL[d1]) / 1e6
    rows = [r for r in flows if r["pool"] == name]
    dep = sum(value_of(r["detail"]["assets"]) for r in rows if r["action"] == "provide_liquidity")
    wd = sum(value_of(r["detail"]["refund_assets"]) for r in rows if r["action"] == "withdraw_liquidity")
    a = v(before) + dep - wd - v(after)

    swaps = [r for r in rows if r["action"] == "swap"]
    take = sum(r["take"] for r in swaps)
    maker = sum(r["maker_fee"] for r in swaps)
    att_take = sum(r["take"] for r in swaps if r["sender"] in ATT)
    att_maker = sum(r["maker_fee"] for r in swaps if r["sender"] in ATT)
    by_tx = collections.defaultdict(float)
    for r in rows:
        if r["action"] == "provide_liquidity": by_tx[(r["tx"], r["sender"] in ATT)] += value_of(r["detail"]["assets"])
        if r["action"] == "withdraw_liquidity": by_tx[(r["tx"], r["sender"] in ATT)] -= value_of(r["detail"]["refund_assets"])
    att_left = sum(x for (tx, att), x in by_tx.items() if att)
    a -= att_left
    b = take + maker - att_left
    print(f"{name} (balances at {end_height}):")
    print(f"  A. pool value change net of liquidity flows, less attacker rounds: {a:,.1f} LUNA")
    print(f"  B. swaps {take:,.1f} + maker fees {maker:,.1f} - attacker rounds {att_left:,.1f} = {b:,.1f} LUNA")
    print(f"  attacker: swaps {att_take:,.1f} - deposit rounds {att_left:,.1f} = {att_take - att_left:,.1f} LUNA; maker fees on attacker swaps {att_maker:,.1f}")
    print(f"  others' swaps {take - att_take:,.1f}; all maker fees {maker:,.1f}")
    tot["loss"] += a; tot["att"] += att_take - att_left; tot["others"] += take - att_take; tot["maker"] += maker
print(f"\nTOTAL LP loss {tot['loss']:,.1f} LUNA = ${tot['loss']*LUNA_USD:,.0f}; attacker net {tot['att']:,.1f} (${tot['att']*LUNA_USD:,.0f}); "
      f"other traders {tot['others']:,.1f} (${tot['others']*LUNA_USD:,.0f}); maker fees {tot['maker']:,.1f} (${tot['maker']*LUNA_USD:,.0f})")

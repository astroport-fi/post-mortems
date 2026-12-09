# Per-share values, the attacker's realised profit, and the oracle and price-scale checks.
# The LP loss and its split are in loss.py.
import json
st = json.load(open("data/pool_states.json"))
ARB, AMP = st[0]["arb_rate"], st[0]["amp_rate"]
VAL = {"LUNA/arbLUNA": (1.0, ARB), "ampLUNA/arbLUNA": (AMP, ARB)}
LUNA_USD = 100 / 3797.808306
print(f"reference: arbLUNA {ARB:.6f} LUNA, ampLUNA {AMP:.6f} LUNA, LUNA ${LUNA_USD:.5f}")
for name, (v0, v1) in VAL.items():
    per = []
    for row in (st[0], st[3], st[-1]):
        p = row["pools"][name]
        per.append((p["balances"][0] * v0 + p["balances"][1] * v1) / p["lp"])
    print(f"{name}: value per LP {per[0]:.4f} -> after extraction #1 {per[1]:.4f} ({per[1]/per[0]-1:+.1%}) -> now {per[2]:.4f} ({per[2]/per[0]-1:+.1%})")
usdc = 7708.932472 - 2224.339553 - 309.737135
luna = 211.667606 - 2 - 9.950824
print(f"attacker realised {usdc:,.6f} USDC, spent {luna:,.6f} LUNA net of external transfers")
import math
o = 971423.52 * (1 - 0.5 ** (3674 / 600))
print(f"oracle after 3,674 s: {o:,.2f}")
for n in (7, 8):
    print(f"LUNA/arbLUNA scale after {n} steps: {o * (1 - 0.9 ** n) + 2.376104 * 0.9 ** n:,.1f}")

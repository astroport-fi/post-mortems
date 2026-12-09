from chain import *
START, END = 24093039, 24107714
res = {}
for who, addr in (("wallet", WALLET), ("proxy", PROXY)):
    for h in (START, END):
        try: res[(who, h)] = holdings(addr, h)
        except Exception as e: res[(who, h)] = f"ERR {e}"
for k, v in res.items(): print(k, v)
json.dump({f"{a}@{b}": {f"{x[0]}:{x[1]}": y for x, y in v.items()} if isinstance(v, dict) else v for (a, b), v in res.items()}, open("data/attacker_balances.json", "w"), indent=1)
print("now:", holdings(WALLET, None), holdings(PROXY, None))

# Fetches every tx involving the attacker's wallet and proxy into data/txs.json.
import json, os, time, urllib.parse, urllib.request
os.makedirs("data", exist_ok=True)
L = "https://terra-api.polkachu.com"
WALLET = "terra1a7q0rfxacpv5w3gsnda25uxfhgm7wf30lt5y8m"
PROXY = "terra1xj7yq3tm20j37f0d2uzqdaku6jq64mly039gew0sjy7dfwjt8gvss2nlj2"

def get(path):
    for i in range(6):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(L + path, headers={"User-Agent": "curl/8"}), timeout=60))
        except Exception as e:
            err = e; time.sleep(2 + 2 * i)
    raise err

def search(q):
    out, page = [], 1
    while True:
        d = get(f"/cosmos/tx/v1beta1/txs?query={urllib.parse.quote(q)}&limit=100&page={page}&order_by=ORDER_BY_ASC")
        out += d.get("tx_responses", [])
        if not d.get("tx_responses") or len(out) >= int(d.get("total", 0)): return out
        page += 1

queries = {
    "wallet_sender": f"message.sender='{WALLET}'",
    "wallet_recipient": f"transfer.recipient='{WALLET}'",
    "wallet_spender": f"coin_spent.spender='{WALLET}'",
    "proxy_executed": f"execute._contract_address='{PROXY}'",
    "proxy_recipient": f"transfer.recipient='{PROXY}'",
}
txs = {}
for name, q in queries.items():
    res = search(q)
    print(name, len(res))
    for t in res:
        txs.setdefault(t["txhash"], t).setdefault("_matched", []).append(name)
json.dump(sorted(txs.values(), key=lambda t: int(t["height"])), open("data/txs.json", "w"))
for t in sorted(txs.values(), key=lambda t: int(t["height"])):
    m = t["tx"]["body"]["messages"]
    print(t["height"], t["timestamp"], t["code"], t["txhash"][:12], m[0].get("sender", m[0].get("from_address", ""))[:16], [x["@type"].split(".")[-1] for x in m][:3], len(m), t["_matched"])

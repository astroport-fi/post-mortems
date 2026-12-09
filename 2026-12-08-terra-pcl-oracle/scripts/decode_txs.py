# Summarises each attacker tx: transfers touching wallet/proxy and wasm actions per contract.
import json, collections, base64
WALLET = "terra1a7q0rfxacpv5w3gsnda25uxfhgm7wf30lt5y8m"
PROXY = "terra1xj7yq3tm20j37f0d2uzqdaku6jq64mly039gew0sjy7dfwjt8gvss2nlj2"
ME = {WALLET: "WALLET", PROXY: "PROXY"}
txs = json.load(open("data/txs.json"))
import sys
sys.stdout = open("data/txs_decoded.txt", "w")
for t in txs:
    print(f"\n=== {t['height']} {t['timestamp']} code={t['code']} {t['txhash']}")
    if t["code"]: print("  raw_log:", t["raw_log"][:200])
    for m in t["tx"]["body"]["messages"]:
        typ = m["@type"].split(".")[-1]
        if typ == "MsgSend": print("  MsgSend", m["from_address"], "->", m["to_address"], m["amount"])
        elif typ == "MsgInstantiateContract": print("  Instantiate code", m["code_id"], "label", m["label"], json.dumps(m["msg"])[:300])
        elif typ == "MsgExecuteContract":
            s = json.dumps(m["msg"])
            print("  Exec", m["contract"], s[:160], m.get("funds"))
        else: print(" ", typ)
    if t["code"]: continue
    for e in t["events"]:
        if e["type"] == "transfer":
            a = {x["key"]: x["value"] for x in e["attributes"]}
            if a.get("sender") in ME or a.get("recipient") in ME:
                print(f"  transfer {ME.get(a.get('sender'), a.get('sender'))} -> {ME.get(a.get('recipient'), a.get('recipient'))}: {a.get('amount')}")
        if e["type"] == "wasm":
            a = {x["key"]: x["value"] for x in e["attributes"]}
            if a.get("action") == "transfer" and (a.get("from") in ME or a.get("to") in ME):
                print(f"  cw20 {a['_contract_address'][:16]} {ME.get(a['from'], a['from'][:16])} -> {ME.get(a['to'], a['to'][:16])}: {a['amount']}")
            if a.get("action") in ("send",) and (a.get("from") in ME):
                print(f"  cw20 send {a['_contract_address'][:16]} {ME.get(a['from'])} -> {a['to'][:16]}: {a['amount']}")
            if a.get("action") in ("mint","burn") and (a.get("to") in ME or a.get("from") in ME):
                print(f"  cw20 {a['action']} {a['_contract_address'][:16]} {a.get('to', a.get('from'))[:16]} {a['amount']}")
    acts = collections.Counter()
    for e in t["events"]:
        if e["type"] == "wasm":
            a = {x["key"]: x["value"] for x in e["attributes"]}
            acts[(a["_contract_address"][:16], a.get("action"))] += 1
    print("  actions:", dict(acts))

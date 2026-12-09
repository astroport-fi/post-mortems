import json, time, base64, urllib.request
import os
os.makedirs("data", exist_ok=True)
L = "https://terra-api.polkachu.com"
def get(path, height=None):
    h = {"User-Agent": "curl/8"}
    if height: h["x-cosmos-block-height"] = str(height)
    for i in range(8):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(L + path, headers=h), timeout=60))
        except Exception as e:
            err = e; time.sleep(2 + 2 * i)
    raise err
def smart(addr, msg, height=None):
    return get(f"/cosmwasm/wasm/v1/contract/{addr}/smart/" + base64.b64encode(json.dumps(msg).encode()).decode(), height)["data"]
def raw(addr, key, height=None):
    d = get(f"/cosmwasm/wasm/v1/contract/{addr}/raw/" + base64.b64encode(key.encode()).decode(), height)["data"]
    return json.loads(base64.b64decode(d)) if d else None
def bank(addr, height=None):
    return {c["denom"]: int(c["amount"]) for c in get(f"/cosmos/bank/v1beta1/balances/{addr}?pagination.limit=200", height)["balances"]}
# Last block before the first plant, and last block before the upgrade (A14 executed at 24117189).
START_HEIGHT = 24106081
END_HEIGHT = 24117188
WALLET = "terra1a7q0rfxacpv5w3gsnda25uxfhgm7wf30lt5y8m"
PROXY = "terra1xj7yq3tm20j37f0d2uzqdaku6jq64mly039gew0sjy7dfwjt8gvss2nlj2"
USDC = "ibc/E8481AD838C31D4FC12A504B10F9B4E2F830F8818D2735C2FFC707579B5FA60B"
CW20 = {
    "arbLUNA": "terra1se7rvuerys4kd2snt6vqswh9wugu49vhyzls8ymc02wl37g2p2ms5yz490",
    "ampLUNA": "terra1ecgazyd0waaj3g7l9cmy5gulhxkps2gmxu9ghducvuypjq68mq2s5lvsct",
    "SOLID": "terra10aa3zdkrc7jwuf8ekl3zq7e7m42vmzqehcmu74e4egc7xkm5kr2s0muyst",
    "LP LUNA/arbLUNA": "terra1phz6qdzszgwj303rp5cfpfgcgfq0wwg0na2he980t58mryz69hyqsjkfc0",
    "LP LUNA/ampLUNA": "terra1my4tml2ae4zewq0u5fpq2qzq4rdpfh5pq7y3eekxxhwxdwdmce4shw9mt4",
    "LP ampLUNA/arbLUNA": "terra1ws9zqpaamv0etkahpspl2a5mhs8mtp84glpkregm4hnhdkac7qkscngv7n",
}
POOLS = {
    "LUNA/arbLUNA": "terra1p9lcjw8knxhtv2pyr9wa8e2ushjnjllljvsuu9cugv7trqynjzasz4x52j",
    "ampLUNA/arbLUNA": "terra19h78tjeywars6afflsup5er8qm7kl5d8ukednnfxcc2vwhzyf2vsspynjy",
    "LUNA/ampLUNA": "terra1cupwgntu082ypw2ztgtxfzcenexcu6ggp5zzunn3yzfwgrvdcclqgjrjqg",
    "LUNA/USDC": "terra1heml6j6ewfmjj845vmhm27a4xt9hfgs67uv8qfsjkyza0auelyksmm6cxv",
    "ampLUNA/USDC": "terra1dqlk6vtuuqdyq2ua8v7yg86dha9kvwsdan73f5y6hnsnmwhmn4hs2wf6nt",
}
def holdings(addr, height):
    out = {("bank", d): a for d, a in bank(addr, height).items()}
    for name, c in CW20.items():
        b = int(smart(c, {"balance": {"address": addr}}, height)["balance"])
        if b: out[("cw20", name)] = b
    return out

# Post-mortem: price-oracle manipulation of two Terra PCL pools (2026-12-08)

## Summary

On 2026-12-08, an attacker manipulated the internal price oracle of two Astroport concentrated-liquidity (PCL) pools on Terra, **LUNA/arbLUNA** and **ampLUNA/arbLUNA**. Both pools then re-centred their liquidity around prices more than 175,000 times too high, and the attacker traded against the mispriced pools.

| | |
|---|---|
| Liquidity providers' loss | **260,286 LUNA (≈ $6,854)** across the two pools |
| Taken by the attacker | 240,618 LUNA (≈ $6,336) |
| Taken by other traders arbitraging the broken pools | 18,510 LUNA (≈ $487) |
| Maker fees on those swaps, which left the pools | 1,158 LUNA (≈ $31) |
| Attacker's realised profit | **5,174.86 USDC**, after converting out through other pools |
| Exposure window | 2026-12-08 14:15 UTC → 2026-12-09 08:09 UTC |
| Pools affected | 2 of 166 Terra PCL pools lost value. A third, LUNA/ampLUNA, had a price planted but lost nothing; see [below](#other-pools-in-the-attackers-transactions) |

USD figures use LUNA at $0.02633 (the LUNA/USDC pool just before the attack). LUNA amounts value arbLUNA and ampLUNA at their redemption rates just before the attack (3.172737 and 2.510195 LUNA).

The flaw was in how PCL pools record the "last price" that feeds their oracle. It has existed in every PCL release since 1.0.0. It is fixed in PCL 1.2.18, which now runs on all 166 Terra PCL pools.

## Background: how a PCL pool follows the market

A PCL pool concentrates liquidity around a **price scale**, its estimate of the market price. Three values in its price state decide when that estimate moves:

- **`last_price`**: a price recorded after each swap or liquidity provision.
- **`oracle_price`**: an exponential moving average of `last_price`. At the next action, the stored `last_price` is blended in, weighted by the time since the last update, with a 600-second half-life on these pools:

  ```
  oracle = last_price · (1 − α) + oracle · α,   α = 0.5^(elapsed / 600)
  ```

- **`price_scale`**: when the oracle drifts away from it, the pool *repegs* and moves `price_scale` toward the oracle on each action, by at least 10% of the remaining gap. A repeg is only allowed if the pool stays profitable: its virtual price (`xcp_profit_real`, the value of the pool per LP token, measured at the price scale) has to stay above a floor.

All of this runs in `update_price` (`contracts/pair_concentrated/src/state.rs`).

## Root cause

`last_price` could be set to an arbitrary value, and the profit check that guards repegs could be fooled.

**1. Providing liquidity recorded an arbitrary price.** After a deposit, the pool compared the deposit with a perfectly balanced deposit of the same size and recorded the ratio of the leftovers as the price:

```rust
let assets_diff = vec![
    deposits[0].diff(balanced_share[0]),
    deposits[1].diff(balanced_share[1]),
];
// ...
let last_price = assets_diff[0] / assets_diff[1];
```

For a deposit that is *almost* balanced, both leftovers are tiny, and their ratio is whatever the depositor makes it. The attacker tuned the second asset's leftover to be just above the minimum trade size (0.00001), so the recorded price came out more than 300,000 times too high. They withdrew all but 1 LP token in the same transaction, which costs little, and withdrawals don't touch `last_price`.

**2. Swaps recorded their average execution price.** This is a second way to plant a price: a swap followed by a reverse swap leaves the balances where they were, but records the reverse swap's price.

**3. The oracle took any value.** Whatever `last_price` held was blended into the oracle at the next action, without bounds.

**4. The repeg's profit check measures profit at the new price scale.** Moving `price_scale` toward an inflated price raises the measured virtual price, so the check passes. In LUNA/arbLUNA, `xcp_profit_real` went from 1.0024 to 2.66 during the attack.

**5. Every swap is another repeg.** `update_price` runs after every swap above `MIN_TRADE_SIZE` (0.00001 of a token), and each run does this:

```rust
let norm = (price_state.oracle_price / price_state.price_scale).diff(Decimal256::one());
let scale_delta = Decimal256::from(pool_params.min_price_scale_delta)
    .max(norm * Decimal256::from_ratio(1u8, 10u8));
// if norm >= scale_delta and xcp_profit_real - 1 > profit floor:
let price_scale_new = (price_state.price_scale * (norm - scale_delta)
    + scale_delta * price_state.oracle_price) / norm;
```

With `scale_delta = norm / 10`, this simplifies to `new_scale = 0.9 · scale + 0.1 · oracle`: one step of 10% of the remaining gap.

- **Gate:** the first step passes the profit gate because the pool is slightly in profit, and every later step passes because of point 4.
- **Oracle:** within one block the elapsed time is zero, so the oracle stays where the first swap put it.
- **Cost:** a 0.01 LUNA swap buys another 10% step for almost nothing. After *n* swaps in one block, the price scale has covered `1 − 0.9ⁿ` of the way to the oracle.

## The attack

Attacker wallet [`terra1a7q0rfxacpv5w3gsnda25uxfhgm7wf30lt5y8m`](https://chainsco.pe/terra2/address/terra1a7q0rfxacpv5w3gsnda25uxfhgm7wf30lt5y8m). It was funded on 2026-12-07 with 211.67 LUNA from `terra1u3nwanzplnw0amhwyqn5e8gzudfmlumcx33gkh` and 2,224.34 USDC from `terra1gfpldmt9aztlt6rz8lvm5d5y5au9andjpzzqp4`, plus 309.74 USDC over IBC on 2026-12-08.

### 1. Planting the price (14:15:07 UTC)

Transaction [`16FCD657…`](https://chainsco.pe/terra2/tx/16FCD657D6B29161815F864942E4774839B3AA2BBF6DA24006B1AA6511D5DCE2), height 24106082. In one transaction the attacker deposited into each target pool and immediately withdrew:

| Pool | Deposit | Recorded `last_price` | Real price |
|---|---|---|---|
| LUNA/arbLUNA | 25,000 LUNA + 4,844.110487 arbLUNA | **971,424** (≈ 313,000×) | ≈ 3.10 |
| ampLUNA/arbLUNA | 11,988 ampLUNA + 15,254.751761 arbLUNA | **466,226** (≈ 367,000×) | ≈ 1.27 |

The same transaction did the same to a third pool, LUNA/ampLUNA, but the planted price there was overwritten within the block; see [below](#other-pools-in-the-attackers-transactions).

The planted price sits in `last_price` until the pool's next action, which blends it into the oracle. Nobody touched either target pool for the next hour, and the longer the wait, the more of the planted price the oracle absorbs: 98.6% after the 3,674 seconds the attacker waited.

### 2. Capital

The attacker deployed a proxy contract, [`terra1xj7yq3tm20j37f0d2uzqdaku6jq64mly039gew0sjy7dfwjt8gvss2nlj2`](https://chainsco.pe/terra2/address/terra1xj7yq3tm20j37f0d2uzqdaku6jq64mly039gew0sjy7dfwjt8gvss2nlj2), from Capapult's public `capa-cw1-proxy` code (code 80). Its admins are the attacker's wallet and Capapult's flash-mint contract (`terra1h4cknjl5k0aysdhv0h4eqcaka620g8h69k8h0pjjccxvf9esfhws3cyqnc`). This setup lets the proxy flash-mint 2,975 SOLID with no collateral, provided it repays 2,975.74375 SOLID (the loan plus a 0.74375 SOLID fee) within the same transaction. The attacker swapped the SOLID to USDC, and the USDC to about 115,000 LUNA.

### 3. Extraction (15:16:21 UTC)

Transaction [`9785BA2E…`](https://chainsco.pe/terra2/tx/9785BA2E4E106A5444E5CAC47100434F687389A82570E78A0D2DC709AF8FF35D), height 24106717, 3,674 seconds after the plant.

In **LUNA/arbLUNA**:
1. The attacker bought 24,300.48 arbLUNA for 115,362.80 LUNA on the pool's normal curve; at that size it paid 4.75 LUNA per arbLUNA on average. That swap's `update_price` blended in the planted price: with 3,674 s elapsed, α = 0.5^(3674/600) ≈ 0.0143, so the oracle became 971,424 · (1 − α) ≈ **957,489**. The repeg then moved `price_scale` 10% of the way there, and the profit check passed because the virtual price, now measured at the inflated scale, had risen.
2. Six swaps of 0.01 LUNA followed. Within one block the oracle doesn't change, but every swap runs another repeg step. A swap is priced at the scale it starts with, and its own repeg step runs afterwards. So after these 7 steps, the price scale stood at about **499,526** (= 957,489 · (1 − 0.9⁷) + 2.376 · 0.9⁷), up from 2.376.
3. The attacker sold the 24,300.48 arbLUNA back into a pool now pricing arbLUNA about 160,000× too high, and received **255,178.49 LUNA**. The sell's own repeg left the scale at 545,322 (= 957,489 · (1 − 0.9⁸) + 2.376 · 0.9⁸). The pool lost 140,188 LUNA of value in this one transaction: 139,816 LUNA to the attacker and 372 LUNA in maker fees.

In **ampLUNA/arbLUNA**, the same pattern ran over 31 swaps (29 of them tiny). The price scale went from 1.405 to **442,006** (≈ 459,538 · (1 − 0.9³¹)), and the pool lost 103,455 LUNA of value: 103,015 LUNA to the attacker and 439 LUNA in maker fees.

The attacker then converted the proceeds back to USDC through other pools, repaid the flash mint, and moved 6,217.80 USDC to the wallet ([`F04AEF2A…`](https://chainsco.pe/terra2/tx/F04AEF2A9CE96D8CC5FB03805C46566371C4D590EE7828303FC91875CB01E45D)).

### 4. Further rounds and cash-out

| Time (UTC) | Transaction | What happened |
|---|---|---|
| 15:23:27 | [`3D27F01B…`](https://chainsco.pe/terra2/tx/3D27F01BC89CB113EA07C120D4F5627387FC95A58914CB63B312FEFBA26C1509) | Second flash-mint round: bought LUNA with USDC and sold it back in LUNA/USDC; returned less than it used |
| 15:32:30 | [`935CD192…`](https://chainsco.pe/terra2/tx/935CD192D11665BC96D19A902A4CDA4F807ED9428C507E41A28E285B6CC95D3E) | Another deposit and withdrawal in LUNA/ampLUNA |
| 16:10:23 | [`5F1E8206…`](https://chainsco.pe/terra2/tx/5F1E8206DF129522E3513A0BD1A194EDD44E2203329C8311C7A61C2B5AFE4F37) | Deposits and withdrawals in all three pools again |
| 16:16:17 | [`AD7C9A27…`](https://chainsco.pe/terra2/tx/AD7C9A27EAC2C18FF56E186295FAB18A286C11F30BD648D750F09187EBA09351) | Third flash-mint round; returned less than it used and didn't trade the two damaged pools |
| 16:48:10 | [`5F748880…`](https://chainsco.pe/terra2/tx/5F7488802B5783C035F37EDF2BACB99157635E29AE18DA20C96411F49334C6AE) | Redeemed 41,867.20 arbLUNA instantly for 125,706.42 LUNA, swapped to USDC |
| 16:52:35 and 16:52:42 | [`4E69873A…`](https://chainsco.pe/terra2/tx/4E69873A2BA9D5ADDBB1BA04F21847CCDE7D0EEE96EC21EC45239BB373D55DF1), [`02AF9229…`](https://chainsco.pe/terra2/tx/02AF9229ED91F36B0A80C3424058C031448037D4A249C13F1670D799C0676307) | Sent 7,708.93 USDC and 9.95 LUNA to `terra1gfpldmt9aztlt6rz8lvm5d5y5au9andjpzzqp4`, the address that sent the wallet its USDC on 2026-12-07 |

The wallet and proxy started empty. After these transactions, they hold nothing but 1–3 leftover LP tokens in each of three pools (about 24 LUNA, under $1) and a dust balance of WBTC. The attacker's realised profit is therefore their external transfers: 7,708.93 USDC sent out, minus 2,224.34 + 309.74 USDC received, for **5,174.86 USDC**. They also spent a net 199.72 LUNA (about $5).

### Other pools in the attacker's transactions

Six other pools appear in the attacker's transactions. Only one of them was a target.

**Targeted, and saved by a same-block arbitrage: LUNA/ampLUNA.** The attacker ran the same deposit-and-withdraw on this pool three times, at 14:15, 15:32 and 16:10, and the deposits did plant a price. Recomputing the pool's math from its state one block earlier, the 14:15 deposit recorded a price of about 1,589,037 and the 16:10 deposit about 1,565,766, against a market price of about 2.44. The 15:32 deposit can't be recomputed this way, because another swap preceded it in its block. The same calculation reproduces the two planted prices above exactly.

None of these prices lasted beyond its block. Each planting transaction began with the attacker buying LUNA with USDC in the LUNA/USDC pool, which pushed LUNA's price up there and opened an arbitrage: sell LUNA for USDC, buy ampLUNA with the USDC, and sell the ampLUNA for LUNA in LUNA/ampLUNA. An arbitrage contract (`terra1e2zpdpfjh32cy0glm0l2djr78xe53pphljgj3psag2h4ypleejjqqecyus`) ran that cycle later in the same block all three times:

| Plant | Arbitrage transaction | Position in the block |
|---|---|---|
| 14:15, [`16FCD657…`](https://chainsco.pe/terra2/tx/16FCD657D6B29161815F864942E4774839B3AA2BBF6DA24006B1AA6511D5DCE2) (first in block) | [`D96E5B98…`](https://chainsco.pe/terra2/tx/D96E5B987B59951DAE83B95C711526BEE91290EEA1267533881C00846FC8079B) | Next transaction |
| 15:32, [`935CD192…`](https://chainsco.pe/terra2/tx/935CD192D11665BC96D19A902A4CDA4F807ED9428C507E41A28E285B6CC95D3E) (fourth) | [`AE3EB24D…`](https://chainsco.pe/terra2/tx/AE3EB24DE6DF05CB84A965C68C0D0379290DA7A208556948005732F42A18E260) | Next transaction |
| 16:10, [`5F1E8206…`](https://chainsco.pe/terra2/tx/5F1E8206DF129522E3513A0BD1A194EDD44E2203329C8311C7A61C2B5AFE4F37) (first) | [`9B9EB212…`](https://chainsco.pe/terra2/tx/9B9EB212E0AFC61B1B24708C3375943B9B67C6A5F7186A6067D3633255CE8392), and again in [`826D8123…`](https://chainsco.pe/terra2/tx/826D8123391C1BE2A5E10D8E0F00C36EA50318D407B28CE02EC1EFAD41D09196) | Two transactions later |

The arbitrage's swap in LUNA/ampLUNA replaced the planted `last_price` with a normal one, between 2.434 and 2.456. No time passes within a block, so the planted price never reached the oracle. The pool's price scale didn't move, and it lost nothing.

This was a near miss on a much larger pool. LUNA/ampLUNA held about 12.12 million LUNA and 2.99 million ampLUNA, roughly 11 times the two damaged pools combined. Had the next action on the pool come one block later, about 6 seconds, the oracle would have absorbed 0.7% of the planted price and moved from 2.44 to roughly 10,800.

The two arbLUNA pools had no such protection. No Astroport pool pairs arbLUNA with USDC, so the attacker's USDC swap opened no arbitrage through them, and nobody traded either pool for the next hour.

**Used to move funds, not attacked.** The attacker only swapped through these pools, at normal prices. The attacker made no deposits into these pools. In each PCL pool, the price state at the end of every block containing one of their transactions was normal, and the price scales moved only by normal amounts.

| Pool | What it was used for |
|---|---|
| SOLID/USDC (stable) | Converting the flash-minted SOLID to USDC at the start of each round, and USDC back to SOLID to repay it. A stable pool has no price oracle of this kind. |
| LUNA/USDC (PCL) | Moving between USDC and LUNA: 16 swaps across 7 transactions. Recorded prices stayed between 37.6 and 39.3 LUNA per USDC, and the price scale between 37.95 and 38.31. |
| ampLUNA/USDC (PCL) | Selling the ampLUNA proceeds for USDC |
| USDC/WBTC and LUNA/WBTC (PCL) | A second route between USDC and LUNA, used in round 3 only |

Rounds 2 and 3 only cycled funds through these pools, and each returned less USDC than it started with: 273.88 for 300, and 362.45 for 400.

### After the attack

For about five hours the price scales kept moving toward the inflated oracle and back, while other traders arbitraged the mispriced pools and took a further 18,510 LUNA, mostly from LUNA/arbLUNA. By about 20:00 UTC the oracles had returned to market, and the price scales stayed stuck at 165.4 and 3.0. The last swap on either pool before the upgrade was at 07:09 UTC on 2026-12-09.

## Impact

All amounts are valued at the pre-attack redemption rates.

**How we measured the loss.** The LP loss is the pool's value before the attack, plus every deposit, minus every withdrawal, minus its value now. It is then reduced by the value the attacker's own deposit-and-withdraw rounds left behind, which went to the other LPs. Counting what every swap took out, plus maker fees, minus those rounds, gives the same totals to the LUNA.

| Pool | LP loss | Attacker (swaps, less their deposit rounds) | Other traders | Maker fees | Value per LP share |
|---|---|---|---|---|---|
| LUNA/arbLUNA | 154,642 LUNA ($4,072) | 138,122 | 16,016 | 504 | −29.0% |
| ampLUNA/arbLUNA | 105,644 LUNA ($2,782) | 102,496 | 2,494 | 655 | −8.5% |
| **Total** | **260,286 LUNA ($6,854)** | **240,618** | **18,510** | **1,158** | |

**The repeg profit floor is not a defence.** PCL 1.2.17, rolled out on 2026-12-02, made the floor configurable and set it to 0.25 on these pools. With a one-third maker fee, that lets a pool spend half of its swap fees on repegging, the budget of the Curve v2 design its parameters come from; the earlier hardcoded floor of 0.5 allowed a third.

The floor only limits how much accumulated profit a repeg may spend; it doesn't check the price the pool repegs to. Just before the attack:

- **ampLUNA/arbLUNA** met it under both settings.
- **LUNA/arbLUNA** met it under the new setting only: its measured profit was 0.00234, against 0.00195 required now and 0.00389 under the old rule.

Under the old rule, swap fees raise the measured profit twice as fast as the required level. So the attacker could have opened the gate by paying roughly $65 of swap fees first.

## The fix

### Code

[astroport-core#505](https://github.com/astroport-fi/astroport-core/pull/505) (PCL 1.2.18, Terra; merged 2026-12-08 22:02 UTC) and [#506](https://github.com/astroport-fi/astroport-core/pull/506) (the same fix on `main`; merged 22:35 UTC).

**1. Record the pool's real marginal price.** After a swap or a liquidity provision that updates the price (the same minimum-size conditions as before apply), `last_price` is now the fee-free marginal price of the pool's curve at its new balances:

```rust
pub fn calc_spot_price(xs: &[Decimal256], config: &Config, env: &Env) -> StdResult<Decimal256> {
    let mut offer_amount = Decimal256::one().min(xs[0] * OFFER_PERCENT);
    if offer_amount.is_zero() {
        offer_amount = Decimal256::raw(1u128);
    }

    let price_scale = config.pool_state.price_state.price_scale;
    let mut ixs = vec![xs[0], xs[1] * price_scale];
    let amp_gamma = config.pool_state.get_amp_gamma(env);
    let d = calc_d(&ixs, &amp_gamma)?;
    ixs[0] += offer_amount;
    let new_y = calc_y(&ixs, d, &amp_gamma, 1)?;
    let dy = ixs[1].checked_sub(new_y)? / price_scale;

    offer_amount
        .checked_div(dy)
        .map_err(|e| StdError::generic_err(e.to_string()))
}
```

This price depends only on the pool's balances and price scale, so neither attack vector can plant a price anymore:
- A near-balanced deposit leaves the price where it was.
- A swap round trip returns the balances, and therefore the price, to where they started.

To move the recorded price, a trader has to actually move the pool's price, and others can arbitrage that.

The price is fee-free on purpose. Recording the execution price including fees would bias the oracle upward by one fee.

**2. Cap the oracle input.** As a second safeguard, the value blended into the oracle is now capped at twice the price scale. The cap is upper-only:

```rust
let capped_last_price = price_state
    .last_price
    .min(price_state.price_scale * Decimal256::from_ratio(2u8, 1u8));
```

**3. A way to repair a damaged pool.** The 1.2.18 migration takes an optional `reset_price`. It records the TWAP up to that moment, searches for the price scale at which the pool's spot price equals the given market price, and fails if it can't get within a set tolerance. It then sets the oracle and last price to the market price, and re-bases the profit counters on the pool's current value.

### Testing

- **Integration test:** a swap round trip can no longer move `last_price` or the price scale.
- **Unit tests:** a reset never leaves a mispriced pool, across market prices from 0.05× to 6× the pool's balance ratio.
- **Simulation:** each governance proposal was simulated on mainnet as the Contributors DAO before it was posted.

### Rollout

| Time (UTC) | Step |
|---|---|
| 2026-12-08 22:02 | #505 merged into `rel/v2.x.x` |
| 2026-12-08 22:03 | Code [4101](https://chainsco.pe/terra2/tx/A38E1A75CF85DFC0A5EA75A578E774774CDDD6871AB91BE8AA70BAD3D3E16788) uploaded (checksum `245c887ab726cd64e34fedf7283c50f1701a41700895ccf73be14e916b85dc94`) |
| 2026-12-09 08:09 | Contributors DAO proposal [A14](https://daodao.zone/dao/terra1txh3xyk0yzkhwzwckzh8sswlywrhrvkr2fe97rfmxvt6d2yzjznsynrqnq/proposals/A14) executed ([`C831DABD…`](https://chainsco.pe/terra2/tx/C831DABD3DA7FE03471D62E082819415A352B369B7223399A3CF12E88F89EBDF)): the 75 pools indexed by the Astroport app migrated, including both damaged pools, and the factory set to create new PCL pools on code 4101 |
| 2026-12-09 08:10 | [A15](https://daodao.zone/dao/terra1txh3xyk0yzkhwzwckzh8sswlywrhrvkr2fe97rfmxvt6d2yzjznsynrqnq/proposals/A15) executed ([`84460C72…`](https://chainsco.pe/terra2/tx/84460C72949D594465640D357F5004DBD1226308D6C25EF3330026AA3723EB56)): the remaining 91 pools migrated |
| pending | [A16](https://daodao.zone/dao/terra1txh3xyk0yzkhwzwckzh8sswlywrhrvkr2fe97rfmxvt6d2yzjznsynrqnq/proposals/A16): reset LUNA/arbLUNA to 3.117 LUNA per arbLUNA, and ampLUNA/arbLUNA to 1.267 ampLUNA per arbLUNA |

After the upgrade, all 166 Terra PCL pools run code 4101, and so does the factory's PCL configuration.

Code 4101 can be rebuilt from source. Running `cosmwasm/workspace-optimizer:0.12.13` on commit `04186d57`, the merge of #505, produces `astroport_pair_concentrated.wasm` with the same checksum, `245c887ab726cd64e34fedf7283c50f1701a41700895ccf73be14e916b85dc94`.

The upgrade stops further manipulation but doesn't restore the two pools' price scale. They can't repeg back on their own: valued at a corrected price scale, they sit below their profit floor, so every repeg step toward the market price fails the profit check. A16 resets them.

## Reproducing these figures

Every number above comes from on-chain data, read from an archive node (`x-cosmos-block-height` queries against `https://terra-api.polkachu.com`). The scripts are in [`scripts/`](scripts). They need only Python 3 and write their output to `scripts/data/`. Run them from that folder, in this order:

| Script | What it produces |
|---|---|
| `fetch_txs.py`, `decode_txs.py` | Every transaction of the attacker's wallet and proxy |
| `attacker_pnl.py` | The wallet and proxy balances before and after the attack |
| `pool_states.py` | The damaged pools' balances and price state at each step |
| `pool_flows.py` | Every swap and liquidity event on the two pools since the plant, valued at pre-attack rates and grouped by sender |
| `other_pools.py`, `other_pools_state.py` | The other pools the attacker touched, and their price state around each attacker transaction |
| `loss.py` | The LP loss, computed two independent ways, and its split |
| `luna_ampluna.py`, `deposit_price.py` | Why LUNA/ampLUNA kept no planted price: the pool's actions in the blocks of the three attempts, in order, and the price each deposit recorded |
| `figures.py` | Per-share values, the attacker's realised profit, and the oracle and price-scale checks |

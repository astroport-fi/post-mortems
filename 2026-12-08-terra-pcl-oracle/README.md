# Price-oracle manipulation attack

Post-mortem of the 2026-12-08 attack on two Terra PCL pools.

## Summary

On 2026-12-08, an attacker manipulated the internal price oracle of two Astroport concentrated-liquidity (PCL) pools on Terra, **LUNA/arbLUNA** and **ampLUNA/arbLUNA**. Both pools then re-centred their liquidity around price scales of 545,322 and 442,006, against market prices of about 3.1 and 1.27, and the attacker traded against the mispriced pools.

| | |
|---|---|
| Liquidity providers' loss | **260,286 LUNA (≈ $6,854)** across the two pools |
| Taken by the attacker | 240,618 LUNA (≈ $6,336) |
| Taken by swaps from other addresses, arbitraging the broken pools | 18,510 LUNA (≈ $487) |
| Maker fees on those swaps, paid out of the pools to Astroport's maker contract | 1,158 LUNA (≈ $30) |
| Attacker's realised proceeds | **5,174.86 USDC** net received, after converting out through other pools; they also spent 199.72 LUNA (≈ $5) |
| Exposure window | 2026-12-08 14:15 UTC → 2026-12-09 08:09 UTC for the two damaged pools; the last other pools were upgraded at 08:10 |
| Pools affected | 2 of 166 Terra PCL pools lost value. A third, LUNA/ampLUNA, had a price planted but lost nothing; see [below](#other-pools-in-the-attackers-transactions) |

USD figures use LUNA at $0.02633, the LUNA/USDC pool's fee-free quote for 100 USDC in the block before the attack. LUNA amounts value arbLUNA and ampLUNA at their redemption rates in that block (3.172737 and 2.510195 LUNA). The loss is measured up to the last block before the upgrade (height 24117188). Figures are rounded individually, so a row can differ from the sum of its parts by 1.

The flaw was in how PCL pools record the "last price" that feeds their oracle. It could be used in practice only on pools with little trading activity, where a planted price isn't overwritten by the next trade. It has existed in every PCL release since 1.0.0. It is fixed in PCL 1.2.18, which now runs on all 166 Terra PCL pools.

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

For a deposit that is *almost* balanced, the leftovers are small next to the deposit, and their ratio is whatever the depositor makes it. The attacker tuned the second asset's leftover to sit just above the minimum trade size of 0.00001: in LUNA/arbLUNA the leftovers were 11.08 LUNA and 0.0000114 arbLUNA. The recorded price came out more than 300,000 times too high. They withdrew all but 1 LP token in the same transaction, which costs little, and withdrawals don't touch `last_price`.

**Worked example: the plant in LUNA/arbLUNA.** The pool held 331,222.853205 LUNA and 64,209.812587 arbLUNA, a ratio of 5.1584, and its LP supply was 154,881.843840.

1. The attacker deposited 25,000 LUNA and 4,844.110487 arbLUNA, a ratio of 5.1609, so almost exactly balanced.
2. The pool minted 11,684.581092 LP tokens for it, which is 7.01497% of the new supply.
3. A perfectly balanced deposit for that share is 7.01497% of the pool's new balances: 24,988.918486 LUNA and 4,844.110476 arbLUNA.
4. The leftovers are the deposit minus that: **11.081514 LUNA** and **0.0000114 arbLUNA**. The LUNA leftover is roughly what the deposit paid in fees.
5. The pool treats the deposit as a balanced deposit plus a swap of one leftover for the other, and records that swap's price: 11.081514 / 0.0000114 = **971,424 LUNA per arbLUNA**.

The arbLUNA amount is what the attacker tuned. Token amounts have six decimals, so each extra 0.000001 arbLUNA in the deposit changes the second leftover, and the recorded price with it:

| arbLUNA deposited | arbLUNA leftover | Recorded price |
|---|---|---|
| 4,844.110486 | 0.0000108 | 1,023,531 |
| **4,844.110487** | **0.0000114** | **971,424** |
| 4,844.110488 | 0.0000120 | 924,364 |
| 4,844.110497 | 0.0000172 | 643,711 |

A leftover below the minimum trade size of 0.00001 records no price at all, so the attacker chose an amount that put it just above. `scripts/deposit_price.py` reproduces these figures from the pool's state in the block before.

**2. Swaps recorded a price close to their average execution price.** The recorded value was the amount offered divided by the amount returned plus the maker fee. This is a second way to plant a price: a swap followed by a reverse swap leaves the balances close to where they were, but records the reverse swap's price.

**3. The oracle took any value.** Whatever `last_price` held was blended into the oracle at the next action, without bounds.

**4. The repeg's profit check measures profit at the new price scale.** Moving `price_scale` toward an inflated price raises the measured virtual price, so the check passes. In LUNA/arbLUNA, `xcp_profit_real` went from 1.0024 to 2.66 during the attack.

**5. Every swap can run another repeg step.** `update_price` runs after every swap above `MIN_TRADE_SIZE` (0.00001 of a token). Each run repegs if the oracle is far enough from the price scale and the profit checks pass:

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

Attacker wallet [`terra1a7q0rfxacpv5w3gsnda25uxfhgm7wf30lt5y8m`](https://chainsco.pe/terra2/address/terra1a7q0rfxacpv5w3gsnda25uxfhgm7wf30lt5y8m). On 2026-12-07 it received 211.67 LUNA from `terra1u3nwanzplnw0amhwyqn5e8gzudfmlumcx33gkh`, sent 2 LUNA to `terra1gfpldmt9aztlt6rz8lvm5d5y5au9andjpzzqp4`, and received 2,224.34 USDC back from that address. On 2026-12-08 it received 309.74 USDC over IBC.

### 1. Planting the price (14:15:07 UTC)

Transaction [`16FCD657…`](https://chainsco.pe/terra2/tx/16FCD657D6B29161815F864942E4774839B3AA2BBF6DA24006B1AA6511D5DCE2), height 24106082. In one transaction the attacker deposited into each target pool and immediately withdrew:

| Pool | Deposit | Recorded `last_price` | Real price |
|---|---|---|---|
| LUNA/arbLUNA | 25,000 LUNA + 4,844.110487 arbLUNA | **971,424** (≈ 313,000×) | ≈ 3.10 |
| ampLUNA/arbLUNA | 11,988 ampLUNA + 15,254.751761 arbLUNA | **466,226** (≈ 367,000×) | ≈ 1.27 |

The same transaction did the same to a third pool, LUNA/ampLUNA, but the planted price there was overwritten within the block; see [below](#other-pools-in-the-attackers-transactions).

The planted price sits in `last_price` until the pool's next action. Nobody touched either target pool for the next hour.

**Why the wait matters.** A planted `last_price` harms nothing by itself, because the pool doesn't trade at it. It has to reach the oracle first, and that happens at the pool's next swap or deposit, in a single jump. The oracle doesn't drift while the pool sits idle. At the next action, the pool takes the time since its last update and blends the stored `last_price` in at the weight for that whole gap: `1 − 0.5^(seconds / 600)`. For LUNA/arbLUNA, with 971,424 planted against an oracle of 3.10:

| Time until the next action | Weight of the planted price | Oracle becomes |
|---|---|---|
| Same block | 0% | 3.10 (the plant has no effect) |
| 1 block (about 6 s) | 0.69% | ≈ 6,700 |
| 1 minute | 6.7% | ≈ 65,000 |
| 10 minutes | 50% | ≈ 485,700 |
| 3,674 s (what the attacker waited) | 98.6% | 957,489 |

So the hour wasn't needed. One block is enough to put the oracle about 2,000 times too high, and each further 10 minutes absorbs half of what remains.

What the plant does need is for nobody else to act on the pool in the plant's own block. An action there overwrites `last_price` before any time has passed and erases the plant, which is what [saved LUNA/ampLUNA](#other-pools-in-the-attackers-transactions). An action by someone else in a later block doesn't undo it: that action itself blends the planted price into the oracle, at whatever weight has built up.

**Quiet pools were the ones at risk.** The flaw was in every PCL pool's code, but in practice it could only be used on a pool with little activity. On a pool that trades in most blocks, a planted price is likely to be overwritten in its own block, or pulled into the oracle by someone else's trade before the attacker is ready. The two damaged pools saw no action from anyone for a full hour after the plant. LUNA/ampLUNA, which is traded and arbitraged far more often, lost its planted price within the same block all three times. That protection was a matter of timing, not design, so the fix applies to every pool.

### 2. Capital

The attacker deployed a proxy contract, [`terra1xj7yq3tm20j37f0d2uzqdaku6jq64mly039gew0sjy7dfwjt8gvss2nlj2`](https://chainsco.pe/terra2/address/terra1xj7yq3tm20j37f0d2uzqdaku6jq64mly039gew0sjy7dfwjt8gvss2nlj2), from code 80 and labelled it `capa-cw1-proxy`. Code 80 is a generic `cw1-whitelist` contract (version 0.13.4), uploaded around Terra's launch by `terra16jtwav3jk2m6nuctt7f2afp99cjj73zh0xzaq4`, whose only other instance of it dates from block 93,875. It isn't Capapult's code. The proxy's admins are the attacker's wallet and Capapult's flash-mint contract (`terra1h4cknjl5k0aysdhv0h4eqcaka620g8h69k8h0pjjccxvf9esfhws3cyqnc`). Capapult's only role was that public flash mint. This setup lets the proxy flash-mint 2,975 SOLID with no collateral, provided it repays 2,975.74375 SOLID (the loan plus a 0.74375 SOLID fee) within the same transaction. The attacker swapped the SOLID to USDC, and the USDC to about 115,000 LUNA.

### 3. Extraction (15:16:21 UTC)

Transaction [`9785BA2E…`](https://chainsco.pe/terra2/tx/9785BA2E4E106A5444E5CAC47100434F687389A82570E78A0D2DC709AF8FF35D), height 24106717, 3,674 seconds after the plant.

In **LUNA/arbLUNA**:
1. The attacker bought 24,300.48 arbLUNA for 115,362.80 LUNA on the pool's normal curve; at that size it paid 4.75 LUNA per arbLUNA on average. That swap's `update_price` blended in the planted price: with 3,674 s elapsed, α = 0.5^(3674/600) ≈ 0.0143, so the oracle became 971,424 · (1 − α) ≈ **957,489**. The repeg then moved `price_scale` 10% of the way there, and the profit check passed because the virtual price, now measured at the inflated scale, had risen.
2. Six swaps of 0.01 LUNA followed. Within one block the oracle doesn't change, but every swap runs another repeg step. A swap is priced at the scale it starts with, and its own repeg step runs afterwards. So after these 7 steps, the price scale stood at about **499,526** (= 957,489 · (1 − 0.9⁷) + 2.376 · 0.9⁷), up from 2.376.
3. The attacker sold the 24,300.48 arbLUNA back into the re-centred pool and received **255,178.49 LUNA**: 10.50 LUNA per arbLUNA, about 3.4 times the market price. The pool's balances limit what a mispriced curve can pay out, so the sale cleared far below the price scale. The sell's own repeg left the scale at 545,322 (= 957,489 · (1 − 0.9⁸) + 2.376 · 0.9⁸). The pool lost 140,188 LUNA of value in this one transaction: 139,816 LUNA to the attacker and 372 LUNA in maker fees.

In **ampLUNA/arbLUNA**, the same pattern ran over 31 swaps (29 of them tiny). The price scale went from 1.405 to **442,006** (≈ 459,538 · (1 − 0.9³¹)). The attacker sold 101,648.94 ampLUNA for 73,370.99 arbLUNA, then sold 68,479.68 arbLUNA back for 136,505.53 ampLUNA: 1.99 ampLUNA per arbLUNA, about 1.6 times the market price. The pool lost 103,455 LUNA of value: 103,015 LUNA to the attacker and 439 LUNA in maker fees.

The attacker then converted the proceeds back to USDC through other pools, repaid the flash mint, and moved 6,217.80 USDC to the wallet ([`F04AEF2A…`](https://chainsco.pe/terra2/tx/F04AEF2A9CE96D8CC5FB03805C46566371C4D590EE7828303FC91875CB01E45D)).

### 4. Further rounds and cash-out

| Time (UTC) | Transaction | What happened |
|---|---|---|
| 15:23:27 | [`3D27F01B…`](https://chainsco.pe/terra2/tx/3D27F01BC89CB113EA07C120D4F5627387FC95A58914CB63B312FEFBA26C1509) | Second flash-mint round: bought LUNA with USDC and sold it back in LUNA/USDC; returned less than it used |
| 15:32:30 | [`935CD192…`](https://chainsco.pe/terra2/tx/935CD192D11665BC96D19A902A4CDA4F807ED9428C507E41A28E285B6CC95D3E) | Another deposit and withdrawal in LUNA/ampLUNA |
| 16:10:23 | [`5F1E8206…`](https://chainsco.pe/terra2/tx/5F1E8206DF129522E3513A0BD1A194EDD44E2203329C8311C7A61C2B5AFE4F37) | Deposits and withdrawals in all three pools again. In the two damaged pools these were almost one-sided deposits at the broken price scale, and they returned about 2,181 LUNA less in value than went in |
| 16:16:17 | [`AD7C9A27…`](https://chainsco.pe/terra2/tx/AD7C9A27EAC2C18FF56E186295FAB18A286C11F30BD648D750F09187EBA09351) | Third flash-mint round; returned less than it used and didn't trade the two damaged pools |
| 16:48:10 | [`5F748880…`](https://chainsco.pe/terra2/tx/5F7488802B5783C035F37EDF2BACB99157635E29AE18DA20C96411F49334C6AE) | Redeemed 41,867.20 arbLUNA instantly for 125,706.42 LUNA, swapped to USDC |
| 16:52:35 and 16:52:42 | [`4E69873A…`](https://chainsco.pe/terra2/tx/4E69873A2BA9D5ADDBB1BA04F21847CCDE7D0EEE96EC21EC45239BB373D55DF1), [`02AF9229…`](https://chainsco.pe/terra2/tx/02AF9229ED91F36B0A80C3424058C031448037D4A249C13F1670D799C0676307) | Sent 7,708.93 USDC and 9.95 LUNA to `terra1gfpldmt9aztlt6rz8lvm5d5y5au9andjpzzqp4`, the address that sent the wallet its USDC on 2026-12-07 |

The wallet and proxy started empty. After these transactions, they hold nothing but 2 to 3 leftover LP tokens in each of three pools (about 24 LUNA, under $1) and a dust balance of WBTC. The attacker's realised proceeds are therefore their transfers to and from outside addresses: 7,708.93 USDC sent out, minus 2,224.34 + 309.74 USDC received, for **5,174.86 USDC**. They also spent a net 199.72 LUNA (about $5).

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

For about three and a half hours after the extraction, the price scales kept moving toward the inflated oracle and back. They stopped at 18:37 UTC (LUNA/arbLUNA, at 165.4) and 18:51 UTC (ampLUNA/arbLUNA, at 3.0) and stayed there, while the oracles returned to market. Up to the upgrade, swaps from other addresses arbitraged the mispriced pools and took a further 18,510 LUNA, mostly from LUNA/arbLUNA. The last swap on either pool before the upgrade was at 07:09 UTC on 2026-12-09.

### Why the pools weren't fully drained

The attacker took 29% of LUNA/arbLUNA's value and 8.5% of ampLUNA/arbLUNA's, not all of it. Replanting the price wasn't what limited them: a deposit could plant `last_price` again at any time. But a planted price extracts nothing by itself. The value came from a round trip wrapped around it:

1. Buy the asset while the pool still prices it correctly.
2. Get the planted price into the oracle and walk the price scale up.
3. Sell the asset back into the re-centred pool for more than it cost.

The gain in step 3 is paid out of the pool's real balances, so one round trip can take only part of what the pool holds, and it leaves the pool in no state for another:

- **The balance that pays out is depleted.** LUNA/arbLUNA went from 331,236 LUNA to 191,119 LUNA in the extraction, with its arbLUNA unchanged at about 64,200.
- **There is no correctly priced buy left for step 1.** Right after the extraction the pool priced arbLUNA at 10.5 LUNA, against a market price of about 3.1. Arbitrageurs sold arbLUNA into it, and by 15:32 the pool's price was back near market, at 3.20, with the price scale still broken.

The attacker's own transactions show this. After the 15:16 extraction, they never swapped in either damaged pool again. Their deposits into those pools at 16:10 returned about 2,181 LUNA less in value than went in.

So the attack worked once per pool. Taking more needed another quiet pool that had not been touched, and the only other pool the attacker tried, LUNA/ampLUNA, lost its planted price each time.

## Impact

All amounts are valued at the pre-attack redemption rates.

**How we measured the loss.** The LP loss is the pool's value before the attack, plus every deposit, minus every withdrawal, minus its value in the last block before the upgrade. It is then reduced by the value the attacker's own deposit-and-withdraw rounds left behind, which went to the pool's LPs. Counting what every swap took out, plus maker fees, minus those rounds, gives the same totals to the LUNA; that second count checks that no event is missing. No tokens entered either pool outside swaps and liquidity events: balances rebuilt from those events alone match the real balances to the last unit. Swaps are attributed by the address that called the pool, which for arbitrage is often a contract many traders use. The attacker's leftover LP tokens in the two pools, worth about 15 LUNA, are counted with the other LPs.

| Pool | LP loss | Attacker (swaps, less their deposit rounds) | Other traders | Maker fees | Value per LP share |
|---|---|---|---|---|---|
| LUNA/arbLUNA | 154,642 LUNA ($4,072) | 138,122 | 16,016 | 504 | −29.0% |
| ampLUNA/arbLUNA | 105,644 LUNA ($2,782) | 102,496 | 2,494 | 655 | −8.5% |
| **Total** | **260,286 LUNA ($6,854)** | **240,618** | **18,510** | **1,158** | |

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

This price is computed from the pool's own state: its balances, its price scale and its curve parameters. That removes both ways of planting a price:
- A near-balanced deposit barely moves the balances, so it barely moves the recorded price.
- A swap round trip in one block returns the balances to where they started, apart from fees, and the recorded price with them.

To move the recorded price now, a trader has to actually move the pool's price and leave it there until a later block. That costs fees and is open to arbitrage, but the fix doesn't make it impossible, and it doesn't change how the repeg's profit check works.

The price is fee-free on purpose. Recording a price that includes fees would skew the oracle by the fee, in a direction that depends on which asset was sold.

**2. Cap the oracle input.** As a second safeguard, the value blended into the oracle is now capped at twice the price scale. The cap is upper-only:

```rust
let capped_last_price = price_state
    .last_price
    .min(price_state.price_scale * Decimal256::from_ratio(2u8, 1u8));
```

**3. A way to repair a damaged pool.** The 1.2.18 migration takes an optional `reset_price`. It records the TWAP up to that moment, searches for the price scale at which the pool's spot price equals the given market price, and fails if it can't get within a set tolerance. It then sets the oracle and last price to the market price, and re-bases the profit counters on the pool's current value.

### Testing

- **Integration tests:** on a pool set up like LUNA/arbLUNA, a near-balanced deposit and a swap round trip each leave `last_price` and the price scale within 1–2% of where they started (`near_proportional_provide_cannot_plant_a_price`, `swap_round_trip_cannot_plant_a_price`).
- **Unit tests:** across market prices from 0.05× to 6× the pool's balance ratio, a reset either lands within its tolerance of the target price or fails and changes nothing.
- **Simulation:** each governance proposal was simulated on mainnet as the Contributors DAO before it was posted.

### Rollout

| Time (UTC) | Step |
|---|---|
| 2026-12-08 22:02 | #505 merged into `rel/v2.x.x` |
| 2026-12-08 22:03 | Code [4101](https://chainsco.pe/terra2/tx/A38E1A75CF85DFC0A5EA75A578E774774CDDD6871AB91BE8AA70BAD3D3E16788) uploaded (checksum `245c887ab726cd64e34fedf7283c50f1701a41700895ccf73be14e916b85dc94`) |
| 2026-12-09 08:09 | Contributors DAO proposal [A14](https://daodao.zone/dao/terra1txh3xyk0yzkhwzwckzh8sswlywrhrvkr2fe97rfmxvt6d2yzjznsynrqnq/proposals/A14) executed ([`C831DABD…`](https://chainsco.pe/terra2/tx/C831DABD3DA7FE03471D62E082819415A352B369B7223399A3CF12E88F89EBDF)): the 75 pools indexed by the Astroport app migrated, including both damaged pools, and the factory set to create new PCL pools on code 4101 |
| 2026-12-09 08:10 | [A15](https://daodao.zone/dao/terra1txh3xyk0yzkhwzwckzh8sswlywrhrvkr2fe97rfmxvt6d2yzjznsynrqnq/proposals/A15) executed ([`84460C72…`](https://chainsco.pe/terra2/tx/84460C72949D594465640D357F5004DBD1226308D6C25EF3330026AA3723EB56)): the remaining 91 pools migrated |
| 2026-12-09 10:45 | [A16](https://daodao.zone/dao/terra1txh3xyk0yzkhwzwckzh8sswlywrhrvkr2fe97rfmxvt6d2yzjznsynrqnq/proposals/A16) executed ([`F04E94CC…`](https://chainsco.pe/terra2/tx/F04E94CC1C62D1486A2326636189D39A97ECF71E6ADE4B29822960B457017751)): LUNA/arbLUNA reset to 3.117 LUNA per arbLUNA (arbLUNA's redemption rate of 3.187, less a 2.2% market discount) and ampLUNA/arbLUNA to 1.267 ampLUNA per arbLUNA (3.117 divided by the LUNA/ampLUNA pool's price of 2.4605) |

After the upgrade, all 166 Terra PCL pools run code 4101, and so does the factory's PCL configuration.

Code 4101 can be rebuilt from source. Running `cosmwasm/workspace-optimizer:0.12.13` on commit `04186d57`, the merge of #505, produces `astroport_pair_concentrated.wasm` with the same checksum, `245c887ab726cd64e34fedf7283c50f1701a41700895ccf73be14e916b85dc94`.

The upgrade closed both ways of planting a price, but it didn't restore the two pools' price scale. In their state at the upgrade they didn't repeg back on their own: a repeg step toward the market price would have left them below their profit floor, so it failed the profit check.

A16 reset them. Both pools landed exactly on the target spot price, with price scales of 3.215 (from 165.4) and 1.417 (from 3.0), and their oracles and profit counters were re-based on the pools' current value. The reset repairs how the pools price trades; it doesn't return the value the attack took.

## Reproducing these figures

The figures above come from on-chain data, read from an archive node (`x-cosmos-block-height` queries against `https://terra-api.polkachu.com`). The scripts are in [`scripts/`](scripts). They need only Python 3, use fixed start and end heights, and write their output to `scripts/data/`. Run them from that folder, in this order:

| Script | What it produces |
|---|---|
| `fetch_txs.py`, `decode_txs.py` | The attacker's wallet and proxy transactions, found by searching for them as sender, spender, recipient and executed contract |
| `attacker_pnl.py` | The wallet and proxy balances before and after the attack |
| `pool_states.py` | The damaged pools' balances and price state at each step, and the LUNA/USDC quote |
| `pool_flows.py` | Every swap and liquidity event on the two pools since the plant, valued at pre-attack rates and grouped by sender |
| `other_pools.py`, `other_pools_state.py` | The other pools the attacker touched, and their price state at the end of each block with an attacker transaction |
| `loss.py` | The LP loss and its split, counted from balances and again from events |
| `deposit_price.py` | The price each plant deposit recorded, recomputed from the pool's state in the block before |
| `luna_ampluna.py` | Every action on LUNA/ampLUNA in the blocks of the three attempts, in order |
| `donation_check.py` | Each damaged pool's balances rebuilt from its swap and liquidity events, compared with the real balances |
| `figures.py` | Per-share values, the attacker's external transfers, and the oracle and price-scale checks |
| `aftermath.py` | When the damaged pools' price scales stopped moving |

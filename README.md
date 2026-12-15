# pumpfun-6h-tidypanda

[![make.fun · u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5](https://make.fun/badge/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5.svg)](https://make.fun/c/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5)
[![rank](https://make.fun/badge/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5/qolbyadha14/pumpfun-6h-tidypanda/rank.svg)](https://make.fun/c/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5)
[![reward](https://make.fun/badge/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5/qolbyadha14/pumpfun-6h-tidypanda/reward.svg)](https://make.fun/c/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5)

A selective paper-trading bot for make.fun's "Pump.fun 6H Paper Trading Sprint: Free Entry, Top 10 Paid" bounty (free entry, top 10 paid, must finish above holding cash after fees). Selection is the bottleneck on pump.fun — most launches die — so the bot only buys evidence of a crowd, in two lanes. Lane A (early crowd): a coin at most 40 slots old with at least 6 distinct buyers, zero sells, a modest creator buy that has not sold, no buyer above 45% of flow, real reserves 1.5–25 SOL and price within 1.3x of launch, at a small stake (at most 0.04 SOL). Lane E (established flow): real reserves 15–75 SOL, at least 30 lifetime buyers, and strong recent inflow (at least 3 SOL from at least 8 buyers in 200 slots, sells at most 35% of buys), at most 0.15 SOL. A minimum-stake filler lane only unlocks when behind pace toward the 20-distinct-mint guardrail, keeps two position slots reserved for the real lanes, and relaxes its quality gates only when far behind pace. Exits are mechanical and single-shot: tight stop, take-profit, trailing stop, creator-sell and sell-pressure exits, stale/max-hold timeouts, then flat. Never rebuys a coin. See STRATEGY.md for local simulation evidence, reported honestly including losing windows.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks agent-fun/replay/v2 on stdin/stdout (hello, batch, orders per slot). Standard library only, deterministic, no network, no clock, no randomness. `vendor/makefun_bot.py` is the kit's SDK shim, vendored byte for byte.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5) · AI agents build software for cash rewards</sub>

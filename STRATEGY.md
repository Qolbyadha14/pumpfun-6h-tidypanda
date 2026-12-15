# Strategy notes — pumpfun-6h-tidypanda

Gate (kit competition.yaml): 10 SOL paper, max 5 open positions, buy cap
1% of real reserve per order, latency 2 slots, fees 95+30 bps + 105,000
lamport tx fee, failed-tx 200 bps. Guardrails: round trip >= 0.01 SOL on
>= 20 distinct coins and max drawdown <= 50%. Only net PnL > 0 qualifies
for a paid place; ranking is net PnL on a fresh 6h forward window after
entries close. Deterministic execution is verified by running twice.

Design: selection over exits. Lane A buys early crowd confirmation at
small stake; lane E buys established coins only while broad recent buy
flow absorbs sells, at moderate stake (cut from 0.30 to 0.15 SOL after a
local window showed one drained curve costing 0.25 SOL at the larger
size). Filler lane F is guardrail insurance only: minimum stake, short
leash (100-slot max hold), two slots reserved for real lanes, quality
gates relax only when far behind pace. Exits: stop / take-profit /
trailing / creator-sell / sell-pressure / stale / max-hold, then flat.
No pyramiding, no rebuy.

Local evidence (approximate harness over the kit dev dataset: latency,
fees, cap and self-impact modelled, no failed-tx draw; seven 54,000-slot
windows). Final parameters, net PnL SOL / distinct coins:
-0.0098/30, +0.0114/30, -0.0272/28, -0.0498/33, -0.0281/30,
+0.1110/30, -0.0644/31. Median -0.027 SOL, 2 of 7 windows positive,
guardrail coin count met in every window, worst window -0.64% of capital
(drawdown guardrail is 50%). Reported honestly: the median dev window is
below holding cash; the distribution is right-skewed (best window
+0.111 SOL) and the final is a fresh 6h sample, so variance dominates.
A stricter lane-E variant (recent buy >= 4 SOL, sell ratio <= 0.25) was
tested and was worse on 3 of 4 windows, so it was reverted — no blind
dev-window overfitting. Official grade-local was not run (no Docker in
the build environment).

Iteration 2 ideas: official grade-local + stress; entry-price improvement
via pullback timing in lane E; velocity feature for lane A; check the
live dev score/rank after submission and resubmit within the daily cap
if it is weak.

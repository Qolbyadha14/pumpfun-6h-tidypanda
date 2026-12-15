"""Pump.fun 6H paper-trading bot: crowd confirmation, then flat.

Selection is the bottleneck on pump.fun (most launches die), so this bot
only buys evidence of a crowd, in two lanes, and exits fast:

Lane A (early crowd): a coin <=40 slots old that already has >=6 distinct
buyers, zero sells, a modest creator buy that has not sold, no single
buyer dominating, real reserves 1.5-25 SOL and price still <=1.3x launch.
Small stake (<=0.04 SOL): early coins are a lottery ticket, sized like one.

Lane E (established flow): a coin with 15-75 SOL real reserves, >=30
distinct buyers, and strong recent inflow (>=3 SOL of buys from >=8
buyers in the last 200 slots, sells <=35% of buys). Bigger stake
(<=0.15 SOL, still under the 1%-of-reserve order cap): flow that already
exists is the closest thing pump.fun has to a trend.

Lane F (pace filler): minimum-stake buys only when behind the pace needed
to clear the >=20 distinct-mint guardrail with buffer (target ~30 coins
per 54,000 slots, roughly a 6h window). Filler quality still requires
multiple buyers and no creator dump; it never trades for its own sake.

Exits are mechanical: tight stop, take-profit, trailing stop after a real
move, creator-sell exit, stale/max-hold timeouts, then flat. Never rebuy
a coin. A rejected buy frees the coin for at most one retry. Everything
is deterministic: no network, no clock, no randomness; ties break on mint.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
LAUNCH_PRICE = 30_000_000_000 / 1_073_000_000_000_000  # virtual quote / virtual tokens at create

# Lane A: early crowd
A_MAX_AGE = 40
A_MIN_BUYERS = 6
A_REAL_LO, A_REAL_HI = 1.5 * SOL, 25 * SOL
A_MAX_PRICE_X = 1.3
A_CREATOR_MAX = 1.5 * SOL
A_TOP_MAX = 0.45
A_STAKE = 40_000_000          # 0.04 SOL
A_SL, A_TP = -0.06, 0.30
A_TRAIL_ARM, A_TRAIL = 0.20, 0.08
A_STALE, A_MAXHOLD = 40, 250

# Lane E: established flow
E_REAL_LO, E_REAL_HI = 15 * SOL, 75 * SOL
E_MIN_BUYERS = 30
E_MIN_AGE = 80
E_WINDOW = 200                # slots of recent flow
E_RECENT_BUY = 3 * SOL
E_RECENT_BUYERS = 8
E_SELL_RATIO = 0.35
E_STAKE = 150_000_000         # 0.15 SOL: one drained curve must not sink the window
E_SL, E_TP = -0.04, 0.12
E_TRAIL_ARM, E_TRAIL = 0.10, 0.06
E_STALE, E_MAXHOLD = 25, 120

# Lane F: pace filler (guardrail insurance, minimum stake, short leash:
# filler must never squat on a position slot a real lane could use)
F_STAKE = 11_000_000          # 0.011 SOL, just over the 0.01 round-trip floor
F_MIN_BUYERS = 5
F_MAX_AGE = 150
F_STALE, F_MAXHOLD = 20, 100
PACE_COINS = 34               # target distinct coins (guardrail is 20; buffer for quiet windows) ...
PACE_SLOTS = 54_000           # ... per ~6h window

MIN_BUY = 10_500_000          # never send a buy under the guardrail floor + margin
BUY_SLIPPAGE_BPS = 2_000
SELL_SLIPPAGE_BPS = 10_000


class Coin:
    __slots__ = ("mint", "created", "creator", "buyers", "sells", "creator_buy",
                 "creator_sold", "flow", "last_trade_slot")

    def __init__(self, mint, created, creator):
        self.mint = mint
        self.created = created
        self.creator = creator
        self.buyers = {}            # user -> total buy lamports
        self.sells = 0
        self.creator_buy = 0
        self.creator_sold = False
        self.flow = deque()         # (slot, user, signed lamports) recent trades
        self.last_trade_slot = created


class Bot:
    def __init__(self):
        self.coins = {}             # mint -> Coin (candidates + held)
        self.meta = {}              # mint -> [lane, entry_slot, entry_price, peak_price]
        self.tried = {}             # mint -> buy attempts sent
        self.bought = set()         # mints with a filled/pending buy (never rebuy)
        self.selling = set()        # mints with a sell already sent
        self.first_slot = None
        self.last_prune = -10_000

    # -- event intake ---------------------------------------------------
    def ingest(self, state, batch):
        slot = batch["slot"]
        if self.first_slot is None:
            self.first_slot = slot
        for f in batch["fills"]:
            if f["side"] == "buy" and f.get("status") == "rejected":
                # A refused buy never happened: free the coin (one retry max,
                # enforced by self.tried) instead of blacklisting it forever.
                self.bought.discard(f["mint"])
                self.meta.pop(f["mint"], None)
        for e in batch["events"]:
            mint = e["mint"]
            kind = e["event"]
            if kind == "CreateEvent":
                if mint not in self.coins:
                    self.coins[mint] = Coin(mint, e["slot"], e.get("creator") or e.get("user"))
                continue
            coin = self.coins.get(mint)
            if coin is None:
                coin = self.coins[mint] = Coin(mint, None, e.get("creator"))
            if kind != "TradeEvent":
                continue
            user = e.get("user")
            amount = int(e.get("quote_amount") or e.get("sol_amount") or 0)
            coin.last_trade_slot = e["slot"]
            if e.get("is_buy"):
                coin.buyers[user] = coin.buyers.get(user, 0) + amount
                if user == coin.creator:
                    coin.creator_buy += amount
                coin.flow.append((e["slot"], user, amount))
            else:
                coin.sells += 1
                if user == coin.creator:
                    coin.creator_sold = True
                coin.flow.append((e["slot"], user, -amount))
            while coin.flow and coin.flow[0][0] < slot - E_WINDOW:
                coin.flow.popleft()
        if slot - self.last_prune >= 2_000:
            self.last_prune = slot
            dead = [m for m, c in self.coins.items()
                    if m not in self.meta and m not in state.positions
                    and c.created is not None and slot - c.created > 900]
            for m in dead:
                del self.coins[m]

    # -- helpers --------------------------------------------------------
    @staticmethod
    def price(curve):
        if curve is None or curve.virtual_token_reserves <= 0:
            return 0.0
        return curve.virtual_quote_reserves / curve.virtual_token_reserves

    def pace_deficit(self, slot):
        """Coins behind guardrail pace; >0 means filler lane may trade."""
        elapsed = max(slot - (self.first_slot or slot), 0)
        target = PACE_COINS * elapsed / PACE_SLOTS
        return target - len(self.bought)

    def recent_flow(self, coin, slot):
        buy = sell = 0
        buyers = set()
        for s, user, amount in coin.flow:
            if s < slot - E_WINDOW:
                continue
            if amount > 0:
                buy += amount
                buyers.add(user)
            else:
                sell -= amount
        return buy, sell, len(buyers)

    # -- entry lanes ----------------------------------------------------
    def lane_a(self, coin, curve, slot):
        if coin.created is None or slot - coin.created > A_MAX_AGE:
            return None
        if len(coin.buyers) < A_MIN_BUYERS or coin.sells > 0 or coin.creator_sold:
            return None
        if coin.creator_buy > A_CREATOR_MAX:
            return None
        real = curve.real_quote_reserves
        if not (A_REAL_LO <= real <= A_REAL_HI):
            return None
        if self.price(curve) > LAUNCH_PRICE * A_MAX_PRICE_X:
            return None
        total = sum(coin.buyers.values())
        if total <= 0 or max(coin.buyers.values()) / total > A_TOP_MAX:
            return None
        return A_STAKE

    def lane_e(self, coin, curve, slot):
        if coin.created is None or slot - coin.created < E_MIN_AGE:
            return None
        if len(coin.buyers) < E_MIN_BUYERS or coin.creator_sold:
            return None
        real = curve.real_quote_reserves
        if not (E_REAL_LO <= real <= E_REAL_HI):
            return None
        buy, sell, buyers = self.recent_flow(coin, slot)
        if buy < E_RECENT_BUY or buyers < E_RECENT_BUYERS:
            return None
        if sell > E_SELL_RATIO * buy:
            return None
        return E_STAKE

    def lane_f(self, coin, curve, slot):
        deficit = self.pace_deficit(slot)
        if deficit <= 1.0:
            return None
        # Far behind pace, guardrail failure costs more than a weak filler:
        # relax quality gates (never the creator-dump or reserve floors).
        urgent = deficit > 4.0
        max_age = 400 if urgent else F_MAX_AGE
        min_buyers = 3 if urgent else F_MIN_BUYERS
        max_sells = 4 if urgent else 2
        max_price_x = 1.8 if urgent else 1.4
        if coin.created is None or slot - coin.created > max_age:
            return None
        if len(coin.buyers) < min_buyers or coin.creator_sold or coin.sells > max_sells:
            return None
        if curve.real_quote_reserves < 1.5 * SOL:
            return None
        if self.price(curve) > LAUNCH_PRICE * max_price_x:
            return None
        return F_STAKE

    # -- exits ----------------------------------------------------------
    def exit_reason(self, mint, coin, curve, slot):
        lane, entry_slot, entry_price, peak = self.meta[mint]
        if coin is not None and coin.creator_sold:
            return "creator-sold"
        if curve is None or curve.complete:
            return None  # harness closes completed curves itself
        price = self.price(curve)
        if price <= 0 or entry_price <= 0:
            return None
        if price > peak:
            self.meta[mint][3] = peak = price
        ret = price / entry_price - 1.0
        if lane == "E":
            sl, tp, arm, trail, stale, maxhold = E_SL, E_TP, E_TRAIL_ARM, E_TRAIL, E_STALE, E_MAXHOLD
        elif lane == "F":
            sl, tp, arm, trail, stale, maxhold = A_SL, A_TP, A_TRAIL_ARM, A_TRAIL, F_STALE, F_MAXHOLD
        else:
            sl, tp, arm, trail, stale, maxhold = A_SL, A_TP, A_TRAIL_ARM, A_TRAIL, A_STALE, A_MAXHOLD
        held = slot - entry_slot
        if coin is not None and held >= 10:
            # Flow flipping against us is an exit even before price confirms:
            # in the last window sells outweigh buys while we are not in profit.
            buy, sell, _buyers = self.recent_flow(coin, slot)
            if sell > buy and sell > SOL // 2 and ret < 0.02:
                return "sell-pressure"
        if ret <= sl:
            return "stop"
        if ret >= tp:
            return "take-profit"
        if peak / entry_price - 1.0 >= arm and price <= peak * (1.0 - trail):
            return "trailing"
        if held >= maxhold:
            return "max-hold"
        if coin is not None and held >= stale and slot - coin.last_trade_slot >= stale:
            return "stale"
        return None

    # -- main decision --------------------------------------------------
    def on_batch(self, state, batch):
        self.ingest(state, batch)
        slot = batch["slot"]
        caps = state.hello["caps"]
        tx = state.tx_fee_lamports()
        free = state.free_cash_lamports()
        orders = []

        # Exits first: freeing a slot matters more than a new entry.
        for mint in sorted(state.positions):
            if mint in self.selling or mint not in self.meta:
                continue
            if self.exit_reason(mint, self.coins.get(mint), state.curves.get(mint), slot):
                orders.append({"side": "sell", "mint": mint,
                               "token_amount": state.positions[mint].token_amount,
                               "max_slippage_bps": SELL_SLIPPAGE_BPS})
                self.selling.add(mint)
        slots_free = caps["max_open_positions"] - state.committed_position_count()
        slots_free += sum(1 for o in orders if o["side"] == "sell")
        if slots_free <= 0:
            return orders[: caps["max_orders_per_batch"]]

        # Rank fresh candidates: established flow first, then early crowd,
        # then filler; inside a lane, more buyers first; mint breaks ties.
        ranked = []
        for mint, coin in self.coins.items():
            if mint in self.bought or self.tried.get(mint, 0) >= 2:
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete or curve.real_quote_reserves <= 0:
                continue
            for lane, fn in (("E", self.lane_e), ("A", self.lane_a), ("F", self.lane_f)):
                stake = fn(coin, curve, slot)
                if stake:
                    ranked.append((lane, -len(coin.buyers), mint, stake))
                    break
        ranked.sort(key=lambda r: ("EAF".index(r[0]), r[1], r[2]))

        for lane, _neg_buyers, mint, stake in ranked:
            if slots_free <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                break
            if lane == "F" and caps["max_open_positions"] - slots_free >= 3:
                continue  # keep at least two slots open for real lanes
            cap = state.max_buy_lamports(mint) * 95 // 100
            amount = min(stake, cap)
            if amount < MIN_BUY or free < amount + tx:
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                           "max_slippage_bps": BUY_SLIPPAGE_BPS})
            self.tried[mint] = self.tried.get(mint, 0) + 1
            self.bought.add(mint)
            price = self.price(state.curves[mint])
            self.meta[mint] = [lane, slot, price, price]
            free -= amount + tx
            slots_free -= 1
        return orders[: caps["max_orders_per_batch"]]


_bot = Bot()


def on_batch(state, batch):
    return _bot.on_batch(state, batch)


if __name__ == "__main__":
    makefun_bot.run(on_batch)

"""Dip-reclaim bot for the pump.fun 6-hour paper sprint.

Chasing a launch's first spike means paying the top of someone
else's trade. This bot waits for the second chance: a coin that
already proved demand (ran to at least ~1.8x its launch price with
real SOL in the curve), pulled back 22-45% from its peak as early
buyers took profit, and is now reclaiming -- rising off its trough
on buy-dominated flow from several wallets, creator not selling.
That reclaim, not the dip itself, is the entry: a coin still
falling through its pullback is dying, not resting. One buy per
coin at the harness size cap, never averaged down, mechanical
exits with a longer leash than a snipe because a reclaim needs
time to reach the old peak. Marginal pacing trades for the >=20
distinct round-trip guardrail are token-stake trades on deep,
calm curves rather than weakened reclaim filters.

Wire protocol: agent-fun/replay/v2 via the vendored makefun_bot
shim. Deterministic: no clock, no randomness, sorted candidates.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

PARAMS = {
    # proven demand, then a pullback, then a reclaim (slots ~0.4s)
    "min_age": 750, "max_age": 18000,
    "min_real": 4.0, "max_real": 80.0,
    "min_peak_mult": 1.8,          # peak price / launch price
    "min_dd_peak": 0.22, "max_dd_peak": 0.45,
    "min_above_trough": 0.10,      # price vs trough of last ~10 min
    # reclaim trigger is deliberately modest: by the time a reclaim
    # has printed +6% in a minute much of the bounce is already gone;
    # the trough and pullback filters do the real work
    "flow_window": 150, "min_ret": 0.03, "max_ret": 0.60,
    "min_buy_share": 0.60, "min_buyers": 5, "min_buy_vol": 0.6,
    "max_buyer_share": 0.40,
    # sizing by conviction
    "max_stake": 0.30, "cash_reserve": 1.5, "min_amount": 0.02,
    "filler_stake": 0.015,
    "buy_slippage_bps": 2000, "sell_slippage_bps": 4000,
    # exits (net of the ~1.25% sell fee): target is the old peak area
    "stop": -0.14, "tp1": 0.18, "tp1_frac": 0.50, "tp_all": 0.45,
    "trail_arm": 0.30, "trail_dd": 0.12,
    "time_stop": 600, "time_stop_gain": 0.04, "max_hold": 2250,
    # pacing: 26 distinct coins front-loaded over ~42,000 slots
    "target_coins": 26, "no_buys_after": 47000, "flatten_after": 51000,
    "risk_cap_equity": 9.7,
}


class Coin:
    __slots__ = ("creator", "created_slot", "create_price", "trades",
                 "peak_price", "entry_slot", "peak_since_entry",
                 "tp1_done", "done", "filler")

    def __init__(self):
        self.creator = None
        self.created_slot = None
        self.create_price = None
        self.trades = deque()  # (slot, price, is_buy, quote, user)
        self.peak_price = 0.0
        self.entry_slot = None
        self.peak_since_entry = 0.0
        self.tp1_done = False
        self.done = False
        self.filler = False


class Strategy:
    def __init__(self, **overrides):
        self.p = dict(PARAMS)
        self.p.update(overrides)
        self.coins = {}
        self.bought = set()
        self.first_slot = None

    def ingest(self, batch):
        traded = []
        for e in batch["events"]:
            mint = e["mint"]
            coin = self.coins.get(mint)
            if coin is None:
                coin = self.coins[mint] = Coin()
            if e["event"] == "CreateEvent":
                coin.creator = e.get("creator")
                coin.created_slot = e["slot"]
                vt = int(e["virtual_token_reserves"])
                if vt > 0:
                    coin.create_price = int(e["virtual_quote_reserves"]) / vt
            elif e["event"] == "TradeEvent":
                vt = int(e["virtual_token_reserves"])
                if vt <= 0:
                    continue
                price = int(e["virtual_quote_reserves"]) / vt
                coin.trades.append(
                    (e["slot"], price, bool(e["is_buy"]),
                     int(e.get("quote_amount") or e.get("sol_amount") or 0),
                     e.get("user")))
                coin.peak_price = max(coin.peak_price, price)
                traded.append(mint)
                cutoff = e["slot"] - 7500
                while coin.trades and coin.trades[0][0] < cutoff:
                    coin.trades.popleft()
        return traded

    def flow(self, coin, slot, window):
        start = slot - window
        base = None
        buy_vol = sell_vol = 0
        per_buyer = {}
        creator_sold = False
        for t_slot, price, is_buy, quote, user in coin.trades:
            if t_slot <= start:
                base = price
                continue
            if is_buy:
                buy_vol += quote
                if user:
                    per_buyer[user] = per_buyer.get(user, 0) + quote
            else:
                sell_vol += quote
                if user and coin.creator and user == coin.creator:
                    creator_sold = True
        last = coin.trades[-1][1] if coin.trades else 0.0
        ret = (last / base - 1.0) if base else None
        top = (max(per_buyer.values()) / buy_vol) if buy_vol and per_buyer else 1.0
        return ret, buy_vol, sell_vol, len(per_buyer), creator_sold, top

    def exit_orders(self, state, slot, elapsed):
        p = self.p
        orders = []
        selling = {q.order["mint"] for q in state.pending.values()
                   if q.order["side"] == "sell"}
        for mint in sorted(state.positions):
            if mint in selling:
                continue
            holding = state.positions[mint]
            curve = state.curves.get(mint)
            if curve is None or curve.complete or holding.token_amount <= 0:
                continue
            if curve.virtual_token_reserves <= 0:
                continue
            price = curve.virtual_quote_reserves / curve.virtual_token_reserves
            coin = self.coins.get(mint)
            if coin is None:
                coin = self.coins[mint] = Coin()
            if coin.entry_slot is None:
                coin.entry_slot = slot
                coin.peak_since_entry = price
            coin.peak_since_entry = max(coin.peak_since_entry, price)
            cost = holding.cost_lamports / holding.token_amount
            if cost <= 0:
                continue
            net = price * 0.9875 / cost - 1.0
            held = slot - coin.entry_slot
            if coin.filler:
                close = (elapsed >= p["flatten_after"] or net >= 0.08
                         or net <= -0.08 or held >= 450)
            else:
                peak_net = coin.peak_since_entry * 0.9875 / cost - 1.0
                close = (
                    elapsed >= p["flatten_after"]
                    or net <= p["stop"]
                    or net >= p["tp_all"]
                    or held >= p["max_hold"]
                    or (held >= p["time_stop"] and net < p["time_stop_gain"])
                    or (peak_net >= p["trail_arm"]
                        and price <= coin.peak_since_entry * (1 - p["trail_dd"]))
                )
                if not close and net >= p["tp1"] and not coin.tp1_done:
                    amount = int(holding.token_amount * p["tp1_frac"])
                    if amount > 0:
                        orders.append({"side": "sell", "mint": mint,
                                       "token_amount": amount,
                                       "max_slippage_bps": p["sell_slippage_bps"]})
                        coin.tp1_done = True
                    continue
            if close:
                orders.append({"side": "sell", "mint": mint,
                               "token_amount": holding.token_amount,
                               "max_slippage_bps": p["sell_slippage_bps"]})
                coin.done = True
        return orders

    def candidates(self, state, slot, traded):
        p = self.p
        scored = []
        for mint in sorted(set(traded)):
            coin = self.coins[mint]
            if coin.done or mint in self.bought or mint in state.positions:
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            if coin.created_slot is None or not coin.create_price \
                    or not coin.trades:
                continue
            age = slot - coin.created_slot
            if age < p["min_age"] or age > p["max_age"]:
                continue
            real_sol = curve.real_quote_reserves / SOL
            if real_sol < p["min_real"] or real_sol > p["max_real"]:
                continue
            if curve.virtual_token_reserves <= 0:
                continue
            price = curve.virtual_quote_reserves / curve.virtual_token_reserves
            if price <= 0 or coin.peak_price <= 0:
                continue
            # proven demand earlier, meaningful pullback since
            if coin.peak_price / coin.create_price < p["min_peak_mult"]:
                continue
            dd = 1.0 - price / coin.peak_price
            if dd < p["min_dd_peak"] or dd > p["max_dd_peak"]:
                continue
            # reclaim: off the recent trough, not still falling
            trough = min(t[1] for t in coin.trades if t[0] > slot - 1500)
            if trough <= 0 or price / trough - 1.0 < p["min_above_trough"]:
                continue
            ret, bv, sv, buyers, creator_sold, top = self.flow(
                coin, slot, p["flow_window"])
            if ret is None or ret < p["min_ret"] or ret > p["max_ret"]:
                continue
            if creator_sold or buyers < p["min_buyers"]:
                continue
            if bv < p["min_buy_vol"] * SOL or bv / (bv + sv) < p["min_buy_share"]:
                continue
            if top > p["max_buyer_share"]:
                continue
            # deeper pullback with a stronger reclaim ranks first
            score = dd + ret + 0.02 * buyers
            scored.append((-score, mint))
        scored.sort()
        return [mint for _, mint in scored]

    def filler_candidates(self, state, slot, traded):
        scored = []
        for mint in sorted(set(traded)):
            coin = self.coins[mint]
            if coin.done or mint in self.bought or mint in state.positions:
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            if coin.created_slot is None or not coin.trades:
                continue
            if slot - coin.created_slot > 7200:
                continue
            real_sol = curve.real_quote_reserves / SOL
            if real_sol < 5.0 or curve.virtual_token_reserves <= 0:
                continue
            price = curve.virtual_quote_reserves / curve.virtual_token_reserves
            peak = max(t[1] for t in coin.trades)
            if peak <= 0 or 1.0 - price / peak > 0.25:
                continue
            ret, bv, sv, buyers, creator_sold, _ = self.flow(coin, slot, 150)
            if creator_sold or buyers < 3 or bv + sv <= 0:
                continue
            if ret is not None and ret < -0.02:
                continue
            if bv / (bv + sv) < 0.50:
                continue
            scored.append((-(real_sol + 20.0 * (ret or 0.0)), mint))
        scored.sort()
        return [mint for _, mint in scored]

    def equity(self, state):
        total = state.cash
        for mint, holding in state.positions.items():
            curve = state.curves.get(mint)
            if curve is not None and curve.virtual_token_reserves > 0:
                price = curve.virtual_quote_reserves / curve.virtual_token_reserves
                total += holding.token_amount * price * 0.9875
        return total / SOL

    def on_batch(self, state, batch):
        p = self.p
        slot = batch["slot"]
        if self.first_slot is None:
            self.first_slot = slot
        elapsed = slot - self.first_slot
        traded = self.ingest(batch)
        caps = state.hello["caps"]
        orders = self.exit_orders(state, slot, elapsed)
        if elapsed < p["no_buys_after"]:
            expected = p["target_coins"] * min(1.0, elapsed / 42000.0)
            slots_free = caps["max_open_positions"] - state.committed_position_count()
            free = state.free_cash_lamports() - int(p["cash_reserve"] * SOL)
            tx = state.tx_fee_lamports()
            stake_cap = p["max_stake"]
            if self.equity(state) < p["risk_cap_equity"]:
                stake_cap *= 0.5
            for mint in self.candidates(state, slot, traded):
                if slots_free <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                    break
                amount = min(state.max_buy_lamports(mint) * 95 // 100,
                             int(stake_cap * SOL))
                if amount < int(p["min_amount"] * SOL):
                    continue
                if free < amount + tx:
                    continue
                orders.append({"side": "buy", "mint": mint,
                               "quote_lamports": amount,
                               "max_slippage_bps": p["buy_slippage_bps"]})
                free -= amount + tx
                slots_free -= 1
                self.bought.add(mint)
            if (len(self.bought) < expected and slots_free > 0
                    and len(orders) < caps["max_orders_per_batch"]):
                for mint in self.filler_candidates(state, slot, traded):
                    amount = min(state.max_buy_lamports(mint) * 95 // 100,
                                 int(p["filler_stake"] * SOL))
                    if amount < int(0.011 * SOL) or free < amount + tx:
                        continue
                    orders.append({"side": "buy", "mint": mint,
                                   "quote_lamports": amount,
                                   "max_slippage_bps": p["buy_slippage_bps"]})
                    self.coins[mint].filler = True
                    self.bought.add(mint)
                    break
        return orders[: caps["max_orders_per_batch"]]


def make_bot(**overrides):
    return Strategy(**overrides)


_bot = Strategy()


def on_batch(state, batch):
    return _bot.on_batch(state, batch)


if __name__ == "__main__":
    makefun_bot.run(on_batch)

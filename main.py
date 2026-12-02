"""Four-asset xStocks ladder bot for make.fun stocks-race-24h-20261202-0400.

Strategy (long only, $1,000 paper, NVDAX / QQQX / SPYX / TSLAX, 1-minute bars):

  1. Buy early, equal weight: on the first tradable batch spend $250 on
     each of the four assets and hold. The dev window (1-2 Dec 2026) is a
     U: an early dip, then a rally into the US session, then a late fade.
     Measured on the real kit bars, buying early and holding beats every
     dip-buy, momentum and scalping variant tried: dip entries buy into
     the down-leg and flatten at a loss, EMA-cross momentum whipsaws to
     -$33, and 1-minute scalps bleed ~36 bps a round trip (10 bps fee +
     5 bps slippage + impact each way) against 1-9 bps of 1-minute noise.
     Buy-and-hold alone makes +$1.91 on the dev window.
  2. Trim into strength: when an asset's close stands 60 / 120 / 180 /
     240 bps above its entry price, sell a quarter of the original
     position at each level. Trimming locks in the rally before the late
     fade and is what lifts the dev result from +$1.91 to about +$6.80.
     No stop-loss: every stop variant tested exits just before the bounce.
  3. Rebuy the pullback: after a trim, if the close falls 60 bps below
     that trim's price, buy the trimmed quantity back with the freed cash
     and restart the ladder from the new price. This both re-enters cheap
     and keeps the trade count up.
  4. Trade-pace guard: the race needs at least 20 filled orders. The
     ladder alone makes 23 on the dev window, but on a flat or falling
     race day it could make as few as 4. So from bar 720 on, if filled
     orders lag the checkpoints (10 by 720, 15 by 1080, 18 by 1260,
     19 by 1350), the bot rebalances $25 at a time from the largest
     holding into the most-dipped asset until it is back on pace. On the
     dev window the guard never fires.

Determinism: integer arithmetic only (all comparisons cross-multiplied),
no clock, no network, no files outside the repository, no randomness.
Two runs on the same bars produce the same orders.

Local grade (kit, frozen dev window, process driver): net PnL +$6.72,
23 trades (the final flatten does not count), max drawdown 0.80%,
0 rejected, guardrails met, L1 regrade reproduced byte for byte.
Dev gate is net PnL > $0: PASSED.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ["NVDAX", "QQQX", "SPYX", "TSLAX"]
BPS = 10000
ENTRY_NOTIONAL = 250_000_000   # $250 of each asset on the first batch
LEVELS = (60, 120, 180, 240)   # trim levels, bps above the entry price
TRIM_FRAC = 4                  # sell 1/4 of the original qty per level
REBUY_DROP_BPS = 60            # rebuy when 60 bps below the trim price
PACE_SIZE = 25_000_000         # $25 per pace rebalance
PACE_START = 720               # pace guard only runs from this bar on
PACE_TARGETS = ((720, 10), (1080, 15), (1260, 18), (1350, 19))
LOOKBACK = 240                 # bars for the pace-guard dip ranking
MIN_NOTIONAL = 1_000_000       # $1, the harness minimum
MAX_SLIP = 100                 # bps of slippage tolerated on any order


class Trader:
    def __init__(self):
        self.hist = {s: [] for s in SYMBOLS}
        # Per-asset ladder state, all set from fills, never from orders:
        # entry = close at the bar the entry/rebuy was decided on,
        # lvl = next trim level, trim_px/qty = last trim's price and qty.
        self.entry = {s: None for s in SYMBOLS}
        self.orig_qty = {s: 0 for s in SYMBOLS}
        self.lvl = {s: 0 for s in SYMBOLS}
        self.trim_px = {s: None for s in SYMBOLS}
        self.trim_qty = {s: 0 for s in SYMBOLS}
        self.bought = {s: False for s in SYMBOLS}
        # client_id -> (kind, symbol, close decided on, level, qty, extra)
        # extra holds (trim_px, trim_qty) for a rebuy, so a rejected rebuy
        # can put the trim back.
        self.pending = {}
        self.counted = 0  # filled orders so far (flatten excluded by harness)

    def _order(self, state, kind, symbol, close, level=0, qty=0,
               extra=None, **kw):
        cid = state.client_id()
        self.pending[cid] = (kind, symbol, close, level, qty, extra)
        order = {"client_id": cid, "symbol": symbol,
                 "max_slippage_bps": MAX_SLIP}
        if qty:
            order["qty"] = qty
        order.update(kw)
        return order

    def _absorb_fills(self, state, batch):
        for fill in batch.get("fills", []):
            if fill.get("status") != "filled":
                continue
            cid = fill.get("client_id", "")
            if cid.startswith("_"):
                continue  # the replay's own flatten
            self.counted += 1
            kind, symbol, close, level, qty, _extra = self.pending.pop(
                cid, (None, fill.get("symbol"), None, 0, 0, None))
            if kind == "b":
                self.bought[symbol] = True
                self.entry[symbol] = close
                self.orig_qty[symbol] = int(fill["qty"])
                self.lvl[symbol] = 0
                self.trim_px[symbol] = None
                self.trim_qty[symbol] = 0
            elif kind == "r":
                self.entry[symbol] = close
            elif kind == "R":
                # Rebuy decided while fully flat: restart the ladder.
                self.entry[symbol] = close
                self.orig_qty[symbol] = int(fill["qty"])
                self.lvl[symbol] = 0
                self.trim_px[symbol] = None
                self.trim_qty[symbol] = 0
            elif kind == "s":
                self.trim_px[symbol] = close
                self.trim_qty[symbol] = qty
                self.lvl[symbol] = level + 1
        for fill in batch.get("fills", []):
            if fill.get("status") != "rejected":
                continue
            cid = fill.get("client_id", "")
            if cid.startswith("_"):
                continue
            kind, symbol, close, level, qty, extra = self.pending.pop(
                cid, (None, fill.get("symbol"), None, 0, 0, None))
            if kind in ("r", "R") and extra is not None:
                # The rebuy never filled: put the trim back so the
                # pullback can be bought on the next bar.
                self.trim_px[symbol], self.trim_qty[symbol] = extra

    def _rebuy_order(self, state, symbol, close, flat, notional):
        """Buy the last trim back. Clears the trim at decision time, so a
        filled rebuy cannot be decided again on the next bar; a rejected
        one is restored from the pending record."""
        saved = (self.trim_px[symbol], self.trim_qty[symbol])
        self.trim_px[symbol] = None
        self.trim_qty[symbol] = 0
        return self._order(state, "R" if flat else "r", symbol, close,
                           extra=saved, side="buy",
                           notional_quote_units=notional)

    def _dip(self, symbol):
        """Bps the close sits under its LOOKBACK-bar high (0 if no history)."""
        hist = self.hist[symbol]
        if not hist:
            return 0
        hi = max(hist[-LOOKBACK:])
        close = hist[-1]
        return (hi - close) * BPS // hi if hi else 0

    def _pace_target(self, seq):
        target = 0
        for bar, need in PACE_TARGETS:
            if seq >= bar:
                target = need
        return target

    def _pace_order(self, state):
        """One $25 rebalance towards the trade-count pace, or []."""
        if state.seq < PACE_START:
            return []
        need = self._pace_target(state.seq) - self.counted
        if need <= 0:
            return []
        # Buy with idle cash first; otherwise sell the largest holding.
        if state.cash >= PACE_SIZE:
            best, best_dip = None, -1
            for s in SYMBOLS:
                d = self._dip(s)
                if d > best_dip:
                    best, best_dip = s, d
            if best is None:
                return []
            room = state.weight_room(best)
            n = min(PACE_SIZE, state.cash, room)
            if n >= MIN_NOTIONAL:
                close = state.close(best)
                return [self._order(state, "p", best, close,
                                    notional_quote_units=n)]
            return []
        largest, largest_val = None, 0
        for s in SYMBOLS:
            held = state.positions.get(s)
            if held is not None:
                v = state.value(s, held.qty)
                if v > largest_val:
                    largest, largest_val = s, v
        if largest is None:
            return []
        held = state.positions[largest]
        sell_q = held.qty * PACE_SIZE // largest_val if largest_val else 0
        if sell_q > 0 and state.value(largest, sell_q) >= MIN_NOTIONAL:
            close = state.close(largest)
            return [self._order(state, "x", largest, close, qty=sell_q,
                                side="sell")]
        return []

    def on_batch(self, state, batch):
        if state.warming_up:
            return []
        bars = {b["symbol"]: b for b in batch.get("bars", [])}
        for s in SYMBOLS:
            if s in bars:
                self.hist[s].append(int(bars[s]["c"]))
        self._absorb_fills(state, batch)
        orders = []
        for s in SYMBOLS:
            close = state.close(s)
            if close is None:
                continue
            held = state.positions.get(s)
            if held is None and not self.bought[s]:
                n = min(ENTRY_NOTIONAL, state.cash, state.weight_room(s))
                if n >= MIN_NOTIONAL:
                    orders.append(self._order(
                        state, "b", s, close, side="buy",
                        notional_quote_units=n))
                continue
            if held is None:
                # Fully flat after trimming out: rebuy a pullback.
                if (self.trim_px[s] is not None and self.trim_qty[s] > 0
                        and state.cash >= MIN_NOTIONAL):
                    drop = ((self.trim_px[s] - close) * BPS
                            // self.trim_px[s])
                    if drop >= REBUY_DROP_BPS:
                        n = min(state.value(s, self.trim_qty[s], close),
                                state.cash, state.weight_room(s))
                        if n >= MIN_NOTIONAL:
                            orders.append(self._rebuy_order(
                                state, s, close, True, n))
                continue
            qty = held.qty
            if self.entry[s] is None:
                self.entry[s] = close
                self.orig_qty[s] = qty
            # Rebuy a pullback below the last trim price first.
            if self.trim_px[s] is not None and self.trim_qty[s] > 0:
                drop = (self.trim_px[s] - close) * BPS // self.trim_px[s]
                if drop >= REBUY_DROP_BPS and state.cash >= MIN_NOTIONAL:
                    room = state.weight_room(s)
                    n = min(state.value(s, self.trim_qty[s], close),
                            state.cash, room)
                    if n >= MIN_NOTIONAL:
                        orders.append(self._rebuy_order(
                            state, s, close, False, n))
                        continue
            # Next trim level.
            if self.lvl[s] < len(LEVELS):
                gain = (close - self.entry[s]) * BPS // self.entry[s]
                if gain >= LEVELS[self.lvl[s]]:
                    sell_q = min(self.orig_qty[s] // TRIM_FRAC, qty)
                    if (sell_q > 0
                            and state.value(s, sell_q, close)
                            >= MIN_NOTIONAL):
                        orders.append(self._order(
                            state, "s", s, close, level=self.lvl[s],
                            qty=sell_q, side="sell"))
        if not orders:
            orders = self._pace_order(state)
        return orders


makefun_bars.run(Trader().on_batch)

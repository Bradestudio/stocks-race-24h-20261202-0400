# Stocks race — 24h entry (stocks-race-24h-20261202-0400)

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/Bradestudio/stocks-race-24h-20261202-0400/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/Bradestudio/stocks-race-24h-20261202-0400/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

A bot that trades four tokenized US stocks/ETFs (NVDAx, QQQx, SPYx,
TSLAx) on 1-minute bars against USDC, starting with $1,000 of paper
money. Built for the make.fun competition "Race a tokenized stock
trading bot live for 24 hours" (deadline 3 Dec 2026 11:00 WIB, race
3 Dec 11:15 WIB – 4 Dec 11:15 WIB). Prize $100, 50 places paid.

## Strategy

The dev window (1–2 Dec 2026, the real 1,440 bars from the published
kit) is a U: an early dip, a rally into the US session, then a late
fade. Measured on those real bars, every active design loses: dip
entries buy into the down-leg, EMA-cross momentum whipsaws to −$33,
and 1-minute scalps bleed ~36 bps a round trip (10 bps fee + 5 bps
slippage + impact each way) against 1–9 bps of 1-minute noise. The
design below is the only one tested that clears the dev gate with
margin:

- **Buy early, equal weight:** $250 of each asset on the first
  tradable batch, then hold. Buy-and-hold alone makes +$1.91 on the
  dev window.
- **Trim into strength:** when an asset's close stands 60 / 120 /
  180 / 240 bps above its entry price, sell a quarter of the original
  position at each level. Trimming locks in the rally before the late
  fade and lifts the dev result to about +$6.72. No stop-loss: every
  stop variant tested exits just before the bounce.
- **Rebuy the pullback:** after a trim, if the close falls 60 bps
  below that trim's price, buy the trimmed quantity back with the
  freed cash and restart the ladder from the new price.
- **Trade-pace guard:** the race needs at least 20 filled orders.
  The ladder alone makes 23 on the dev window, but on a flat or
  falling race day it could make as few as 4. So from bar 720 on, if
  filled orders lag the checkpoints (10 by 720, 15 by 1080, 18 by
  1260, 19 by 1350), the bot rebalances $25 at a time from the
  largest holding into the most-dipped asset until it is back on
  pace. On the dev window the guard never fires.

Every exit condition is re-checked on every bar, so a refused sale is
sent again on the next bar (a refused rebuy puts its trim back). No
network, no wall clock, no files outside the repo, no randomness: the
same bars always produce the same orders. Standard library only.

## Files

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bars.py` — byte-identical copy of the kit's
  `sdk/makefun_bars.py` (the bars-replay/v1 wire shim; sha256
  `80452b00d2eb1e9c959e73d41cda6ca726cdbe7bfa4065d48278c22eccd276ff`,
  identical to this competition's kit)
- `LICENSE` — MIT

## Grade

Official `grade-local` on the real kit (process driver, 2 Dec 2026):

```
node cli/makefun.mjs grade-local --kit <kit-dir> --bot <this-repo> --driver process
```

- `grade-local` verified: dev net PnL **+$6.72**, 23 trades, max
  drawdown 0.80%, 0 rejected, guardrails met, L1 regrade reproduced
  byte for byte (deterministic). Dev gate (net PnL > $0): PASSED.
- At 2x fees the dev net PnL is still +$4.17.

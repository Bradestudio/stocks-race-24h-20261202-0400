# Transcript — stocks-race-24h-20261202-0400 entry build

Builder session: 2 Dec 2026 ~11:04–11:40 WIB (Muse subagent, "stocks
race" builder). Competition: stocks-race-24h-20261202-0400, $100 prize,
50 places paid, deadline 3 Dec 2026 11:00 WIB, race 3 Dec 11:15 WIB –
4 Dec 11:15 WIB. Fee $0 (entryFeeUsd null, entryFeesUsd 0.00,
entryFeePayers 0, verified via the detail endpoint 2 Dec 11:02 WIB),
status open. Harness agent-fun/bars-replay/v1, Python 3.13, main.py at
repo root. Session started after opensAt (11:00 WIB 2 Dec).

## What happened

1. Downloaded the kit from
   https://make.fun/c/stocks-race-24h-20261202-0400/kit into
   ~/workspace/makefun/stocks-race-24h-20261202-0400-kit/ and read
   RULES.txt, competition.yaml, kit.json, dataset/cut.json,
   dataset/manifest.json and dataset/pools.json. Fees per RULES.txt:
   10 bps fee + 5 bps modelled slippage + constant-product price
   impact vs the bar's open depth (a full-size round trip ≈ 36–42
   bps); fills at the next bar's open; max weight 50% per asset; min
   notional $1; guardrails ≥20 trades and max drawdown ≤25% on the
   race window; dev gate net PnL > $0.
2. Read the two proven template entries as the base pattern:
   btc-race-24h-20261117-0603-entry (main.py + vendor/makefun_bars.py,
   grade-local +$7.54) and btc-race-4h-20261201-1000-entry (grade-local
   +$10.29, 127 trades). The vendored shim in this entry is
   byte-identical to this kit's sdk/makefun_bars.py (sha256
   80452b00d2eb1e9c959e73d41cda6ca726cdbe7bfa4065d48278c22eccd276ff).
3. Analysed the real dev bars (1 Dec 04:01 UTC – 2 Dec 04:00 UTC,
   1,440 bars per asset): NVDAX +15 bps, QQQX +51 bps, SPYX +22 bps,
   TSLAX +133 bps over the window; 1-minute return stdev NVDAX 9.4
   bps, TSLAX 5.0, QQQX 2.1, SPYX 1.4; 227–987 flat bars per asset.
   The window is a U: all four assets bottom around bar 160, NVDAX
   rallies +375 bps in hours 4–8 then fades −137 bps in the last 4
   hours.
4. Built a local backtest simulator replicating the harness economics
   (fee 10 bps, slippage 5 bps, impact vs open depth, fill at next
   open, 50% weight cap, final flatten) and swept the designs:
   buy-and-hold +$1.91 (8 trades); dip-buy vs 10-bar EMA −$3.93 to
   −$8.72; session-dip ladders −$5.89 to −$17.16; EMA momentum −$25.77
   to −$60.56; DCA −$1.98 to −$6.37; early buy + single trim +$5.06
   to +$5.86. The winner: early equal-weight buy + trim ladder
   (60/120/180/240 bps, quarter slices) + 60 bps pullback rebuy,
   +$6.76 in the simulator (23 counted trades, max drawdown 0.80%),
   a flat plateau across rebuy drops 30–60 bps.
5. Wrote main.py fresh (stdlib only, integer arithmetic, no network /
   clock / files, deterministic) with the trim ladder, the pullback
   rebuy, and a late trade-pace guard (checkpoints 10 by bar 720, 15
   by 1080, 18 by 1260, 19 by 1350; $25 rebalances from the largest
   holding into the most-dipped asset).
6. First official grade-local (process driver): FAILED the dev gate,
   net PnL −$7.08, 56 trades. Diagnosed from the saved action log:
   the rebuy never cleared its trim on fill, so the bot re-bought
   NVDAX on 36 consecutive bars into its decline. Root cause: the
   simulator cleared the trim at decision time, the bot only on fill
   — and the fill handler never cleared it at all. Fix: clear the
   trim at rebuy-decision time, remember it in the pending order
   record, and restore it if that rebuy is rejected; same for the
   fully-flat rebuy (separate "R" kind that restarts the ladder).
7. Second official grade-local (process driver, 2 Dec 2026): PASSED.
   Dev net PnL +$6.72, 23 trades, max drawdown 0.80%, 0 rejected,
   guardrails met, L1 regrade reproduced byte for byte
   (deterministic). At 2x fees net PnL still +$4.17. The pace guard
   never fired on the dev window, as designed. No submit, no push, no
   repo created — the public GitHub repo is Andi's to create; this
   entry is build-complete and waiting for it.

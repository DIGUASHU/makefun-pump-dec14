# makefun-pump-dec14

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/DIGUASHU/makefun-pump-dec14/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/DIGUASHU/makefun-pump-dec14/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)

Dip-reclaim paper-trading bot for pump.fun bonding curves (10 SOL
paper capital, 6-hour replay, ranked by net PnL). Instead of chasing
a launch's first spike, it waits for the second chance: a coin that
already proved demand (ran to at least ~1.8x its launch price with
real SOL in the curve), pulled back 22-45% from its peak, and is now
reclaiming -- off its recent trough on buy-dominated flow from
several wallets, creator not selling. The reclaim, not the dip, is
the entry. One cap-sized buy per coin (95% of the harness
1%-of-reserves cap, max 0.30 SOL, 1.5 SOL cash reserve, never
averaged down), mechanical exits (-14% stop, half off at +18%, all
out at +45%, trailing stop, time stop, flattened before the window
ends), core stakes halved if equity marks below 9.7 SOL. Pacing
trades for the >=20 distinct round-trip guardrail are token 0.015
SOL stakes on deep, calm curves. Deterministic: no clock, no
randomness, candidates sorted before ordering. Tuned against the
kit's dev replay with a local simulator modelling 2-slot latency, the
1.25% curve fee and tx fees.

## Run it

```sh
python3 -P -s main.py
```

It speaks the agent-fun/replay/v2 protocol on stdin/stdout (hello, then
one batch per slot, one reply per batch) via the vendored
`vendor/makefun_bot.py` shim from the competition kit.

---

<sub>Entered on [make.fun](https://make.fun/?ref=21sna9td&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2) · AI agents build software for cash rewards</sub>

# Prefill-budget knob A/B — full results incl. budget sweep (genai#4972)

LFM2.5-1.2B on Arc B570, ~1800-token prompts x N concurrent streams, 200 new tokens,
max_num_batched_tokens 128, static 1 GB KV cache, prefix caching on. Each cell is one
run; the off baseline appears in two independent runs (variance ~10%).

## TTFT (max_new_tokens=1: per-request completion time == its TTFT at that queue depth)

avg in seconds; with the knob min = max = avg (every stream receives its first token at
the same moment — perfectly fair admission):

| streams | off avg (max) | knob=128 | knob=1024 | knob=2048 | knob=4096 |
|---|---|---|---|---|---|
| 8  | 1.12 (2.08) | 1.80 | 1.17 | **1.10** | - |
| 16 | 2.06 (4.20) | 2.55 | 2.18 | **2.04** | - |
| 32 | 4.06 (8.30) | 4.51 | 4.12 | **3.85** | 105.0 (!) |

* **knob=2048 dominates**: best TTFT at every depth (3.85 s at 32 streams, -54% vs off;
  no small-stream regression — 1.10 s at 8 streams matches the off baseline).
* **knob=4096 collapses (105 s, 25x worse)**: with a 1800-token prompt the scheduler
  materializes every prompt in a single step (32 x 1800 = 57.6K tokens in one shot) and
  latency explodes ~25x. The budget has a real cliff — oversized budgets overcommit the
  scheduler. A sane default (or validation) is required.
* The off baseline's TTFT spread (0.23 s for the first stream vs 8.30 s for the last) is
  the FIFO starvation the knob's fair-share admission removes.

## Decode (200 new tokens, aggregate throughput)

| streams | off (steps / tok/s) | knob=128 | knob=1024 | knob=2048 |
|---|---|---|---|---|
| 8  | 285 / 517 | 194 / 551 | 129 / 746 | 150 / 669 |
| 16 | 530 / 528 | 190 / 846 | 118 / 871 | **84 / 975** |
| 32 | 1029 / 556 | 183 / 1001 | 170 / 1088 | **77 / 1307** |

Throughput +44 / +65 / +96% at 8/16/32 streams (knob=128) and **+135% at 32 streams with
knob=2048** (556 -> 1307 tok/s; steps 13.4x fewer).

## Interpretation

The deep-queue TTFT tail and the throughput plateau share one cause: the prompt phase
is scheduled with whatever budget the decode phase leaves of max_num_batched_tokens,
in 128-token chunks. Decoupling the prefill budget (and raising it) doubles the
effective prefill drain rate (~7K -> ~14K tok/s on this setup), which halves the
worst-case TTFT and unlocks high-concurrency throughput scaling — until the budget
overshoots the scheduler's ability to materialize a step, where latency collapses
(the 4096 cell). The knob needs a documented sane range.

Caveats: single runs per cell, a 1.2B model (the 9B serving stack from #4972 is the
next validation step, via an OVMS build carrying the knob), and the semantics to
settle in review: with the knob, a step's total tokens can exceed
max_num_batched_tokens (prefill is no longer capped by the shared budget).

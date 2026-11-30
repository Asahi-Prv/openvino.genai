# Prefill-budget knob A/B — full results (genai#4972)

LFM2.5-1.2B on Arc B570, ~1800-token prompts x N concurrent streams, 200 new tokens,
max_num_batched_tokens 128, static 1 GB KV cache, prefix caching on. Each cell is one
run; the off baseline appears in two independent runs (variance ~10%).

## TTFT (max_new_tokens=1: per-request completion time == its TTFT at that queue depth)

| streams | off avg / max (s) | knob=128 avg / max | knob=1024 avg / max |
|---|---|---|---|
| 8  | 1.12 / 2.08 | 1.80 / 3.32 | **1.17 / 1.17** |
| 16 | 2.06 / 4.20 | 2.55 / 4.64 | **2.18 / 2.18** |
| 32 | 4.06 / 8.30 | 4.51 / 7.55 | **4.12 / 4.12** |

* knob=1024 halves the worst-case TTFT at every depth (-44/-48/-50%) while leaving the
  average unchanged (within noise).
* The TTFT distribution collapses to a single point: every stream receives its first
  token at the same moment (perfectly fair admission).

## Decode (200 new tokens, aggregate throughput)

| streams | off (steps / tok/s) | knob=128 | knob=1024 |
|---|---|---|---|
| 8  | 285 / 517 | 194 / 551 | **129 / 746** |
| 16 | 530 / 528 | 190 / 846 | **118 / 871** |
| 32 | 1029 / 556 | 183 / 1001 | **170 / 1088** |

Throughput +44 / +65 / +96% at 8/16/32 streams; steps 2.2-6x fewer.

## Interpretation

The deep-queue TTFT tail and the throughput plateau share one cause: the prompt phase
is scheduled with whatever budget the decode phase leaves of max_num_batched_tokens,
in 128-token chunks. Decoupling the prefill budget (and raising it) doubles the
effective prefill drain rate (~7K -> ~14K tok/s on this setup), which halves the
worst-case TTFT and unlocks high-concurrency throughput scaling.

Caveats: single runs per cell, a 1.2B model (the 9B serving stack from #4972 is the
next validation step, via an OVMS build carrying the knob), and the semantics to
settle in review: with the knob, a step's total tokens can exceed
max_num_batched_tokens (prefill is no longer capped by the shared budget).

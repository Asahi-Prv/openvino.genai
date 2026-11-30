# Prefill-budget knob A/B benchmark (genai#4972)

Prototype for `SchedulerConfig::max_num_prefill_tokens` — a separate per-step
prefill budget for the dynamic_split_fuse scheduler. Motivated by the deep-queue
TTFT measurements in openvino.genai#4972 (TTFT grows super-linearly with queued
streams while per-stream TPOT stays flat).

## What the knob changes

`scheduler.hpp` (`_schedule_prompt_phase_dynamic_split_fuse`): the prompt phase
budget is `max_num_prefill_tokens` when > 0, instead of the decode-phase leftover
of `max_num_batched_tokens`. Note the current prototype grants the budget per
prompt per step (several prompts can be scheduled in one step), so total step
tokens can exceed `max_num_batched_tokens` — semantics to settle in review.

## Results (see RESULTS.md)

LFM2.5-1.2B on Arc B570, ~1800-token prompts, 200 new tokens:

| | off (current) | on (knob) |
|---|---|---|
| decode steps @32 streams | 1029 | 183 (5.6x fewer) |
| aggregate throughput @32 | 496 tok/s | **1001 tok/s (2.0x)** |
| TTFT max @32 streams | 9.08 s | 7.23 s (-20%) |
| TTFT avg @8 streams | 1.10 s | 1.80 s (slightly worse — fixed budget coarsens shallow-queue steps) |

The 22.04 / 24.04 build failures in the validation runs were distro
opencl.hpp-vintage issues (see #40461), not compiler issues; 26.04 builds the
full SYCL stack end-to-end.

Run it yourself: `python bench/prefill_ab.py --mode on --streams 32` (needs a
GenAI build with the knob + an OpenVINO GPU runtime).

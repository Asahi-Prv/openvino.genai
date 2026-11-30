# oneAPI 2026.2 prefill-budget knob A/B (LFM2.5-1.2B on B570, genai 2026.4.1.0 + knob,
# max_num_batched_tokens 128, static 1GB KV, prefix caching, ~1800-token prompts)

## TTFT cells (max_new_tokens=1: completion time == TTFT at that queue depth)

| mode | streams | TTFT avg (s) | TTFT min | TTFT max | failures |
|---|---|---|---|---|---|
| off | 8 | 1.098 | 0.232 | 2.072 | 0 |
| off | 16 | 2.304 | 0.238 | 4.621 | 0 |
| off | 32 | 4.666 | 0.255 | 9.078 | 0 |
| on | 8 | 1.796 | 0.444 | 3.316 | 0 |
| on | 16 | 2.553 | 0.492 | 4.642 | 0 |
| on | 32 | 4.51 | 0.544 | 7.232 | 0 |

## Decode cells (max_new_tokens=200)

| mode | streams | steps | wall (s) | agg tok/s | last-step streams | failures |
|---|---|---|---|---|---|---|
| off | 8 | 285 | 3.2 | 493.5 | None | 0 |
| off | 16 | 530 | 5.7 | 566.1 | None | 0 |
| off | 32 | 1029 | 12.9 | 495.7 | None | 0 |
| on | 8 | 194 | 3.0 | 538.5 | None | 0 |
| on | 16 | 190 | 3.8 | 846.1 | None | 0 |
| on | 32 | 183 | 6.4 | 1001.2 | None | 0 |

(total 1017 s)

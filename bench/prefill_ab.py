"""A/B benchmark for the max_num_prefill_tokens scheduler knob (genai#4972).

Drives the ContinuousBatching pipeline directly (the same entry point OVMS
uses) with N concurrent requests, measuring per-request TTFT / TPOT, with
the knob off or on.

  python prefill_ab.py --mode off --streams 8 --prompt-blocks 24
"""
import argparse
import statistics
import sys
import time

import openvino  # noqa: F401  (load the core runtime first)
import openvino_genai as og

MODEL_DIR = r"C:\Users\asahi\ov-ir\models\LFM2.5-1.2B-Instruct-int4-ov-real"

FILLER = (
    "The engineering team reviewed the deployment pipeline and identified several "
    "bottlenecks in the staging environment that required immediate attention before "
    "the next release window. {} "
    "A follow-up meeting was scheduled to align the infrastructure owners on the "
    "migration plan, including rollback procedures and monitoring dashboards. {} "
    "The capacity model suggested that peak traffic could be absorbed with the current "
    "fleet, provided the caching layer was warmed ahead of the promotional campaign. {} "
    "Documentation for the on-call rotation was updated to reflect the new escalation "
    "path, and the runbook gained a section on graceful degradation under partial "
    "outages. {}"
)

SUBJECTS = [
    "A prototype of the telemetry collector was benchmarked against the legacy agent.",
    "The release notes were drafted with input from the support and QA leads.",
    "An internal audit flagged two configuration drifts across the fleet.",
    "A cost model for the storage tier was validated against three months of usage.",
    "The onboarding checklist was shortened after feedback from recent hires.",
    "A security patch was staged for the edge nodes behind a feature flag.",
    "The design review approved the new sharding scheme for the metadata store.",
    "A load test on the payment gateway reproduced the intermittent timeout.",
    "The data retention policy was aligned with the new compliance guidance.",
    "A canary deployment of the search service began in the staging region.",
    "The incident retrospective produced three action items for the platform team.",
    "A capacity reservation was requested for the quarter-end batch window.",
    "The observability stack gained a dashboard for the new event bus.",
    "A rollback of the experimental feature completed without user impact.",
    "The quarterly architecture review consolidated two overlapping proposals.",
    "A drain-and-refill procedure was tested on the burstable worker pool.",
    "The documentation portal was reindexed with the updated search weights.",
    "A hardware refresh schedule was proposed for the aging inference nodes.",
    "The schema migration tool gained a dry-run mode for the operators.",
    "A regional failover exercise validated the replication lag budget.",
    "The caching strategy for the media service was benchmarked under load.",
    "A proposal to consolidate the build agents reached the budget committee.",
    "The throttling thresholds were retuned after the last traffic spike.",
    "A joint exercise with the SRE team rehearsed the database switchover.",
    "The frontend bundle size was reduced by deferring the analytics chunk.",
    "A deadlock in the job scheduler was reproduced with a minimal harness.",
    "The quarterly benchmark showed a regression in the tail latency budget.",
    "A new alerting rule caught the recurring disk pressure incident early.",
    "The vendor evaluation matrix was updated with the migration timeline.",
    "A postmortem template was adopted across the incident response teams.",
    "The backup verification job now reports checksum mismatches to the on-call.",
    "A shadow traffic experiment measured the new ranking model offline.",
]


def make_prompt(i: int, blocks: int = 4) -> str:
    subs = [SUBJECTS[(i * 7 + k) % len(SUBJECTS)] for k in range(blocks * 4)]
    parts = [FILLER.format(*subs[b * 4:(b + 1) * 4]) for b in range(blocks)]
    return " ".join(parts) + f"\n\nSummarize scenario {i} in one sentence."


def gen_config(max_tokens):
    c = og.GenerationConfig()
    c.max_new_tokens = max_tokens
    c.do_sample = False
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["off", "on"], required=True)
    ap.add_argument("--streams", type=int, required=True)
    ap.add_argument("--max-tokens", type=int, default=1)
    ap.add_argument("--prefill-budget", type=int, default=128)
    ap.add_argument("--model", default=MODEL_DIR)
    ap.add_argument("--prompt-blocks", type=int, default=4)
    args = ap.parse_args()

    cfg = og.SchedulerConfig()
    cfg.max_num_batched_tokens = 128
    cfg.cache_size = 1
    cfg.enable_prefix_caching = True
    if args.mode == "on":
        cfg.max_num_prefill_tokens = args.prefill_budget

    print(f"[load] mode={args.mode} streams={args.streams} prefill_budget="
          f"{cfg.max_num_prefill_tokens if args.mode == 'on' else 0}", flush=True)
    pipe = og.ContinuousBatchingPipeline(models_path=args.model,
                                         scheduler_config=cfg, device="GPU")

    # warmup: one request through the full loop
    h = pipe.add_request(999, make_prompt(999, 2), gen_config(16))
    while pipe.has_non_finished_requests():
        pipe.step()
    h.read_all()
    print("[warmup] done", flush=True)

    # submit N requests (FIFO admission order = submission order)
    prompts = [make_prompt(i, args.prompt_blocks) for i in range(args.streams)]
    handles = {}
    t_submit = time.perf_counter()
    for i, prompt in enumerate(prompts):
        handles[i] = pipe.add_request(i, prompt, gen_config(args.max_tokens))

    t_done = {i: None for i in handles}
    steps = 0
    step_us = []       # per-step generate duration (us) from pipeline metrics
    step_sched = []    # requests scheduled in that step
    while pipe.has_non_finished_requests() and steps < 20000:
        pipe.step()
        steps += 1
        now = time.perf_counter()
        try:
            m = pipe.get_metrics()
            step_us.append(m.m_generate_durations)          # last step duration, us
            step_sched.append(m.m_num_scheduled_requests)   # streams scheduled in it
        except Exception:
            pass
        for i, h in handles.items():
            if t_done[i] is None and h.can_read():
                t_done[i] = now   # first possible read == generation finished
    wall = time.perf_counter() - t_submit

    done = [i for i in handles if t_done[i] is not None]
    donetimes = [t_done[i] - t_submit for i in done]

    if args.max_tokens == 1:
        # completion time of a 1-token request == its TTFT at this queue depth
        row = dict(mode=args.mode, streams=args.streams, cell="ttft",
                   ttft_avg=round(statistics.mean(donetimes), 3) if donetimes else None,
                   ttft_max=round(max(donetimes), 3) if donetimes else None,
                   ttft_min=round(min(donetimes), 3) if donetimes else None,
                   failures=args.streams - len(done))
        print("RESULT " + str(row), flush=True)
    else:
        ntok = sum(min(200, 200) for _ in done)  # tokens counted below from steps
        agg = round(sum(1 for _ in done) * args.max_tokens / wall, 1) if done else 0.0
        steps_gt = [s for s in step_sched]
        row = dict(mode=args.mode, streams=args.streams, cell="decode",
                   steps=steps, wall=round(wall, 1),
                   agg_tps=agg,
                   last_step_streams=step_sched[-1] if step_sched else None,
                   failures=args.streams - len(done))
        print("RESULT " + str(row), flush=True)
        # step-time growth profile: first quartile vs last quartile of the run
        if len(step_us) >= 8:
            q = len(step_us) // 4
            first_q = statistics.mean(step_us[:q]) / 1000.0
            last_q = statistics.mean(step_us[-q:]) / 1000.0
            print("STEPPROFILE " + str(dict(mode=args.mode, streams=args.streams,
                                            step_ms_first_q=round(first_q, 2),
                                            step_ms_last_q=round(last_q, 2))), flush=True)


if __name__ == "__main__":
    main()

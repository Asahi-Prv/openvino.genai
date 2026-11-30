import os
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BLD = r"C:\ovcmp\bench\genai_release"
VENV = r"C:\ovcmp\bench\venv_ov2026"
BENCH = r"C:\ovcmp\bench\prefill_ab.py"
OUT = r"C:\ovcmp\gh_drafts\prefill_ab_lfm_results.md"

env = dict(os.environ)
env["PYTHONPATH"] = BLD
env["OPENVINO_TOKENIZERS_PATH_GENAI"] = BLD + r"\openvino_genai\openvino_tokenizers.dll"
env["PATH"] = (VENV + r"\Scripts" + os.pathsep +
               VENV + r"\Lib\site-packages\openvino\libs" + os.pathsep +
               BLD + r"\openvino_genai" + os.pathsep + env["PATH"])
PY = VENV + r"\Scripts\python.exe"

PROMPT_BLOCKS = 24  # ~1800-token prompts -> deep prefill queue vs the 128 budget

cells = []
for mode in ["off", "on"]:
    for streams in [8, 16, 32]:
        cells.append((mode, streams, "ttft", 1))
        cells.append((mode, streams, "decode", 200))

rows = []
profiles = []

t_start = time.time()
for mode, streams, cell, mt in cells:
    print(f"=== cell mode={mode} streams={streams} {cell} @ {time.strftime('%H:%M:%S')} ===", flush=True)
    r = subprocess.run([PY, BENCH, "--mode", mode, "--streams", str(streams),
                        "--max-tokens", str(mt), "--prompt-blocks", str(PROMPT_BLOCKS)],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       env=env, timeout=1800)
    out = r.stdout.decode("utf-8", errors="replace")
    got = False
    for l in out.splitlines():
        if l.startswith("RESULT "):
            rows.append(l[len("RESULT "):])
            print("  ", l[len("RESULT "):], flush=True)
            got = True
        elif l.startswith("STEPPROFILE "):
            profiles.append(l[len("STEPPROFILE "):])
            print("  ", l[len("STEPPROFILE "):], flush=True)
        elif "FAILDETAIL" in l or "Error" in l or "Traceback" in l:
            print("  !!", l[:200], flush=True)
    if not got:
        print("  (no RESULT)", flush=True)
        for l in out.splitlines()[-6:]:
            print("     |", l[:170], flush=True)

with open(OUT, "w", encoding="utf-8") as f:
    f.write("# oneAPI 2026.2 prefill-budget knob A/B (LFM2.5-1.2B on B570, genai 2026.4.1.0 + knob,\n"
            "# max_num_batched_tokens 128, static 1GB KV, prefix caching, ~1800-token prompts)\n\n")
    f.write("## TTFT cells (max_new_tokens=1: completion time == TTFT at that queue depth)\n\n")
    f.write("| mode | streams | TTFT avg (s) | TTFT min | TTFT max | failures |\n|---|---|---|---|---|---|\n")
    for row in rows:
        d = eval(row)  # noqa: S307
        if d.get("cell") == "ttft":
            f.write(f"| {d['mode']} | {d['streams']} | {d['ttft_avg']} | {d['ttft_min']} | "
                    f"{d['ttft_max']} | {d['failures']} |\n")
    f.write("\n## Decode cells (max_new_tokens=200)\n\n")
    f.write("| mode | streams | steps | wall (s) | agg tok/s | last-step streams | failures |\n|---|---|---|---|---|---|---|\n")
    for row in rows:
        d = eval(row)  # noqa: S307
        if d.get("cell") == "decode":
            f.write(f"| {d['mode']} | {d['streams']} | {d['steps']} | {d['wall']} | "
                    f"{d['agg_tps']} | {d['last_step_streams']} | {d['failures']} |\n")
    if profiles:
        f.write("\n## Step-time growth (first vs last quartile of each decode run)\n\n")
        f.write("| mode | streams | step ms (first q) | step ms (last q) |\n|---|---|---|---|\n")
        for pr in profiles:
            d = eval(pr)  # noqa: S307
            f.write(f"| {d['mode']} | {d['streams']} | {d['step_ms_first_q']} | {d['step_ms_last_q']} |\n")
    f.write(f"\n(total {time.time() - t_start:.0f} s)\n")
print("wrote", OUT, flush=True)

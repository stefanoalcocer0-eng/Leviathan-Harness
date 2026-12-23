"""Deterministic scheduling study. No models, private prompts or external services."""
import argparse
from collections import OrderedDict
from itertools import product
import json
from math import ceil
from pathlib import Path
from random import Random
from statistics import fmean

SMALL = ("coder", "scout", "review")
# Each rate is an assumption, not an observed hardware capability.
SPEED = {"scout": 44, "coder": 27, "review": 21, "qwen4": 3}
POLICIES = ("alone", "serial", "parallel", "routed", "cached", "deadline", "qwen4")

def requests(seed, count, repeat):
    random = Random(seed)
    history = []
    for i in range(count):
        if history and random.random() < repeat:
            yield random.choice(history[-16:])
            continue
        kind = random.choice(("edit", "review", "search", "debug", "refactor"))
        tokens = random.randint(36, 140)
        work = {name: (0.15 + tokens / rate) * random.uniform(.75, 1.35)
                for name, rate in SPEED.items()}
        row = (i, kind, work, random.randint(8, 48), random.randint(128, 512))
        history.append(row)
        yield row

def schedule(jobs, contention, cap):
    # Processor sharing. With n active jobs each receives 1/(1+c*(n-1))
    # units of isolated service per second. Recompute on each completion.
    remaining = jobs.copy()
    finished = {}
    t = 0
    while remaining:
        step = min(remaining.values())
        t += step * (1 + contention * (len(remaining) - 1))
        if t > cap:
            return finished, cap
        for k in list(remaining):
            remaining[k] -= step
            if remaining[k] <= 1e-9:
                finished[k] = t
                del remaining[k]
    return finished, t

def evaluate(rows, policy, contention, args):
    cache = OrderedDict()
    delays, overhead, duration = [], [], []
    hits = calls = delivered = covered = 0
    for i, kind, work, plan, answer in rows:
        chosen = {"edit": ("coder",), "review": ("review",), "search": ("scout",),
                  "debug": ("coder", "review"), "refactor": ("coder", "scout")}[kind]
        if policy == "alone": chosen = ()
        if policy in ("serial", "parallel"): chosen = SMALL
        if policy == "qwen4": chosen = ("qwen4",)
        missing = {}
        for role in chosen:
            if (i, role) in cache:
                cache.move_to_end((i, role))
                hits += 1
            else:
                missing[role] = work[role]
        calls += len(missing)
        planning = plan / args.deepseek
        limit = args.cap if policy in ("deadline", "qwen4") else float("inf")
        if policy == "serial":
            done, wait = missing, sum(missing.values())
        else:
            done, wait = schedule(missing, contention, limit)
        if policy in ("cached", "deadline", "qwen4"):
            for role in done:
                cache[i, role] = True
                if len(cache) > 64: cache.popitem(last=False)
        count = len(chosen) - len(missing) + len(done)
        delivered += count
        covered += int(count > 0)
        extra = wait + count * args.note / args.prefill
        delays.append(wait)
        overhead.append(extra)
        duration.append(planning + answer / args.deepseek + extra)
    n = len(rows)
    return dict(policy=policy, contention=contention, mean_total_s=round(fmean(duration), 3),
                mean_wait_s=round(fmean(delays), 3), p95_wait_s=round(sorted(delays)[ceil(.95*n)-1], 3),
                mean_added_s=round(fmean(overhead), 3), helper_runs=calls, notes_delivered=delivered,
                exact_hits=hits, jobs_with_notes=covered, missed=calls+hits-delivered,
                break_even_saved_tokens_per_covered_job=round(sum(overhead)*args.deepseek/covered, 3)
                if covered else None)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key, default in dict(seed=671, jobs=1000, deepseek=1., prefill=12., note=32, cap=20.).items():
        p.add_argument("--"+key, type=type(default), default=default)
    p.add_argument("--output",type=Path,default=Path(__file__).with_name("simulation-results.json"))
    a = p.parse_args()
    if min(a.jobs, a.deepseek, a.prefill, a.cap, a.note) <= 0: p.error("Use positive settings")
    output = dict(simulated=True, assumptions={k:v for k,v in vars(a).items() if k!="output"},
                  helper_tps_assumed=SPEED, results=[])
    for cap,repeat in product(sorted({8.,a.cap,45.}), (0., .3)):
        stream = list(requests(a.seed, a.jobs, repeat))
        for c, policy in product((0., .5, 1., 1.5), POLICIES):
            r = evaluate(stream, policy, c, argparse.Namespace(**{**vars(a),"cap":cap}))
            r["deadline_s"]=cap
            r["repeat_probability"] = repeat
            assert r["helper_runs"]+r["exact_hits"] == r["notes_delivered"]+r["missed"]
            output["results"].append(r)
            if c in (.5,1.5) and repeat and (cap == a.cap or policy in ("deadline","qwen4")):
                print(policy, c, cap, r["mean_wait_s"],r["mean_added_s"],r["jobs_with_notes"],
                      r["helper_runs"],r["break_even_saved_tokens_per_covered_job"])
    a.output.write_text(json.dumps(output,indent=2)+"\n", encoding="utf-8")
if __name__ == "__main__": main()

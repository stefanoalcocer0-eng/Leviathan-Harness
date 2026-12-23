# What parallel helpers could cost

This is a synthetic scheduling experiment. It runs without downloading weights or executing a model. The figures are calculated from assumed service rates. They do not predict the speed, accuracy or memory fit of either PC.

With 30% probability of requesting a recent identical job, moderate contention and a 20 second deadline, routing and caching cut mean helper wait from 10.50 to 2.98 seconds versus asking three helpers sequentially. **DeepSeek alone was still fastest** when it generated the same number of tokens. Adding the selected notes cost 6.70 seconds per job including their prompt processing. At the assumed one DeepSeek token per second, the helpers would need to avoid about seven generated tokens per job on average to pay for themselves. A real reduction in retries could also justify the added time. No such benefit was assumed.

| Policy | Helper runs per 1,000 jobs | Jobs receiving notes | Mean helper wait, s | Mean total added time, s |
|---|---:|---:|---:|---:|
| DeepSeek alone | 0 | 0 | 0 | 0 |
| Three small models in series | 3,000 | 1,000 | 10.495 | 18.495 |
| Same three in parallel | 3,000 | 1,000 | 7.589 | 15.589 |
| Route to one or two roles | 1,395 | 1,000 | 4.353 | 8.073 |
| Route and reuse identical results | 948 | 1,000 | 2.978 | 6.698 |
| Same with 20 second deadline | 948 | 1,000 | 2.978 | 6.698 |
| Qwen4 alone as helper with cache and deadline | 931 | 223 | 17.926 | 18.520 |

The table compares different amounts of work. Only the two three-model policies request the same three notes on every job. A delivered note is any completed reply and may be useless. The Qwen4 assumption of three tokens per second is hypothetical. With its deadline extended to 45 seconds, it covered 852 jobs, at a mean added cost of 25.17 seconds. This supports giving slow helpers a separate time budget if coverage matters. Under severe contention, sending all three requests concurrently increased wait from 10.50 to 13.40 seconds. With the same severe contention, an eight-second cutoff reduced coverage of the routed cache policy to 844 jobs. In the stream with no repeats, the exact cache produced zero hits as intended.

## Reproduce or change assumptions

Run `python simulation.py` from the extracted directory. It rewrites simulation-results.json with 168 policy and workload combinations. A custom example is `python simulation.py --jobs 2000 --seed 12 --deepseek 0.4 --prefill 5 --note 64 --cap 30 --output custom.json`. Edit SPEED in the script to substitute actual isolated helper rates. Inspect the JSON for p95 wait, coverage, break-even costs and total simulated duration.

- One request at a time on PC1 starts with a DeepSeek plan of 8–48 tokens and ends with 128–512 generated tokens. The common plan includes delegation. Helpers start after planning. The same main generation length is charged everywhere. PC1 processes each returned 32-token note at an assumed 12 tokens/s. Changes in CPU load, answer quality, unscheduled requests, warm-up, queue carryover and extra prompt formatting are excluded.
- PC2 has warm workers with sufficient memory. Each role incurs 0.15 seconds plus a 36–140 token generation, multiplied by uniform jitter from 0.75 to 1.35. Assumed solo rates in tokens/s are 44 for scout, 27 for coder, 21 for review and 3 for Qwen4. No model tokenizer is loaded. Slow clocks, weight paging and network effects require real measurements.
- All policies in each stream see identical jobs and service times. Requests are uniformly drawn from edit, search, review, debug and refactor. The last two request two roles. The replay stream draws old jobs from the latest 16 unique jobs. Cache entries represent an exact request and role identity with a 64-entry LRU limit. No semantic approximation is modeled. A timed out job does not cache incomplete notes. Cancellation costs are assumed zero.
- For n active jobs, each receives a fraction 1 / (1 + contention × (n − 1)) of its isolated rate until the next completion. Zero means independent devices, 0.5 means moderate overlap, one means fixed total throughput and 1.5 means additional contention. Simulation time advances to each completion or timeout. The experiment covers both zero and 30% repetition, four contention values and 8, 20 and 45 second deadline scenarios. Uncapped policies ignore the scenario deadline.
- The break-even estimate divides the added time across jobs receiving notes, then multiplies by the assumed main decode rate. It charges unsuccessful waits too. It has no value when all helpers time out.

The study models possible scheduling policies independently of the app. Actual router choices, deadlines, caching and role limits can differ. Validate wall time and passing solutions on the same held-out coding tasks before ranking configurations.

## Adapting to contention

Run python simulate-contention.py for an additional experiment with the actual selection code. Each pair has two 64-token completions and one isolated observation per role before each pair. Seed 671 generates per-token service costs from 32–40 and 43–49 milliseconds. Concurrent execution multiplies these by 1.15, 2.65 and 1.15 across three 40-job phases. Four recent samples per role are required. If predicted concurrent time exceeds the serial estimate by 15%, the dispatcher uses serial calls and probes again after three serial pairs.

| Phase | Always parallel (s) | Always serial (s) | Adaptive (s) |
|---|---:|---:|---:|
| Initial | 3.373 | 5.247 | 3.373 |
| Busy | 7.738 | 5.206 | 5.974 |
| Recovered | 3.412 | 5.252 | 3.642 |
| All 120 | 4.841 | 5.235 | 4.330 |

A longer 12-sample history with seven serial pairs before retry averaged 4.764 seconds. The shorter window improved recovery on this specific synthetic trace. We chose it using this same workload, so it needs independent validation. The estimates exclude network delay and prefill. Use python schedule_policy.py to see local decisions based on recent advisor timings. Without sufficient samples from both workloads, the default is parallel. Missing decode timing or repeated cache hits can prevent learning.

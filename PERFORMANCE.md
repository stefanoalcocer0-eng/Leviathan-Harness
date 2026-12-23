# 671B feasibility and measurement record

## Evidence

The preparation environment exposed three virtual AMD EPYC CPUs with a two-core quota, 8 GiB memory limit, about 7.5 GiB initially free disk and no visible NVIDIA GPU. It cannot hold the four files.

Before testing was stopped a standalone CPU llama-server logged a successful Qwen2.5-Coder 0.5B Q4_K_M load. That is the largest observed load. A 3B file was checked against the recorded hash. No coherent generation, coding success, quality winner, speed winner, best balance or winning optimization was established. Neither the assembled app nor the source extensions were run. There is no Windows, CUDA or 671B performance result.

The largest prepared candidate is DeepSeek-R1-0528 671B UD-IQ1_S. A smaller Qwen3-Coder 30B-A3B is a more plausible fit for interactive coding. Neither was evaluated here.

## Calculations

Hub GGUF metadata reports 671,026,419,200 scalar parameters. The model family reports around 37B active per token. Files total 185.487 decimal GB or about 2.21 file bits per parameter including overhead. IQ1_S alone does not describe average precision. No pruning or distillation is performed here. Residency varies with placement and OS paging. Never count CPU and GPU copies twice.

For 58 routed layers with 256 experts per layer and 8 selected, the selected fraction of equally sized routed weights per layer is 1/32. Each routed MLP has three 7168 × 2048 matrices. Around 654B routed parameters exist and about 20.4B are selected per token. Other weights include shared experts, attention, embeddings and output. The entire input embedding table need not be fetched each token.

Let R be the sum of routed tensor spans from GGUF headers and H the fraction of selected routed bytes served from memory. With all shared data hot, routed SSD payload per decoded token is approximately R × (1 − H) / 32. Add shared misses, filesystem alignment, wasted reads and extra passes. Prompt batches can amortize reads. The planner measures spans including padding, not residency.

Illustration only with R = 170 GB, 3 GB/s effective reads and no shared misses.

| Byte hit rate | SSD GB/token | I/O-only ceiling tok/s | Min I/O time per 1,000 tokens |
|---|---:|---:|---:|
| 0% | 5.313 | 0.56 | 29.5 min |
| 25% | 3.984 | 0.75 | 22.1 min |
| 50% | 2.656 | 1.13 | 14.8 min |
| 75% | 1.328 | 2.26 | 7.4 min |

These optimistic scenarios omit compute, routing dependencies, thermal throttling, PCIe, prompt processing and reasoning. Even 1 tok/s would require roughly 44% byte hits here. A few GiB of cache may never reach that. Peak sequential SSD speed is a poor substitute for this access pattern.

## Measurement on the target PC

Compare reference, mapped, stream and custom with the same short task, project, power and sampling settings. Start a fresh process then repeat warm. Process restart may leave OS caches warm. Save engine.log and placement.json per profile. Repeat promising runs three times. Check answer correctness before speed. Compare trace-disabled timings on separate prompts.

The console appends numeric timing and I/O deltas to state/deepseek-runs.jsonl. First token can include reasoning. Sampling during streamed events may miss peaks. GPU usage includes other apps. Process I/O counters do not reliably measure physical traffic, especially with mapping. Use OS disk counters too. Report-671B summarizes medians. It cannot score intelligence.

For smaller models only, Benchmark runs three task types and start.cmd full runs nine, twice per configuration. Docker with python:3.12-alpine is required. SQLite progress is in state/runs.db. Scores separate first-pass and after-repair outcomes. The repair gets a failure signal. Acceptance scripts are excluded from prompts but inspectable in the disposable grader. This does not resist adversarial submissions. Review for hardcoding and skipped requirements. Checks are partial. Scores are not equivalent to external benchmarks. Context is configured capacity, not verified long-context accuracy.

The 671B profile avoids automatic large sweeps. The planner, cache and trace tools are hypotheses until measured.

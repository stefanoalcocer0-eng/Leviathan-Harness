# Can the full 671B reach 5 tokens/s?

No result yet. The target is sustained single-user generation of new tokens, counting reasoning tokens, with all routed experts. Prompt throughput, multiple users combined and cached answers do not qualify. This build has not been compiled or tested here.

## First measurement

Follow README.md for Download-671B. Quit other Forge instances. Run **Five-671B.cmd** or **sh Five-671B.sh**. It requests one deterministic 128-token topological-sort completion, disables drafting, ignores EOS for timing, and unloads before analysis. Allow up to an hour for the request plus loading. Ctrl+C interrupts. It never runs generated code. This is a timing sample only. Repeated runs and longer natural completions are necessary to establish sustained speed and quality.

Look in state/five-*.json for backend decode speed, whole request speed including prompt work, separate load time and sampled activity. Disk counters include other processes and prompt reads. The captured trace forces host cache lookup, which can reduce speed. Get a clean stock timing with `start.cmd serve deepseek --target control`. Replace start.cmd with sh start.sh on Linux. Compare like-for-like runs and retain the logs.

## Where a breakthrough would have to come from

At five tokens/s the total budget is 200 ms/token. For example, if routed weights occupy 170 decimal GB, selecting 8 of 256 in every routed layer demands 5.3125 GB/token before reuse. This example excludes shared weights. The local placement report estimates the actual routed volume from GGUF headers.

| Sustained effective SSD GB/s | Maximum GB/token | Minimum routed bytes reused in this example |
|---|---|---|
| 3 | 0.6 | 88.7% |
| 5 | 1.0 | 81.2% |
| 7 | 1.4 | 73.6% |

Prefetch can overlap work but cannot overcome that byte budget. Advertised sequential bandwidth can be far higher than the achieved rate for layer-dependent reads.

Five-671B analyzes a hypothetical 7 GB/s drive. Recalculate without inference with `start.cmd --ceiling 3.5` or `start.cmd trace state/routing-EXAMPLE.mct --ceiling 3.5`. The adjacent .ceiling.json gives the minimum SSD rate needed at each cache size. The analyzer requires 32 complete contiguous steps, eight distinct experts per layer and full single-GPU MCT1 coverage of layers 3 through 60. It takes the longest complete run up to 2048 steps. A trailing partial record is ignored. A single-token prompt remainder can be included. Traces contain expert selections and should be treated as private.

Each saved byte occupies cache between consecutive requests. The simulation lets first uses start in a perfectly chosen warm cache. On overflow it drops bytes with the latest next demand, maximizing the count of saved equal-value byte intervals. It pools RAM and VRAM, permits arbitrary byte splitting and charges nothing for compute, shared weights, PCIe, scratch, alignment or latency. Even 28 GiB is included as an intentionally unrealistic upper extreme. Only count memory actually available for routed weights when interpreting rows.

An excluded row rules out 5 for that workload, grouped schedule, representation, cache budget and assumed bandwidth. Passing that condition alone proves no achievable speed. Widths 2 through 16 assume perfect drafts with all tokens accepted, merging the selected experts per layer. These are hypothetical scenarios. They show whether investing in better draft prediction could plausibly save enough reads. Real verification uses extra memory, may reject drafts, and can change the route sequence.

## Experimental cache policy

Run Build-671B per README.md for a fresh v7 source build. Compare these commands on the same machine with other programs closed.

    start.cmd experimental deepseek --target control
    start.cmd experimental deepseek --target renewal

Alternate order and repeat three times. Check state/engine.log for “Forge renewal enabled” before crediting the policy. Compare median decode and whole request times, disk bytes and actual allocated cache sizes. A different allocation or CUDA retry can confound comparisons. The control allows native in-graph lookup, so this compares the net effect including host overhead. No winner is installed automatically.

The new host replacement policy combines a four-token activity estimate with the native 128-token decayed frequency. It looks ahead to the layer's next turn and scans up to four eligible slots per frequency class. Selected experts stay protected. Prefill and initial fill keep the original victim policy. Host synchronization and scoring could cost more than the saved reads. For experimental chat only, set deepseek.renewal to true in config.json and launch the v7 experimental server. Keep the default false for rollback.

## Research checks

- [Pinned llama.cpp cache](https://github.com/ggml-org/llama.cpp/blob/123d31f7860916dead7eb13753be014a36ee9e43/src/llama-moe-cache.cpp) supplies the trace and baseline frequency policy.
- [Pulsar](https://github.com/giannisanni/pulsar) reports 2.7–2.8 tokens/s for a different 744B MoE on a larger dual-GPU setup. This is a project report and cannot predict this PC.
- [APRO-MoE](https://arxiv.org/abs/2612.16084) reports relative gains on different Qwen models. Its kernels do not establish a speedup for this GGUF.
- [MoE-Spec](https://arxiv.org/abs/2602.16052) and [Edge0](https://arxiv.org/abs/2609.18063) explore alternatives involving expert selection changes. This experiment preserves the original routed set. No novelty or measured speedup is claimed.

# Forge v6 • 671B speed options

The 671B build is experimental. No weights are included, and neither speed nor successful loading has been measured on your hardware. No firmware, driver, voltage, power or clock modifications are involved.

## Quick start

Use Download-671B once if the four model shards are absent. When upgrading, set FORGE_MODELS to the existing directory containing the four GGUF files as shown in V3.md. Use the following launchers from the new extracted folder.

| Action | Windows | Linux |
|---|---|---|
| Start a speed-oriented NVIDIA session | Fast-671B.cmd | sh Fast-671B.sh |
| Compare the stock runtime on this PC, optional | Compare-671B.cmd | sh Compare-671B.sh |
| Return to normal NVIDIA behavior | NVIDIA-671B.cmd | sh NVIDIA-671B.sh |

After launching the session select deepseek and Load model. The Fast launcher reduces prompt boilerplate, limits prior chat text to 220 characters at most and asks for concise answers. For short autonomous requests in small projects it combines planning with implementation. Larger or apparently complex tasks retain a separate planning pass. Sandbox checks, repair and review remain in the workflow. Shorter history can lose important details. Use normal NVIDIA mode for nuanced follow-ups or when a separate plan is important. The Fast launcher is separate from the generic model-ranking menu.

## Optional local comparison

First confirm a normal 671B session can load and reply. Close it before starting the comparison. The comparison is explicit, never automatic. Expect potentially hours of work, many SSD reads and substantial memory pressure. Ctrl+C stops it. A run uses the packaged NVIDIA backend with tracing disabled. It loads the model up to four times and requests three fixed 32-token completions per configuration. Output is discarded and never executed. A single request has a one-hour socket timeout. If the PC becomes unresponsive, stop the run. Do not run other GPU workloads concurrently.

Candidates are the current baseline, microbatch 16 without drafting, microbatch 8 with two n-gram draft tokens and microbatch 4 without drafting. Results go to state/speed-671b.json. Successful configurations resume after interruption. To repeat everything, close Forge and rename the results file. The device, driver, settings, revision, model location and prompts form the matching key. The Fast launcher uses a matching completed selection only. It recomputes memory placement at load time. A failed or different setup uses the usual placement policy. The comparison rejects CPU fallback, allocation retries and unexpectedly reused prompt tokens.

Selection requires at least a 5% reduction in total request time, wins on two of three prompts, and at least 95% of baseline median decode throughput. These are heuristics. The comparison excludes model load time from ranking, includes prompt evaluation and uses different prompts within a load. It does not measure correctness. SSD cache warming, sampling choices, memory pressure, backend support for timing fields and variation across real tasks can change the result. Greedy raw completions differ from the reasoning chat workload. A winning configuration is a candidate for real work, not proof of optimality. No configuration is applied to ordinary launches.

## Optional native cache

Rebuild with Build-671B in the v6 folder to try the new packed cache. See experimental/README.md for prerequisites. Use start.cmd experimental deepseek --nvidia or sh start.sh experimental deepseek --nvidia. This is separate from the stock Fast and Compare launchers. The prior v5 installation remains the reference for the older custom cache.

A direct-read piece can be up to 2 MiB. V6 divides an 8 MiB set into 32 frames of 256 KiB and allocates only as many frames as the piece needs. A 300 KiB tail uses 512 KiB of logical capacity instead of one 2 MiB slot. This is a capacity calculation. Actual RAM residency depends on OS page allocation. The full set pool is allocated lazily. Lookup still requires an exact source address and length match, with second-touch admission. Eviction considers age, prior hits and wasted space. The staging layout, router, required experts and upload completion events remain unchanged.

Extra frame lookups, copies and eviction work could outweigh savings for large uniform pieces. Inspect the Forge packed RAM log line at graceful shutdown for hit counts, read attempts, evictions, avoided payload and final occupied frame bytes. Saved bytes represent payload hits, not measured physical SSD traffic. There is no extra tier when ram_cache_mib is zero or the memory planner finds insufficient RAM.

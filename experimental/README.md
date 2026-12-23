**v8 overrides the earlier checkout and launch details.** See [current instructions](../V8.md).

**v6 update.** The current custom build uses the [packed RAM cache](../SPEED.md#optional-native-cache) in a separate state/llama-671-v6 checkout. The fixed 2 MiB slot and four-way descriptions below document the earlier implementation. The build prerequisites remain the same.

# 671B experimental runtime

The stock build is the reference. These source changes are uncompiled. They are optional and preserve the same checkpoint and router. They require Git, CMake, CUDA Toolkit with a supported C++ compiler, and on Windows a Visual Studio x64 developer shell. Target SM 89 is for the 4070. Set FORGE_SM to your card's compute capability without the dot for another NVIDIA card. Allow extra disk and build time.

Run Build-671B.cmd on Windows or sh Build-671B.sh on Linux. This fetches ggml-org/llama.cpp commit 123d31f7860916dead7eb13753be014a36ee9e43 into state/llama-671-v3 and applies guarded edits. The script halts on a mismatched source. Use start.cmd experimental deepseek or sh start.sh experimental deepseek after the build. Use Launch-671B to go back to stock. The state directory holds the downloaded MIT source including its license. Do not modify the GGUFs or the mapped files while loaded.

## Why three changes

1. In the model loader, suppress eager global mapping prefetch only when FORGE_COLD_MAP exists. The default Linux MAP_POPULATE and Windows PrefetchVirtualMemory paths can touch an enormous working set before there is a single routing decision. Dense tensor transfers, vocabulary setup and backend allocations still cost time. Mapping remains read-only.
2. Direct SSD transfers into pinned GPU staging slots can bypass the OS page cache entirely. The optional RAM tier caches exactly the subranges requested by that path. A 64-tag history per four-way set rejects first-touch reads. A repeat can allocate a 2 MiB slot. Subsequent hits copy only the payload into the backend's original staging buffer. Cache identity is the exact mapped source address and length, scoped to the reader. The tag hash only governs admission. The code does not return data on a hash match alone. Locks are per set and never held over SSD I/O. Upload order and device events stay with upstream.

3. A small quantization group can receive less than eight slots with proportional allocation. If that happens and the device budget covers the sum of the group minimums, reserve the exact padded minimum per group and split only the remainder in proportion to host bytes. The change targets single-token decode. Larger prompt batches may bypass the cache. It can reduce hits for popular groups.

The RAM tier is bounded by the smaller of the planner allowance, 4 GiB, and a quarter of available memory at initialization. A low hit rate, partial slots, copy cost, duplicate GPU residency, or changing transfer boundaries could make it slower. Set ram_cache_mib to 0 to isolate the mapping change. Backend direct-I/O counters include supplied payload even on RAM hits. The new destructor logs avoided payload separately on graceful shutdown. A forced stop can lose final stats. Compare OS physical disk counters as well.

## Trace workflow

Enable deepseek.trace in config.json **before loading** and use the stream profile. Trace collection can perturb timing. Each load writes a separate MCT1 file in state. Close the server gracefully where possible. Use start.cmd trace or sh start.sh trace to analyze the latest, or append a path. A partial final record is ignored. A truncated header requires a longer recording. Keep traces private since routing can reflect input.

The analyzer reports observed layers, layer-local frequencies, and next-step prediction precision using only prior transitions. It estimates upper-bound wasted payload if two predicted experts were always fetched. No speculative reads are issued. Compare coding, debugging and non-code traces separately, keeping the same sampling and prompt lengths. The simulated cache is shared LRU plus second-touch admission, whereas upstream uses grouped frequency-decayed LRU and the patch caches pieces. Replay ranks hypotheses only. It cannot establish full-model bandwidth or accuracy.

allocate.py takes a JSON path and solves a discrete multiple-choice budget problem with dominance pruning and MiB rounding. Supply per-component measurements from calibration, with router and sensitive tensors restricted to acceptable options. Evaluate the selected joint assignment on separate coding tasks. Additive losses ignore interactions. This is a planning tool, not a checkpoint converter.

## Trace-guided allocation

Optional v2 extension. Do not enable this until the default configuration works. The aim is to give extra GPU slots to groups where recent coding requests show repeated expert use. No inference or download is performed by the calibration command.

1. Extract v2 separately. If upgrading, reuse the absolute FORGE_MODELS path. Build the custom server with Build-671B. The v3 checkout is separate from earlier versions. Set deepseek.trace to true and routing_plan to false. Choose a positive cache_mib within the allowance shown by the original placement report. Keep this value fixed across both runs. Verify the actual size in state/placement.json.
2. Use start.cmd experimental deepseek on Windows or sh start.sh experimental deepseek on Linux. Capture a representative coding task, then Stop & unload. Keep the new state/routing-*.mct file. Repeat with a different representative task, using the same settings. Stop before analysis. The analyzer needs at least 64 single-token lookups per routed layer in each trace. Use independent sessions. Traces can reveal aspects of prompt content and should stay private.
3. Use the following command, substituting the two actual filenames and your cache size in MiB. 2048 is an example, not a recommendation.

        start.cmd --calibrate state/first.mct state/second.mct 2048

4. Inspect state/routing-plan.json. A single group requires no adjustment. Incomplete coverage or incompatible layouts are rejected. A plan is eligible only if both simulations estimate at least 2% fewer missed payload bytes than the existing allocation. This threshold is a heuristic. No changes are applied automatically.
5. For an eligible plan set deepseek.trace to false, routing_plan to true, and launch the latest experimental build at the same fixed cache size. Verify the Forge trace plan lines in state/engine.log. A mismatch falls back to the default allocation. A requested plan in the numeric report is not proof it was applied. Set routing_plan to false to revert. Use Launch-671B for the unpatched reference.

### How to interpret the result

For up to 2,048 single-token records per routed layer, the analyzer computes reuse distances separately for each GPU cache group. A Fenwick tree counts unique intervening experts. A multiple-choice knapsack allocates the available bytes in 8 MiB steps and reserves at least eight slots plus backend padding for each group. Unused capacity is shared by weight size. The native patch checks group order, first layer, count, host bytes, padded minimums and total device budget before applying the proposal.

This proxy assumes ordinary LRU, serialized expert visits and cold starts. Upstream uses decayed frequency and protects simultaneous selections. Prompt batches, alignment of disk reads, PCIe, the RAM tier and arithmetic time are excluded. Two traces can overfit. The second trace is used for selection. Reserve a third independent workload for timing. No performance result has been measured here.


See [v3 changes](../V3.md) for optional ready-first SSD transfers. The ordering description above applies to the default configuration.

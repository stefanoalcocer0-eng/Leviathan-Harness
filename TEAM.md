# Leviathan v8 · Local assistants

Use the small helpers on the 3060 PC first. Keep the 4070 PC for the 671B checkpoint. All inference stays on your computers. The software, model loading, two-PC paths and throughput are experimental. The simulations are CPU-only scheduling models and mock calls.

## Install on Windows

1. Use 64-bit Python 3.12 or 3.13 and a current NVIDIA driver on both computers. Extract a copy of Leviathan on each. Run Install.cmd on each computer. Choose option 1 on the main PC and 2 or 3 on the second PC. The numbered steps below give the equivalent direct launchers. All weights are fetched during installation. If FORGE_MODELS is set it overrides this folder.
2. On the main PC run Download-671B.cmd for the four DeepSeek shards. Allow at least 205 GB free on a local NVMe drive. To reuse a verified v7 installation set FORGE_MODELS to the old absolute state/models directory for both download and launch. Do not overwrite v7.
3. On the second PC run Download-Small.cmd to verify or fetch the small models and install the runtime. Download-Team.cmd also gets Qwen4. Allow about 10 GB free for small setup or 38 GB with Qwen4. Download-All.cmd is an alternative for a single disk with at least 230 GB free, including DeepSeek and all helpers. Downloading everything on one machine does not ensure enough RAM to run everything together.
4. Run Team-Key.cmd once. Keep the generated key private. On the 3060 PC run Agents-Small.cmd and enter the key at the hidden prompt. Keep the window open until it says helpers are ready. To try the larger advisor instead, close the pool and start Agents-Qwen4.cmd with the same key. It uses lazy loading for the embedding table and attempts to add the scout when memory allows. This may still exceed memory limits. Use the small pool if the large one fails.
5. For two PCs, the worker needs a working OpenSSH server on the trusted local network. On the main PC run Team-Link.cmd, enter your worker SSH login, check its host fingerprint and leave the tunnel running. When using a single PC skip the link. The tunnel forwards only localhost ports 17901–17904. There is no need to expose model server ports on the LAN.
6. On the main PC run Team-671B.cmd and enter the same key. Select deepseek in the console, load it and select Autonomous mode on a sanitized project. Follow README for Docker setup. During planning DeepSeek sees the available roles. It can issue up to two lines such as `CALL review Which edge case could break this change?` and `CALL coder Suggest a minimal fix`. Calls are optional. Check the activity log to see which helpers actually replied. Plain chat does not dispatch helpers.
7. On Linux use sh followed by the same script names ending in .sh. The variable LEVIATHAN_AGENT_KEY may supply the secret instead of typing it in each window. Stop services with Ctrl+C. If the helper host chooses a CPU backend for one role, its first launch may fetch the CPU runtime. Keep the runtime, models and environment for offline reuse.

Each selected helper receives a small task and source excerpt, limited to 360 and 900 characters respectively, and a question up to 320 characters. Its endpoint and role are fixed by the application. Replies are untrusted advice, cannot directly run commands and go through DeepSeek for synthesis. Helper calls have a 20 second group deadline or 45 seconds when Qwen4 is selected. Late workers can remain busy until network timeouts. A 64-entry memory cache keys on the exact request, role and pinned model revision. A fresh server process clears it. state/advisor-timing.jsonl contains role names, counts, concurrency decisions and timing. This is separate from normal project history and runtime logs.

## Model sources

All helper files are Apache 2.0 according to the pinned repositories. See APACHE-2.0.txt, QWEN-CODER-LICENSE.txt and helpers.json for exact revisions, file sizes and hashes. The installers fetch the original GGUF files from their respective repositories.

| Role | Source | Storage | Purpose |
|---|---|---:|---|
| coder | [Qwen2.5-Coder 1.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF) | 1.117 GB | Implementation ideas |
| scout | [Qwen3.5 0.8B](https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF) | 0.533 GB | Dependency lookup |
| review | [SmolLM2 1.7B Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF) | 1.056 GB | Test ideas and review |
| qwen4 | [Qwen4 35B A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) with [Unsloth UD-IQ2_M](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) | 26.613 GB | Design review on a separate large profile |

A3B describes the approximate active count. The full model files must be stored. Aggressive quantization can affect results. Helpers are independent advisors and do not increase the parameter count of DeepSeek. They need no shared tokenizer. Speculative draft mode in V8.md has a different compatibility requirement.

## Research and validation

[RouteLLM](https://arxiv.org/abs/2406.18665) motivates selective use of costly models. Here DeepSeek chooses the roles directly. [SGLang](https://arxiv.org/abs/2312.07104) motivates prefix reuse and parallel execution. The client uses a stable role prefix and exact reply caching. [PagedAttention](https://arxiv.org/abs/2309.06180) describes KV memory fragmentation and sharing in batched workloads. This app uses separate llama.cpp processes with one slot each and budgets context per process. It does not implement PagedAttention. [Unsloth's Qwen4 guide](https://unsloth.ai/docs/models/qwen4) informs the optional embedding placement.

See SIMULATION.md for the 168 synthetic experiments. Run python simulation.py to regenerate the tables. Run python simulate-team.py in the installed virtual environment for a second simulation using the actual dispatcher, a synchronization barrier and simulated replies. No inference is required. Compare the same coding tasks with and without Team mode on the target computers. Count completed fixes and full elapsed time including retries. A faster helper response alone cannot establish better software or higher DeepSeek throughput.

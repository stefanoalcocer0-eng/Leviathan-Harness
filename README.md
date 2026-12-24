# Leviathan Harness

A local coding assistant that makes several small AI models work as a team, with an optional 671B model as a last helper. It is plain Python around [llama.cpp](https://github.com/ggml-org/llama.cpp) and is designed to start at 4 GB of RAM and use more when it is there.

![The opening screen: a sea monster made of thousands of small fish](ui/console.jpg)

**Status: experimental.** The code and its checks are tested, but none of the models Leviathan downloads has been run with this version yet. Speed and success rates in the documents are estimates unless marked as measured.

**[Council mode](V9.md)** is the main feature:
- Small models take turns, one loaded at a time. Your project's tests, run in a Docker sandbox, decide whether an edit passes.
- When your tests look too weak to trust, a second model answers too, and Council asks you which result is right if they disagree.
- It suggests tests for bugs yours would miss. You tick the ones to keep.
- Edits are only staged. Nothing is saved until you apply it.

**[Two Qwen 27B models come with it](QWEN27.md)** on PCs with a 12 GB NVIDIA card such as the RTX 4070 Ti. The first start downloads both, 17.6 GB in total, and checks them. They use agent tools in Build mode and built-in drafting for speed. Third parties removed their refusals, so read that page first. Set `"qwen27": false` in config.json to skip them.

**Use the AI you already have.** Open **Choose your AI** in the console. Leviathan looks for these on your computer, and needs no API key:
- **Claude** through [Claude Code](https://code.claude.com/docs/en/setup), or **ChatGPT** through [Codex](https://developers.openai.com/codex/cli). You sign in inside their own app. Leviathan starts that unmodified app, sends your request and reads the reply. It never sees your password, key or token.
- **Ollama** and **LM Studio** models that run on your computer.

An account is used only after you press Allow. From then on, your requests and the project text they need go to that company and count toward your plan and its terms. A connected account can also join Council, after your local models. If you share or sell a product built on this, check each company's terms first: Anthropic does not let other products offer Claude sign-in themselves.

See [progress and measurements](PROGRESS.md) and [how to repeat them](evals/README.md). No model weights are included.

# Leviathan v9 · DeepSeek-R1-0528 671B

Run **Install.cmd** or **sh Install.sh** to choose your PC’s role. For the two-PC assistant see [Team setup](TEAM.md). Start with option 1 on the RTX 4070 PC and option 2 on the RTX 3060 PC. Option 3 adds Qwen4. [Experiments](V8.md) covers native tuning and split inference. [Simulation results](SIMULATION.md) describe the synthetic comparisons. Model inference, compilation and GPU performance have not been tested here.

**Experimental, untested build.** The archive contains source, download manifests and launchers. It contains no weights. The target is the full-size DeepSeek-R1-0528 architecture quantized by Unsloth as UD-IQ1_S. Quantization changes numerical quality. This is a severe out-of-core workload on a 16 GiB PC. It may fail to load, stall the machine or generate too slowly to use. No 671B inference result is available.

See [v4 changes and optimization ideas](V4.md) and [v3 changes and upgrade instructions](V3.md) to reuse existing model files and compare placement options.

For v5 see [NVIDIA launch and memory recovery](NVIDIA.md). This optional launcher can replace Launch-671B after download.

For v6, see [671B speed options](SPEED.md). Fast-671B starts a session. Compare-671B is a separate, optional, potentially long timing run.

For v7 see [the 5 tokens/s experiment](FIVE.md). Five-671B is an optional benchmark. No speed gain has been measured.

## Start here

1. Install **64-bit Python 3.12 or 3.13** with pip and venv, and update your NVIDIA driver. Windows 10/11 x64 or modern Ubuntu x64 with AVX2 is the intended host. On Ubuntu, install python3-venv if needed. Use a current driver supporting CUDA 12.4 on Windows or 12.8 on Linux. The standard installer fetches the CUDA runtime, so no compiler is needed.
2. Extract the ZIP onto a **local NVMe SSD** with **at least 205 GB free**, preferably more. Keep the folder outside OneDrive, network shares and synced folders. The exact weights occupy 185,486,672,288 bytes (172.75 GiB). The downloader reserves another 12 GiB. FAT32 cannot hold these files. To put the weights elsewhere set FORGE_MODELS to an absolute directory before both download and launch.
3. Double-click **Download-671B.cmd**. On Linux run **sh Download-671B.sh**. This makes a project venv, fetches four pinned shards one at a time, verifies SHA-256 and installs the selected llama.cpp runtime. Rerun after interruption. New downloads hash bytes as they arrive. Completed shards are read back on rerun. Partial files resume if HTTP Range is supported. A server that ignores Range leaves the partial file intact. At a sustained 100 Mbps, transfer alone takes about 4 hours 7 minutes. Review the MIT [model license](https://huggingface.co/deepseek-ai/DeepSeek-R1-0528/blob/main/LICENSE) and [quantization source](https://huggingface.co/unsloth/DeepSeek-R1-0528-GGUF/tree/72f5d5bd7f0821bc0be039b094cc1501bdbf232a/UD-IQ1_S).
4. Close memory-intensive programs. Double-click **Launch-671B.cmd** or run **sh Launch-671B.sh**. Keep the terminal open. Visit [the local console](http://127.0.0.1:17841) if it does not open. Open **Choose your AI**, confirm **DeepSeek 671B** is selected, click **Load now**, and wait for Ready. No inference starts during download. For a first request use a short question. In Ask mode the stop button ends the reply and keeps the model loaded. **Stop and free memory** unloads it. Ctrl+C ends the console.
5. After a chat, open **Report-671B.cmd** or run **sh Report-671B.sh**. No prompt text is included in that report. Compare runs on the same tasks with the same context and power settings.

The project works without cloud inference. Accounts are off until you connect one. Keep the same runtime, model path, virtual environment and Docker image for offline use. Switching CPU/GPU or installing an additional model may need internet. Use only one instance at a time. The automatic standalone option and plain start scripts can choose and fetch a **smaller** model. Use the named 671B launchers for this project.

## Controls

Run these from the extracted folder. Linux users can replace start.cmd with sh start.sh.

| Command | Effect |
|---|---|
| start.cmd info | Detect RAM, CPU threads, first NVIDIA device, current memory and disk |
| start.cmd plan | Read shard metadata and write the estimated allocation to state/placement.json, without loading inference |
| start.cmd serve deepseek --profile stream | Default GPU cache with direct I/O requested |
| start.cmd serve deepseek --profile mapped | Keep GPU cache, let OS paging handle misses |
| start.cmd serve deepseek --profile reference | Conventional split with CPU experts, no GPU expert cache |
| start.cmd serve deepseek --profile cpu | CPU-only mapping, likely extremely slow |
| start.cmd trace | Analyze latest opt-in routing trace |
| start.cmd report | Summarize your local 671B sessions |
| start.cmd import "C:\dev\example" | Copy supported project text into a new managed project |
| start.cmd docker | Pull the default Python Linux image for sandbox checks |
| start.cmd download qwen27 | Fetch the two Qwen 27B models, 17.6 GB |
| start.cmd list | Display smaller alternatives and licenses |
| start.cmd install moe30-q3_k_m | Optional Qwen3-Coder 30B-A3B, 14.71 GB |
| start.cmd serve moe30-q3_k_m | Use the alternative explicitly |

**Optional custom build** is described in [experimental/README.md](experimental/README.md). Use stock first. The optional source changes address startup prefetch, cache group starvation and repeated direct SSD reads. The stock runtime ignores the custom environment flags. See [trace-guided allocation](experimental/README.md#trace-guided-allocation) for the optional v2 cache planner. Nothing alters a model shard.

Edit config.json while stopped. Default reserves are 3 GiB RAM and 1536 MiB VRAM in addition to the planner's runtime estimate. Increase reserve_vram_mib by 512 or 1024 on allocation errors. In deepseek settings, cache_mib 0 selects heuristics, a positive value requests an exact size subject to the VRAM safety cap. ram_cache_mib is a ceiling for custom builds. microbatch 8 is for low scratch usage. Try 4 or 1 if memory spikes. context 2048 and reasoning_tokens 512 constrain long outputs. Raise context to 4096 only with headroom, then increase max_tokens and reasoning_tokens separately. A truncated answer can indicate that reasoning consumed the budget. Avoid tuning while compiling.

## Coding workspace and security

Chat uses project context. Autonomous mode plans, proposes edits, runs the configured command in Docker and can repair and review. Check the diff and test log before applying. The original imported folder is untouched. Export changes by copying from state/projects after review. Agent output can still be wrong, omit tests or propose unsafe code. Never automatically run it on your host.

Use a Docker installation with Linux containers, working cgroup memory, CPU and process limits. The sandbox uses an unprivileged account, no network, no host mounts, a read-only root and temporary storage. It requires a local image with Python and /bin/sh. If Docker is unavailable, there is no host execution fallback. Rootless Docker without cgroups may ignore limits. Avoid running untrusted workloads there. Default checks cover Python unittest. For compiled languages build a trusted local image containing Python and the toolchain, and set test_image and test_command. Checks have a 55-second timeout. The project scanner filters extensions, dot paths, links and likely secrets. Filtering is heuristic. Only import sanitized projects. Keep credentials out of prompts and files. History, source copies, logs and traces are local, unencrypted and private to the extent your OS account is private.

A local OpenAI-compatible endpoint is available at http://127.0.0.1:17842/v1 after loading. Use model forge and the ephemeral bearer key shown in the terminal for a local editor such as Continue. Never forward the ports. API clients bypass the console's retrieval, prompt fitting and session reporting.

## Recovery

- **Interrupted transfer**. Keep the .part files in place and rerun the same downloader. A bad partial digest is quarantined. Existing mismatched final files are preserved. Move them aside before retrying. Launch checks sizes only. Rerun the downloader to verify hashes.
- **Very slow load**. Inspect state/engine.log for mapping, allocated slots, direct I/O and CUDA errors. First load may read most shards even with mmap. The standard backend can fall back to paging. Verify the log before assuming direct reads are active. Watch OS responsiveness. Stop on repeated stalls. The low-memory watchdog samples periodically and cannot guarantee protection.
- **Memory error**. Reduce context and microbatch, reserve more VRAM, close browsers, or try reference. Do not disable OS paging or force the entire model into locked memory. If the GPU is missing check nvidia-smi. Launchers select the first NVIDIA GPU.
- **Runtime error**. Inspect state/errors.log and state/engine.log. Set server_path to a trusted compatible b13359 llama-server absolute path if distribution libraries differ. Avoid passing unsupported flags to older builds. On Windows install the current Microsoft Visual C++ x64 redistributable if required.
- **Update**. Extract a fresh release beside the old one. Copy config settings deliberately. Set FORGE_MODELS to the existing weights directory. Never mix shard revisions. Back up projects before replacing software.
- **Uninstall**. Stop Leviathan, export wanted projects, then remove its extracted folder including .venv and state. External models and any Docker images remain under your control.

See [research rationale](research/NOTES.md) and [performance and limits](PERFORMANCE.md).

## Source distribution

The MIT license in LICENSE covers original project code. Third-party projects and models retain their respective terms. See LLAMA-CPP-LICENSE.txt for llama.cpp, TEAM.md for the optional assistants and the model links above for DeepSeek. No model weights, runtime binaries or keys are shipped. The installer downloads dependencies and selected weights from their publishers. Use python package-source.py to export the reviewed source file list. Update source-files.json explicitly when adding files.

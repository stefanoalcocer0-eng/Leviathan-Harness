# Engineering notes • December 2026

## Evidence

[DeepSeek R1](https://huggingface.co/deepseek-ai/DeepSeek-R1), [0528 configuration](https://huggingface.co/deepseek-ai/DeepSeek-R1-0528/blob/main/config.json), [paper](https://arxiv.org/abs/2501.12948), [Unsloth conversion](https://huggingface.co/unsloth/DeepSeek-R1-0528-GGUF) and [b13359](https://github.com/ggml-org/llama.cpp/releases/tag/b13359) anchor this build. Model and conversion list MIT. This third-party quantization may lose reasoning skills. A four-shard manifest and an upstream DeepSeek2 implementation recognizing the 61-layer 671B family support an experiment. They do not establish compatibility on the target PC.

[Cache documentation](https://github.com/ggml-org/llama.cpp/blob/b13359/docs/moe-cache.md), [reader](https://github.com/ggml-org/llama.cpp/blob/b13359/src/llama-moe-cache.cpp), [mmap loader](https://github.com/ggml-org/llama.cpp/blob/b13359/src/llama-mmap.cpp) and [tuner](https://github.com/ggml-org/llama.cpp/blob/b13359/scripts/moe-cache-tune.py) informed backend choice. The pinned revision supports eight reader threads and 32 two-MiB staging slots per GPU. Windows uses unbuffered overlapped reads and Linux uses O_DIRECT where supported. The upstream GPU expert cache uses decaying frequency and recency. Tracing requires host lookups. Forge extensions make no claim of research priority.

The survey.json snapshot contains Hub API metadata, revisions, license tags and selected hashes. Refreshing via survey.py changes installer inputs. Keep the shipped snapshot. Metadata totals may count auxiliary tensors or packed weights. The trending feed included Qwen4-35B-A3B and DeepSeek-V4.1-Flash-1214. The filtered snapshot did not contain a matching full Qwen4 GGUF. An MTP draft cannot substitute for a full model. The newer DeepSeek would require a separate architecture and quantization review.

| Candidate | Opportunity and constraint |
|---|---|
| Qwen2.5 Coder 14B / 32B | Dense references. Q4_K_M files 8.99 / 19.85 GB. Dense SSD execution touches almost all layers each token. |
| GPT-OSS 20B / 120B | Sparse, native MXFP4 experts. 20B conversion about 11.62 GB. 120B beyond normal resident budget. Verify Harmony support. |
| Qwen3 Coder 30B / Next 80B | Apache 2.0 coding MoEs. 30B Q3_K_M 14.71 GB. Next IQ2_XXS 23.31 GB leaves little headroom. Hybrid state changes context cost. |
| Devstral 24B / Codestral 22B / Mixtral 47B | Devstral Q3_K_M 11.47 GB. Codestral license differs. Mixtral has relatively many active parameters. |
| Llama 70B / 405B, Gemma 27B | Custom terms. Dense scanning is costly. 70B at raw 2 bits already needs 17.5 GB. |
| GLM 4.5 Air 106B class, MiniMax M2 230B, Qwen3 235B, DeepSeek Coder V2 236B | Sparse alternatives. Compare active footprint, kernels, terms and quantization before extrapolating cache behavior. |
| Nemotron 3 Nano 30B | Hybrid sparse candidate. Different recurrent state merits its own planner. |
| DeepSeek V3 / R1 671B, Kimi K2 about 1T | SSD research only. Kimi at one raw bit needs about 125 GB. No demonstrated trillion-parameter path. |
| BitNet b1.58 2B | Natively trained ternary weights need matching kernels. Post-training binary conversion cannot assume the same quality. |

Raw decimal GB at 2 bits = B / 4. For 14, 20, 30, 32, 40, 70, 80, 100, 120, 200, 235, 400, 600 and 1000B this gives 3.5, 5, 7.5, 8, 10, 17.5, 20, 25, 30, 50, 58.75, 100, 150 and 250 GB. Multiply by 8 for FP16/BF16, 4 for FP8/INT8, 2 for INT4, 1.5 for INT3 and 0.5 for binary. Allow for metadata, exceptions, scratch, KV and OS reserves.

## Ranked hypotheses

Relative judgments for a 16 GiB host. High retention means routing and arithmetic should remain intact if implemented correctly. Speed is expected direction only.

| Rank and change | Memory or I/O effect | Retention | Feasibility | Overhead | Complexity | Possible speed effect |
|---|---|---|---|---|---|---|
| 1 Direct reads, GPU expert cache | high I/O | high | high | staging | medium | high if faults dominate |
| 2 Avoid eager full mapping | high startup | high | medium | later faults | low | startup only |
| 3 Place shared tensors by GGUF span | high RAM | high | medium | PCIe | medium | fewer shared faults |
| 4 Group minimum before proportional split | medium I/O | high | medium | fewer popular slots | medium | layout dependent |
| 5 Repeated piece admission in RAM | costs RAM | high | medium | memcpy | high | only on reuse |
| 6 Stable prefix and token fitting | high prompt I/O | retrieval dependent | high | tokenizer | low | high on repeated passes |
| 7 Small prefill microbatches | medium scratch | high | high | extra dispatch | low | may slow prefill |
| 8 Short context and latent KV | medium RAM | truncation risk | high | truncation | low | fewer faults |
| 9 Expert forecasts | latency overlap | high if hints only | medium | wasted reads | high | trace first |
| 10 Mixed precision allocation | high disk | uncertain | low | calibration | high | fewer bytes |
| 11 CPU share of GPU misses | medium transfer | high | medium | CPU faults | low | unlikely for SSD |
| 12 Unload before heavy builds | high peak RAM | high | high | reload | low | safer but slower |
| 13 Speculative decoding | amortizes reads | verifier dependent | low | draft model | high | divergence risk |

The first eight have mechanisms in the launcher, backend or optional code. The ninth is offline prediction. The tenth is a discrete allocator only. Others are follow-ups. A next refinement is to measure reuse distance after GPU filtering and reserve RAM only for groups with reuse shorter than retention. Hold out a second trace to decide whether a copy beats the SSD. Another possibility is batching planned edits that share a prefix while limiting the union of active experts. Never drop required experts.

## Prior work and alternatives

[LLM in a flash](https://arxiv.org/abs/2312.11514) discusses sparse flash reads. [MoE offloading](https://arxiv.org/abs/2312.17238) studies locality and quantization on Mixtral. Neither result transfers directly to R1. [AWQ](https://arxiv.org/abs/2306.00978), [QLoRA](https://arxiv.org/abs/2305.14314) and [BitNet](https://arxiv.org/abs/2402.17764) motivate sensitivity-aware precision and native training. GPTQ, AWQ and EXL2 use different kernel stacks. GGUF is a container. IQ formats, group scales, importance matrices, vector or additive codebooks, residuals and outlier exceptions add storage and decode costs. Preserve router, attention and safeguards. Avoid requantizing already lossy IQ weights.

Transformers is a modeling reference. Ollama simplifies packaging but hides some controls. ExLlama, TensorRT-LLM, vLLM and SGLang favor GPU-heavy configurations. ONNX Runtime needs a compatible sparse export. MLX targets Apple hardware. [KTransformers](https://github.com/kvcache-ai/ktransformers) and [ik_llama.cpp](https://github.com/ikawrakow/ik_llama.cpp) deserve follow-up with more RAM or other quantizations. [Aider](https://aider.chat/docs/leaderboards/) illustrates edit-format sensitivity. External results at other precisions cannot establish this checkpoint's performance.

Pruning, SVD, clustering, weight sharing, early exits and distilled substitutes change computation or parameter counts. Retraining 671B is outside this budget. No required expert is deliberately skipped. Graph capture, fusion, flash attention and CPU dispatch are left to upstream. Measure storage stalls before rewriting matmul kernels.

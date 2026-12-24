# Current checkpoint: v9, iteration 10

Theoretical pass at the owner's request: no model, runtime or 671B execution. No speed or quality has been measured.

Added since iteration 1, covered by `python -m unittest discover` (129 tests):
- measure.py: paired accept/reject gate with held-out prompts for ordinary-model speed options.
- RAM reserve scales below 12 GiB. Larger machines keep config.json's reserve. The 671B launch gate now passes on a 4 GB PC with about 1.4 GiB free or more. It has not been run there. Expect SSD paging and very slow output.
- compact.json: pinned small models, including two official DeepSeek distilled models. `trial` entries are never auto-selected because they have not been loaded with b13359.
- Microbatch 64 to 1024 accepted for the 671B, with estimated extra scratch and a CUDA out-of-memory step-down. Default stays 8 until Compare-671B accepts a wider one.
- council.py and Council mode: small models of different families, one loaded at a time, each tested in the sandbox and told why the last failed. Members get short failure facts, not each other's code. The 671B is an optional last resort: it patches the draft with the fewest failing tests, and writes a full edit only if council_full_edit is on or no draft exists. A sandbox timeout counts as a failed try. Output is labelled with who solved it, and as unverified when the models wrote the tests.
- studio.retrieve sends whole relevant functions first. Measured without a model on Python library code with docstrings removed: the needed lines were present in 54/68/75/80% of 5-file projects (was 12/15/25/41%) and 39/53/64/69% of 40-file projects (was 6/8/14/31%) at 900/2048/4096/8192 characters. Seeds 301+, not used for tuning. Real requests may score lower.
- Helpers get their own 900-character excerpt. Before, it was mostly the file index.
- Helper breaker (3 misses, pause 4 to 64 jobs), learned per-role deadlines, total time limit, answers kept across restarts (64, stored in state/).
- Rejected in simulation: scheduler retune, one-miss breaker, cost gates, ignoring case in cache keys.

Council settings after simulation (seeds 301-340, assumed solve rates; tables in the simulator's report, not shipped):
- Accepted: rank files by quality after compression, strongest member first, 671B patch at the end. Two tries each kept.
- Rejected: 3 or 4 tries each, dropping the team for one model (except possibly on 4 GB), local training there.
- Open: LoRA specialists looked best in simulation, but no adapters exist. The reasoning-off penalty can flip the best-first result, so measure it first.

Unproven: council quality against the 671B, error overlap between members, all speed estimates. Never run: any model, Windows, Docker checks, GPU, real pip download.
Iteration 4:
- witness.py: without project tests, Council gets two answers from different models, runs them on the same inputs and asks the owner up to two questions. The answer becomes a test. A rejected or typed answer triggers one more round.
- Measured by running real code, no model: 24 small correct functions and mechanical bugs that pass a weak visible test, with an owner who is always right. Held-out half: right choice 54 of 54 when one of two candidates was correct, wrong pairs rejected 60%, a lone wrong answer rejected 56%, right answers kept 24 of 24. The first version caught 36% of lone wrong answers on the tuning half, the shipped one 54%. Bugs resemble the module's own bug list, so real model bugs may be caught less often.
- Rejected by the same measurement: favouring inputs from unseen situations (54% fell to 39%).
- combine.py: joins failed attempts that fixed different project tests, using sandbox time only.
- learn.py: opt-in ("learn" in config.json), local. Keeps applied solutions with real tests, shows one clear match as an example, runs about 10% of tasks without as a control, and stops using examples if they do not help. `start.cmd learned` exports training and held-out files split by project, `start.cmd forget` deletes the store. Whether examples help is untested.
- Question box checked in a real browser with a scripted Council run.

Iteration 5, from the frontier helper's round 6. Measured by running real code, no model:
- Retrieval puts a function the request names first. Whole function shown on Python library files: 81% to 89% at 2048 context, 88% to 91% at 4096 (188 requests that name function and file, none newly hidden). Requests without exact names did not get worse.
- edits.py repairs format slips when exactly one place fits and the result is valid Python. Applied: text around the JSON 0% to 99.8%, raw newlines 0% to 99.3%, lost indent 73% to 97.9%, trailing spaces 0% to 96.3%. One wrong result in 428 lost-indent cases, the same as before. Unescaped quotes 0% to 97.7% (84 of 86, none wrong). Changed quote style is still refused, because it cannot be told from a real mismatch.
- An edit that passes the tests but crashes on an input the old code handled gets one retry. A second edit with the same effect is accepted with a warning. Flagged 9 of 33 planted bugs and 1 of 20 correct rewrites (a negative input to fib).
- Changes that no test needs are listed in the answer. They are never removed, because removal broke 24% of correct two-part edits.
- Held: numbered-line 671B patches (about 10% faster, simulated only), 671B without thinking first (depends on an unknown success rate), grammar-constrained output (2.8 times longer output).
- Rejected: requiring tests to run every changed line, preferring the smallest edit, fixed prompt size.

Iteration 6:
- With project tests, the answer lists up to three results to check: two the edit changed and one it left alone (witness.telling). evals/eval_effects.py, wrong fixes that pass a weak visible test, a wrong result was in the list for 66.7% (tuning half) and 71.4% (other half). The mix was picked after seeing both halves, so expect less on new code. The first version, three changed results, scored 67% and 60%.
- Retrieval uses a class name in the request to choose between equal method names, labels methods with their class, and keeps short functions whole with their inner functions. Whole method shown: 107 to 112 of 115 on the tuning half, 105 to 105 of 110 held out, so no proven gain. Without a class name 107 to 106.

Iteration 7:
- Second opinion with project tests (council_second_opinion: auto, always or never). After an edit passes, council.missed plants up to 8 small bugs in the edited functions and reruns the tests. If two survive, or fewer than 3 can be planted, a second model answers too. If the two disagree, the owner is asked up to two questions. If they agree, none. A lone edit gets one question. Without a console to ask in, nothing changes.
- Bugs that change no result are skipped, since no test can catch them.
- evals/eval_gate.py, real code, no model, edits that pass 1 to 8 random tests. Sent for a second opinion, tuning half: wrong edits 79%, right edits 37%. Held out: 77% and 39%. Without skipping harmless bugs: 77% and 54% on the tuning half. The planted bugs resemble the wrong edits, so real wrong edits may be sent less often. The bugs do nothing for a wrong edit the second model repeats.
- When the owner's answer rules out a passing edit, that model's solve record is corrected.

Iteration 8:
- Suggested tests: after a pass, council.suggest plants up to 12 small bugs, reruns the tests and offers up to three examples that would catch the missed ones. They appear as unticked rows under Review changes. Ticked rows are saved in test_approved_results.py when the edit is applied. The server keeps the rows, so the browser only sends row numbers.
- evals/eval_suggest.py, real code, no model, right code with 1 to 8 random tests, counting only bugs Council does not plant itself. Missed bugs, tuning half: 26% to 9% (random examples 14%). Held out: 20% to 7% (random 14%). About one example is added. Assumes the owner ticks every suggestion on right code.
- "None of these" now starts another round, and the rejected edit cannot pass again.

Iteration 9:
- council.Checks keeps everything learned about one passing edit, so the crash check, second opinion, uncovered changes, suggested tests and results to check share two sandbox runs. council.many tests many small variations in one container and stops each at its first failure. The verdict that accepts an edit still uses its own run.
- The comparison probe forks variants from a warm Python: 1.19 s to 0.51 s each, with identical results on 12 comparisons.
- evals/eval_checks.py, one scripted task without a model or Docker: 27 sandbox runs to 5, 6.6 s to 1.5 s, same answer. Docker start time comes on top, so fewer runs should save more there. Not measured.

The owner wants the work kept theoretical: no model downloads or real-model runs. Remaining gains rest on assumed solve and error rates, so label them that way.

# v9, iteration 1

Theoretical pass at the owner's request: no model, runtime or 671B execution. No inference speed has been measured.

Done and covered by `python -m unittest discover` (28 tests, loopback mocks only):
- Console token header fixed. In v8 every button returned HTTP 403.
- N-gram drafts use ngram-map-k. The v8 ngram-simple settings could never offer a draft. Old draft comparisons are void.
- safeio.py: atomic writes, OS locks, damaged-state recovery. Downloads locked per file, receipts, `verify`.
- bootstrap.py: hash-pinned requirements.lock, completion marker, rebuild after interruption, vendor/wheels offline mode.
- update.py: checksum-verified release update with journal, crash recovery and rollback.
- bundle.py: license-verified offline model bundle. CUDA runtime excluded.
- Agent checks need at least one executed test and reject files that shadow Python modules.
- Single-use console link, LLAMA_ARG_* filtering, port-in-use message.

Not run: Windows, real pip download, Docker, any GPU.

Earlier checkpoints follow.

See [v8](V8.md) and [simulation results](SIMULATION.md) for the current status. Earlier checkpoints follow.

# Handoff checkpoint

Portable source and installer prepared for four DeepSeek-R1-0528 671B UD-IQ1_S GGUF shards. The ZIP excludes weights, logs, temporary files and virtual environments. No testing of the assembled build or optional backend. No background job is scheduled.

Start with README.md. On the target PC the first milestone is a verified download, then a stock load with placement.json and engine.log, then a short task and Report-671B. Keep these separate from the optional source build. Record allocation failures, partial answers and SSD traffic. The most valuable missing evidence is hit rate versus transfer cost on the user's NVMe and GPU. No maximum usable parameter count is established.

## v2
Added optional per-layout allocation from two real MCT1 traces, guarded native overrides, explicit cache targets, streaming integrity checking and lower monitoring overhead. The optional build uses a separate checkout. No runs, compilation, simulated traces or benchmark results from this pass. The earlier ZIP remains available.

## v3
Added placement search, compact exact edits, stale-change detection, optional n-gram drafts and an optional completion-order direct upload path. See V3.md. No model run, compilation or tests in this pass. The earlier ZIPs remain available. No subscription meter or reset notification is exposed to this workspace.

## v4
Split stream cancellation from model unloading. Reworked prompt ordering, token counting and GGUF summary reuse. Six follow-up experiments are described in V4.md. No model execution, tests or compilation in this pass.

## v5
NVIDIA launcher with UUID selection, free-memory sampling, one CUDA memory retry and host I/O plus device measurements. No device modifications, tests or 671B benchmarks. See NVIDIA.md.

## v6
Added a compact RAM cache to the custom source build, Fast-671B and a separate opt-in Compare-671B launcher. No tests, compilation or measurements performed in this pass. No hardware modifications. See SPEED.md.

Iteration 10, console redesign and AI accounts:
- console.html rebuilt: opening screen, conversation with steps, review panel, AI chooser. ui/ocean.js draws the leviathan with plain WebGL 2: 9,000 instanced fish on a hull with a hinged jaw. It stops drawing once a request is sent, so the graphics card is free for the model. It lowers detail when frames are slow and honours reduced motion. Nothing loads from the internet.
- providers.py finds Claude Code, Codex, Ollama and LM Studio. Accounts need the owner's consent, run with tools off in an empty folder, and get the prompt through standard input. Requests that look like they hold a secret are not sent. Ollama cloud models are left out.
- Checked: 129 tests with stand-in apps, and a full click-through in Chromium with scripted replies. One short real message to Claude Code confirmed its options and reply format. Not checked: Codex, Ollama and LM Studio for real, the sign-in window, Windows, frame rate on a real graphics card.
- First start no longer downloads a model when a usable AI app is found.

Iteration 11, two Qwen 27B models and a tool agent:
- compact.json pins qwen27-fast and qwen27-sharp (field `tuned`), both abliterated by third parties at the owner's request. engine.tuned() offers them on NVIDIA cards with about 12 GB or more; forge.bring() fetches them at first start, in the background when something else can already answer. `"qwen27": false` turns this off.
- engine.settings(): whole model on the card, embedded MTP drafting, 8-bit KV, context from free VRAM (engine.window, an estimate). Freed VRAM is now re-read after unloading a model.
- agent.py: tool loop on an in-memory copy. Commands run only in the Docker sandbox. Leviathan reruns the tests when the model claims to be done.
- measure.py: extra drafting candidates for these two models only.
- Not checked: either model on a real card, real speed, real memory use, Windows, real Docker. File headers were read; no weights were downloaded.

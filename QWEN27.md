# The two Qwen 27B models

Leviathan comes with two tuned builds of Qwen3.8-27B for NVIDIA cards with about 12 GB of memory or more, such as the RTX 4070 Ti. The files are too large for GitHub, so the first start downloads them from pinned Hugging Face revisions and checks their SHA-256. Interrupted downloads resume.

| Name | File | Download | For |
|---|---|---|---|
| `qwen27-fast` | [Ternary Bonsai 2.5 27B, uncensored, Q2_0 with draft head](https://huggingface.co/kelsey1337/Ternary-Bonsai-2.5-27B-Uncensored-MTP-GGUF) | 7.91 GB | Default |
| `qwen27-sharp` | [Qwen3.8-27B Heretic, GSQ-RCO IQ2_S with draft head](https://huggingface.co/0bserverx/Qwen3.8-27B-Heretic-GSQ-RCO-GGUF) | 9.73 GB | Intelligence and Extreme answer styles, where it reasons first |

Both are listed as Apache-2.0. Leviathan does not change the files.

## They do not refuse

Both are *abliterated*: third parties removed the models' built-in refusals. They will answer things the original would decline, and they are more likely to give harmful or wrong answers, or to follow bad instructions hidden in a file. Do not offer them to the public. The publishers' own tests show a small loss in quality.

Set `"qwen27": false` in config.json before the first start to skip them.

## What makes them fast

- **The whole model stays on the graphics card.** Leviathan picks the largest context up to 32,768 tokens that still leaves room.
- **Drafting.** A small head inside each file guesses three tokens ahead and the full model checks every guess, so drafting is not meant to change quality.
- **8-bit context memory, flash attention and larger prompt batches.**
- **No reasoning by default.** Choose the Intelligence or Extreme style to turn it on.

`start.cmd measure qwen27-fast` compares drafting settings on your own card and keeps one only if it wins on held-out prompts.

**Speed on an RTX 4070 Ti: not measured.** From memory bandwidth and the drafting gains the publishers report, a rough estimate is 50 to 80 tokens/s for Fast and 40 to 60 for Sharp. Close games and browsers first. If memory runs short, part of the model moves to system RAM and speed drops a lot.

## Agent tools

In **Build** mode these models work through tools: list, search and read files, edit and write files, run the tests, and run a shell command.

- Files are a copy in memory. Nothing reaches your project until you review the changes and save them.
- Tests and commands run only in the Docker sandbox: no internet, none of your files. Without Docker they are unavailable and the result says so.
- Existing tests, excluded paths and text that looks like a secret cannot be written.
- When the model says it is done, Leviathan runs the tests itself and sends failures back.

## Status

The settings were checked against the source of the pinned llama.cpp b13359, and the headers of both files were read to confirm the draft head and tool template. The agent was tested with scripted replies. **Neither model has been run with Leviathan yet.**

## Commands

| Command | Effect |
|---|---|
| `start.cmd download qwen27` | Fetch both now |
| `start.cmd serve qwen27-fast` | Start with one of them |
| `start.cmd verify qwen27-sharp` | Check a file again |

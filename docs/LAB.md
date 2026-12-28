# HapiTech Lab

Public page: hapitech.dev/lab. Admin: Admin → Benchmarks. Reworked 28 Dec 2026 for people new to AI: plain questions first, every number one click away.

## The tests

Eleven tests, 66 questions, in `lab/tasks/*.json`. Each file holds the prompt template (`{curly}` parts are filled in per question), the questions, and how each is marked.

| Test | Asks | Marked by |
|---|---|---|
| Write a tricky email | 5 emails with rules | length, must-mention, banned words |
| Find the details | 5 messy messages | every fact matches |
| Everyday maths | 10 sums | exact answer |
| Tricky questions | 10 puzzles | exact answer |
| Remember a long story | 5 facts in 20,000 words | exact answer |
| Say "I don't know" | 10, half unanswerable | right, or "not stated" |
| Write working code | 6 functions | hidden checks in a locked box |
| Use tools | 5 shop lookups | right answer and right tool |
| Read a picture | 6 pictures we drew | exact answer |
| Build a game | 1 game | opens, moves, answers keys, no errors |
| Draw a picture | 3 drawings | not marked |

Changing a question or template: raise that file's `version`, then run that test again on every model, or the scores aren't comparable.

## Testing a model

1. Add it to `lab/models.json` (`id` must match the server's `--alias`).
2. Start it in llama-server, for example:
   `llama-server -hf unsloth/gemma-4-12b-it-GGUF:Q8_0 --alias gemma-4-12b --jinja -ngl 999 --ctx-size 65536 --parallel 1 --port 8001`
   Use the maker's recommended settings, and at least 40,000 context for the long story.
3. Leave the PC alone (other work slows the answers), then: `python3 tools/lab/run.py gemma-4-12b`. It can be stopped and started again.
4. Read the wrong answers. If a question or the marking was unfair, fix it for every model, then `--remark`.
5. Upload `lab/results/<id>.json` in Admin → Benchmarks (or `flask import-lab FILE`), check it, press **Publish**.

`flask clear-lab` saves every entry to `instance/backups/`, then removes them all.

## Models worth testing next

For this PC: RTX 4070 Ti Super (16 GB), 32 GB memory. Sizes are the real downloads, checked on Hugging Face on 28 Dec 2026. None of these has been run with the new tests.

| Model | Version | Size | Fits on the card? | Why |
|---|---|---|---|---|
| gpt-oss 20B (OpenAI) | `unsloth/gpt-oss-20b-GGUF:Q4_K_M` | 11.6 GB | Yes | The best-known free model from the ChatGPT makers. No pictures |
| Gemma 4 26B (Google) | `google/gemma-4-26B-A4B-it-qat-q4_0-gguf` | 14.4 GB + 1.2 GB for pictures | Just; may need a few layers in memory | Qwen4's closest rival, sees pictures |
| Gemma 4 12B (Google) | `unsloth/gemma-4-12b-it-GGUF:Q8_0` | 13.1 GB + 0.6 GB for pictures | Yes | Barely squeezed, so it shows what a smaller model does at full quality |
| Qwen 3.8 27B (Alibaba) | `unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL` | 13.1 GB + picture file | Yes, with a shorter context | How much better is Qwen4? |
| Ministral 3 14B (Mistral) | `unsloth/Ministral-3-14B-Instruct-2512-GGUF:Q6_K` | 11.1 GB + picture file | Yes | The European one |
| Granite 4.2 8B (IBM) | `ibm-granite/granite-4.2-8b-GGUF:Q8_0` | 9.3 GB | Yes | Made for business use |
| Gemma 4 E4B (Google) | `unsloth/gemma-4-E4B-it-GGUF:Q4_K_M` | 5 GB + picture file | Yes, and on an 8 GB card | What an ordinary laptop can run |
| Phi-4 mini (Microsoft) | `unsloth/Phi-4-mini-instruct-GGUF:Q8_0` | 4.1 GB | Yes, and on a 6 GB card | The tiny one: how low can you go? |
| Nemotron Cascade 3 30B (NVIDIA) | `bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF:Q4_K_M` | 24.7 GB | No, shares with memory | Released December 2026, built for coding. Has its own licence |

Start with the first four, then a small one. That gives beginners a big, medium and small choice. GLM-5.3 Flash is popular but its smallest version is 120 GB, so it won't run here.

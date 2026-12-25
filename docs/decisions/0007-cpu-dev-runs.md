# 0007. Dev prompt work on GitHub's CPU runners when no free GPU is available

2026-11-11. Applied Nov 11–12 for dev-split format checks; every later run follows [0008](0008-qwen3-4b-and-t4-serving.md) (Kaggle, 2× T4). Amends the fallbacks in 0006 for the dev split only.

Free Colab GPU time ran out on Nov 11, before the first dev run finished. Prompt development (Nov 3–12 in the plan) needs model replies on dev, and the prompts freeze on Nov 12.

1. **Where.** `.github/workflows/cpu-model-run.yml` runs `firstfault.harness` on GitHub-hosted Linux runners (2 vCPU, 7 GB RAM for a private repository at the time), against llama.cpp's OpenAI-compatible server. It is triggered by pushing a `cpu-run/<name>` branch with settings in `.github/cpu-run.json`, runs one job per prompt, and posts the analysis as a comment on that branch's pull request. Raw outputs are kept as workflow artifacts for 30 days.
2. **Models.** The same families as 0006, as 4-bit GGUF files (Q4_K_M) because a CPU runner has no GPU and 7 GB of memory. The GGUF repository, file, weights commit and llama.cpp release are recorded in each run's manifest and in the comment. This quantization differs from 0006 (Qwen3-8B AWQ, Phi-4-mini fp16), so these runs guide prompt wording only. Reported results still come from the GPU setup in 0006.
3. **Split.** The workflow fixes `--split dev`. Test runs are not possible from it.
4. **Scope.** Sized to fit CPU speed and the repository's free Actions minutes: start with 4 dev base incidents per prompt to measure seconds per call, then scale up. Each job is capped at 340 minutes.
5. **Back to GPU.** When free GPU time is available again (Colab after its quota resets, or Kaggle), the frozen prompts are run on the 0006 setup for the dev check and the test run.

## What the first runs showed (Nov 11–12)

- **Speed.** Reading the prompt runs at about 10 input tokens per second on these runners, so a typical dev incident takes 4 to 25 minutes per call (median 13 minutes over 40 calls). Flood versions, which are several times longer, are left out (`.github/cpu-run.json`), and the work is split into one job per prompt and test type so the jobs run side by side.
- **Memory.** The first two jobs were stopped by the runner after 17 and 114 minutes with nothing saved, most likely for lack of memory. An 8-bit key/value cache with flash attention and smaller batches brought use down to about 3.6 GB of the 7 GB, and every job now posts its progress and partial records to the pull request while it runs, because the runs' artifacts cannot be downloaded from where this work is done.
- **Use.** The CPU runs are a check of answer format and prompt-following on a handful of dev incidents, not prompt tuning. The first check found that nearly every answer broke the answer format (PR #8), which would have wasted a GPU test run. Prompt tuning on 40 dev base incidents and the test run use the GPU setup in 0006, now run on Kaggle (`notebooks/kaggle_run.ipynb`, PR #7).

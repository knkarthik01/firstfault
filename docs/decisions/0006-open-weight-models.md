# 0006. Two open-weight models on free GPUs; no API spend

2026-11-02. Accepted by Karthik (no spend). Model choice and repeats to confirm at the Nov 13 freeze.

There is no budget for paid API usage, so both models under test are open-weight and run on Google Colab's free T4 GPU through `notebooks/open_weight_run.ipynb`.

1. **Models.** Two families, both ungated on Hugging Face and small enough for a 15 GB T4 with about 24k tokens of context (the longest prompt is roughly 15–17k tokens):
   - M1: Qwen3-8B, the official 4-bit AWQ release (`Qwen/Qwen3-8B-AWQ`), with its thinking mode off so it answers directly.
   - M2: Phi-4-mini-instruct (`microsoft/Phi-4-mini-instruct`, 3.8B), in fp16.

   The quantization is part of M1's identity and is reported as such. The exact weights commit is recorded in each run's manifest.
2. **Decoding.** Greedy (temperature 0), served by vLLM. Greedy decoding with batching is close to deterministic but not exactly, so repeats now measure that rather than sampling noise: the main configuration (F2, P1) of M1 runs 3 times on the 40 dev base incidents, and each test configuration runs once. This replaces "3 repeats of the main API configuration".
3. **What the results can claim.** Findings describe small open models (8B and below), not frontier models. A sentence in the report says so. Neither model comes from a company whose assistant helped build the benchmark.
4. **Fallbacks.** Free Colab GPUs are not guaranteed. Runs save every reply to Google Drive and resume after a disconnect. If Colab time runs short, Kaggle's free GPU quota is the next option, then the 120-incident fallback in the pre-registration.

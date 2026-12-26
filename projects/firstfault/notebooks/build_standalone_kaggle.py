"""Build a public-repo, pinned, standalone notebook without needing a pushed branch.

Usage from repo root:
  python projects/firstfault/notebooks/build_standalone_kaggle.py /mnt/data/firstfault-kaggle-v2.ipynb
The embedded patch includes only the registered KC protocol and runner.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import nbformat as nbf

BASE = "d9503d6b91d423255dd70f09698e4cb65f11e4a3"
FILES = [
    "projects/firstfault/firstfault/harness.py",
    "projects/firstfault/firstfault/kc.py",
    "projects/firstfault/firstfault/plan_runner.py",
    "projects/firstfault/preregistration.md",
]

def build(out: Path):
    patch = subprocess.check_output(["git", "diff", "--binary", BASE, "--", *FILES], text=True)
    if not patch:
        raise ValueError("No sprint patch found")
    digest = hashlib.sha256(patch.encode()).hexdigest()
    md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
    nb = nbf.v4.new_notebook(cells=[
        md("""# FirstFault v2 — known-cause pairs on free Kaggle GPUs

**Zero API spend.** The notebook uses the public repository at an exact revision plus an embedded patch; no GitHub token is needed. It evaluates the two originally studied open-weight models on 360 known-cause items (120 matched triplets), with frozen F2/P1 prompts. All raw replies and the exact split are saved.

1. Import this notebook into Kaggle.
2. Enable Internet and select GPU T4 x2 (or a single T4 if only one is available).
3. Run the setup cell; ensure the GPU names appear. Use Save Version → Save & Run All to run in the background, within your free quota. Do not purchase capacity.
4. Download `firstfault-runs.zip` from the run's Output tab and return it for analysis. Incomplete runs are valid partial evidence, not complete experiments. To resume, add the previous output as an input and set RESUME_FROM.

The 8B AWQ model is optional: it may be slower than the 4B model on T4; choose it on a separate run if free quota permits. CPU is not supported by this GPU notebook. The synthetic data is distinct from the frozen v1 split. This notebook has been syntax-checked and its patch verified locally, but not run on Kaggle in this environment."""),
        code('''MODELS = ["qwen3-4b", "phi4-mini"]  # one model per GPU; single T4: keep only one
# Optional separate stronger-model run: MODELS = ["qwen3-8b"]
N_BASE = 120
DEADLINE_HOURS = 5.0
VLLM_VERSION = "0.19.0"
VLLM_EXTRA = ""
VLLM_FALLBACK = "--attention-backend TRITON_ATTN"
RESUME_FROM = ""  # folder containing previous run directories'''),
        md("## 1. Pinned code and environment"),
        code(f'''import hashlib, json, pathlib, subprocess, sys, os
BASE = {BASE!r}
PATCH_SHA256 = {digest!r}
PATCH = {patch!r}
assert hashlib.sha256(PATCH.encode()).hexdigest() == PATCH_SHA256
REPO = pathlib.Path("/kaggle/working/firstfault-source")
OUT = pathlib.Path("/kaggle/working/firstfault-runs")
OUT.mkdir(exist_ok=True)
def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)

gpu_info = subprocess.check_output(["nvidia-smi", "--query-gpu=index,name,memory.total,driver_version", "--format=csv,noheader"], text=True)
print(gpu_info)
gpu_ids = [ln.split(",")[0].strip() for ln in gpu_info.strip().splitlines()]
assert len(gpu_ids) >= len(MODELS), "Select one GPU per model or reduce MODELS."
if not REPO.exists():
    run(["git", "clone", "--no-checkout", "https://github.com/knkarthik01/firstfault.git", str(REPO)])
    run(["git", "-C", str(REPO), "checkout", "--detach", BASE])
    run(["git", "-C", str(REPO), "apply", "--check", "-"], input=PATCH, text=True)
    run(["git", "-C", str(REPO), "apply", "-"], input=PATCH, text=True)
else:
    assert subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True).strip() == BASE
    run(["git", "-C", str(REPO), "apply", "--check", "--reverse", "-"], input=PATCH, text=True)
(OUT / "sprint.patch").write_text(PATCH)
(OUT / "provenance.json").write_text(json.dumps({{"base_commit": BASE, "patch_sha256": PATCH_SHA256, "gpu_info": gpu_info,
    "models": MODELS, "n_base": N_BASE, "vllm_version": VLLM_VERSION}}, indent=2))
run([sys.executable, "-m", "pip", "install", "-q", "-e", str(REPO), "huggingface_hub"])
run([sys.executable, "-m", "pip", "install", "-q", "vllm==" + VLLM_VERSION])
'''),
        md("## 2. Registered known-cause run\nAn unfinished server or deadline is explicitly recorded; no mock or paid API fallbacks are used."),
        code('''cmd = [sys.executable, "-m", "firstfault.plan_runner", "--plan", "kc", "--models", *MODELS,
       "--gpus", *gpu_ids[:len(MODELS)], "--n-base", str(N_BASE), "--out", str(OUT),
       "--deadline-hours", str(DEADLINE_HOURS), "--vllm-extra=" + VLLM_EXTRA,
       "--vllm-fallback=" + VLLM_FALLBACK]
if RESUME_FROM:
    cmd += ["--resume-from", RESUME_FROM]
result = subprocess.run(cmd, cwd=REPO)
print("Runner exit:", result.returncode, "(nonzero means incomplete, see logs)")
'''),
        md("## 3. Package reproducible results"),
        code('''import shutil
from IPython.display import Markdown, display
(OUT / "environment.txt").write_text(subprocess.check_output([sys.executable, "-m", "pip", "freeze"], text=True))
if (OUT / "summary.md").exists():
    display(Markdown((OUT / "summary.md").read_text()))
else:
    print("No summary generated; inspect raw logs.")
archive = shutil.make_archive("/kaggle/working/firstfault-runs", "zip", OUT)
print(archive, round(pathlib.Path(archive).stat().st_size / 1e6, 2), "MB")
''')])
    nb.metadata["kernelspec"] = {"name":"python3", "display_name":"Python 3", "language":"python"}
    nb.metadata["accelerator"] = "GPU"
    nbf.validate(nb)
    for cell in nb.cells:
        if cell.cell_type == "code":
            compile(cell.source, "<kaggle-cell>", "exec")
    nbf.write(nb, out)
    print(out, "patch SHA256", digest)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    build(ap.parse_args().out)

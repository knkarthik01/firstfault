"""Builds kaggle_run.ipynb. Run: python build_kaggle_notebook.py"""
import nbformat as nbf

nb = nbf.v4.new_notebook()
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell

nb.cells = [
    md("""# FirstFault: run both open-weight models on Kaggle's free 2x T4

Starts one vLLM server per GPU (Qwen3-4B on GPU 0, Phi-4-mini on GPU 1) and runs a whole plan with
`python -m firstfault.plan_runner`. Both models run at the same time. No API spend.

**One-time setup**
1. A Kaggle account with a verified phone number (needed for GPUs and internet).
2. *File → Import notebook*, upload this file.
3. *Settings*: **Accelerator → GPU T4 x2**, **Internet → On**.
4. Optional, only to run a private fork: *Add-ons → Secrets*, add `GITHUB_TOKEN` (fine-grained, read-only *Contents* on that fork), attach it to this notebook, and set `REPO` below.

**Running**
- Set `PLAN` below. Start with `"smoke"` interactively (about 15 minutes, mostly installing and loading).
- For long plans use **Save Version → Save & Run All (Commit)**. It runs in the background for up to 12 hours with the browser closed. `DEADLINE_HOURS` stops new calls in time for the outputs to be saved.
- When it finishes, open the version's **Output** tab and download `firstfault-runs.zip`.

**Resuming** a plan that hit the deadline: *Add Input → Your Work →* this notebook's previous version, then set `RESUME_FROM` to the folder it shows (ending in `firstfault-runs`). Finished calls are skipped.

The `test` and `kc` plans refuse to start until `preregistration.md` is marked FINAL."""),
    md("## Settings"),
    code("""PLAN = "kc"             # "smoke" | "speed" | "dev-check" | "test" | "kc"
MODELS = "qwen3-4b phi4-mini"  # one per GPU (decision 0008)
N_BASE = 120            # known-cause base incidents; 360 items
DEADLINE_HOURS = 5.0   # Kaggle stops commits at 12 h; leave time to score and save
RESUME_FROM = ""        # e.g. "/kaggle/input/<previous-version>/firstfault-runs"
REPO = "github.com/knkarthik01/firstfault.git"   # or your fork
BRANCH = "research/v2-free-sprint"
VLLM_VERSION = "0.19.0" # change if Kaggle's CUDA driver is older than vLLM's torch build needs
VLLM_EXTRA = ""         # extra `vllm serve` flags (empty: vLLM picks FlashInfer on a T4)
VLLM_FALLBACK = "--attention-backend TRITON_ATTN"  # retried if a server fails to start; slower"""),
    md("## 1. GPUs and code"),
    code("""!nvidia-smi --query-gpu=index,name,memory.total,driver_version --format=csv
import os, subprocess, sys
try:   # only a private fork needs a token
    from kaggle_secrets import UserSecretsClient
    token = UserSecretsClient().get_secret("GITHUB_TOKEN")
except Exception:
    token = None
auth = f"x-access-token:{token}@" if token else ""
if not os.path.exists("/tmp/firstfault"):
    subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, f"https://{auth}{REPO}", "/tmp/firstfault"],
                   check=True, capture_output=True)
else:   # rerunning in the same session: pick up fixes pushed since the clone
    subprocess.run(["git", "-C", "/tmp/firstfault", "pull", "-q"], check=True, capture_output=True)
del token, auth
!cd /tmp/firstfault && git log -1 --format='%h %s'
!pip install -q -e /tmp/firstfault huggingface_hub
!pip install -q vllm=={VLLM_VERSION}
for path in ("/tmp/firstfault/core", "/tmp/firstfault/projects/firstfault"):   # editable installs need a restart otherwise
    if path not in sys.path:
        sys.path.insert(0, path)
import firstfault"""),
    md("## 2. Run the plan\n\nServer and harness logs go to `firstfault-runs/logs/`. Exit code 1 means something is unfinished; the summary says what."),
    code("""OUT = "/kaggle/working/firstfault-runs"
resume = f'--resume-from "{RESUME_FROM}"' if RESUME_FROM else ""
!cd /tmp/firstfault && python -m firstfault.plan_runner --plan {PLAN} --models {MODELS} --n-base {N_BASE} --out "{OUT}" --deadline-hours {DEADLINE_HOURS} --vllm-extra="{VLLM_EXTRA}" --vllm-fallback="{VLLM_FALLBACK}" {resume}"""),
    md("## 3. Package the outputs"),
    code("""import shutil, pathlib
zip_path = shutil.make_archive("/kaggle/working/firstfault-runs", "zip", OUT)
print(zip_path, round(pathlib.Path(zip_path).stat().st_size / 1e6, 1), "MB")
from IPython.display import Markdown
Markdown(pathlib.Path(OUT, "summary.md").read_text())"""),
]
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3"}
nb.metadata["accelerator"] = "GPU"
nbf.write(nb, "kaggle_run.ipynb")
print("wrote kaggle_run.ipynb")

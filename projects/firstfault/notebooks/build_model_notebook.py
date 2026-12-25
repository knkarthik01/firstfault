"""Builds open_weight_run.ipynb. Run: python build_model_notebook.py"""
import nbformat as nbf

nb = nbf.v4.new_notebook()
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell

nb.cells = [
    md("""# FirstFault: run an open-weight model on a free Colab GPU

Serves the model with vLLM on Colab's free T4, runs `firstfault.harness` against it, and scores the replies with `firstfault.analyze`. No API spend.

**Before you start**
1. *Runtime → Change runtime type → T4 GPU.*
2. Optional, only to run a private fork: in Colab's *Secrets* panel (key icon), add `GITHUB_TOKEN`, a fine-grained GitHub token with read-only *Contents* access to that fork, and set `REPO` in section 2. Never paste a token into a cell.
3. Edit the settings cell. Keep `SPLIT = "dev"` until `preregistration.md` is marked FINAL; the harness refuses the test split before that.

Replies are saved to Google Drive (`MyDrive/firstfault-runs/`) after every call. If Colab disconnects, run the cells again: the harness skips calls that already succeeded.

Free Colab GPUs come and go, and sessions end after some hours. Expect a 40-incident dev run of one format and two prompts (about 500 calls) to take roughly 10–20 minutes, and a full test configuration a few hours. These are estimates, not measurements."""),
    md("## Settings"),
    code("""MODELS = {
    # Two families, both ungated on Hugging Face, both small enough for a 15 GB T4 with ~24k tokens of context.
    "qwen3-8b": {"hf": "Qwen/Qwen3-8B-AWQ", "vllm": "--quantization awq",
                 "extra": '{"chat_template_kwargs": {"enable_thinking": false}}'},   # answer directly, no hidden reasoning
    "phi4-mini": {"hf": "microsoft/Phi-4-mini-instruct", "vllm": "", "extra": ""},
}
MODEL = "qwen3-8b"
SPLIT = "dev"            # "test" only after the pre-registration is FINAL
N_BASE = 40              # 40 for dev prompt work; 240 for the test run (120 is the fallback)
FORMATS = "F2"           # any of F1 F2 F3
PROMPTS = "P1 P2"
VARIANTS = ""            # "" = every test type; e.g. "original order_swap" for the F1 configuration
REPEAT_TAG = ""          # e.g. "-r2" for an extra repeat in its own folder
MAX_MODEL_LEN = 24576    # longest prompt is ~15-17k tokens, plus up to 1024 for the reply
MAX_TOKENS = 1024
VLLM_VERSION = "0.19.0"  # works with Colab's CUDA 12.8 runtime (2026.04); change it if the runtime moves

cfg = MODELS[MODEL]
HF = cfg["hf"]
RUN_NAME = f"{MODEL}-{SPLIT}-{N_BASE}-{FORMATS.replace(' ', '')}-{PROMPTS.replace(' ', '')}" + \\
           (f"-{VARIANTS.replace(' ', '+')}" if VARIANTS else "") + REPEAT_TAG
print(RUN_NAME)"""),
    md("## 1. GPU and Drive"),
    code("""!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
from google.colab import drive
drive.mount('/content/drive')
import pathlib
RUN_ROOT = pathlib.Path('/content/drive/MyDrive/firstfault-runs'); RUN_ROOT.mkdir(parents=True, exist_ok=True)
RUN_DIR = RUN_ROOT / RUN_NAME
print(RUN_DIR)"""),
    md("## 2. Code (set `REPO` to your fork to run your own changes)"),
    code("""import os, subprocess
REPO = 'github.com/knkarthik01/firstfault.git'
try:   # only a private fork needs a token
    from google.colab import userdata
    token = userdata.get('GITHUB_TOKEN')
except Exception:
    token = None
auth = f'x-access-token:{token}@' if token else ''
if not os.path.exists('/content/firstfault'):
    subprocess.run(['git', 'clone', '--depth', '1', f'https://{auth}{REPO}', '/content/firstfault'],
                   check=True, capture_output=True)
del token, auth
!cd /content/firstfault && git log -1 --format='%h %s'
!pip install -q -e /content/firstfault
# An editable install only takes effect in a new Python process (the harness subprocess sees it,
# this running kernel does not), so also put the source folders on this kernel's path.
import sys
for path in ('/content/firstfault/core', '/content/firstfault/projects/firstfault'):
    if path not in sys.path:
        sys.path.insert(0, path)
import firstfault  # fails here, early, if the clone is incomplete"""),
    md("## 3. Start the model server"),
    code("""!pip install -q vllm=={VLLM_VERSION}
import subprocess, time, json, urllib.request
log = open('/content/vllm.log', 'w')
server = subprocess.Popen(
    f"vllm serve {HF} --dtype half --max-model-len {MAX_MODEL_LEN} --gpu-memory-utilization 0.90 "
    f"--port 8000 {cfg['vllm']}", shell=True, stdout=log, stderr=subprocess.STDOUT)
up = False
for _ in range(240):                                     # model download plus load can take ~10 minutes
    try:
        urllib.request.urlopen('http://localhost:8000/v1/models', timeout=5)
        up = True
        break
    except Exception:
        if server.poll() is not None:
            break
        time.sleep(5)
!tail -n 25 /content/vllm.log
assert up, 'the server did not start; read /content/vllm.log above' 
from huggingface_hub import model_info
REVISION = model_info(HF).sha
print('model revision:', REVISION)"""),
    md("## 4. Check that the longest prompts fit\n\nCounts tokens with the model's own tokenizer and chat template on the 20 longest prompts, so no call fails for length in the middle of a run."),
    code("""from transformers import AutoTokenizer
from firstfault import harness
tok = AutoTokenizer.from_pretrained(HF)
assert SPLIT == 'dev' or harness.prereg_is_final(), 'the test split is locked until the pre-registration is FINAL'
items = harness.build_items(SPLIT, N_BASE, 388, VARIANTS.split() or None)
calls = [(i, f, p) for i in items for f in FORMATS.split() for p in PROMPTS.split()]
longest = sorted(calls, key=lambda c: -len(''.join(harness.build_prompt(*c))))[:20]
kw = {'enable_thinking': False} if 'enable_thinking' in (cfg['extra'] or '') else {}
counts = []
for inc, f, p in longest:
    system, user = harness.build_prompt(inc, f, p)
    ids = tok.apply_chat_template([{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
                                  tokenize=True, add_generation_prompt=True, **kw)
    counts.append(len(ids))
print(f'longest prompt: {max(counts)} tokens; limit {MAX_MODEL_LEN - MAX_TOKENS}')
assert max(counts) + MAX_TOKENS <= MAX_MODEL_LEN, 'raise MAX_MODEL_LEN (and restart the server) or lower MAX_TOKENS'"""),
    md("## 5. Run\n\nRerun this cell after any disconnect; finished calls are skipped. Exit code 1 means some calls failed and will be retried on the next run."),
    code("""import shlex
args = ['python', '-m', 'firstfault.harness', '--split', SPLIT, '--n-base', str(N_BASE),
        '--model', f'openai:{HF}', '--label', MODEL, '--base-url', 'http://localhost:8000/v1',
        '--formats', *FORMATS.split(), '--prompts', *PROMPTS.split(), '--max-tokens', str(MAX_TOKENS),
        '--temperature', '0', '--model-revision', REVISION, '--workers', '8', '--timeout', '600', '--out', str(RUN_DIR)]
if VARIANTS:
    args += ['--variants', *VARIANTS.split()]
if cfg['extra']:
    args += ['--extra-body', cfg['extra']]
CMD = ' '.join(shlex.quote(a) for a in args)
print(CMD)
!cd /content/firstfault && {CMD}"""),
    md("## 6. Score"),
    code("""!cd /content/firstfault && python -m firstfault.analyze "{RUN_DIR}" --out "{RUN_DIR}/analysis" > /dev/null
from IPython.display import Markdown
Markdown((RUN_DIR / 'analysis' / 'report.md').read_text())"""),
    md("## 7. Stop the server"),
    code("""server.terminate()"""),
]
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3"}
nb.metadata["accelerator"] = "GPU"
nbf.write(nb, "open_weight_run.ipynb")
print("wrote open_weight_run.ipynb")

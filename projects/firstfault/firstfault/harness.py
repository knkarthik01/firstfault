"""Run a language model on FirstFault incidents and save every raw reply.

Examples (from the repository root):

    # No model, no key: check prompts and estimate tokens and cost on dev
    python -m firstfault.harness --split dev --n-base 40 --model mock --estimate --price-in 3 --price-out 15

    # A pipeline check with a stand-in model that answers like the first-error rule
    python -m firstfault.harness --split dev --n-base 12 --model mock --out runs/models/mock-dev

    # An API model (key from ANTHROPIC_API_KEY), capped at $5
    python -m firstfault.harness --split dev --n-base 40 --model anthropic:<model-id> \\
        --formats F2 --prompts P1 P2 --max-usd 5 --price-in 3 --price-out 15 --out runs/models/<name>-dev

    # An open-weight model behind an OpenAI-compatible server (vLLM, Ollama, LM Studio);
    # notebooks/open_weight_run.ipynb does this on a free Colab GPU
    python -m firstfault.harness --split dev --model openai:<hf-model-id> --base-url http://localhost:8000/v1 \
        --extra-body '{"chat_template_kwargs": {"enable_thinking": false}}' --out runs/models/<name>-dev

The test split is refused until preregistration.md is marked FINAL. Each run directory holds
`incidents.jsonl` (inputs and gold), `outputs.jsonl` (one line per call: the exact prompt hash,
settings, raw reply, token usage, errors), and `manifest.json`. A rerun with the same `--out`
resumes and skips calls that already succeeded. Scores come from `firstfault.analyze`, which
re-parses the raw replies, so nothing here decides what counts as correct.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sysreason.events import Incident, read_jsonl, write_jsonl

from . import baselines as B
from . import generator as G
from .formats import FORMATS

HERE = Path(__file__).resolve().parent.parent           # projects/firstfault
PROMPT_DIR = HERE / "prompts"
PREREG = HERE / "preregistration.md"

FORMAT_NOTES = {
    "F1": "Lines are grouped under a header per machine (=== name ===), each group in that machine's time "
          "order, so the machine name is in the header rather than on each line.",
    "F2": "Lines from all machines are merged into one list in time order.",
    "F3": "Lines from all machines are merged into one list in time order. The \"Known facts\" at the end "
          "are data relationships recorded by the system, such as which executor wrote a block.",
}


# --------------------------------------------------------------------------- prompts


def load_prompt(prompt_id: str) -> tuple[str, str]:
    """Return (system, user template) for P1 or P2; the template has {incident} and {format_note}."""
    def read(name):
        text = (PROMPT_DIR / name).read_text(encoding="utf-8")
        return "\n".join(line for line in text.splitlines() if not line.startswith("<!--")).strip()

    task, answer = read("_task.md"), read("_answer.md")
    user = read(f"{prompt_id}.md").replace("{task}", task).replace("{answer}", answer)
    return read("SYSTEM.md"), user


def build_prompt(inc: Incident, fmt: str, prompt_id: str) -> tuple[str, str]:
    system, user = load_prompt(prompt_id)
    return system, user.replace("{format_note}", FORMAT_NOTES[fmt]).replace("{incident}", FORMATS[fmt](inc))


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def approx_tokens(text: str) -> int:
    """Rough count (about 4 characters per token) for estimates; real usage comes from the API."""
    return max(1, len(text) // 4)


# --------------------------------------------------------------------------- models


@dataclass
class Reply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class Mock:
    """A stand-in that answers like the first-error rule. For checking the pipeline, never for results."""
    provider, name = "mock", "first-error-rule"

    def __init__(self, incidents: dict[str, Incident]):
        self.incidents = incidents

    def __call__(self, system: str, user: str, incident_id: str) -> Reply:
        a = B.r1_first_error(self.incidents[incident_id])
        body = json.dumps({"first_fault": a.first_fault, "cause": a.cause, "evidence": a.evidence,
                           "explanation": "Earliest ERROR line (mock model)."})
        return Reply(body, approx_tokens(system + user), approx_tokens(body))


def _post(url: str, headers: dict, payload: dict, timeout: float, retries: int = 5) -> dict:
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers={"content-type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:500]
            if exc.code in (408, 409, 429, 500, 502, 503, 504, 529) and attempt < retries:
                time.sleep(min(60, 2 ** attempt * 2))
                continue
            raise RuntimeError(f"HTTP {exc.code}: {body}") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < retries:
                time.sleep(min(60, 2 ** attempt * 2))
                continue
            raise RuntimeError(f"connection failed: {exc}") from None
    raise RuntimeError("unreachable")


class Anthropic:
    provider = "anthropic"

    def __init__(self, name: str, max_tokens: int, temperature: float | None, timeout: float):
        self.name, self.max_tokens, self.temperature, self.timeout = name, max_tokens, temperature, timeout
        self.key = os.environ.get("ANTHROPIC_API_KEY")
        if not self.key:
            raise SystemExit("Set ANTHROPIC_API_KEY in the environment (never in a file in this repo).")

    def __call__(self, system: str, user: str, incident_id: str) -> Reply:
        payload = {"model": self.name, "max_tokens": self.max_tokens, "system": system,
                   "messages": [{"role": "user", "content": user}]}
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        out = _post("https://api.anthropic.com/v1/messages",
                    {"x-api-key": self.key, "anthropic-version": "2023-06-01"}, payload, self.timeout)
        text = "".join(block.get("text", "") for block in out.get("content", []) if block.get("type") == "text")
        usage = out.get("usage", {})
        return Reply(text, usage.get("input_tokens"), usage.get("output_tokens"))


class OpenAICompatible:
    """OpenAI's API, or any server that speaks its chat-completions format (vLLM, Ollama, LM Studio)."""
    provider = "openai"

    def __init__(self, name: str, max_tokens: int, temperature: float | None, timeout: float, base_url: str | None,
                 max_tokens_field: str, extra_body: dict | None = None):
        self.name, self.max_tokens, self.temperature, self.timeout = name, max_tokens, temperature, timeout
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.max_tokens_field = max_tokens_field
        self.extra_body = extra_body or {}
        self.key = os.environ.get("OPENAI_API_KEY", "")
        if not self.key and "api.openai.com" in self.base_url:
            raise SystemExit("Set OPENAI_API_KEY in the environment (never in a file in this repo).")

    def __call__(self, system: str, user: str, incident_id: str) -> Reply:
        payload = {"model": self.name, self.max_tokens_field: self.max_tokens,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        payload.update(self.extra_body)               # e.g. {"chat_template_kwargs": {"enable_thinking": false}}
        headers = {"authorization": f"Bearer {self.key}"} if self.key else {}
        out = _post(f"{self.base_url}/chat/completions", headers, payload, self.timeout)
        text = out["choices"][0]["message"].get("content") or ""
        usage = out.get("usage") or {}
        return Reply(text, usage.get("prompt_tokens"), usage.get("completion_tokens"))


def make_model(spec: str, args, incidents: dict[str, Incident]):
    provider, _, name = spec.partition(":")
    temperature = None if args.temperature == "none" else float(args.temperature)
    if provider == "mock":
        return Mock(incidents)
    if not name:
        raise SystemExit(f"--model {spec!r}: use provider:model-id, e.g. anthropic:<model-id>")
    if provider == "anthropic":
        return Anthropic(name, args.max_tokens, temperature, args.timeout)
    if provider == "openai":
        return OpenAICompatible(name, args.max_tokens, temperature, args.timeout, args.base_url,
                                args.max_tokens_field, json.loads(args.extra_body) if args.extra_body else None)
    raise SystemExit(f"unknown provider {provider!r}; use mock, anthropic, or openai")


# --------------------------------------------------------------------------- run


def prereg_is_final(path: Path | None = None) -> bool:
    path = path or PREREG  # looked up at call time, so tests can point it at a draft
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("Status:"):
            return line.split(":", 1)[1].strip().upper().startswith("FINAL")
    return False


def git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5,
                              cwd=HERE).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def build_items(split: str, n_base: int, seed: int, variants: list[str] | None) -> list[Incident]:
    if split == "kc":                                   # known-cause counterfactuals (firstfault.kc, decision 0013)
        from . import kc
        items = kc.build(n_base, seed)
    else:
        templates = G.DEV_TEMPLATES if split == "dev" else G.TEST_TEMPLATES
        items = G.build(templates, n_base, seed, split)
    if variants:
        items = [i for i in items if i.meta["variant"] in variants]
    return items


def plan_calls(items, formats, prompts, repeats):
    for inc in items:
        for fmt in formats:
            for pid in prompts:
                for r in range(repeats):
                    yield inc, fmt, pid, r


def call_key(row: dict) -> tuple:
    return row["incident_id"], row["format"], row["prompt"], row["repeat"]


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=["dev", "test", "kc"], default="dev",
                    help="kc: known-cause counterfactuals (firstfault.kc), 120 base incidents")
    ap.add_argument("--n-base", type=int, default=40, help="base incidents (default 40 dev; 240 for test)")
    ap.add_argument("--seed", type=int, default=388)
    ap.add_argument("--variants", nargs="*", help="only these test types (default: all)")
    ap.add_argument("--formats", nargs="+", default=["F2"], choices=sorted(FORMATS))
    ap.add_argument("--prompts", nargs="+", default=["P1"], choices=["P1", "P2"])
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--model", default="mock", help="mock | anthropic:<model-id> | openai:<model-id>")
    ap.add_argument("--label", help="name for this model in reports (default: the model id)")
    ap.add_argument("--base-url", help="OpenAI-compatible server for open-weight models")
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--max-tokens-field", default="max_tokens",
                    help="OpenAI-style APIs: some models need max_completion_tokens")
    ap.add_argument("--temperature", default="0", help="a number, or 'none' to leave it unset")
    ap.add_argument("--extra-body", help="JSON merged into each OpenAI-style request (server-specific options)")
    ap.add_argument("--model-revision", help="exact weights version (e.g. a Hugging Face commit); recorded only")
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--price-in", type=float, default=0.0, help="USD per million input tokens")
    ap.add_argument("--price-out", type=float, default=0.0, help="USD per million output tokens")
    ap.add_argument("--max-usd", type=float, help="stop before estimated spend would pass this")
    ap.add_argument("--estimate", action="store_true", help="count tokens and cost; make no calls")
    ap.add_argument("--show-prompt", action="store_true", help="print the first rendered prompt and stop")
    ap.add_argument("--out", help="run directory (use runs/models/...)")
    a = ap.parse_args(argv)

    if a.split in ("test", "kc") and not prereg_is_final():
        raise SystemExit("The test and kc splits are locked until preregistration.md is marked FINAL. Use --split dev.")
    items = build_items(a.split, a.n_base, a.seed, a.variants)
    by_id = {i.incident_id: i for i in items}
    calls = list(plan_calls(items, a.formats, a.prompts, a.repeats))
    if a.show_prompt:
        system, user = build_prompt(*calls[0][:3])
        print(f"--- system ---\n{system}\n--- user ({calls[0][1]}, {calls[0][2]}) ---\n{user}")
        return 0

    tokens_in = sum(approx_tokens("\n".join(build_prompt(inc, f, p))) for inc, f, p, _ in calls)
    est_cost = (tokens_in * a.price_in + len(calls) * a.max_tokens * 0.4 * a.price_out) / 1e6
    print(f"{len(calls)} calls on {len(items)} {a.split} items; about {tokens_in / 1e6:.2f}M input tokens; "
          f"estimated cost ${est_cost:.2f} (output assumed at 40% of --max-tokens)")
    if a.estimate:
        return 0
    if not a.out:
        raise SystemExit("--out is required (a directory under runs/)")

    model = make_model(a.model, a, by_id)
    label = a.label or (a.model if a.model == "mock" else a.model.partition(":")[2])
    dest = Path(a.out)
    dest.mkdir(parents=True, exist_ok=True)
    inc_path, out_path, man_path = dest / "incidents.jsonl", dest / "outputs.jsonl", dest / "manifest.json"
    if inc_path.exists():
        if G.dataset_hash(list(read_jsonl(inc_path))) != G.dataset_hash(items):
            raise SystemExit(f"{inc_path} holds a different dataset; use a new --out")
    else:
        write_jsonl(items, inc_path)
    prompts = {p: sha("\n".join(load_prompt(p))) for p in a.prompts}
    manifest = {
        "synthetic": True, "split": a.split, "seed": a.seed, "n_base": a.n_base, "variants": a.variants,
        "dataset_sha256": G.dataset_hash(items), "model": a.model, "label": label, "provider": model.provider,
        "base_url": a.base_url, "formats": a.formats, "prompts": prompts, "repeats": a.repeats,
        "temperature": a.temperature, "max_tokens": a.max_tokens, "extra_body": a.extra_body,
        "model_revision": a.model_revision, "git_commit": git_commit(),
        "preregistration_final": prereg_is_final(), "started": datetime.now(timezone.utc).isoformat(),
        "max_tokens_field": a.max_tokens_field,
    }
    if man_path.exists() and out_path.exists():
        old = json.loads(man_path.read_text(encoding="utf-8"))
        # A resume must not mix a different model, prompt, weights or decoding policy.
        keys = ("split", "seed", "n_base", "variants", "dataset_sha256", "model", "label", "provider",
                "formats", "prompts", "repeats", "temperature", "max_tokens", "extra_body", "model_revision",
                "max_tokens_field")
        for key in keys:
            default = "max_tokens" if key == "max_tokens_field" else None
            if old.get(key, default) != manifest[key]:
                raise SystemExit(f"{man_path}: incompatible resume field {key}; use a new --out")
    else:
        man_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    done, spent = set(), 0.0
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if not row.get("error"):
                done.add(call_key(row))
            spent += row.get("cost_usd") or 0.0
    todo = [c for c in calls if (c[0].incident_id, c[1], c[2], c[3]) not in done]
    print(f"{len(done)} calls already saved; {len(todo)} to go; ${spent:.2f} spent so far")

    lock = threading.Lock()
    stop = threading.Event()
    state = {"spent": spent, "n": 0, "errors": 0}

    def run_one(call):
        inc, fmt, pid, rep = call
        if stop.is_set():
            return
        system, user = build_prompt(inc, fmt, pid)
        worst = (approx_tokens(system + user) * a.price_in + a.max_tokens * a.price_out) / 1e6
        with lock:
            if a.max_usd is not None and state["spent"] + worst > a.max_usd:
                stop.set()
                return
            state["spent"] += worst                     # reserve the worst case, settle after the call
        t0 = time.time()
        row = {"incident_id": inc.incident_id, "base_id": inc.meta["base_id"], "variant": inc.meta["variant"],
               "format": fmt, "prompt": pid, "prompt_sha256": prompts[pid], "repeat": rep, "model": label,
               "provider": model.provider, "user_sha256": sha(user)}
        try:
            reply = model(system, user, inc.incident_id)
            row.update(text=reply.text, input_tokens=reply.input_tokens, output_tokens=reply.output_tokens, error="")
        except Exception as exc:                        # saved and retried on the next run
            row.update(text="", input_tokens=None, output_tokens=None, error=str(exc)[:500])
        tin = row["input_tokens"] if row["input_tokens"] is not None else approx_tokens(system + user)
        tout = row["output_tokens"] if row["output_tokens"] is not None else approx_tokens(row["text"])
        row["cost_usd"] = round((tin * a.price_in + tout * a.price_out) / 1e6, 6) if not row["error"] else 0.0
        row["seconds"] = round(time.time() - t0, 3)
        row["time"] = datetime.now(timezone.utc).isoformat()
        with lock:
            state["spent"] += row["cost_usd"] - worst
            state["n"] += 1
            state["errors"] += bool(row["error"])
            with out_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, sort_keys=True) + "\n")
            if state["n"] % 50 == 0:
                print(f"  {state['n']}/{len(todo)} calls, {state['errors']} errors, ${state['spent']:.2f}")

    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        list(pool.map(run_one, todo))
    print(f"Saved {state['n']} calls to {out_path} ({state['errors']} errors); ${state['spent']:.2f} spent in total.")
    if stop.is_set():
        print(f"Stopped at the --max-usd cap (${a.max_usd:.2f}); rerun with a higher cap to resume.")
        return 2
    return 1 if state["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

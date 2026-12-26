"""Run a whole pre-registered plan on one machine with one GPU per model (e.g. Kaggle's 2x T4).

For each model it starts an OpenAI-compatible vLLM server on its own GPU and port, then runs the
plan's configurations one after another with firstfault.harness, writing one run directory per
configuration. Models run in parallel. Every reply is saved as it arrives, so a run stopped by the
deadline (or a lost session) resumes where it left off when started again on the same output
directory, or on a copy passed with --resume-from.

    python -m firstfault.plan_runner --plan dev-check --out runs/kaggle
    python -m firstfault.plan_runner --plan test --n-base 240 --out runs/kaggle --deadline-hours 11

Plans (configurations per model):
  smoke      dev, 2 base incidents, F2, P1                        (checks the servers start)
  dev-check  dev, 40 base incidents, F2, P1 and P2                (frozen prompts on the GPU setup)
  kc         120 base incidents, F2/P1, known-cause paired evaluation
  test       as in preregistration.md "Models": (F1, P1) on originals and order swaps; (F2, P1) and
             (F2, P2) on every item; (F3, P1) on originals and link swaps; plus 3 repeats of M1's
             (F2, P1) on the 40 dev base incidents. Needs the pre-registration to be FINAL.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import harness

MODELS = {
    # Decision 0006's M1, replaced by qwen3-4b (decision 0008); kept for the Colab notebook.
    "qwen3-8b": {"hf": "Qwen/Qwen3-8B-AWQ", "vllm": ["--quantization", "awq"],
                 "extra": '{"chat_template_kwargs": {"enable_thinking": false}}'},
    "phi4-mini": {"hf": "microsoft/Phi-4-mini-instruct", "vllm": [], "extra": "",
                  "revision": "cfbefacb99257ffa30c83adab238a50856ac3083"},
    # M1 since decision 0008: Qwen3-8B-AWQ was too slow on a T4. Same family, fp16, about 8 GB.
    "qwen3-4b": {"hf": "Qwen/Qwen3-4B", "vllm": [],
                 "revision": "1cfa9a7208912126459214e8b04321603b3df60c",
                 "extra": '{"chat_template_kwargs": {"enable_thinking": false}}'},
}
VLLM_ARGS = ["--dtype", "half", "--max-model-len", "24576", "--gpu-memory-utilization", "0.90"]


@dataclass
class Config:
    split: str
    n_base: int
    formats: list[str]
    prompts: list[str]
    variants: list[str] = field(default_factory=list)
    tag: str = ""

    def name(self, model: str) -> str:
        v = "-" + "+".join(self.variants) if self.variants else ""
        return f"{model}-{self.split}-{self.n_base}-{''.join(self.formats)}-{''.join(self.prompts)}{v}{self.tag}"


def cuda_link_env(scratch: Path = Path("/tmp/firstfault-libcuda")) -> dict[str, str]:
    """Let kernels compiled at start-up link against libcuda.

    On Kaggle, vLLM's FlashInfer kernels are compiled on first use and the link step failed with
    "cannot find -lcuda": the image has the driver's libcuda.so.1 but no unversioned libcuda.so, and
    no CUDA toolkit stub where the linker looks. Point LIBRARY_PATH at a stub if there is one, else
    at a folder with a libcuda.so link to the driver's library.
    """
    candidates = sorted(glob.glob("/usr/local/cuda*/lib64/stubs/libcuda.so") +
                        glob.glob("/usr/local/cuda*/targets/x86_64-linux/lib/stubs/libcuda.so") +
                        glob.glob("/usr/local/lib/python3*/dist-packages/nvidia/cu*/lib/stubs/libcuda.so"))
    link_dir = os.path.dirname(candidates[0]) if candidates else ""
    if not link_dir:
        real = sorted(glob.glob("/usr/lib/x86_64-linux-gnu/libcuda.so.1") + glob.glob("/usr/local/nvidia/lib64/libcuda.so.1") +
                      glob.glob("/usr/lib64/libcuda.so.1") + glob.glob("/usr/lib/wsl/lib/libcuda.so.1"))
        if not real:
            try:
                out = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True, timeout=10).stdout
                real = [line.rsplit("=>", 1)[-1].strip() for line in out.splitlines() if "libcuda.so.1 " in line]
            except Exception:
                real = []
        if not real:
            return {}
        scratch.mkdir(parents=True, exist_ok=True)
        link = scratch / "libcuda.so"
        if not link.exists():
            link.symlink_to(real[0])
        link_dir = str(scratch)
    old = os.environ.get("LIBRARY_PATH", "")
    return {"LIBRARY_PATH": link_dir + (":" + old if old else "")}


def error_lines(log: Path, limit: int = 8) -> list[str]:
    """The first distinct error lines in a server log, skipping the generic wrapper messages."""
    skip = ("Traceback", "raise ", "File \"")
    out: list[str] = []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        text = line.split(") ", 1)[-1].strip() if line.startswith("(") else line.strip()
        if any(k in text for k in ("Error", "error:", "not supported", "cannot find")) and not text.startswith(skip) \
                and "Engine core initialization failed" not in text \
                and text not in out:
            out.append(text[:300])
            if len(out) >= limit:
                break
    return out


def plan_configs(plan: str, model: str, n_base: int) -> list[Config]:
    if plan == "smoke":
        return [Config("dev", 2, ["F2"], ["P1"])]
    if plan == "speed":  # about 50 calls per model: seconds per call and valid answers, both prompts
        return [Config("dev", 4, ["F2"], ["P1", "P2"])]
    if plan == "dev-check":
        return [Config("dev", 40, ["F2"], ["P1", "P2"])]
    if plan == "kc":
        return [Config("kc", n_base, ["F2"], ["P1"])]
    if plan == "test":
        out = [Config("test", n_base, ["F2"], ["P1", "P2"]),
               Config("test", n_base, ["F1"], ["P1"], ["original", "order_swap"]),
               Config("test", n_base, ["F3"], ["P1"], ["original", "link_swap"])]
        if model.startswith("qwen3"):  # batch nondeterminism, measured on dev (pre-registration "Models")
            out += [Config("dev", 40, ["F2"], ["P1"], tag=f"-r{i}") for i in (1, 2, 3)]
        return out
    raise SystemExit(f"unknown plan {plan!r}")


def wait_for(url: str, proc: subprocess.Popen | None, seconds: float) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=5)
            return True
        except Exception:
            if proc is not None and proc.poll() is not None:
                return False
            time.sleep(3)
    return False


def model_revision(hf_id: str) -> str:
    try:
        from huggingface_hub import model_info
        return model_info(hf_id).sha
    except Exception:
        return "unknown"


def run_model(model: str, gpu: str, port: int, args, deadline: float, status: dict) -> None:
    spec = MODELS[model]
    log_dir = args.out / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    st = status[model] = {"gpu": gpu, "port": port, "runs": [], "server": "starting", "vllm_extra": args.vllm_extra}
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=gpu, **cuda_link_env())
    revision = args.revision or spec.get("revision") or model_revision(spec["hf"])
    if revision == "unknown" and args.plan == "kc" and not args.server_cmd:
        st["server"] = "unresolved weights revision; no calls started"
        return
    attempts = [args.vllm_extra] + ([args.vllm_fallback] if args.vllm_fallback else [])
    with open(log_dir / f"{model}-server.log", "w") as server_log:
        for i, extra in enumerate(attempts):
            if args.server_cmd:
                cmd = shlex.split(args.server_cmd.format(port=port, model=model, hf=spec["hf"]))
            else:
                cmd = ["vllm", "serve", spec["hf"], *VLLM_ARGS, "--port", str(port), *spec["vllm"],
                       *shlex.split(extra)]
                if revision != "unknown":
                    cmd += ["--revision", revision]
            server_log.write("$ " + " ".join(cmd) + "\n")
            server_log.flush()
            server = subprocess.Popen(cmd, stdout=server_log, stderr=subprocess.STDOUT, env=env)
            if wait_for(f"http://localhost:{port}/v1/models", server, args.server_wait):
                st["vllm_extra"] = extra
                break
            server.terminate()
            try:
                server.wait(timeout=60)
            except subprocess.TimeoutExpired:
                server.kill()
            server_log.flush()
            st["error"] = error_lines(log_dir / f"{model}-server.log")
            if i + 1 < len(attempts):
                server_log.write(f"\n--- server failed with {extra!r}; retrying with {attempts[i + 1]!r} ---\n")
        else:
            st["server"] = "failed to start (see logs/%s-server.log)" % model
            return
        try:
            if st["vllm_extra"] == args.vllm_extra:
                st["server"] = "up"
                st.pop("error", None)
            else:  # keep the first attempt's error in the summary: it says why the fallback was needed
                st["server"] = f"up with fallback flags {st['vllm_extra']!r}"
            for cfg in plan_configs(args.plan, model, args.n_base):
                run_dir = args.out / cfg.name(model)
                entry = {"run": run_dir.name, "result": "not started"}
                st["runs"].append(entry)
                if time.time() >= deadline:
                    entry["result"] = "skipped: deadline"
                    continue
                cmd_h = [sys.executable, "-m", "firstfault.harness", "--split", cfg.split, "--n-base", str(cfg.n_base),
                         "--model", f"openai:{spec['hf']}", "--label", model,
                         "--base-url", f"http://localhost:{port}/v1", "--formats", *cfg.formats,
                         "--prompts", *cfg.prompts, "--max-tokens", "1024", "--temperature", "0",
                         "--model-revision", revision, "--workers", str(args.workers), "--timeout", str(args.call_timeout),
                         "--out", str(run_dir)]
                if cfg.variants:
                    cmd_h += ["--variants", *cfg.variants]
                if spec["extra"]:
                    cmd_h += ["--extra-body", spec["extra"]]
                with open(log_dir / f"{run_dir.name}.log", "a") as hlog:
                    proc = subprocess.Popen(cmd_h, stdout=hlog, stderr=subprocess.STDOUT, cwd=args.repo)
                    entry["result"] = "running"
                    while proc.poll() is None and time.time() < deadline:
                        time.sleep(5)
                    if proc.poll() is None:
                        proc.terminate()
                        proc.wait(timeout=60)
                        entry["result"] = "stopped at deadline (resume later)"
                    else:
                        entry["result"] = "done" if proc.returncode == 0 else f"exit {proc.returncode} (some calls failed; rerun to retry)"
        finally:
            server.terminate()
            try:
                server.wait(timeout=60)
            except subprocess.TimeoutExpired:
                server.kill()


def progress_line(status: dict, out: Path, elapsed: float) -> str:
    """One line for the notebook log while a long plan runs: replies saved so far per model."""
    parts = []
    for model, st in status.items():
        runs = st.get("runs", [])
        saved = sum(count_lines(out / e["run"] / "outputs.jsonl") for e in runs)
        current = next((e["run"] for e in reversed(runs) if e["result"] == "running"), "")
        parts.append(f"{model}: server {st.get('server')}, {saved} replies saved" + (f", on {current}" if current else ""))
    return f"[{elapsed / 60:.0f} min] " + "; ".join(parts)


def run_stats(run_dir: Path) -> str:
    """Speed and validity of one run, for deciding whether a longer plan fits in a Kaggle session."""
    rows = []
    path = run_dir / "outputs.jsonl"
    if path.exists():
        rows = [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
    if not rows:
        return ""
    secs = sorted(r.get("seconds") or 0 for r in rows)
    times = sorted(r["time"] for r in rows if r.get("time"))
    span = 0.0
    if len(times) > 1:
        from datetime import datetime
        span = (datetime.fromisoformat(times[-1]) - datetime.fromisoformat(times[0])).total_seconds() / 3600
    capped = sum(1 for r in rows if (r.get("output_tokens") or 0) >= 1024)
    errors = sum(1 for r in rows if r.get("error"))
    out = f"; median {secs[len(secs) // 2]:.0f} s per call"
    if span > 0:
        out += f", {len(rows) / span:.0f} calls per hour"
    out += f", {capped} hit the token cap, {errors} call errors"
    res = run_dir / "analysis" / "results.json"
    if res.exists():
        summary = json.loads(res.read_text(encoding="utf-8")).get("summary", {})
        invalid = ", ".join(f"{k.split('|')[3]} {v['invalid']:.0f}%" for k, v in sorted(summary.items()))
        if invalid:
            out += f"; invalid: {invalid}"
    return out


def count_lines(path: Path) -> int:
    return sum(1 for _ in path.open(encoding="utf-8")) if path.exists() else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", required=True, choices=["smoke", "speed", "dev-check", "test", "kc"])
    ap.add_argument("--n-base", type=int, default=None, help="base incidents (240 for test, 120 for kc)")
    ap.add_argument("--models", nargs="+", default=["qwen3-4b", "phi4-mini"], choices=list(MODELS))
    ap.add_argument("--gpus", nargs="+", default=["0", "1"], help="one GPU id per model, in --models order")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--resume-from", type=Path, help="earlier output folder to copy in before starting")
    ap.add_argument("--deadline-hours", type=float, default=11.0, help="stop starting/continuing calls after this")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--call-timeout", type=int, default=1800,
                    help="seconds per call; a timed-out call is retried, which adds load, so keep this generous")
    ap.add_argument("--server-wait", type=float, default=1500, help="seconds to wait for each server")
    ap.add_argument("--progress-every", type=float, default=300, help="seconds between progress lines")
    ap.add_argument("--vllm-fallback", default="",
                    help='flags to retry with if the server fails to start, e.g. "--attention-backend TRITON_ATTN"')
    ap.add_argument("--vllm-extra", default="",
                    help='extra arguments for every vllm server, e.g. "--enforce-eager" (recorded in status.json)')
    ap.add_argument("--server-cmd", help="override the server command (tests); {port} {model} {hf} are filled in. Split like a POSIX shell, so write Windows paths with forward slashes")
    ap.add_argument("--revision", help="override the recorded weights revision (tests)")
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[3])
    args = ap.parse_args(argv)
    if args.n_base is None:
        args.n_base = 120 if args.plan == "kc" else 240
    if args.n_base <= 0:
        ap.error("--n-base must be positive")
    if len(args.gpus) < len(args.models):
        raise SystemExit("give one --gpus entry per model")
    if args.plan in ("test", "kc") and not harness.prereg_is_final():
        raise SystemExit("The test or kc plan needs preregistration.md marked FINAL first; nothing was started.")
    args.out.mkdir(parents=True, exist_ok=True)
    if args.resume_from and args.resume_from.exists():
        for d in args.resume_from.iterdir():
            if d.is_dir() and not (args.out / d.name).exists():
                shutil.copytree(d, args.out / d.name)
    deadline = time.time() + args.deadline_hours * 3600
    status: dict = {}
    threads = [threading.Thread(target=run_model, args=(m, g, 8000 + i, args, deadline, status))
               for i, (m, g) in enumerate(zip(args.models, args.gpus))]
    for t in threads:
        t.start()
    start = time.time()
    while any(t.is_alive() for t in threads):
        for t in threads:
            t.join(timeout=args.progress_every / max(1, len(threads)))
        if any(t.is_alive() for t in threads):
            print(progress_line(status, args.out, time.time() - start), flush=True)
    # score what exists, then write a summary
    lines = [f"# Plan `{args.plan}` (n_base {args.n_base})", ""]
    for model, st in status.items():
        lines.append(f"## {model} (GPU {st['gpu']}): server {st['server']}")
        if st.get("error"):
            lines += ["", "Likely cause, from the server log:", "```", *st["error"], "```"]
        for e in st["runs"]:
            run_dir = args.out / e["run"]
            n = count_lines(run_dir / "outputs.jsonl")
            if n:
                if args.plan == "kc":
                    subprocess.run([sys.executable, "-m", "firstfault.kc", "--n-base", str(args.n_base),
                                    "--out", str(run_dir / "analysis"), "--runs", str(run_dir)],
                                   cwd=args.repo, capture_output=True)
                else:
                    subprocess.run([sys.executable, "-m", "firstfault.analyze", str(run_dir), "--out", str(run_dir / "analysis")],
                                   cwd=args.repo, capture_output=True)
            lines.append(f"- `{e['run']}`: {e['result']}; {n} replies saved" + run_stats(run_dir))
        lines.append("")
    (args.out / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    (args.out / "status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
    print("\n".join(lines))
    complete = all(e["result"] == "done" for st in status.values() for e in st["runs"]) and \
        all(st["server"] == "up" for st in status.values())
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())

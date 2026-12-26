#!/usr/bin/env python3
"""Budget-limited, paired FirstFault KC inference via Bedrock.

Only public synthetic incidents are sent. No API calls without --execute.
Use an authorized short-lived Bedrock API key in AWS_BEARER_TOKEN_BEDROCK.
No automatic retries, no reasoning traces or secrets in outputs. A partial
run is retained as such. The ceiling applies to this output ledger, not
other callers or AWS account billing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

from firstfault import generator as G, harness, kc
from sysreason.events import write_jsonl

REGION = "us-west-2"
SOURCE_HASH = "7776df689df8d29d6478e3a6067b271bbb1e5a8f7c719356d5fbb36ed71ce47b"
CAP = 8192
# Dollars per million tokens = microdollars per token. Ergo uses US Geo.
# Charge all reported input at cache-write pricing, even cache hits;
# use a rounded-up allowance for GPT-OSS vs the reported standard price.
MODELS = {
    "amazon-ergo-1.0-bedrock": ("us.amazon.ergo-1.0", Decimal("1.375"), Decimal("3.30")),
    "openai-gpt-oss-120b-bedrock": ("openai.gpt-oss-120b-1:0", Decimal("0.20"), Decimal("0.80")),
}
BUDGET = 9_000_000  # conservative execution ledger, leaves $1 headroom on $10 approval
PROMPT = "P1"
FORMAT = "F2"
EFFORT = "medium"


def utc():
    return datetime.now(timezone.utc).isoformat()


def money(label, input_tokens, output_tokens):
    _, pin, pout = MODELS[label]
    return int((pin * input_tokens + pout * output_tokens).to_integral_value(rounding=ROUND_CEILING))


def reserve(label, system, user):
    # Byte bound plus room for provider role/message formatting and overhead.
    return money(label, len((system + user).encode("utf-8")) + 2048, CAP)


def charge(label, usage):
    # Chat Completions completion_tokens includes reasoning tokens.
    i = usage.get("prompt_tokens")
    o = usage.get("completion_tokens")
    if type(i) is not int or type(o) is not int or min(i, o) < 0:
        raise ValueError("Missing trustworthy prompt/completion usage")
    if o > CAP:
        raise ValueError("Provider exceeded requested output cap")
    return money(label, i, o)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def invoke(label, system, user, token):
    model_id = MODELS[label][0]
    payload = {
        "model": model_id,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_completion_tokens": CAP,
        "temperature": 0,
        "reasoning_effort": EFFORT,
    }
    # No redirects or retries: an ambiguous failure could already be billable.
    req = urllib.request.Request(
        f"https://bedrock-runtime.{REGION}.amazonaws.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=180) as response:
        body = json.loads(response.read())
        request_id = response.headers.get("x-amzn-requestid")
    choice = body["choices"][0]
    visible = choice["message"].get("content") or ""
    if not isinstance(visible, str):
        raise ValueError("Non-text response")
    usage = body.get("usage", {})
    # Never retain reasoning_content, chain-of-thought, auth, or raw HTTP.
    return visible, usage, choice.get("finish_reason"), request_id, body.get("model")


def dump(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def append(path, x):
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(x, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())


def read_ledger(path):
    entries = [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []
    reservations, closed = {}, {}
    for event in entries:
        key = event["key"]
        if event["event"] == "reserve":
            if key in reservations:
                raise ValueError("Duplicate reservation")
            reservations[key] = event
        elif event["event"] == "settle":
            if key not in reservations or key in closed:
                raise ValueError("Invalid settlement")
            closed[key] = event
        else:
            raise ValueError("Unknown ledger event")
    charged = sum(closed[k]["charged_microusd"] if k in closed else v["reserved_microusd"]
                  for k, v in reservations.items())
    return reservations, closed, charged


def materialize(root, closed):
    for label in MODELS:
        d = root / label
        rows = [event["row"] for event in closed.values() if event["row"]["model"] == label
                and event["row"]["split"] == "kc"]
        dest = d / "outputs.jsonl"
        temp = dest.with_suffix(".jsonl.tmp")
        temp.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
        temp.replace(dest)


def dev_items():
    # Separate dev-story fixture; no known-cause test prompts are used for smoke.
    return [G.build(G.DEV_TEMPLATES, 2, 388, "dev")[0]]


def groups(items, smoke):
    # Before test: exactly one dev API setup request per model.
    yield [(label, inc, "dev") for inc in smoke for label in MODELS]
    for ix in range(0, len(items), 3):
        triplet = items[ix:ix+3]
        assert len(triplet) == 3 and [i.meta["variant"] for i in triplet] == kc.VARIANTS
        assert len({i.meta["base_id"] for i in triplet}) == 1
        labels = list(MODELS)
        if (ix // 3) % 2:
            labels.reverse()
        yield [(label, i, "kc") for label in labels for i in triplet]


def plan(items, smoke, source):
    prompt_hash = harness.sha("\n".join(harness.load_prompt(PROMPT)))
    return {
        "source_commit": source, "synthetic": True, "dataset_sha256": G.dataset_hash(items),
        "seed": 388, "n_base": 120, "planned_test_calls": 720,
        "planned_dev_calls": 2, "prompt_sha256": prompt_hash,
        "format": FORMAT, "prompt": PROMPT, "max_completion_tokens": CAP,
        "reasoning_effort": EFFORT, "temperature": 0, "region": REGION,
        "models": {k: {"model_id": v[0], "reserve_input_price_per_million": str(v[1]),
                       "reserve_output_price_per_million": str(v[2])} for k, v in MODELS.items()},
        "ledger_ceiling_microusd": BUDGET,
        "dev_incident": smoke[0].incident_id,
        "ordering": "one dev call per model; ascending base id; alternating model order; original/cause/alive",
        "tools": "none", "retries": 0, "backend": "Bedrock Chat Completions",
    }


def prepare(root, items, meta):
    root.mkdir(parents=True, exist_ok=True)
    p = root / "plan.json"
    if p.exists():
        if json.loads(p.read_text()) != meta:
            raise ValueError("Existing run plan differs; do not mix runs or reset budget")
    else:
        dump(p, meta)
    for label, model in MODELS.items():
        d = root / label
        d.mkdir(exist_ok=True)
        write_jsonl(items, d / "incidents.jsonl")
        dump(d / "manifest.json", {
            "synthetic": True, "split": "kc", "n_base": 120, "seed": 388, "dataset_sha256": SOURCE_HASH,
            "label": label, "model": model[0], "model_revision": "provider model ID; weights revision undisclosed",
            "provider": "bedrock", "formats": [FORMAT], "prompts": {PROMPT: meta["prompt_sha256"]},
            "repeats": 1, "temperature": 0, "max_tokens": CAP, "reasoning_effort": EFFORT,
            "git_commit": meta["source_commit"], "region": REGION,
        })


def run(root, items, smoke, meta, token, call=invoke, deadline=None):
    ledger = root / "ledger.jsonl"
    prompt_hash = meta["prompt_sha256"]
    reservations, closed, spent = read_ledger(ledger)
    if set(reservations) != set(closed):
        raise ValueError("A prior ambiguous request is reserved; stop and reconcile before resuming")
    if any(v["row"].get("error") for v in closed.values()):
        raise ValueError("Prior API failure retained; stop and review rather than automatically retry")
    for group in groups(items, smoke):
        todo = []
        for label, inc, split in group:
            key = label + "|" + split + "|" + inc.incident_id
            if key in closed:
                continue
            sys_text, user = harness.build_prompt(inc, FORMAT, PROMPT)
            todo.append((key, label, inc, split, sys_text, user, reserve(label, sys_text, user)))
        if not todo:
            continue
        if deadline is not None and time.monotonic() > deadline:
            return "time_budget", spent
        # Reserve headroom for the whole matched group so budget alone will not cut a pair.
        if spent + sum(t[-1] for t in todo) > BUDGET:
            return "budget_ceiling", spent
        for key, label, inc, split, system, user, upper in todo:
            row = {
                "incident_id": inc.incident_id, "base_id": inc.meta["base_id"],
                "variant": inc.meta["variant"], "split": split, "format": FORMAT, "prompt": PROMPT,
                "repeat": 0, "model": label, "prompt_sha256": prompt_hash, "user_sha256": harness.sha(user),
                "provider": "bedrock", "time": utc(),
            }
            append(ledger, {"event": "reserve", "key": key, "reserved_microusd": upper, "at": utc()})
            t0 = time.monotonic()
            amount, stop = upper, None
            try:
                text, usage, reason, rid, served = call(label, system, user, token)
                amount = charge(label, usage)
                if amount > upper:
                    stop = "provider_usage_exceeded_reservation"
                row.update(text=text, error="", input_tokens=usage["prompt_tokens"],
                           output_tokens=usage["completion_tokens"], finish_reason=reason,
                           usage=usage, request_id=rid, served_model=served)
            except Exception as exc:
                # Don't echo a server error body, which can include account details.
                kind = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
                row.update(text="", error=kind, input_tokens=None, output_tokens=None)
                stop = "api_failure"
            row.update(seconds=round(time.monotonic() - t0, 3),
                       cost_usd=amount / 1_000_000, reserved_microusd=upper)
            event = {"event": "settle", "key": key, "charged_microusd": amount, "row": row, "at": utc()}
            append(ledger, event)
            closed[key] = event
            spent += amount
            materialize(root, closed)
            print(f"{label} {split} {inc.incident_id}: reserved-ledger $ {spent / 1_000_000:.4f}", flush=True)
            if stop:
                return stop, spent
    return "complete", spent


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--execute", action="store_true", help="authorize real paid calls for this run")
    a = p.parse_args()
    items = kc.build(120, 388)
    assert G.dataset_hash(items) == SOURCE_HASH
    smoke = dev_items()
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    meta = plan(items, smoke, source)
    if not a.execute:
        estimates = []
        for group in groups(items, smoke):
            estimates.append(sum(reserve(label, *harness.build_prompt(inc, FORMAT, PROMPT))
                                 for label, inc, _ in group))
        print(json.dumps({**meta, "dry_run": True, "first_group_reservation_usd": estimates[0] / 1e6,
                          "max_full_schedule_reservation_usd": sum(estimates) / 1e6}, indent=2))
        return 0
    token = os.environ.get("AWS_BEARER_TOKEN_BEDROCK")
    if not token:
        raise SystemExit("Set a short-lived AWS_BEARER_TOKEN_BEDROCK in the environment. No calls made.")
    a.out.mkdir(parents=True, exist_ok=True)
    lock = a.out / ".execution-lock"
    # Never launch concurrent notebook sessions against the same ledger.
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        prepare(a.out, items, meta)
        status, spent = run(a.out, items, smoke, meta, token, deadline=time.monotonic() + 8 * 3600)
        text, results = kc.models_report([a.out / label for label in MODELS], SOURCE_HASH)
        dump(a.out / "results.json", results)
        (a.out / "report.md").write_text(text + "\n")
        dump(a.out / "status.json", {"status": status, "conservative_charge_usd": spent / 1e6})
        print(status, "conservative charge USD:", spent / 1e6)
    finally:
        lock.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

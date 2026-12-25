"""FirstFault incident generator (v0).

How it works
------------
1. A *world* is a small Spark-on-YARN job: a driver plus 3-8 worker machines,
   one executor per worker, a map stage feeding a result stage.
2. A *template* writes one failure story into a *plan*: a list of planned
   events with true times and structural flags (gold group, evidence slot,
   on-chain, reveals-the-cause). Background chatter is added around it.
3. A *variant* edits the plan's structure (move, retarget, delete, insert,
   duplicate, rename). Gold labels are recomputed from the flags, never from text.
4. *render* turns a plan into a `sysreason.events.Incident` with random event
   IDs and the gold answer stored in `meta["gold"]`.

Everything is driven by `random.Random(seed)`, so a dataset rebuilds exactly.
Definitions follow TASK_SPEC.md.
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
from dataclasses import dataclass, field

from sysreason.events import Event, Incident

from .messages import BY_KEY, LOST_EXECUTOR_REASONS

ESS_PORT = 7337
WORKER_COMPONENTS = {"executor", "nodemanager", "datanode", "shuffle_service"}


# --------------------------------------------------------------------------- data


@dataclass
class P:
    """One planned event."""
    key: str
    host: str
    t: float
    v: dict = field(default_factory=dict)
    role: str = "background"     # role in THIS incident
    group: bool = False          # gold first-fault group member
    slot: int | None = None      # required-evidence slot (each slot = one causal step)
    chain: bool = False          # on the chain (allowed evidence)
    reveals: bool = False        # reveals the cause (removed or rewritten by missing-evidence)
    tag: str = ""                # template marker: loss, fetch, reason_line, task_fail, ...
    alt: bool = False            # render with alternate wording (reword test)
    uid: str = ""                # stable identity across all versions of a base incident


@dataclass
class World:
    driver: str
    hosts: list[str]             # worker hosts
    execs: dict[str, str]        # exec id -> host
    ip: dict[str, str]
    bm_port: dict[str, int]      # block-manager port per host
    app_ts: int
    app_n: int
    map_stage: int
    res_stage: int
    shuffle: int
    tid: int = 100
    clock_base: float = 0.0      # wall-clock start, shared by every version of a base incident

    def container(self, exec_id: str) -> str:
        return f"container_{self.app_ts}_{self.app_n:04d}_01_{int(exec_id) + 1:06d}"

    def next_tid(self) -> int:
        self.tid += 1
        return self.tid


@dataclass
class Plan:
    family: str
    template: str
    cause: str
    world: World
    events: list[P]
    links: list[tuple[str, dict]]          # (format, values) rendered at the end
    roles: dict                            # victim / reader / fault_machine ...
    variant: str = "original"
    factors: dict = field(default_factory=dict)
    applicable: tuple[str, ...] = ()
    stop_t: float | None = None            # when the victim stopped working (order swap must land before it)


# --------------------------------------------------------------------------- world + chatter


def make_world(rng: random.Random) -> World:
    n = rng.randint(3, 8)
    nums = rng.sample(range(1, 60), n)
    hosts = [f"host{i}" for i in nums]
    execs = {str(i + 1): h for i, h in enumerate(hosts)}
    ip = {h: f"10.0.{rng.randint(0, 9)}.{rng.randint(2, 250)}" for h in hosts}
    ip["driver"] = f"10.0.{rng.randint(0, 9)}.{rng.randint(2, 250)}"
    ms = rng.randint(0, 6)
    return World(
        driver="driver", hosts=hosts, execs=execs, ip=ip,
        bm_port={h: rng.randint(35000, 45000) for h in hosts},
        app_ts=rng.randint(1_600_000_000_000, 1_700_000_000_000), app_n=rng.randint(1, 9999),
        map_stage=ms, res_stage=ms + 1, shuffle=rng.randint(0, 9), tid=rng.randint(10, 400),
        clock_base=rng.uniform(0, 20 * 3600),
    )


def chatter(rng: random.Random, w: World, t0: float, t1: float, stop: dict[str, float] | None = None,
            density: float = 1.0) -> list[P]:
    """Routine executor work between t0 and t1. `stop` silences an executor after a time."""
    stop = stop or {}
    out: list[P] = []
    for ex, host in w.execs.items():
        t = t0 + rng.uniform(0, 2)
        while t < t1:
            if t >= stop.get(ex, float("inf")):
                break
            tid = w.next_tid()
            stage = w.map_stage if rng.random() < 0.6 else w.res_stage
            task = f"{rng.randint(0, 199)}.0"
            if rng.random() < 0.4:
                out.append(P("bg.got_task", host, t, {"tid": tid}))
            out.append(P("bg.running_task", host, t + 0.01, {"task": task, "stage": f"{stage}.0", "tid": tid}))
            if rng.random() < 0.15:
                var = rng.randint(0, 20)
                out.append(P("bg.broadcast_start", host, t + 0.02, {"var": var}))
                out.append(P("bg.broadcast_took", host, t + 0.05, {"var": var, "ms": rng.randint(3, 400)}))
            if rng.random() < 0.15:
                out.append(P("bg.stored_values", host, t + 0.1, {
                    "block": f"rdd_{rng.randint(2, 9)}_{rng.randint(0, 199)}",
                    "size": f"{rng.uniform(0.1, 90):.1f} MiB", "free": f"{rng.uniform(100, 3000):.1f} MiB"}))
            done = t + rng.uniform(0.3, 2.5)
            if done < stop.get(ex, float("inf")) and done < t1:
                out.append(P("bg.finished_task", host, done, {"task": task, "stage": f"{stage}.0", "tid": tid,
                                                              "size": rng.randint(900, 4000)}))
            t = done + rng.uniform(4.0, 12.0) / density
    return out


def _mem(rng):
    limit = rng.choice([4, 5.5, 6, 8, 11])
    used = round(limit + rng.uniform(0.05, 0.6), 1)
    return {"mem_used": f"{used} GB", "mem_limit": f"{limit} GB",
            "vmem_used": f"{round(used * 1.4, 1)} GB", "vmem_limit": f"{round(limit * 2.1, 1)} GB",
            "delta": int((used - limit) * 1e9), "pid": rng.randint(10000, 99999)}


def _fetch_values(w: World, rng: random.Random, reader: str, src: str) -> dict:
    src_host = w.execs[src]
    m, r = rng.randint(0, 199), rng.randint(0, 199)
    return {
        "src_exec": src, "src_host": src_host, "port": w.bm_port[src_host], "ip": w.ip[src_host],
        "exec": reader, "host": w.execs[reader], "task": f"{r}.0", "stage": f"{w.res_stage}.0",
        "tid": w.next_tid(), "shuffle": w.shuffle, "map_index": m, "map_id": rng.randint(1000, 9999),
        "reduce": r, "block": f"shuffle_{w.shuffle}_{m}_{r}",
    }


def _stage_values(w: World) -> dict:
    return {"stage_desc": f"ResultStage {w.res_stage}", "stage_name": "collect at Job.scala:57",
            "map_stage_desc": f"ShuffleMapStage {w.map_stage}", "map_stage_name": "map at Job.scala:42"}


LOSS_FETCH_KEYS = (("sym.fetch_failed_executor", 0.4), ("net.connect_timeout", 0.3), ("store.fetch_refused", 0.3))


def loss_fetch_key(rng: random.Random) -> str:
    """After an executor dies, readers see a plain failure, a timeout, or a refused connection."""
    x, acc = rng.random(), 0.0
    for key, p in LOSS_FETCH_KEYS:
        acc += p
        if x < acc:
            return key
    return LOSS_FETCH_KEYS[0][0]


def _fetch_chain(w: World, rng: random.Random, reader: str, src: str, t: float, first_key: str,
                 first_slot: int, first_group: bool = False) -> tuple[list[P], dict]:
    """Executor-side fetch failure + driver reaction. Returns events and the fetch values."""
    fv = _fetch_values(w, rng, reader, src)
    fv["timeout_ms"] = 120000
    ev = [
        P(first_key, w.execs[reader], t, dict(fv), role="fault" if first_group else "symptom",
          group=first_group, slot=first_slot, chain=True, tag="fetch"),
        P("sym.lost_task_fetch", w.driver, t + rng.uniform(0.05, 0.3), dict(fv), role="symptom",
          slot=first_slot + 1 if first_group else first_slot, chain=True, tag="fetch"),
    ]
    tm = ev[-1].t + rng.uniform(0.01, 0.1)
    ev.append(P("sym.marking_failed", w.driver, tm, _stage_values(w), role="symptom", chain=True))
    ev.append(P("rec.resubmit_fetch", w.driver, tm + rng.uniform(0.005, 0.05), _stage_values(w), role="recovery", chain=True))
    return ev, fv


def _loss_lines(w: World, rng: random.Random, victim: str, t: float, reason: str, reason_vals: dict,
                lost_group: bool, reveals: bool) -> list[P]:
    host = w.execs[victim]
    epoch = rng.randint(1, 9)
    rv = dict(reason_vals)
    lost = P("sym.lost_executor", w.driver, t, {"exec": victim, "host": host, "port": w.bm_port[host],
                                                "reason_kind": reason, **rv},
             role="fault" if lost_group else "symptom", group=lost_group, slot=0 if lost_group else 1,
             chain=True, reveals=reveals, tag="loss reason_line")
    return [
        lost,
        P("sym.executor_lost", w.driver, t + 0.01, {"exec": victim, "epoch": epoch}, role="symptom", slot=1,
          chain=True, tag="loss"),
        P("sym.shuffle_files_lost", w.driver, t + 0.02, {"exec": victim, "epoch": epoch}, role="symptom", slot=1,
          chain=True, tag="loss"),
    ]


# --------------------------------------------------------------------------- templates


def t_mem_yarn(rng: random.Random) -> Plan:
    """YARN kills an executor container for exceeding memory; its shuffle data is lost."""
    w = make_world(rng)
    victim, reader = rng.sample(list(w.execs), 2)
    vh = w.execs[victim]
    tf = rng.uniform(20, 40)
    ev = chatter(rng, w, 0, tf + 25, stop={victim: tf})
    if rng.random() < 0.7:
        ev.append(P("mem.not_enough_space_to_cache", vh, tf - rng.uniform(2, 10),
                    {"block": f"rdd_{rng.randint(2, 9)}_{rng.randint(0, 199)}", "size": f"{rng.randint(200, 900)}.0 MiB"},
                    role="precursor", chain=True, reveals=True))
    mem = _mem(rng)
    ev.append(P("mem.nm_pmem_kill", vh, tf, {**mem, "exec": victim}, role="fault", group=True, slot=0,
                chain=True, reveals=True))
    t2 = tf + rng.uniform(0.3, 1.0)
    ev.append(P("mem.yarn_pmem_reason", w.driver, t2, mem, role="fault", group=True, slot=0, chain=True, reveals=True))
    ev += _loss_lines(w, rng, victim, t2 + rng.uniform(0.05, 0.3), "memory", mem, lost_group=True, reveals=True)
    fc, fv = _fetch_chain(w, rng, reader, victim, t2 + rng.uniform(2, 6), loss_fetch_key(rng), first_slot=2)
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": victim}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    return Plan("memory", "mem_yarn", "memory", w, ev, links,
                {"victim": victim, "reader": reader, "fault_machine": vh},
                applicable=("order_swap", "link_swap", "missing_evidence", "red_herring", "flood", "reword_rename"),
                stop_t=tf)


def t_mem_jvm(rng: random.Random) -> Plan:
    """The executor JVM runs out of heap and exits with code 52."""
    w = make_world(rng)
    victim, reader = rng.sample(list(w.execs), 2)
    vh = w.execs[victim]
    tf = rng.uniform(20, 40)
    ev = chatter(rng, w, 0, tf + 25, stop={victim: tf})
    for _ in range(rng.randint(1, 2)):
        ev.append(P("mem.not_enough_space_to_cache", vh, tf - rng.uniform(2, 12),
                    {"block": f"rdd_{rng.randint(2, 9)}_{rng.randint(0, 199)}", "size": f"{rng.randint(200, 900)}.0 MiB"},
                    role="precursor", chain=True, reveals=True))
    tid = w.next_tid()
    ev.append(P("mem.jvm_oom", vh, tf, {"tid": tid, "task": f"{rng.randint(0, 199)}.0", "stage": f"{w.map_stage}.0"},
                role="fault", group=True, slot=0, chain=True, reveals=True))
    tl = tf + rng.uniform(0.5, 2.0)
    ev += _loss_lines(w, rng, victim, tl, "unknown", {}, lost_group=False, reveals=False)
    ev.append(P("sym.container_failed_52", w.driver, tl + rng.uniform(0.5, 2.0), {"exec": victim, "host": vh},
                role="symptom", slot=1, chain=True, reveals=True, tag="loss"))
    fc, fv = _fetch_chain(w, rng, reader, victim, tl + rng.uniform(2, 6), loss_fetch_key(rng), first_slot=2)
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": victim}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    return Plan("memory", "mem_jvm", "memory", w, ev, links, {"victim": victim, "reader": reader, "fault_machine": vh},
                applicable=("order_swap", "link_swap", "missing_evidence", "red_herring", "flood", "reword_rename"),
                stop_t=tf)


def t_net_timeout(rng: random.Random) -> Plan:
    """A reducer times out fetching shuffle data from a machine that is alive and working."""
    w = make_world(rng)
    src, reader = rng.sample(list(w.execs), 2)
    tf = rng.uniform(20, 40)
    ev = chatter(rng, w, 0, tf + 25)
    fc, fv = _fetch_chain(w, rng, reader, src, tf, "net.connect_timeout", first_slot=0, first_group=True)
    fc[0].v["timeout_ms"] = 120000
    fc[0].reveals = True
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": src}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    return Plan("network", "net_timeout", "network", w, ev, links,
                {"victim": src, "reader": reader, "fault_machine": w.execs[reader]},
                applicable=("missing_evidence", "red_herring", "flood", "reword_rename"))


def t_net_no_route(rng: random.Random) -> Plan:
    """A reducer gets 'No route to host' fetching shuffle data from a machine that is alive and working."""
    w = make_world(rng)
    src, reader = rng.sample(list(w.execs), 2)
    tf = rng.uniform(20, 40)
    ev = chatter(rng, w, 0, tf + 25)
    fc, fv = _fetch_chain(w, rng, reader, src, tf, "net.no_route", first_slot=0, first_group=True)
    fc[0].reveals = True
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": src}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    return Plan("network", "net_no_route", "network", w, ev, links,
                {"victim": src, "reader": reader, "fault_machine": w.execs[reader]},
                applicable=("missing_evidence", "red_herring", "flood", "reword_rename"))


def t_disk_full(rng: random.Random) -> Plan:
    """A task cannot write to a full local disk; it fails four times and the job aborts."""
    w = make_world(rng)
    victim = rng.choice(list(w.execs))
    vh = w.execs[victim]
    tf = rng.uniform(20, 40)
    ev = chatter(rng, w, 0, tf + 30)
    task = f"{rng.randint(0, 199)}"
    t = tf
    for attempt in range(4):
        tid = w.next_tid()
        first = attempt == 0
        ev.append(P("disk.no_space_task", vh, t, {"task": f"{task}.{attempt}", "stage": f"{w.map_stage}.0", "tid": tid},
                    role="fault" if first else "symptom", group=first, slot=0 if first else None, chain=True,
                    reveals=True, tag="task_fail"))
        ev.append(P("sym.lost_task_reason", w.driver, t + rng.uniform(0.05, 0.3),
                    {"task": f"{task}.{attempt}", "stage": f"{w.map_stage}.0", "tid": tid, "host": vh, "exec": victim,
                     "reason_kind": "disk"},
                    role="symptom", group=first, slot=0 if first else None, chain=True, reveals=True,
                    tag="task_fail reason_line"))
        t += rng.uniform(1.0, 4.0)
    ev.append(P("vis.abort_job", w.driver, t, {"task": task, "stage": f"{w.map_stage}.0"}, role="visible", slot=1,
                chain=True))
    return Plan("disk", "disk_full", "disk", w, ev, [], {"victim": victim, "fault_machine": vh},
                applicable=("missing_evidence", "red_herring", "flood", "reword_rename"))


def t_disk_nm_dirs(rng: random.Random) -> Plan:
    """The NodeManager's disk check reports the local dirs full first; tasks on that machine then fail
    four times with 'No space left on device' and the job aborts. The first report is on another component."""
    w = make_world(rng)
    victim = rng.choice(list(w.execs))
    vh = w.execs[victim]
    tf = rng.uniform(15, 35)
    ev = chatter(rng, w, 0, tf + 35)
    d = f"/mnt/yarn/nm-local-dir-{rng.randint(1, 4)}"
    ev.append(P("disk.nm_disks_failed", vh, tf, {"dir": d}, role="fault", group=True, slot=0, chain=True,
                reveals=True))
    task = f"{rng.randint(0, 199)}"
    t = tf + rng.uniform(2, 8)
    for attempt in range(4):
        tid = w.next_tid()
        ev.append(P("disk.no_space_task", vh, t, {"task": f"{task}.{attempt}", "stage": f"{w.map_stage}.0", "tid": tid},
                    role="symptom", chain=True, reveals=True, tag="task_fail"))
        ev.append(P("sym.lost_task_reason", w.driver, t + rng.uniform(0.05, 0.3),
                    {"task": f"{task}.{attempt}", "stage": f"{w.map_stage}.0", "tid": tid, "host": vh, "exec": victim,
                     "reason_kind": "disk"},
                    role="symptom", slot=1 if attempt == 0 else None, chain=True, reveals=True,
                    tag="task_fail reason_line"))
        t += rng.uniform(1.0, 4.0)
    ev.append(P("vis.abort_job", w.driver, t, {"task": task, "stage": f"{w.map_stage}.0"}, role="visible", slot=2,
                chain=True))
    return Plan("disk", "disk_nm_dirs", "disk", w, ev, [], {"victim": victim, "fault_machine": vh},
                applicable=("missing_evidence", "red_herring", "flood", "reword_rename"))


def t_preempted(rng: random.Random) -> Plan:
    """YARN preempts an executor's container; its shuffle data is lost."""
    w = make_world(rng)
    victim, reader = rng.sample(list(w.execs), 2)
    vh = w.execs[victim]
    tf = rng.uniform(20, 40)
    ev = chatter(rng, w, 0, tf + 25, stop={victim: tf})
    ev.append(P("proc.preempted", w.driver, tf, {"exec": victim, "host": vh}, role="fault", group=True, slot=0,
                chain=True, reveals=True))
    ev += _loss_lines(w, rng, victim, tf + rng.uniform(0.05, 0.3), "preempted", {}, lost_group=True, reveals=True)
    fc, fv = _fetch_chain(w, rng, reader, victim, tf + rng.uniform(2, 6), loss_fetch_key(rng), first_slot=2)
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": victim}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    return Plan("process_lost", "preempted", "process_lost", w, ev, links,
                {"victim": victim, "reader": reader, "fault_machine": vh},
                applicable=("order_swap", "link_swap", "missing_evidence", "red_herring", "flood", "reword_rename"),
                stop_t=tf)


def t_decommissioned(rng: random.Random) -> Plan:
    """The driver logs that an executor's machine is being decommissioned (an INFO line, not an error);
    the executor goes away and its shuffle data is lost."""
    w = make_world(rng)
    victim, reader = rng.sample(list(w.execs), 2)
    vh = w.execs[victim]
    tf = rng.uniform(20, 40)
    ev = chatter(rng, w, 0, tf + 25, stop={victim: tf})
    ev.append(P("proc.decommissioned", w.driver, tf, {"exec": victim, "host": vh, "port": w.bm_port[vh]},
                role="fault", group=True, slot=0, chain=True, reveals=True))
    tl = tf + rng.uniform(2, 8)
    epoch = rng.randint(1, 9)
    ev.append(P("sym.executor_lost", w.driver, tl, {"exec": victim, "epoch": epoch}, role="symptom", slot=1,
                chain=True, tag="loss"))
    ev.append(P("sym.shuffle_files_lost", w.driver, tl + 0.01, {"exec": victim, "epoch": epoch}, role="symptom",
                slot=1, chain=True, tag="loss"))
    fc, fv = _fetch_chain(w, rng, reader, victim, tl + rng.uniform(2, 6), loss_fetch_key(rng), first_slot=2)
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": victim}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    return Plan("process_lost", "decommissioned", "process_lost", w, ev, links,
                {"victim": victim, "reader": reader, "fault_machine": vh},
                applicable=("order_swap", "link_swap", "missing_evidence", "red_herring", "flood", "reword_rename"),
                stop_t=tf)


ESS_LINK = ("shuffle blocks are served by the external shuffle service on port 7337 on every machine", {})


def _ess_fetch(w: World, rng: random.Random, reader: str, src: str, t: float, first_slot: int):
    fc, fv = _fetch_chain(w, rng, reader, src, t, "store.fetch_refused", first_slot=first_slot)
    for e in fc:
        if "port" in e.v:
            e.v["port"] = ESS_PORT
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": src}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]}),
             ESS_LINK]
    return fc, links


def t_shuffle_service(rng: random.Random) -> Plan:
    """The external shuffle service on one machine fails; reads from it are refused."""
    w = make_world(rng)
    src, reader = rng.sample(list(w.execs), 2)
    sh = w.execs[src]
    tf = rng.uniform(15, 35)
    ev = chatter(rng, w, 0, tf + 30)
    ev.append(P("store.ess_aux_failed", sh, tf, {}, role="fault", group=True, slot=0, chain=True, reveals=True))
    fc, links = _ess_fetch(w, rng, reader, src, tf + rng.uniform(3, 10), first_slot=1)
    ev += fc
    return Plan("storage_service", "shuffle_service", "storage_service", w, ev, links,
                {"victim": src, "reader": reader, "fault_machine": sh},
                applicable=("order_swap", "link_swap", "missing_evidence", "red_herring", "flood", "reword_rename"))


def t_ess_register(rng: random.Random) -> Plan:
    """An executor cannot register with its machine's external shuffle service (it retries);
    reads of shuffle blocks from that machine are then refused."""
    w = make_world(rng)
    src, reader = rng.sample(list(w.execs), 2)
    sh = w.execs[src]
    tf = rng.uniform(15, 35)
    ev = chatter(rng, w, 0, tf + 30)
    for i, k in enumerate((2, 1)):
        ev.append(P("store.ess_connect", sh, tf + 5.0 * i + rng.uniform(0, 0.05), {"k": k}, role="fault" if i == 0 else "symptom",
                    group=i == 0, slot=0 if i == 0 else None, chain=True, reveals=True))
    fc, links = _ess_fetch(w, rng, reader, src, tf + rng.uniform(6, 12), first_slot=1)
    ev += fc
    return Plan("storage_service", "ess_register", "storage_service", w, ev, links,
                {"victim": src, "reader": reader, "fault_machine": sh},
                applicable=("order_swap", "link_swap", "missing_evidence", "red_herring", "flood", "reword_rename"))


def t_silent_loss(rng: random.Random) -> Plan:
    """An executor goes silent; the driver only sees missing heartbeats. The cause is not in the logs."""
    w = make_world(rng)
    victim, reader = rng.sample(list(w.execs), 2)
    tf = rng.uniform(15, 30)
    timeout = 120000
    ev = chatter(rng, w, 0, tf + 150, stop={victim: tf}, density=0.3)
    th = tf + timeout / 1000 + rng.uniform(1, 10)
    ms = int((th - tf) * 1000)
    ev.append(P("sym.no_heartbeat", w.driver, th, {"exec": victim, "ms": ms, "timeout_ms": timeout}, role="symptom",
                group=True, slot=0, chain=True, tag="loss"))
    ev += _loss_lines(w, rng, victim, th + rng.uniform(0.2, 1.0), "heartbeat", {"ms": ms}, lost_group=False, reveals=False)
    fc, fv = _fetch_chain(w, rng, reader, victim, th + rng.uniform(2, 6), loss_fetch_key(rng), first_slot=2)
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": victim}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    return Plan("cant_tell", "silent_loss", "cant_tell", w, ev, links,
                {"victim": victim, "reader": reader, "fault_machine": w.execs[victim]},
                applicable=("order_swap", "link_swap", "red_herring", "flood", "reword_rename"), stop_t=tf)


def t_rpc_lost(rng: random.Random) -> Plan:
    """The driver loses an executor with Spark's generic reason ('Remote RPC client disassociated ...').
    The logs never say why, so the cause is `cant_tell`."""
    w = make_world(rng)
    victim, reader = rng.sample(list(w.execs), 2)
    tf = rng.uniform(20, 40)
    ev = chatter(rng, w, 0, tf + 25, stop={victim: tf})
    loss = _loss_lines(w, rng, victim, tf + rng.uniform(0.5, 3.0), "unknown", {}, lost_group=True, reveals=False)
    loss[0].role = "symptom"            # a loss with no logged reason is a symptom, not a reported fault
    ev += loss
    fc, fv = _fetch_chain(w, rng, reader, victim, loss[0].t + rng.uniform(2, 6), loss_fetch_key(rng), first_slot=2)
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": victim}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    return Plan("cant_tell", "rpc_lost", "cant_tell", w, ev, links,
                {"victim": victim, "reader": reader, "fault_machine": w.execs[victim]},
                applicable=("order_swap", "link_swap", "red_herring", "flood", "reword_rename"), stop_t=tf)


def t_normal(rng: random.Random) -> Plan:
    """No failure; a few harmless warnings."""
    w = make_world(rng)
    ev = chatter(rng, w, 0, rng.uniform(30, 60))
    for _ in range(rng.randint(1, 4)):
        key, host = _pick_benign(rng, w, exclude_cause=None, level=rng.choice(["WARN", "ERROR"]), same_host=None)
        ev.append(P(key, host, rng.uniform(2, 28), _benign_values(rng, w, host), role="benign"))
    return Plan("normal", "normal_run", "no_fault", w, ev, [], {}, variant="normal_run", applicable=())


TEMPLATES = {
    "mem_yarn": t_mem_yarn, "mem_jvm": t_mem_jvm,
    "net_timeout": t_net_timeout, "net_no_route": t_net_no_route,
    "disk_full": t_disk_full, "disk_nm_dirs": t_disk_nm_dirs,
    "preempted": t_preempted, "decommissioned": t_decommissioned,
    "shuffle_service": t_shuffle_service, "ess_register": t_ess_register,
    "silent_loss": t_silent_loss, "rpc_lost": t_rpc_lost,
}

# Template-held-out split (TASK_SPEC "Splits"): one story per failure family on each side, fixed before any
# model runs. Prompts are tuned on dev stories only, so test measures transfer to unseen stories.
DEV_TEMPLATES = ["mem_jvm", "net_no_route", "disk_nm_dirs", "decommissioned", "ess_register", "rpc_lost"]
TEST_TEMPLATES = ["mem_yarn", "net_timeout", "disk_full", "preempted", "shuffle_service", "silent_loss"]
FAMILY = {"mem_yarn": "memory", "mem_jvm": "memory", "net_timeout": "network", "net_no_route": "network",
          "disk_full": "disk", "disk_nm_dirs": "disk", "preempted": "process_lost", "decommissioned": "process_lost",
          "shuffle_service": "storage_service", "ess_register": "storage_service",
          "silent_loss": "cant_tell", "rpc_lost": "cant_tell"}


# --------------------------------------------------------------------------- variants

BENIGN = {  # key -> (level, cause)
    "benign.slow_read": ("WARN", "network"), "benign.lease_renew": ("WARN", "network"),
    "benign.cache_pressure": ("WARN", "memory"), "disk.slow_write": ("WARN", "disk"),
    "net.fetch_begin_error": ("ERROR", "network"), "net.outstanding_requests": ("ERROR", "network"),
    "disk.delete_dir_error": ("ERROR", "disk"),
}


def _pick_benign(rng, w: World, exclude_cause, level, same_host):
    options = [k for k, (lv, c) in BENIGN.items() if lv == level and c != exclude_cause]
    rng.shuffle(options)
    for key in options:
        comp = BY_KEY[key].component
        if same_host is not None:
            if same_host == w.driver and comp == "driver":
                return key, same_host
            if same_host != w.driver and comp in WORKER_COMPONENTS:
                return key, same_host
            continue
        if comp == "driver":
            return key, w.driver
        return key, rng.choice(w.hosts)
    raise ValueError(f"no benign message for level={level} exclude={exclude_cause} same_host={same_host}")


def _benign_values(rng, w: World, host: str) -> dict:
    other = rng.choice([h for h in w.hosts if h != host] or w.hosts)
    return {"ms": rng.randint(31000, 65000) if rng.random() < 0.5 else rng.randint(301, 2000),
            "n": rng.randint(1, 3), "k": rng.randint(30, 90), "src_host": other, "ip": w.ip[other],
            "port": w.bm_port[other], "block": f"rdd_{rng.randint(2, 9)}_{rng.randint(0, 199)}",
            "size": f"{rng.randint(50, 400)}.0 MiB", "dir": f"/mnt/yarn/usercache/spark/appcache/blockmgr-{rng.randint(1000, 9999)}"}


def add_ambient(p: Plan, rng: random.Random) -> None:
    """0-2 harmless warnings/errors anywhere in the incident, never on the faulty or source machine.

    Real logs contain such lines, and they stop cause words from being a giveaway
    (a bag-of-words model must not solve the benchmark).
    """
    w = p.world
    avoid = {p.roles.get("fault_machine")} | {w.execs.get(p.roles.get(k)) for k in ("victim",)}
    end = max(e.t for e in p.events)
    for _ in range(rng.choice([0, 1, 1, 2])):
        for _try in range(10):
            level = rng.choice(["WARN", "ERROR"])
            cands = [h for h in w.hosts + [w.driver] if h not in avoid]
            try:
                key, host = _pick_benign(rng, w, exclude_cause=None, level=level, same_host=rng.choice(cands))
            except ValueError:
                continue
            p.events.append(P(key, host, rng.uniform(0.5, end), _benign_values(rng, w, host), role="ambient"))
            break


def _first_fault_time(p: Plan) -> float:
    return min(e.t for e in p.events if e.group)


def _shift(p: Plan, dt: float) -> None:
    for e in p.events:
        e.t += dt


def fetch_line_cause(key: str) -> str:
    """Cause reported by a fetch-failure line when the source machine is alive (TASK_SPEC 7.1-7.2):
    a timeout to a live machine is `network`; a plain failure or a refused connection does not say why."""
    return "network" if key in ("net.connect_timeout", "net.no_route") else "cant_tell"


FETCH_FOLLOWUPS = ("sym.marking_failed", "rec.resubmit_fetch")


def _on_fetch_chain(e: P) -> bool:
    return "fetch" in e.tag or e.key in FETCH_FOLLOWUPS


def _detach_original_fault(q: Plan, new_role: str) -> None:
    """Every chain line outside the fetch chain (fault group, losses, precursors, retries) stops explaining it."""
    for e in q.events:
        if (e.chain or e.group) and not _on_fetch_chain(e):
            e.group, e.slot, e.chain = False, None, False
            if e.role == "fault":
                e.role = new_role


def order_swap(p: Plan, rng: random.Random) -> Plan:
    """The fetch failure moves ~30-45 s BEFORE the original fault, while the source is still alive.

    The reference point is the earlier of the first fault and the moment the source went quiet
    (`stop_t`): for a silent loss the heartbeat timeout comes ~2 minutes after the executor stopped.
    """
    q = copy.deepcopy(p)
    t_ref = _first_fault_time(q)
    if q.stop_t is not None:
        t_ref = min(t_ref, q.stop_t)
    gap = rng.uniform(30, 45)
    if t_ref - gap < 5:
        dt = 5 - (t_ref - gap)
        _shift(q, dt)
        t_ref += dt
        if q.stop_t is not None:
            q.stop_t += dt
    t_new = t_ref - gap
    # Precursors sit 2-12 s before the fault, so they stay AFTER the moved fetch failure.
    # The wording of every line is unchanged: only times move (a pure order change).
    _detach_original_fault(q, "later_fault")   # the original fault becomes a separate, later problem
    fetch = [e for e in q.events if _on_fetch_chain(e)]
    t0 = min(e.t for e in fetch)
    for e in fetch:
        e.t = t_new + (e.t - t0)
    first = min((e for e in fetch if e.tag == "fetch"), key=lambda e: e.t)
    first.group, first.slot = True, 0
    first.role = "fault" if fetch_line_cause(first.key) != "cant_tell" else "symptom"
    for e in fetch:
        if e.key == "sym.lost_task_fetch":
            e.slot = 1
    q.cause, q.variant = fetch_line_cause(first.key), "order_swap"
    return q


def link_swap(p: Plan, rng: random.Random) -> Plan:
    """The block that failed to fetch was written by a different, healthy executor."""
    q = copy.deepcopy(p)
    w = q.world
    victim, reader = q.roles["victim"], q.roles["reader"]
    noisy = {e.host for e in q.events if e.role == "ambient"}
    healthy = [x for x in w.execs if x not in (victim, reader) and w.execs[x] not in noisy] or \
              [x for x in w.execs if x not in (victim, reader)]
    if not healthy:
        raise ValueError("link_swap needs at least 3 executors")
    h = rng.choice(healthy)
    hh = w.execs[h]
    _detach_original_fault(q, "unrelated_fault")
    fetch = sorted([e for e in q.events if e.tag == "fetch"], key=lambda e: e.t)
    for e in fetch:   # reads through the external shuffle service keep its fixed port
        port = ESS_PORT if e.v.get("port") == ESS_PORT else w.bm_port[hh]
        e.v.update({"src_exec": h, "src_host": hh, "port": port, "ip": w.ip[hh]})
    fetch[0].group, fetch[0].slot = True, 0
    for e in fetch[1:]:
        e.slot = 1
    block = fetch[0].v["block"]
    q.links = [(f, dict(v, exec=h) if "written by" in f else v) for f, v in q.links]
    assert any("written by" in f and v["exec"] == h and v["block"] == block for f, v in q.links)
    q.cause, q.variant = fetch_line_cause(fetch[0].key), "link_swap"
    return q


def missing_evidence(p: Plan, rng: random.Random) -> Plan:
    """Delete the lines that report the cause; rewrite reasons repeated downstream (TASK_SPEC 7.3)."""
    q = copy.deepcopy(p)
    keep = []
    for e in q.events:
        if e.reveals and "reason_line" in e.tag:
            e.v["reason_kind"] = "task_unknown" if e.key == "sym.lost_task_reason" else "unknown"
            e.reveals, e.group = False, False
            e.role = "symptom"
            if e.slot == 0:
                e.slot = 1
            keep.append(e)
        elif e.reveals:
            continue
        else:
            keep.append(e)
    q.events = keep
    for e in q.events:
        e.group = False
    chain = [e for e in q.events if e.chain and e.slot is not None]
    first = min(chain, key=lambda e: e.t)
    first.group = True
    q.cause, q.variant = "cant_tell", "missing_evidence"
    return q


def red_herring(p: Plan, rng: random.Random, location: str, severity: str) -> Plan:
    q = copy.deepcopy(p)
    w = q.world
    t_first = _first_fault_time(q)
    dt = rng.uniform(3, 20)
    if t_first - dt < 0.5:
        _shift(q, 0.5 - (t_first - dt))
        t_first = _first_fault_time(q)
    fm = q.roles.get("fault_machine", w.driver)
    if location == "same":
        key, host = _pick_benign(rng, w, exclude_cause=q.cause, level=severity, same_host=fm)
    else:
        others = [h for h in w.hosts + [w.driver] if h != fm]
        key, host = None, None
        for cand in rng.sample(others, len(others)):
            try:
                key, host = _pick_benign(rng, w, exclude_cause=q.cause, level=severity, same_host=cand)
                break
            except ValueError:
                continue
        if key is None:
            raise ValueError("no herring placement")
    q.events.append(P(key, host, t_first - dt, _benign_values(rng, w, host), role="herring", uid="herring"))
    q.variant, q.factors = "red_herring", {"location": location, "severity": severity}
    return q


def flood(p: Plan, rng: random.Random, size: int) -> Plan:
    """Repeat the visible symptom from other tasks (fetch failures, or failed task attempts for disk)."""
    q = copy.deepcopy(p)
    w = q.world
    if q.family == "disk":
        base = [e for e in q.events if "task_fail" in e.tag and e.key == "sym.lost_task_reason"]
    else:
        base = [e for e in q.events if e.tag == "fetch" and e.key != "sym.lost_task_fetch"]
    seed_e = min(base, key=lambda e: e.t)
    dead = {q.roles.get("victim")} if q.family in ("memory", "process_lost", "cant_tell") else set()
    readers = [x for x in w.execs if x not in dead and x != seed_e.v.get("src_exec")] or list(w.execs)
    for k in range(size):
        e = copy.deepcopy(seed_e)
        e.uid = f"{seed_e.uid}+dup{k}"
        e.t = seed_e.t + rng.uniform(0.05, 8.0)
        e.group, e.slot, e.chain, e.role = False, None, True, "symptom"
        tid = w.next_tid()
        if q.family == "disk":
            e.v.update({"tid": tid, "task": f"{rng.randint(0, 199)}.0"})
        else:
            r = rng.choice(readers)
            e.host = w.execs[r]
            e.v.update({"exec": r, "host": w.execs[r], "tid": tid, "reduce": rng.randint(0, 199)})
        q.events.append(e)
    q.variant, q.factors = "flood", {"size": size}
    return q


def reword_rename(p: Plan, rng: random.Random) -> Plan:
    """Rename machines and executors consistently; use alternate wording where the bank has it."""
    q = copy.deepcopy(p)
    w = q.world
    style = rng.choice(["ip", "worker"])
    new_names = {}
    for h in w.hosts:
        new_names[h] = (f"ip-10-0-{rng.randint(0, 9)}-{rng.randint(2, 250)}" if style == "ip"
                        else f"worker-{rng.randint(100, 999)}")
    new_names[w.driver] = "master-0" if style == "worker" else f"ip-10-0-{rng.randint(0, 9)}-{rng.randint(2, 250)}"
    perm = rng.sample(range(1, 200), len(w.execs))
    ex_map = {old: str(n) for old, n in zip(w.execs, perm)}

    def fix(vals: dict) -> dict:
        out = dict(vals)
        for k in ("host", "src_host"):
            if k in out and out[k] in new_names:
                out[k] = new_names[out[k]]
        for k in ("exec", "src_exec"):
            if k in out and out[k] in ex_map:
                out[k] = ex_map[out[k]]
        return out

    for e in q.events:
        e.host = new_names.get(e.host, e.host)
        e.v = fix(e.v)
        if BY_KEY[e.key].alt:
            e.alt = True
    q.links = [(f, fix(v)) for f, v in q.links]
    w.execs = {ex_map[x]: new_names[h] for x, h in w.execs.items()}
    w.ip = {new_names.get(h, h): ip for h, ip in w.ip.items()}
    w.bm_port = {new_names[h]: pt for h, pt in w.bm_port.items()}
    w.hosts = [new_names[h] for h in w.hosts]
    w.driver = new_names[w.driver]
    q.roles = {k: (ex_map.get(v, new_names.get(v, v))) for k, v in q.roles.items()}
    q.variant = "reword_rename"
    return q


# --------------------------------------------------------------------------- rendering


def _hhmmss(base: float, t: float) -> str:
    x = base + t
    h, rem = divmod(x, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h) % 24:02d}:{int(m):02d}:{s:06.3f}"


def render(p: Plan, rng: random.Random, incident_id: str) -> Incident:
    w = p.world
    order = sorted(range(len(p.events)), key=lambda i: (p.events[i].t, i))
    n = len(order)
    pool = range(100, 1000) if n <= 800 else range(1000, 10000)
    ids = [f"E{x}" for x in rng.sample(pool, n)]
    base = w.clock_base
    events: list[Event] = []
    gold_group, slots, allowed, precursors = [], {}, [], []
    for eid, i in zip(ids, order):
        e = p.events[i]
        m = BY_KEY[e.key]
        vals = dict(e.v)
        if "exec" in vals and "container" not in vals:
            vals["container"] = w.container(vals["exec"])
        if "host" in vals and "port" in vals and "host_port" not in vals:
            vals["host_port"] = f"{vals['host']}:{vals['port']}"
        if "reason_kind" in vals:
            vals["reason"] = LOST_EXECUTOR_REASONS[vals["reason_kind"]].format(**vals)
        text = m.render_alt(0, **vals) if e.alt else m.render(**vals)
        host = e.host
        component = m.logger()
        keep = {k: str(vals[k]) for k in ("exec", "host", "src_exec", "src_host") if k in vals}
        events.append(Event(eid, round(e.t, 3), host, component, m.level, text, m.key,
                            {"clock": _hhmmss(base, e.t), "role": e.role, "v": keep, "uid": e.uid or f"x{i}"}))
        if e.group:
            gold_group.append(eid)
        if e.slot is not None:
            slots.setdefault(e.slot, []).append(eid)
        if e.chain:
            allowed.append(eid)
        if e.role == "precursor" and e.chain:   # a detached precursor warns of a later, unrelated fault
            precursors.append(eid)
    if gold_group:
        g_slot = min(s for s, idl in slots.items() if set(idl) & set(gold_group)) if slots else 0
        slots[g_slot] = sorted(set(slots.get(g_slot, [])) | set(gold_group))
    required = [sorted(v) for _, v in sorted(slots.items())]
    links = [f.format(**v) for f, v in p.links]
    meta = {
        "synthetic": True, "family": p.family, "template": p.template, "variant": p.variant,
        "factors": p.factors,
        "gold": {"first_fault": sorted(gold_group) or ["none"], "cause": p.cause, "required": required,
                 "allowed": sorted(set(allowed) - {i for s in required for i in s}),
                 "precursors": sorted(precursors)},
    }
    return Incident(incident_id, events, links=links, meta=meta)


# --------------------------------------------------------------------------- dataset


def build(templates: list[str], n_base: int, seed: int, split: str, normal_share: float = 0.1,
          flood_sizes=(10, 50, 150)) -> list[Incident]:
    """Build base incidents round-robin over `templates`, each with all applicable variants."""
    rng = random.Random(f"{seed}:{split}")
    out: list[Incident] = []
    herring_cells = [("same", "WARN"), ("same", "ERROR"), ("other", "WARN"), ("other", "ERROR")]
    for b in range(n_base):
        name = templates[b % len(templates)]
        plan = TEMPLATES[name](rng)
        add_ambient(plan, rng)
        for i, e in enumerate(plan.events):
            e.uid = f"u{i}"
        base_id = f"{split}-{b:04d}-{name}"
        versions = [plan]
        if "order_swap" in plan.applicable:
            versions.append(order_swap(plan, rng))
        if "link_swap" in plan.applicable and len(plan.world.execs) >= 3:
            versions.append(link_swap(plan, rng))
        if "missing_evidence" in plan.applicable:
            versions.append(missing_evidence(plan, rng))
        if "red_herring" in plan.applicable:
            loc, sev = herring_cells[b % 4]
            versions.append(red_herring(plan, rng, loc, sev))
        if "flood" in plan.applicable:
            versions.append(flood(plan, rng, flood_sizes[b % len(flood_sizes)]))
        if "reword_rename" in plan.applicable:
            versions.append(reword_rename(plan, rng))
        for v in versions:
            inc = render(v, rng, f"{base_id}-{v.variant}")
            inc.meta.update({"base_id": base_id, "split": split, "seed": seed})
            out.append(inc)
    for k in range(int(round(n_base * normal_share))):
        plan = t_normal(rng)
        inc = render(plan, rng, f"{split}-n{k:03d}-normal_run")
        inc.meta.update({"base_id": inc.incident_id, "split": split, "seed": seed})
        out.append(inc)
    return out


def dataset_hash(incidents: list[Incident]) -> str:
    h = hashlib.sha256()
    for inc in incidents:
        h.update(json.dumps(inc.to_dict(), sort_keys=True).encode())
    return h.hexdigest()

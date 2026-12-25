"""Message bank: real log wording for the FirstFault generator.

Every entry records where its wording comes from:
  - "spark-3.5.3:<file>:<line>"   checked against Apache Spark v3.5.3 source
  - "hadoop-3.3.6:<file>:<line>"  checked against Apache Hadoop 3.3.6 source
  - "loghub2:<dataset>:<id>"      a Loghub-2.0 corrected template (2k sample)
  - "modeled:<note>"              plausible wording NOT checked against source

`verified` is True only for the first three kinds. The paper reports what
share of generated lines use verified wording.

Roles:
  fault      directly reports the problem that starts a chain
  precursor  warns that a problem is coming, on the same machine
  symptom    a downstream consequence (lost executor, fetch failure, ...)
  recovery   the system reacting (resubmitting a stage, re-running tasks)
  visible    what a user notices (job aborted)
  background routine INFO chatter
  benign     a warning or error that has no downstream effect
             (used for red herrings and normal runs)

Placeholders use str.format names; see PLACEHOLDERS for the full list.
"""

from __future__ import annotations

import string
from dataclasses import dataclass

ROLES = ("fault", "precursor", "symptom", "recovery", "visible", "background", "benign")

PLACEHOLDERS = {
    "app", "container", "pid", "exec", "host", "host_port", "port", "ip",
    "src_exec", "src_host", "task", "stage", "tid", "attempt", "stage_desc", "stage_name",
    "map_stage_desc", "map_stage_name", "block", "shuffle", "map_index", "map_id", "reduce",
    "mem_used", "mem_limit", "vmem_used", "vmem_limit", "delta", "ms", "timeout_ms",
    "dir", "epoch", "size", "free", "split", "var", "n", "k", "pct", "partitions", "reason",
}


@dataclass(frozen=True)
class Msg:
    key: str
    component: str          # driver | executor | nodemanager | datanode | resourcemanager | shuffle_service
    level: str              # INFO | WARN | ERROR | FATAL
    role: str
    cause: str | None       # cause tag for fault / precursor / benign lines; None otherwise
    text: str               # template with {placeholders}
    source: str
    verified: bool
    alt: tuple[str, ...] = ()   # same meaning, other wording (used by the reword test)

    def logger(self) -> str:
        """Short logger/class name as it appears in real log lines (e.g. DAGScheduler)."""
        if self.key in LOGGER_OVERRIDES:
            return LOGGER_OVERRIDES[self.key]
        if self.source.startswith(("spark-", "hadoop-")):
            return self.source.split(":", 1)[1].split(".")[0]
        return self.component

    def fields(self) -> set[str]:
        out = set()
        for t in (self.text, *self.alt):
            out |= {f for _, f, _, _ in string.Formatter().parse(t) if f}
        return out

    def render(self, **values) -> str:
        return self.text.format(**values)

    def render_alt(self, i: int, **values) -> str:
        return self.alt[i % len(self.alt)].format(**values) if self.alt else self.render(**values)


LOGGER_OVERRIDES = {
    "bg.got_task": "CoarseGrainedExecutorBackend", "bg.running_task": "Executor", "bg.finished_task": "Executor",
    "bg.broadcast_start": "TorrentBroadcast", "bg.broadcast_took": "TorrentBroadcast", "bg.stored_values": "MemoryStore",
    "bg.found_locally": "BlockManager", "bg.partition_computing": "CacheManager", "bg.input_split": "HadoopRDD",
    "bg.local_dir": "DiskBlockManager", "net.retry_connect": "Client", "benign.slow_read": "DFSClient",
    "benign.lease_renew": "LeaseRenewer", "mem.jvm_oom": "SparkUncaughtExceptionHandler",
    "proc.sigterm": "CoarseGrainedExecutorBackend", "store.ess_aux_failed": "AuxServices",
}

S = "spark-3.5.3:"
H = "hadoop-3.3.6:"

MESSAGES: tuple[Msg, ...] = (
    # ---------------- memory ----------------
    Msg("mem.nm_pmem_kill", "nodemanager", "WARN", "fault", "memory",
        "Container [pid={pid},containerID={container}] is running {delta}B beyond the 'PHYSICAL' memory limit. "
        "Current usage: {mem_used} of {mem_limit} physical memory used; {vmem_used} of {vmem_limit} virtual memory used. Killing container.",
        H + "ContainersMonitorImpl.java:853", True,
        alt=("Container [pid={pid},containerID={container}] is running beyond physical memory limits. "
             "Current usage: {mem_used} of {mem_limit} physical memory used; {vmem_used} of {vmem_limit} virtual memory used. Killing container.",)),
    Msg("mem.yarn_pmem_reason", "driver", "WARN", "fault", "memory",
        "Container killed by YARN for exceeding physical memory limits. {mem_used} of {mem_limit} physical memory used. "
        "Consider boosting spark.executor.memoryOverhead.",
        S + "YarnAllocator.scala:883", True),
    Msg("mem.jvm_oom", "executor", "ERROR", "fault", "memory",
        "Uncaught exception in thread Executor task launch worker for task {tid}: java.lang.OutOfMemoryError: Java heap space",
        "modeled:SparkUncaughtExceptionHandler + JVM OOM message on one line", False,
        alt=("Exception in task {task} in stage {stage} (TID {tid}): Java heap space",)),
    Msg("mem.not_enough_space_to_cache", "executor", "WARN", "precursor", "memory",
        "Not enough space to cache {block} in memory! (computed {size} so far)",
        S + "MemoryStore.scala:650", True),
    Msg("mem.will_not_store", "executor", "WARN", "precursor", "memory",
        "Will not store {block}", S + "MemoryStore.scala:539", True),

    # ---------------- disk ----------------
    Msg("disk.no_space_task", "executor", "ERROR", "fault", "disk",
        "Exception in task {task} in stage {stage} (TID {tid}): No space left on device",
        S + "Executor.scala:786 (+ java.io.IOException message)", True),
    Msg("disk.nm_disks_failed", "nodemanager", "ERROR", "fault", "disk",
        "Most of the disks failed. 1/1 local-dirs usable space is below configured utilization percentage/no more usable space "
        "[ {dir} : used space above threshold of 90.0% ]",
        H + "LocalDirsHandlerService.java:514,64", True),
    Msg("disk.failed_local_dir", "executor", "ERROR", "fault", "disk",
        "Failed to create local dir in {dir}. Ignoring this directory.",
        S + "DiskBlockManager.scala:257", True),
    Msg("disk.delete_dir_error", "executor", "ERROR", "benign", "disk",
        "Exception while deleting local spark dir: {dir}", S + "DiskBlockManager.scala:372", True),
    Msg("disk.slow_write", "datanode", "WARN", "benign", "disk",
        "Slow BlockReceiver write data to disk cost:{ms}ms (threshold=300ms)",
        H + "BlockReceiver.java:752", True),

    # ---------------- network ----------------
    Msg("net.connect_timeout", "executor", "ERROR", "fault", "network",
        "Failed to get block(s) from {src_host}:{port}: java.io.IOException: Connecting to {src_host}/{ip}:{port} timed out ({timeout_ms} ms)",
        S + "ShuffleBlockFetcherIterator.scala:316 + TransportClientFactory.java:291", True),
    Msg("net.no_route", "executor", "ERROR", "fault", "network",
        "Failed to get block(s) from {src_host}:{port}: java.net.NoRouteToHostException: No route to host",
        S + "ShuffleBlockFetcherIterator.scala:316 (+ JDK exception)", True),
    Msg("net.fetch_begin_error", "executor", "ERROR", "benign", "network",
        "Exception while beginning fetchBlocks",
        S + "NettyBlockTransferService.scala:157", True),
    Msg("net.retry_connect", "executor", "INFO", "benign", "network",
        "Retrying connect to server: {src_host}:{port}. Already tried {k} time(s); retry policy is "
        "RetryUpToMaximumCountWithFixedSleep(maxRetries=10, sleepTime=1000 MILLISECONDS)",
        "loghub2:Hadoop:E91", True),
    Msg("net.outstanding_requests", "executor", "ERROR", "benign", "network",
        "Still have {n} requests outstanding when connection from {src_host}/{ip}:{port} is closed",
        S + "TransportResponseHandler.java:145", True),

    # ---------------- process_lost (logged reason) ----------------
    Msg("proc.sigterm", "executor", "ERROR", "fault", "process_lost",
        "RECEIVED SIGNAL TERM", "modeled:Spark SignalUtils handler message", False),
    Msg("proc.preempted", "driver", "WARN", "fault", "process_lost",
        "Container {container} on host: {host} was preempted.",
        S + "YarnAllocator.scala:868", True),
    Msg("proc.decommissioned", "driver", "INFO", "fault", "process_lost",
        "Executor {exec} on {host_port} is decommissioned.",
        S + "TaskSchedulerImpl.scala:1089", True),

    # ---------------- storage_service ----------------
    Msg("store.ess_connect", "executor", "ERROR", "fault", "storage_service",
        "Failed to connect to external shuffle server, will retry {k} more times after waiting 5 seconds...",
        S + "BlockManager.scala:603", True),
    Msg("store.fetch_refused", "executor", "ERROR", "symptom", None,
        "Failed to get block(s) from {src_host}:{port}: java.net.ConnectException: Connection refused: {src_host}/{ip}:{port}",
        S + "ShuffleBlockFetcherIterator.scala:316 (+ JDK exception)", True),
    Msg("store.ess_aux_failed", "nodemanager", "ERROR", "fault", "storage_service",
        "Auxiliary service spark_shuffle failed: java.net.BindException: Address already in use",
        "modeled:YARN AuxServices failure for the Spark shuffle service", False),

    # ---------------- symptoms ----------------
    Msg("sym.lost_executor", "driver", "ERROR", "symptom", None,
        "Lost executor {exec} on {host_port}: {reason}", S + "TaskSchedulerImpl.scala:1092", True),
    Msg("sym.executor_lost", "driver", "INFO", "symptom", None,
        "Executor lost: {exec} (epoch {epoch})", S + "DAGScheduler.scala:2630", True),
    Msg("sym.shuffle_files_lost", "driver", "INFO", "symptom", None,
        "Shuffle files lost for executor: {exec} (epoch {epoch})", S + "DAGScheduler.scala:2657", True),
    Msg("sym.no_heartbeat", "driver", "WARN", "symptom", None,
        "Removing executor {exec} with no recent heartbeats: {ms} ms exceeds timeout {timeout_ms} ms",
        S + "HeartbeatReceiver.scala:207", True),
    Msg("sym.fetch_failed_executor", "executor", "ERROR", "symptom", None,
        "Failed to get block(s) from {src_host}:{port}", S + "ShuffleBlockFetcherIterator.scala:316", True),
    Msg("sym.lost_task_fetch", "driver", "WARN", "symptom", None,
        "Lost task {task} in stage {stage} (TID {tid}) ({host} executor {exec}): FetchFailed(BlockManagerId({src_exec}, {src_host}, {port}, None), "
        "shuffleId={shuffle}, mapIndex={map_index}, mapId={map_id}, reduceId={reduce}, message=Failed to fetch block)",
        S + "TaskSetManager.scala:885 + TaskEndReason.scala:94", True),
    Msg("sym.lost_task_reason", "driver", "WARN", "symptom", None,
        "Lost task {task} in stage {stage} (TID {tid}) ({host} executor {exec}): {reason}",
        S + "TaskSetManager.scala:885", True),
    Msg("sym.marking_failed", "driver", "INFO", "symptom", None,
        "Marking {stage_desc} ({stage_name}) as failed due to a fetch failure from {map_stage_desc} ({map_stage_name})",
        S + "DAGScheduler.scala:1971", True),
    Msg("sym.container_failed_52", "driver", "WARN", "symptom", None,
        "Container from a bad node: {container} on host: {host}. Exit status: 52. Diagnostics: Container exited with a non-zero exit code 52.",
        S + "YarnAllocator.scala:898 (exit code 52 = Spark's OOM exit code; diagnostics text modeled)", True),

    # ---------------- recovery and visible failure ----------------
    Msg("rec.resubmit_fetch", "driver", "INFO", "recovery", None,
        "Resubmitting {map_stage_desc} ({map_stage_name}) and {stage_desc} ({stage_name}) due to fetch failure",
        S + "DAGScheduler.scala:2115", True),
    Msg("rec.resubmit_failed_stages", "driver", "INFO", "recovery", None,
        "Resubmitting failed stages", S + "DAGScheduler.scala:1151", True),
    Msg("vis.abort_job", "driver", "ERROR", "visible", None,
        "Task {task} in stage {stage} failed 4 times; aborting job", S + "TaskSetManager.scala:981", True),

    # ---------------- background (routine) ----------------
    Msg("bg.got_task", "executor", "INFO", "background", None, "Got assigned task {tid}", "loghub2:Spark:E11", True),
    Msg("bg.running_task", "executor", "INFO", "background", None,
        "Running task {task} in stage {stage} (TID {tid})", "loghub2:Spark:E24", True),
    Msg("bg.finished_task", "executor", "INFO", "background", None,
        "Finished task {task} in stage {stage} (TID {tid}). {size} bytes result sent to driver", "loghub2:Spark:E9", True),
    Msg("bg.broadcast_start", "executor", "INFO", "background", None,
        "Started reading broadcast variable {var}", "loghub2:Spark:E29", True),
    Msg("bg.broadcast_took", "executor", "INFO", "background", None,
        "Reading broadcast variable {var} took {ms} ms", "loghub2:Spark:E20", True),
    Msg("bg.stored_values", "executor", "INFO", "background", None,
        "Block {block} stored as values in memory (estimated size {size}, free {free})", "loghub2:Spark:E3", True),
    Msg("bg.found_locally", "executor", "INFO", "background", None, "Found block {block} locally", "loghub2:Spark:E10", True),
    Msg("bg.partition_computing", "executor", "INFO", "background", None,
        "Partition {block} not found, computing it", "loghub2:Spark:E19", True),
    Msg("bg.input_split", "executor", "INFO", "background", None, "Input split: hdfs://{split}", "loghub2:Spark:E12", True),
    Msg("bg.local_dir", "executor", "INFO", "background", None, "Created local directory at {dir}", "loghub2:Spark:E7", True),

    # ---------------- benign warnings (red herrings, normal runs) ----------------
    Msg("benign.slow_read", "executor", "WARN", "benign", "network",
        "Slow ReadProcessor read fields took {ms}ms (threshold=30000ms); ack: seqno: {n} status: SUCCESS status: SUCCESS",
        "loghub2:Hadoop:E96", True),
    Msg("benign.lease_renew", "driver", "WARN", "benign", "network",
        "Failed to renew lease for [DFSClient_NONMAPREDUCE_{n}_1] for {k} seconds.  Will retry shortly ...",
        "loghub2:Hadoop:E44", True),
    Msg("benign.cache_pressure", "executor", "WARN", "benign", "memory",
        "Not enough space to cache {block} in memory! (computed {size} so far)",
        S + "MemoryStore.scala:650", True),
)

# Reasons that appear inside sym.lost_executor / sym.lost_task_reason
LOST_EXECUTOR_REASONS = {
    "memory": "Container killed by YARN for exceeding physical memory limits. {mem_used} of {mem_limit} physical memory used. "
              "Consider boosting spark.executor.memoryOverhead.",
    "unknown": "Remote RPC client disassociated. Likely due to containers exceeding thresholds, or network issues. "
               "Check driver logs for WARN messages.",   # spark-3.5.3: CoarseGrainedSchedulerBackend.scala:390
    "preempted": "Container {container} on host: {host} was preempted.",
    "disk": "java.io.IOException: No space left on device",
    "heartbeat": "Executor heartbeat timed out after {ms} ms",            # spark-3.5.3: HeartbeatReceiver.scala:226
    "task_unknown": "org.apache.spark.SparkException: Task failed while writing rows.",  # modeled on Spark SQL FileFormatWriter (sql module not checked); cause-agnostic
}

BY_KEY = {m.key: m for m in MESSAGES}


def by_role(role: str, cause: str | None = None) -> list[Msg]:
    return [m for m in MESSAGES if m.role == role and (cause is None or m.cause == cause)]

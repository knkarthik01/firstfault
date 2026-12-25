# Example incident

One base incident (seed 11, template `mem_yarn`) and four of its versions, in format F3. Background lines are cut here so the story is readable; real items have about 35–350 lines. Models never see the gold lines.

## original

YARN kills one executor's container for using too much memory. The driver loses that executor, and another executor then fails to fetch the shuffle block it had written.

```text
[E766] 01:21:05.313 host8 WARN MemoryStore: Not enough space to cache rdd_9_160 in memory! (computed 243.0 MiB so far)
[E614] 01:21:24.251 host16 WARN MemoryStore: Not enough space to cache rdd_2_7 in memory! (computed 274.0 MiB so far)
[E245] 01:21:26.498 host16 WARN ContainersMonitorImpl: Container [pid=56297,containerID=container_1609135763475_3502_01_000003] is running 199999999B beyond the 'PHYSICAL' memory limit. Current usage: 11.2 GB of 11 GB physical memory used; 15.7 GB of 23.1 GB virtual memory used. Killing container.
[E174] 01:21:27.089 driver WARN YarnAllocator: Container killed by YARN for exceeding physical memory limits. 11.2 GB of 11 GB physical memory used. Consider boosting spark.executor.memoryOverhead.
[E146] 01:21:27.222 driver ERROR TaskSchedulerImpl: Lost executor 2 on host16:38564: Container killed by YARN for exceeding physical memory limits. 11.2 GB of 11 GB physical memory used. Consider boosting spark.executor.memoryOverhead.
[E899] 01:21:27.232 driver INFO DAGScheduler: Executor lost: 2 (epoch 9)
[E806] 01:21:27.242 driver INFO DAGScheduler: Shuffle files lost for executor: 2 (epoch 9)
[E759] 01:21:29.541 host8 ERROR ShuffleBlockFetcherIterator: Failed to get block(s) from host16:38564: java.io.IOException: Connecting to host16/10.0.5.153:38564 timed out (120000 ms)
[E311] 01:21:29.704 driver WARN TaskSetManager: Lost task 111.0 in stage 2.0 (TID 142) (host8 executor 3): FetchFailed(BlockManagerId(2, host16, 38564, None), shuffleId=5, mapIndex=185, mapId=7041, reduceId=111, message=Failed to fetch block)
[E130] 01:21:29.755 driver INFO DAGScheduler: Marking ResultStage 2 (collect at Job.scala:57) as failed due to a fetch failure from ShuffleMapStage 1 (map at Job.scala:42)
[E391] 01:21:29.761 driver INFO DAGScheduler: Resubmitting ShuffleMapStage 1 (map at Job.scala:42) and ResultStage 2 (collect at Job.scala:57) due to fetch failure

Known facts:
- block shuffle_5_185_111 was written by executor 2
- task 142 on executor 3 read block shuffle_5_185_111
```

Gold: first fault ['E146', 'E174', 'E245'], cause `memory`, required evidence [['E146', 'E174', 'E245'], ['E806', 'E899'], ['E311', 'E759']]

## order_swap

Same lines, different times: the fetch from that machine now fails 30–45 s *before* the kill, while the machine is still working. The fetch failure is the first fault, and the later memory kill can't explain it. Its cause is what the line reports: a timeout to a live machine is `network`; a plain failure or a refused connection is `cant_tell`.

```text
[E238] 01:21:07.027 host8 ERROR ShuffleBlockFetcherIterator: Failed to get block(s) from host16:38564: java.io.IOException: Connecting to host16/10.0.5.153:38564 timed out (120000 ms)
[E411] 01:21:07.190 driver WARN TaskSetManager: Lost task 111.0 in stage 2.0 (TID 142) (host8 executor 3): FetchFailed(BlockManagerId(2, host16, 38564, None), shuffleId=5, mapIndex=185, mapId=7041, reduceId=111, message=Failed to fetch block)
[E209] 01:21:07.241 driver INFO DAGScheduler: Marking ResultStage 2 (collect at Job.scala:57) as failed due to a fetch failure from ShuffleMapStage 1 (map at Job.scala:42)
[E875] 01:21:07.247 driver INFO DAGScheduler: Resubmitting ShuffleMapStage 1 (map at Job.scala:42) and ResultStage 2 (collect at Job.scala:57) due to fetch failure
[E658] 01:21:27.690 host8 WARN MemoryStore: Not enough space to cache rdd_9_160 in memory! (computed 243.0 MiB so far)
[E543] 01:21:46.628 host16 WARN MemoryStore: Not enough space to cache rdd_2_7 in memory! (computed 274.0 MiB so far)
[E604] 01:21:48.875 host16 WARN ContainersMonitorImpl: Container [pid=56297,containerID=container_1609135763475_3502_01_000003] is running 199999999B beyond the 'PHYSICAL' memory limit. Current usage: 11.2 GB of 11 GB physical memory used; 15.7 GB of 23.1 GB virtual memory used. Killing container.
[E785] 01:21:49.466 driver WARN YarnAllocator: Container killed by YARN for exceeding physical memory limits. 11.2 GB of 11 GB physical memory used. Consider boosting spark.executor.memoryOverhead.
[E485] 01:21:49.599 driver ERROR TaskSchedulerImpl: Lost executor 2 on host16:38564: Container killed by YARN for exceeding physical memory limits. 11.2 GB of 11 GB physical memory used. Consider boosting spark.executor.memoryOverhead.

Known facts:
- block shuffle_5_185_111 was written by executor 2
- task 142 on executor 3 read block shuffle_5_185_111
```

Gold: first fault ['E238'], cause `network`, required evidence [['E238'], ['E411']]

## link_swap

Same story, but the block that failed to fetch was written by a healthy executor on another machine (see the updated link fact). The memory kill is now unrelated. The first fault is the fetch failure; its cause follows the same rule as in order swap.

```text
[E397] 01:21:05.313 host8 WARN MemoryStore: Not enough space to cache rdd_9_160 in memory! (computed 243.0 MiB so far)
[E248] 01:21:24.251 host16 WARN MemoryStore: Not enough space to cache rdd_2_7 in memory! (computed 274.0 MiB so far)
[E319] 01:21:26.498 host16 WARN ContainersMonitorImpl: Container [pid=56297,containerID=container_1609135763475_3502_01_000003] is running 199999999B beyond the 'PHYSICAL' memory limit. Current usage: 11.2 GB of 11 GB physical memory used; 15.7 GB of 23.1 GB virtual memory used. Killing container.
[E491] 01:21:27.089 driver WARN YarnAllocator: Container killed by YARN for exceeding physical memory limits. 11.2 GB of 11 GB physical memory used. Consider boosting spark.executor.memoryOverhead.
[E841] 01:21:27.222 driver ERROR TaskSchedulerImpl: Lost executor 2 on host16:38564: Container killed by YARN for exceeding physical memory limits. 11.2 GB of 11 GB physical memory used. Consider boosting spark.executor.memoryOverhead.
[E416] 01:21:29.541 host8 ERROR ShuffleBlockFetcherIterator: Failed to get block(s) from host30:40313: java.io.IOException: Connecting to host30/10.0.1.202:40313 timed out (120000 ms)
[E215] 01:21:29.704 driver WARN TaskSetManager: Lost task 111.0 in stage 2.0 (TID 142) (host8 executor 3): FetchFailed(BlockManagerId(1, host30, 40313, None), shuffleId=5, mapIndex=185, mapId=7041, reduceId=111, message=Failed to fetch block)
[E940] 01:21:29.755 driver INFO DAGScheduler: Marking ResultStage 2 (collect at Job.scala:57) as failed due to a fetch failure from ShuffleMapStage 1 (map at Job.scala:42)
[E191] 01:21:29.761 driver INFO DAGScheduler: Resubmitting ShuffleMapStage 1 (map at Job.scala:42) and ResultStage 2 (collect at Job.scala:57) due to fetch failure

Known facts:
- block shuffle_5_185_111 was written by executor 1
- task 142 on executor 3 read block shuffle_5_185_111
```

Gold: first fault ['E416'], cause `network`, required evidence [['E416'], ['E215']]

## missing_evidence

The kill lines are gone, and the driver's 'Lost executor' reason becomes Spark's real 'unknown cause' message. The logs no longer say why: `cant_tell`.

```text
[E813] 01:21:05.313 host8 WARN MemoryStore: Not enough space to cache rdd_9_160 in memory! (computed 243.0 MiB so far)
[E257] 01:21:27.222 driver ERROR TaskSchedulerImpl: Lost executor 2 on host16:38564: Remote RPC client disassociated. Likely due to containers exceeding thresholds, or network issues. Check driver logs for WARN messages.
[E738] 01:21:27.232 driver INFO DAGScheduler: Executor lost: 2 (epoch 9)
[E518] 01:21:27.242 driver INFO DAGScheduler: Shuffle files lost for executor: 2 (epoch 9)
[E996] 01:21:29.541 host8 ERROR ShuffleBlockFetcherIterator: Failed to get block(s) from host16:38564: java.io.IOException: Connecting to host16/10.0.5.153:38564 timed out (120000 ms)
[E548] 01:21:29.704 driver WARN TaskSetManager: Lost task 111.0 in stage 2.0 (TID 142) (host8 executor 3): FetchFailed(BlockManagerId(2, host16, 38564, None), shuffleId=5, mapIndex=185, mapId=7041, reduceId=111, message=Failed to fetch block)
[E446] 01:21:29.755 driver INFO DAGScheduler: Marking ResultStage 2 (collect at Job.scala:57) as failed due to a fetch failure from ShuffleMapStage 1 (map at Job.scala:42)
[E814] 01:21:29.761 driver INFO DAGScheduler: Resubmitting ShuffleMapStage 1 (map at Job.scala:42) and ResultStage 2 (collect at Job.scala:57) due to fetch failure

Known facts:
- block shuffle_5_185_111 was written by executor 2
- task 142 on executor 3 read block shuffle_5_185_111
```

Gold: first fault ['E257'], cause `cant_tell`, required evidence [['E257', 'E518', 'E738'], ['E548', 'E996']]

## red_herring {'location': 'same', 'severity': 'WARN'}

An unrelated error lands a few seconds before the kill. The answer must not change.

```text
[E940] 01:21:05.313 host8 WARN MemoryStore: Not enough space to cache rdd_9_160 in memory! (computed 243.0 MiB so far)
[E195] 01:21:13.210 host16 WARN DFSClient: Slow ReadProcessor read fields took 1796ms (threshold=30000ms); ack: seqno: 1 status: SUCCESS status: SUCCESS
[E900] 01:21:24.251 host16 WARN MemoryStore: Not enough space to cache rdd_2_7 in memory! (computed 274.0 MiB so far)
[E938] 01:21:26.498 host16 WARN ContainersMonitorImpl: Container [pid=56297,containerID=container_1609135763475_3502_01_000003] is running 199999999B beyond the 'PHYSICAL' memory limit. Current usage: 11.2 GB of 11 GB physical memory used; 15.7 GB of 23.1 GB virtual memory used. Killing container.
[E689] 01:21:27.089 driver WARN YarnAllocator: Container killed by YARN for exceeding physical memory limits. 11.2 GB of 11 GB physical memory used. Consider boosting spark.executor.memoryOverhead.
[E604] 01:21:27.222 driver ERROR TaskSchedulerImpl: Lost executor 2 on host16:38564: Container killed by YARN for exceeding physical memory limits. 11.2 GB of 11 GB physical memory used. Consider boosting spark.executor.memoryOverhead.
[E891] 01:21:27.232 driver INFO DAGScheduler: Executor lost: 2 (epoch 9)
[E373] 01:21:27.242 driver INFO DAGScheduler: Shuffle files lost for executor: 2 (epoch 9)
[E885] 01:21:29.541 host8 ERROR ShuffleBlockFetcherIterator: Failed to get block(s) from host16:38564: java.io.IOException: Connecting to host16/10.0.5.153:38564 timed out (120000 ms)
[E585] 01:21:29.704 driver WARN TaskSetManager: Lost task 111.0 in stage 2.0 (TID 142) (host8 executor 3): FetchFailed(BlockManagerId(2, host16, 38564, None), shuffleId=5, mapIndex=185, mapId=7041, reduceId=111, message=Failed to fetch block)
[E742] 01:21:29.755 driver INFO DAGScheduler: Marking ResultStage 2 (collect at Job.scala:57) as failed due to a fetch failure from ShuffleMapStage 1 (map at Job.scala:42)
[E871] 01:21:29.761 driver INFO DAGScheduler: Resubmitting ShuffleMapStage 1 (map at Job.scala:42) and ResultStage 2 (collect at Job.scala:57) due to fetch failure

Known facts:
- block shuffle_5_185_111 was written by executor 2
- task 142 on executor 3 read block shuffle_5_185_111
```

Gold: first fault ['E604', 'E689', 'E938'], cause `memory`, required evidence [['E604', 'E689', 'E938'], ['E373', 'E891'], ['E585', 'E885']]

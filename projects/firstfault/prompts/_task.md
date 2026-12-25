Below are the logs of one Apache Spark job that ran on YARN: a driver and several worker machines. Each line starts with an event ID in brackets, then the machine's clock time, the machine, the log level, and the logger. Event IDs are random labels; their order means nothing. {format_note}

Find the first fault: the earliest line that directly reports the problem behind the visible failure (a stage retried or a job aborted). Work out which machine and which data the failing work depended on, and what happened first. A loud or often-repeated error is not necessarily the cause. If several lines report the same fault event, for example a NodeManager killing a container and the driver reporting that loss, any of them is acceptable.

The cause is what the first fault line itself reports, not a deeper cause the logs do not show:
- memory: running out of memory (a container killed for exceeding memory limits, OutOfMemoryError)
- disk: a local disk full or failing (No space left on device, local dirs bad)
- network: a connection failure between two machines that are both alive, reported as a timeout or "no route to host"
- process_lost: a process ending for a logged reason other than the above (preempted, decommissioned, SIGTERM)
- storage_service: a shuffle or storage service unavailable while the reader is fine
- cant_tell: there is a failure chain, but the logs do not say what started it. This includes "Lost executor" or missing heartbeats with no logged reason, and a fetch failure from a live machine that is plain or "connection refused"
- no_fault: nothing failed

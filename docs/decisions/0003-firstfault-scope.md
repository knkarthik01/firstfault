# 0003. FirstFault scope

2026-11-01. Accepted.

The first draft framed this as "event-aware models beat text-only models". A behavioral evaluation fits better: a systematic test set with defined changes and the expected behavior for each. So:

- Question: do models follow event order and data links, or the loudest lines?
- Output: first-fault event ID, cause (including `cant_tell`), and evidence IDs.
- Six test types: three that should change the answer, three that shouldn't.
- Real-log check: Loghub Hadoop jobs with injected failures.
- Dropped for v1: fine-tuning (a different study) and a human usefulness score (can't be validated by one person).

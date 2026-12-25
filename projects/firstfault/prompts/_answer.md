Answer with one JSON object:
{"first_fault": "<event ID, or \"none\" only if the cause is no_fault>", "cause": "<one cause value>", "evidence": ["<event IDs that support the answer, one per step from the fault to the visible failure>"], "explanation": "<one or two sentences>"}
Write every event ID on its own, like E123: no brackets, time, or message text. Copy IDs exactly from the logs; never make one up. Write the cause as exactly one of these words and nothing else: memory, disk, network, process_lost, storage_service, cant_tell, no_fault. List at most five evidence IDs.

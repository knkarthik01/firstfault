# 0011. What the 120 shuffle-service items show, and the fix for the next version

2026-11-20. Follows 0009. Exploratory analysis of the test run; the registered labels and scoring are unchanged.

1. **The items.** Gold cause `cant_tell`, first fault a fetch refused on port 7337: all 120 are in the `shuffle_service` test story, 40 each of order swaps, link swaps and missing evidence. In F3 the known facts also say that 7337 is the external shuffle service on every machine.
2. **What the refusal means.** A refusal on an executor's own port says the packets got through and little else, so TASK_SPEC calls it `cant_tell`. On 7337 it says more: nothing is listening on the shuffle service's port, so the service on that machine is down, which is what `storage_service` describes. Under that reading the generator's three variants each have a defect:
   - **Order swap:** the refusal comes 30–45 s before the AuxServices failure is logged. It is the earliest sign of the same failure, so `storage_service` fits better than `cant_tell`.
   - **Link swap:** the refusal comes from the shuffle service of a machine the variant calls healthy. A healthy machine's shuffle service does not refuse connections, so the variant contradicts itself.
   - **Missing evidence:** the AuxServices line is deleted, but the refusal on 7337 still shows the service was down, so the evidence is not fully missing.
3. **What the models did.** `python -m firstfault.analyze` ("refusals by the external shuffle service"; report Table 12) shows the question does not move any result. Across all configurations, 294 valid answers named the right first fault on these items. Of those, 285 said `network`, 5 said `storage_service` and 2 said `cant_tell`. Accuracy on these items is 0–2% under the registered label, 0–2% with `storage_service`, and 0–5% accepting either. With these items relabeled `storage_service`, paired accuracy on order and link swaps stays at or below 3%. Even F3, which states the port's meaning, drew `network` from both models.
4. **Decision for this report.** Keep the registered labels (0009). The report says what the refusal means and shows the numbers above.
5. **Fix for the next version** (with a new pre-registration):
   - Label a refusal on the shuffle service's port `storage_service`.
   - In a link swap from a shuffle-service story, make the healthy machine's read fail in a way that machine can produce, such as a timeout or a plain failure, rather than a refusal.
   - In missing evidence for shuffle-service stories, replace the refusal with a fetch failure that gives no reason.

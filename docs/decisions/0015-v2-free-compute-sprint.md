# 0015: Keep the v1 study intact; validate follow-up experiments separately

Date: 2026-12-25

The published v1 repository is one squashed commit. Its internal lab notes
document pre-registration, but the public commit date is not independent
evidence of the November freeze. The new work records its protocol as a dated
append-only amendment and preserves the original dataset hash and prompts.

- The `kc` plan runs F2/P1, one reply per item, with 120 base incidents unless
  explicitly changed. The scorer verifies dataset identity, rejects duplicate
  successful replies, and reports observed/planned denominators and paired
  Wilson intervals. A partial run is not a completed evaluation.
- The audit-corrected split `audit_v2` uses a separate builder and seed. It
  repairs the short post-kill timeout, chain-to-chain distractor endpoints,
  repeated disk task attempts and ESS refused-port cause policy. It uses
  existing stories and is a synthetic construction check, not evidence of
  generalization or an independent semantic audit. The ESS policy requires F3
  link facts explicitly identifying the service port. The v1 oracle remains
  unchanged; the adapted oracle is a separate construction check.
- Local fault injection matches the target's executor ID and the newly spawned
  process group, requires the map-stage marker, and logs actual signal delivery.
  It retains failed or recovered runs. A single host and standalone Spark are
  not YARN or multi-node validation.
- No new model or real-log accuracy is attributed to the v1 paper.

Follow-up: `kc_diverse_v2` adds six compositional cells (five alternatives to
the original YARN/preemption pair), separately seeded, with a no-route
live-source counterfactual. Its reports show per-composition counts. The
construction oracle and S1 are checked, not an independent label audit.

The public-repository CI workflows are bounded one-time research-branch
runs on standard runners. The CPU pilot is explicitly quantized and the
Spark repeat workflow uses a materialized reduce expression. No paid
resources or updates to main are part of this sprint.

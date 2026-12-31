# Golden dataset for size evaluation

Frozen from the synthetic BX corpus present before the upstream removal of simulation assets.
The source is `outputs/agent-onboarding-corpus/simulation` at local commit 518bb09.
These are fictional author-written references, not hospital policy or independent user validation.

`golden.jsonl` preserves all 30 original cases. The runner selects the 17 retrieval cases with
expected source IDs and adds 6 explicit off-topic questions. `profiles.json` supplies trusted scope.
The split is deterministic by input index: index modulo 3 = 0 is test, the rest calibration.
This split is exploratory, not large enough for statistical assurance.

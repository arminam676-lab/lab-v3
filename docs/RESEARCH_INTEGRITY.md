# Research integrity safeguards (review proposal, 5 Dec 2026)

Paper research only. This branch changes no holdings, trade sizes, decisions, agent
schedules, or live Sheet. Armin must review before merge.

## Holdout
The approved 7 Dec 2026–31 Mar 2027 window remains unchanged. Training uses only
labels whose full forward paths mature before 7 Dec, including the benchmark.
Quant and macro supervised learning cannot use holdout labels; regime parameters
and their normalization are fit on pre-lock VIX only, then filter fresh VIX for
inference. Both live and backtest outcomes are excluded from calibration/votes if
their decision or benchmark endpoint crosses the lock. The manual backtest runs
on pre-lock history only. The holdout does not unlock automatically on 1 April.
Current features for inference are permitted. Retrospective revisions of input
data and other research branches remain outside these protections; review and
reconcile them separately. No predictive improvement is claimed.

## First forecasts are preserved
The original daily scores/cards are published in one batch, verified, and never
overwritten by a rerun. A partial or mixed batch stops rather than blending runs.
A new run always has its own local CSV pair and GitHub artifact. The old rows
predate this safeguard and are not reconstructed. Pushes/PRs now test only;
scheduled/main manual runs publish only on today's open session before 08:07
London (the committee's read time). Late results are research only. No new Sheet
tab is needed. The existing daily workflow serializes publication. All writers
must respect this boundary; this does not make the Sheet tamper-proof against
manual edits or unmerged older branches. A correction must be documented and
owner-approved, never replace the original.

## Register every attempt
Before testing, register the question, experiment ID, evidence source, and number
of variants. After testing, append the result even if blocked, negative, failed,
or abandoned. Do not change prior events. Register a new attempt for extra
variants; do not count reruns of the exact same reproducibility check as a new
statistical hypothesis. Keep raw licensed data and model weights out of Git.

    python -m lab.experiment_register summary
    python -m lab.experiment_register register ID --question "..." --source "..." --comparisons 1
    python -m lab.experiment_register result ID --status no_edge --evidence "..."

The initial register has three known attempts; the 1,023-stock result is owner
reported and its detailed trial count is not yet verified. All registered
comparisons, including incomplete attempts, count conservatively toward the
weekly report. The report's CLI automatically includes them; the existing
extra-trials argument is reserved for additional unregistered comparisons.
The count is a lower bound until older experiments and local logs are reconciled.
This is not a guarantee of statistical independence or a complete multiplicity correction.

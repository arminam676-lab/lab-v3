# HISTORY data-quality gate — 5 December 2026

Priority 14 (Claude gap G4). Paper-only; no new agents or schedules.

## Read-only check of the actual Sheet

All 29 HISTORY blocks were read independently, using the unformatted values,
through 4 December 2026: 15,012 dated observations. No duplicate dates,
non-finite/non-positive prices, negative volumes or missing declared fields
were found. The following are the four exceptions to the structural / large
move screen (two rejected bars, two review-only observations):

| Feed | Date | Observation | Treatment |
| --- | --- | --- | --- |
| LON:ONT | 2026-03-02 | Open 131.2, high 120.3 GBX | Quarantine the bar |
| LON:FSG | 2026-03-02 | Open 406.5, high 402 GBX | Quarantine the bar |
| NBIS | 2025-01-27 | Close fell 37.4% vs previous observation | Review, keep |
| NBIS | 2025-09-09 | Close rose 49.4% vs previous observation | Review, keep |

The first two values cannot both be correct as reported; no independently
verified correction was available here. Do not choose which field is wrong,
replace the bar with a proxy, or edit the original Sheet. Large moves may
be genuine or reflect corporate actions; the 35% screen is a diagnostic,
not evidence of an error. They are not removed merely for being extreme.

ETH and GBP/USD intentionally have close-only blocks; IGLN.L and ANT still
lack the approved daily price block. Missing fields are not invented. This
is an audit of structure and obvious inconsistencies, not independent
verification of provider prices or point-in-time adjustments.

## Code

The existing HISTORY loader validates every declared bar. Invalid dates,
ambiguous headers, inconsistent OHLC, missing declared fields, non-finite
or invalid prices/volumes, and conflicting duplicate dates are flagged.
Identical duplicates count once. Explicitly rejected dated bars retain the
session with empty numeric fields so calendar reindexing cannot make them
look like an ordinary market holiday. Close-only blocks stay close-only.

The daily jobs print a bounded quality summary and concrete GitHub Actions
warnings (including the symbol/date); a read-only detailed audit is available:

```sh
python -m lab.data.history
python -m lab.data.history --input /path/to/raw_history_grid.json
```

Quant and Macro do not use a rejected cutoff bar, and their compatible-
evidence versions advance to 0.2.2 / 0.1.2. Their features, fitted model
choices, targets and holdout dates are unchanged. Paper fills reject
invalid prices or FX. Risk and trend calculations do not turn an invalid
latest observation into a usable fresh signal.

Outcomes keep the existing v2 return convention but use IDs ending in
`|v2q1` ("v2 with quality gate 1") so earlier, unchecked calculations
cannot silently be treated as checked results. Existing older records
remain historical; the next learning run rebuilds outcomes using the
validated data. A known rejected endpoint cannot be treated as an
ordinary missing close or an excuse to invent an entry. News/fundamental
model formulas, human-call logging, the holdout and schedules are unchanged.
New weights/calibration can only use compatible evidence; old rows remain
as history. Report cards may initially have fewer eligible observations.

## Limits

This does not claim that all provider bars are correct, independently verify
splits/dividends or macro releases, or remove all price gaps (existing
calendar/fallback conventions are unchanged, including ETH's close-only
outcome fallback, which is not a genuine executable open). Subsequent
provider revisions to previously valid bars need explicit review, not silent
historical rewriting. The diagnostic warnings are in the existing Actions
logs; no additional alert task or Sheet tab was created.

Verification: reran the new parser against every actual block; exactly the
two rejected bars and two large moves above were reported. Regression tests
exercise rejection, duplicate handling, close-only safety, invalid FX,
cutoff/endpoint handling, fills and current-outcome version filtering.

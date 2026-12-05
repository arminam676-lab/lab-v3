# Holdings reconciliation — 5 December 2026

Priority 12 (Claude review gaps G5/G6). Paper trading only.

## Verified before the live holdout

Read-only comparison of the real eToro portfolio summary (28 holdings), the
Sheet's LIVE_BOOK and HISTORY headers, and the two checked-in configuration
files. All 28 canonical ticker names and units matched the broker and LIVE_BOOK;
all 28 scoring identifiers and currencies matched config/holdings.csv; all
28 instruments matched config/book_start.csv. Cash and copy-trading are ledger
items, not forecast instruments. No correction to position sizes, ticker names,
prices or starting NAV was necessary. ETORO_SNAPSHOT and YOU_RECON had headers
only; the first scheduled snapshot has not run.

The actual feed limitations are **not** ticker mismatches:

| Instrument | Approved mapping | Feed status | Treatment |
| --- | --- | --- | --- |
| IGLN.L | LON:IGLN | No daily close block | No official daily outcome/fill from this feed; gold proxy GLD is not the same instrument. |
| ANT | none | No public quote | Do not guess an alias or use a substitute. |
| ETH | CURRENCY:ETHUSD | Close only, no open/high/low/volume | Close can support valuation; existing no-trade restriction remains, no fabricated OHLCV. |
| Other 25 | As listed in holdings.csv | OHLCV headers present | This confirms structure, not historical bar completeness/quality. |

The HISTORY reference series SPY, CURRENCY:GBPUSD and NYSEARCA:GLD are not
personal holding rows. Research/staging data (including the gold broker bars
and historical universe/delisting work) are not approved inputs to paper fills
or live training. Broad research experiments must use their own explicit
manifest and historical data, not the current portfolio as their universe.
The existing seven-holding diagnostic is explicitly a hindsight sample, not
a broad test.

## Code safeguards

- `lab.universe.load_holdings` rejects duplicate canonical symbols or price
  mappings, invalid market/currency and accounting/reference/proxy inputs to
  the live cohort. Missing public mappings must be explicit.
- `lab.ledger.load_start` rejects duplicate baseline tickers. Snapshot ingestion
  rejects duplicate/blank symbols, duplicate _COMPLETE markers, and invalid
  or non-matching completion counts. It cannot silently overwrite a duplicate
  row and infer the wrong unit change.
- `lab.holdings_audit` is a read-only mapping and feed-header check. With a
  valid latest broker snapshot it lists new/missing symbols for owner review;
  absence of a complete snapshot is explicitly "not checked". It never
  changes the cohort, guesses aliases, or adds/removes trades. Actual bars
  still need the existing data-quality checks.

Manual use with the existing authenticated Sheet client:
```sh
python -m lab.holdings_audit --sheet
```

An offline audit accepts `--input` JSON containing `live_book` (bounded
LIVE_BOOK rows), `history` (the two HISTORY header rows), and optional
`broker_symbols` (a complete broker symbol list). No file containing personal
account amounts or credentials was committed.

## When the real portfolio changes

A newly bought instrument or ticker rename is a review item, not approval to
modify the locked cohort. Confirm the broker's instrument ID, the official
security/venue/currency, the exact history symbol and data eligibility. Keep
the frozen 4 Dec starting book and 7 Dec–31 Mar holdout intact. Record any
owner-approved future universe change and evaluate it separately.

The existing YOU book continues to record real-account changes and
YOU_RECON flags unmatched symbols. This patch does not change Armin's pending
decision about stricter treatment of unrecognized symbols in inferred YOU
trades; a new symbol might be a purchase or an alias, so review it before
interpreting the reconciliation. Do not silently treat either as confirmed.
No new agent, schedule, Sheet tab, price feed or trade was created.

# Reviewed annual issuer accounts

Snapshot prepared 2026-12-05 from original public issuer financial statements and SEC
20-F filings. This is a small, manually reviewed complement to SEC XBRL, **not** a
comprehensive point-in-time fundamental dataset. Each row links to its source, records
the public release/filing date and fiscal year end, and expresses all figures in
individual units of the stated reporting currency. No prices or private staging data
are required. Do not change an original observation to a later restatement with an
earlier announcement date.

The seven issuers are Rolls-Royce, Oxford Nanopore, Legal & General, Foresight Group,
Man Group, TSMC and Nebius. The UK issuers had no configured SEC path; the two
foreign SEC filers had incomplete/stale coverage in the earlier engine. The engine
still checks its existing sources and prefers a newer usable annual period. It does
not combine individual items from different sources. No new scheduled data collector
is required. Review again when new annual results are published; the 550-day age
limit still applies. Missing credentials do not block the reviewed sources.

## Accounting limitations

- The same five company-account signals and existing weights are used. No earnings
  surprise, new signal, or assumption of predictive power is introduced.
- For insurers and asset managers, gross profit is not comparable to industrial
  gross profit. It is left blank. Regulatory assets, insurance liabilities and
  operating cash flows also make the other ratios less comparable across sectors.
- Nebius underwent material divestment/restructuring; total assets and consolidated
  profit/cash-flow changes are not equivalent to organic operating performance.
  Gross profit is omitted rather than mixing continuing and discontinued scopes.
- Gold ETC and cryptocurrency holdings do not receive company-account scores.
  A company without verified public annual accounts remains NO_DATA.
- The engine's cross-sectional ranks change as coverage expands. Version 0.4 uses
  a separate learning-policy ID so earlier fundamental and house results do not
  masquerade as evidence for the new rank universe. All prior records are retained.

This import is for prospective coverage and controlled engine testing. It does
not validate forecasts, imply an edge, create probabilities without calibration,
or justify a historical backfill of the daily production table.

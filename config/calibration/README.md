# Calibration files

One file per engine, e.g. `macro.json`, made by the back-test (`lab/learning/backtest.py`)
ONLY for an engine it graded READY. The back-test never writes here by itself: it puts the
file in its download (`outputs/backtest/calibration/`), and a person reviews the report and
copies the file here in a commit. That review is the safety step.

While a file is here, the daily run turns that engine's RAW points into a tested probability
(status OK). It only does this if the file's `engine_version` matches the engine that wrote
the row. Change an engine's version and its old file stops being used until it's back-tested again.

Empty folder = every engine stays exactly as it is today.

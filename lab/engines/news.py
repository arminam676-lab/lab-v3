"""News engine v0.1: a fixed formula over the news forms the ChatGPT agent fills in.

The agent reads the news and adds one row per story to the Sheet's NEWS_FORMS tab, choosing
only from fixed answers (it never writes a number of its own). This code turns the forms into
a score with a formula that is the same every day:

  story value = direction (+1 good, -1 bad, 0 neutral)
              x magnitude (1 small, 2 medium, 3 large)
              x novelty (NEW 1.0, REPEAT 0.3)
              x not-yet-priced (NO 1.0, PARTLY 0.5, YES 0.2)
              x agent confidence (HIGH 1.0, MEDIUM 0.7, LOW 0.4)
              x age decay (0.7 per day since publication)
  stock news score = sum over its stories from the last 7 days, published before the scoring date
  points = 50 + 8 x score, kept between 0 and 100

A timely complete run receipt is required. Missing or partial runs are explicitly NO_DATA.
Stocks with no stories get no score (NO_DATA), not a neutral 50. Status RAW: the formula's
points are not yet a tested probability. Badly filled rows are skipped and counted.
Research basis: Lopez-Lira & Tang (headline scores by GPT-class models predict next-day returns).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from lab.engines.base import Engine
from lab.news_receipts import FORM_COLUMNS, completion, form_available, rows_from_grid
WINDOW_DAYS = 7
DECAY = 0.7
DIRECTION = {"GOOD": 1.0, "BAD": -1.0, "NEUTRAL": 0.0}
MAGNITUDE = {"1": 1.0, "2": 2.0, "3": 3.0}
NOVELTY = {"NEW": 1.0, "REPEAT": 0.3}
PRICED = {"NO": 1.0, "PARTLY": 0.5, "YES": 0.2}
CONFIDENCE = {"HIGH": 1.0, "MEDIUM": 0.7, "LOW": 0.4}
EVENT_TYPES = {"EARNINGS", "GUIDANCE", "ANALYST", "M&A", "PRODUCT", "REGULATORY", "LEGAL",
               "MANAGEMENT", "MACRO", "OTHER"}


def fetch_news_data() -> tuple[list[dict], list[dict]]:
    from lab.health import COLUMNS as LOG_COLUMNS
    from lab.sheet_writer import SheetsClient
    client = SheetsClient()
    # Read receipt first. The agent publishes it only after writing/verifying forms.
    logs = rows_from_grid(client.get("RUN_LOG_V3!A:G"), LOG_COLUMNS, "RUN_LOG_V3")
    grid = client.get("NEWS_FORMS!A:N")
    if len(grid) > 5000:
        raise RuntimeError("NEWS_FORMS exceeds the supported read limit")
    forms = rows_from_grid(grid, FORM_COLUMNS, "NEWS_FORMS")
    return forms, logs


def parse_time(s: str) -> datetime | None:
    s = str(s).strip().replace("Z", "+00:00")
    for fmt in (None, "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.fromisoformat(s) if fmt is None else datetime.strptime(s, fmt)
        except ValueError:
            continue
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return None


def story_value(form: dict, cutoff_end: datetime) -> tuple[float | None, str]:
    """Value of one story at the cutoff, or (None, why) if the row is unusable or out of window."""
    u = {k: str(form.get(k, "")).strip().upper() for k in
         ("direction", "magnitude", "novelty", "already_priced", "confidence", "event_type")}
    published = parse_time(form.get("published_utc", ""))
    if published is None:
        return None, "bad published_utc"
    if published >= cutoff_end:
        return None, "after cutoff"
    age = (cutoff_end - published).total_seconds() / 86400
    if age > WINDOW_DAYS:
        return None, "too old"
    try:
        v = (DIRECTION[u["direction"]] * MAGNITUDE[u["magnitude"]] * NOVELTY[u["novelty"]]
             * PRICED[u["already_priced"]] * CONFIDENCE[u["confidence"]])
    except KeyError as missing:
        return None, f"bad value in {missing}"
    if u["event_type"] not in EVENT_TYPES:
        return None, "bad event_type"
    return v * DECAY ** int(age), ""


class NewsEngine(Engine):
    name = "news"
    version = "0.2.0"

    def __init__(self, forms: list[dict] | None = None, receipts: list[dict] | None = None,
                 now: datetime | None = None):
        self._forms, self._receipts, self._now = forms, receipts, now

    def score(self, asof_date: str, holdings: list[dict]) -> list[dict]:
        day = date.fromisoformat(asof_date)
        cutoff = day - timedelta(days=1)
        cutoff_end = datetime.combine(day, datetime.min.time(), timezone.utc)
        known = {h["ticker"].upper() for h in holdings}

        def unavailable(why):
            return [self.row(asof_date, h["ticker"], "NO_DATA", data_cutoff=cutoff.isoformat(),
                             reason=why) for h in holdings]

        snapshot_time = self._now or datetime.now(timezone.utc)
        if self._forms is None:
            try:
                forms, logs = fetch_news_data()
            except Exception as exc:
                return unavailable(f"news reader data unavailable: {type(exc).__name__}")
        else:
            forms, logs = self._forms, self._receipts or []
        receipt, why = completion(logs, day, known, snapshot_time)
        if receipt is None:
            return unavailable(why)
        # Count all newly appended rows, including stories published today that
        # cannot enter today's score. A partial write cannot pass as a complete run.
        batch = [f for f in forms if f.get("agent_run_id") == receipt["run_id"]]
        fields = {"direction": DIRECTION, "magnitude": MAGNITUDE, "novelty": NOVELTY,
                  "already_priced": PRICED, "confidence": CONFIDENCE, "event_type": EVENT_TYPES}
        if (len(batch) != receipt["rows_added"]
                or any(not form_available(f, receipt["completed"]) or f.get("ticker") not in known
                       or any(str(f.get(k, "")).strip().upper() not in allowed for k, allowed in fields.items())
                       for f in batch)
                or len({f.get("form_id") for f in batch}) != len(batch)):
            return unavailable("news reader receipt does not match verified form batch")
        ids = [f.get("form_id") for f in forms if f.get("form_id")]
        if len(ids) != len(set(ids)):
            return unavailable("duplicate news form IDs; review required")
        totals: dict[str, list[float]] = {}
        top: dict[str, tuple[float, str]] = {}
        bad = 0
        for f in forms:
            if not form_available(f, receipt["completed"]):
                bad += 1
                continue
            t = str(f.get("ticker", "")).strip().upper()
            if t not in known:
                bad += 1 if t else 0
                continue
            v, why = story_value(f, cutoff_end)
            if v is None:
                bad += 1 if why.startswith("bad") else 0
                continue
            totals.setdefault(t, []).append(v)
            if t not in top or abs(v) > abs(top[t][0]):
                top[t] = (v, str(f.get("headline", ""))[:80])
        rows = []
        for h in holdings:
            t = h["ticker"]
            vals = totals.get(t.upper())
            if not vals:
                rows.append(self.row(asof_date, t, "NO_DATA", data_cutoff=cutoff.isoformat(),
                                     reason=f"news reader completed {len(known)}/{len(known)}; no eligible news forms in the last {WINDOW_DAYS} days"))
                continue
            s = sum(vals)
            pts = round(min(100.0, max(0.0, 50 + 8 * s)), 1)
            rows.append(self.row(
                asof_date, t, "RAW", raw=pts, data_cutoff=cutoff.isoformat(),
                reason=(f"points {pts:.0f}/100 from {len(vals)} stories (score {s:+.2f}); biggest: "
                        f"'{top[t.upper()][1]}'; {bad} unusable form rows skipped; not yet a probability")))
        return rows

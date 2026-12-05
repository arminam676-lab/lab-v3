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

Stocks with no stories get no score (NO_DATA), not a neutral 50. Status RAW: the formula's
points are not yet a tested probability. Badly filled rows are skipped and counted.
Research basis: Lopez-Lira & Tang (headline scores by GPT-class models predict next-day returns).
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

from lab.engines.base import Engine

SHEET_ID = "1gc2JbgAA8K1rLSeurSlKhzizz3kpRO_zx266AsQplC4"
WINDOW_DAYS = 7
DECAY = 0.7
DIRECTION = {"GOOD": 1.0, "BAD": -1.0, "NEUTRAL": 0.0}
MAGNITUDE = {"1": 1.0, "2": 2.0, "3": 3.0}
NOVELTY = {"NEW": 1.0, "REPEAT": 0.3}
PRICED = {"NO": 1.0, "PARTLY": 0.5, "YES": 0.2}
CONFIDENCE = {"HIGH": 1.0, "MEDIUM": 0.7, "LOW": 0.4}
EVENT_TYPES = {"EARNINGS", "GUIDANCE", "ANALYST", "M&A", "PRODUCT", "REGULATORY", "LEGAL",
               "MANAGEMENT", "MACRO", "OTHER"}


def fetch_forms(token: str | None = None) -> list[dict]:
    token = token or os.environ.get("GOOGLE_ACCESS_TOKEN", "")
    if not token:
        raise RuntimeError("no Google login token (GOOGLE_ACCESS_TOKEN)")
    rng = urllib.parse.quote("NEWS_FORMS!A1:N5000")
    req = urllib.request.Request(f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}/values/{rng}",
                                 headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        values = json.load(r).get("values", [])
    if not values:
        return []
    head = [h.strip() for h in values[0]]
    return [dict(zip(head, list(row) + [""] * (len(head) - len(row)))) for row in values[1:]]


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
    version = "0.1.0"

    def __init__(self, forms: list[dict] | None = None):
        self._forms = forms   # tests pass forms in; live runs read the Sheet

    def score(self, asof_date: str, holdings: list[dict]) -> list[dict]:
        forms = self._forms if self._forms is not None else fetch_forms()
        cutoff = date.fromisoformat(asof_date) - timedelta(days=1)
        cutoff_end = datetime.combine(date.fromisoformat(asof_date), datetime.min.time(), timezone.utc)
        known = {h["ticker"].upper() for h in holdings}
        totals: dict[str, list[float]] = {}
        top: dict[str, tuple[float, str]] = {}
        bad = 0
        for f in forms:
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
                                     reason=f"no news forms in the last {WINDOW_DAYS} days"))
                continue
            s = sum(vals)
            pts = round(min(100.0, max(0.0, 50 + 8 * s)), 1)
            rows.append(self.row(
                asof_date, t, "RAW", raw=pts, data_cutoff=cutoff.isoformat(),
                reason=(f"points {pts:.0f}/100 from {len(vals)} stories (score {s:+.2f}); biggest: "
                        f"'{top[t.upper()][1]}'; {bad} unusable form rows skipped; not yet a probability")))
        return rows

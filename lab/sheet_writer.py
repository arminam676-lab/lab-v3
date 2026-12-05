"""Write a day's ENGINE_SCORES rows into the Sheet's ENGINE_SCORES tab.

Rules:
- The tab's header must match the shared format exactly, or nothing is written.
- Live forecasts are first-write-only; the general writer can still update accounting and diagnostic rows.
- New rows go directly after the last filled row (no blank rows).
- After writing, every row is read back and compared; any mismatch fails the run.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

from lab.schema import COLUMNS

SHEET_ID = "1gc2JbgAA8K1rLSeurSlKhzizz3kpRO_zx266AsQplC4"
TAB = "ENGINE_SCORES"


def _col(n: int) -> str:
    return chr(ord("A") + n - 1)


class SheetsClient:
    def __init__(self, token: str | None = None, sheet_id: str = SHEET_ID):
        self.token = token or os.environ.get("GOOGLE_ACCESS_TOKEN", "")
        if not self.token:
            raise RuntimeError("no Google login token (GOOGLE_ACCESS_TOKEN)")
        self.base = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}"

    def _call(self, url: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET",
                                     headers={"Authorization": f"Bearer {self.token}",
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    def get(self, a1: str) -> list[list]:
        q = urllib.parse.urlencode({"valueRenderOption": "UNFORMATTED_VALUE"})
        return self._call(f"{self.base}/values/{urllib.parse.quote(a1)}?{q}").get("values", [])

    def ensure_rows(self, tab: str, needed: int) -> None:
        """Add empty rows to a tab when the writes would go past its last row."""
        meta = self._call(f"{self.base}?fields=sheets.properties")
        for sh in meta.get("sheets", []):
            p = sh["properties"]
            if p["title"] == tab and p["gridProperties"]["rowCount"] < needed:
                extra = needed - p["gridProperties"]["rowCount"] + 1000
                self._call(f"{self.base}:batchUpdate", {"requests": [{"appendDimension": {
                    "sheetId": p["sheetId"], "dimension": "ROWS", "length": extra}}]})

    def append(self, a1: str, values: list[list]) -> None:
        """Server-side append after the last row of the table: two writers cannot pick the same rows."""
        q = urllib.parse.urlencode({"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"})
        self._call(f"{self.base}/values/{urllib.parse.quote(a1)}:append?{q}", {"values": values})

    def put_many(self, updates: list[tuple[str, list[list]]]) -> None:
        body = {"valueInputOption": "RAW", "data": [{"range": a1, "values": v} for a1, v in updates]}
        self._call(f"{self.base}/values:batchUpdate", body)


def _cell(v):
    return "" if v is None else v


def _same(a, b) -> bool:
    """Equal as numbers if both are numbers (the Sheet returns 55 for 55.0), else as text."""
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return str(a) == str(b)


def _forecast_plan(client, tab, columns, rows, id_key):
    """Preflight a complete single-day batch without changing any cells."""
    last_col = _col(len(columns))
    grid = client.get(f"{tab}!A1:{last_col}")
    if not grid or [str(h).strip() for h in grid[0]] != columns:
        raise RuntimeError(f"{tab} header does not match; forecasts not published")
    ids = [str(r.get(id_key, "")) for r in rows]
    days = {str(r.get("asof_date", "")) for r in rows}
    runs = {str(r.get("run_id", "")) for r in rows}
    if not ids or "" in ids or len(ids) != len(set(ids)) or len(days) != 1 or "" in days or len(runs) != 1 or "" in runs:
        raise RuntimeError(f"{tab}: invalid single-day forecast batch")
    day = next(iter(days))
    old = [r for r in grid[1:] if r and str(r[0]).strip()
           and (str(r[0]).startswith(day + "|") or (len(r) > 1 and str(r[1]) == day))]
    if old:
        if len(old) != len(ids) or {str(r[0]) for r in old} != set(ids):
            raise RuntimeError(f"{tab}: partial or changed forecast batch for {day}; preserve originals, review manually")
        run_col = columns.index("run_id")
        old_runs = {str(r[run_col]) if len(r) > run_col else "" for r in old}
        if len(old_runs) != 1 or "" in old_runs:
            raise RuntimeError(f"{tab}: mixed or missing original run IDs; review manually")
        return None, old, next(iter(old_runs))
    values = [[_cell(r[c]) for c in columns] for r in rows]
    first = len(grid) + 1
    return (f"{tab}!A{first}:{last_col}{first + len(values) - 1}", values), None, next(iter(runs))


def _verify_forecast(client, tab, columns, expected):
    grid = client.get(f"{tab}!A1:{_col(len(columns))}")
    by_id = {}
    for row in grid[1:]:
        if row and str(row[0]).strip():
            by_id.setdefault(str(row[0]), []).append(row)
    for row in expected:
        matches = by_id.get(str(row[0]), [])
        actual = (list(matches[0]) + [""] * len(columns))[:len(columns)] if len(matches) == 1 else None
        if actual is None or not all(_same(g, w) for g, w in zip(actual, row)):
            raise RuntimeError(f"{tab}: original forecast verification failed for {row[0]}")


def write_scores(rows: list[dict], client=None) -> dict:
    """Legacy single-table caller, also first-write-only. Live runner uses both tables together."""
    client = client or SheetsClient()
    update, old, _ = _forecast_plan(client, TAB, COLUMNS, rows, "row_id")
    if old is not None:
        _verify_forecast(client, TAB, COLUMNS, old)
        return {"added": 0, "updated": 0, "preserved": len(old)}
    if hasattr(client, "ensure_rows"):
        client.ensure_rows(TAB, int(update[0].split(":")[-1].lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")))
    client.put_many([update])
    _verify_forecast(client, TAB, COLUMNS, update[1])
    return {"added": len(rows), "updated": 0, "preserved": 0}


def publish_forecasts(scores: list[dict], cards: list[dict], client=None) -> dict:
    """Publish both tables in one Sheets batch; preserve the first complete day's forecast.

    The daily workflow serializes writers. A partial/mixed day fails closed; it
    must not be repaired by blending forecasts from different runs. No new tab
    or schema is required. Later runs remain separate CSV artifacts.
    """
    from lab.combiner import CARD_COLUMNS
    if {r["asof_date"] for r in scores} != {r["asof_date"] for r in cards}:
        raise RuntimeError("score and card days differ")
    if {r["ticker"] for r in scores} != {r["ticker"] for r in cards}:
        raise RuntimeError("score and card holding sets differ")
    client = client or SheetsClient()
    plans = [(TAB, COLUMNS, *_forecast_plan(client, TAB, COLUMNS, scores, "row_id")),
             ("CARDS", CARD_COLUMNS, *_forecast_plan(client, "CARDS", CARD_COLUMNS, cards, "card_id"))]
    if len({p[4] for p in plans}) != 1 or len({p[2] is None for p in plans}) != 1:
        raise RuntimeError("ENGINE_SCORES and CARDS form a partial or mixed run; no forecasts changed")
    if plans[0][2] is None:
        for tab, columns, _, old, _ in plans:
            _verify_forecast(client, tab, columns, old)
        return {"added": 0, "preserved": len(scores) + len(cards)}
    if hasattr(client, "ensure_rows"):
        for tab, _, (rng, _), _, _ in plans:
            client.ensure_rows(tab, int(rng.split(":")[-1].lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")))
    client.put_many([p[2] for p in plans])
    for tab, columns, (_, expected), _, _ in plans:
        _verify_forecast(client, tab, columns, expected)
    return {"added": len(scores) + len(cards), "preserved": 0}


def write_rows(tab: str, columns: list[str], rows: list[dict], id_key: str, client=None) -> dict:
    if tab in (TAB, "CARDS"):
        raise RuntimeError("live forecast tables require the first-write-only publisher")
    client = client or SheetsClient()
    last_col = _col(len(columns))
    header = client.get(f"{tab}!A1:{last_col}1")
    if not header or [str(h).strip() for h in header[0]] != columns:
        raise RuntimeError(f"{tab} header does not match the shared format; nothing written")
    col_a = client.get(f"{tab}!A2:A")
    existing = {str(r[0]): i + 2 for i, r in enumerate(col_a) if r and str(r[0]).strip()}
    last = 1 + len(col_a)
    updates, new = [], []
    for r in rows:
        values = [[_cell(r[c]) for c in columns]]
        if r[id_key] in existing:
            n = existing[r[id_key]]
            updates.append((f"{tab}!A{n}:{last_col}{n}", values))
        else:
            new.append(values[0])
    ids = [str(r[id_key]) for r in rows]
    if len(ids) != len(set(ids)):
        raise RuntimeError(f"{tab}: duplicate {id_key} in one write; nothing written")
    if updates:
        client.put_many(updates)
    if new:
        if hasattr(client, "append"):      # real Sheet: atomic append, safe if another job writes too
            client.append(f"{tab}!A1:{last_col}", new)
        else:                              # in-memory test stand-ins
            start = last + 1
            client.put_many([(f"{tab}!A{start}:{last_col}{start + len(new) - 1}", new)])

    # read back and compare every row; an ID that now appears twice means another writer collided
    back = client.get(f"{tab}!A2:{last_col}")
    by_id: dict[str, list] = {}
    for b in back:
        if b and str(b[0]).strip():
            by_id.setdefault(str(b[0]), []).append(b)
    bad = []
    for r in rows:
        matches = by_id.get(str(r[id_key]), [])
        want = [_cell(r[c]) for c in columns]
        got = (list(matches[0]) + [""] * len(columns))[:len(columns)] if len(matches) == 1 else None
        if got is None or not all(_same(g, w) for g, w in zip(got, want)):
            bad.append(r[id_key])
    if bad:
        raise RuntimeError(f"{tab}: read-back mismatch for {len(bad)} rows, e.g. {bad[:3]}")
    return {"updated": len(rows) - len(new), "added": len(new)}

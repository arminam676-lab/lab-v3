"""Write a day's ENGINE_SCORES rows into the Sheet's ENGINE_SCORES tab.

Rules:
- The tab's header must match the shared format exactly, or nothing is written.
- A row whose row_id is already in the tab is overwritten in place (re-runs never duplicate).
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
LAST_COL = chr(ord("A") + len(COLUMNS) - 1)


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


def write_scores(rows: list[dict], client=None) -> dict:
    client = client or SheetsClient()
    header = client.get(f"{TAB}!A1:{LAST_COL}1")
    if not header or [str(h).strip() for h in header[0]] != COLUMNS:
        raise RuntimeError(f"{TAB} header does not match the shared format; nothing written")
    col_a = client.get(f"{TAB}!A2:A")
    existing = {str(r[0]): i + 2 for i, r in enumerate(col_a) if r and str(r[0]).strip()}
    last = 1 + len(col_a)
    updates, new = [], []
    for r in rows:
        values = [[_cell(r[c]) for c in COLUMNS]]
        if r["row_id"] in existing:
            n = existing[r["row_id"]]
            updates.append((f"{TAB}!A{n}:{LAST_COL}{n}", values))
        else:
            new.append(values[0])
    if new:
        start = last + 1
        updates.append((f"{TAB}!A{start}:{LAST_COL}{start + len(new) - 1}", new))
    client.put_many(updates)

    # read back and compare every row
    back = client.get(f"{TAB}!A2:{LAST_COL}")
    by_id = {str(b[0]): b for b in back if b}
    bad = []
    for r in rows:
        got = by_id.get(r["row_id"])
        want = [_cell(r[c]) for c in COLUMNS]
        got = (list(got) + [""] * len(COLUMNS))[:len(COLUMNS)] if got else None
        if got is None or not all(_same(g, w) for g, w in zip(got, want)):
            bad.append(r["row_id"])
    if bad:
        raise RuntimeError(f"read-back mismatch for {len(bad)} rows, e.g. {bad[:3]}")
    return {"updated": len(rows) - len(new), "added": len(new)}

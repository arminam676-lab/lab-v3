from lab.engines.news import NewsEngine, story_value, parse_time

HOLD = [{"ticker": "NVDA"}, {"ticker": "BP.L"}, {"ticker": "PFE"}]


def form(**kw):
    f = {"form_id": "x", "published_utc": "2026-12-03T14:00:00Z", "ticker": "NVDA", "headline": "h",
         "event_type": "EARNINGS", "direction": "GOOD", "magnitude": "2", "novelty": "NEW",
         "already_priced": "NO", "confidence": "HIGH"}
    f.update(kw)
    return f


def test_formula():
    end = parse_time("2026-12-04")
    assert story_value(form(), end) == (2.0, "")
    assert story_value(form(direction="BAD", already_priced="YES"), end)[0] == -0.4
    assert story_value(form(published_utc="2026-12-01T14:00:00Z"), end)[0] == 2.0 * 0.7 ** 2


def test_time_rules_and_bad_rows():
    end = parse_time("2026-12-04")
    assert story_value(form(published_utc="2026-12-04T08:00:00Z"), end) == (None, "after cutoff")
    assert story_value(form(published_utc="2026-11-20"), end) == (None, "too old")
    assert story_value(form(direction="GREAT"), end)[1].startswith("bad")
    assert story_value(form(event_type="RUMOUR"), end) == (None, "bad event_type")


def test_engine_rows():
    forms = [form(), form(direction="BAD", magnitude="1", ticker="BP.L"), form(ticker="ZZZ"),
             form(direction="??")]
    rows = {r["ticker"]: r for r in NewsEngine(forms=forms).score("2026-12-04", HOLD)}
    assert rows["NVDA"]["status"] == "RAW" and rows["NVDA"]["raw_score"] == 66.0
    assert rows["BP.L"]["raw_score"] == 42.0 and rows["NVDA"]["prob_beat_spy_20d"] is None
    assert rows["PFE"]["status"] == "NO_DATA" and rows["PFE"]["raw_score"] is None
    assert "2 unusable" in rows["NVDA"]["reason"]

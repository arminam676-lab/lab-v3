from lab.market_calendar import uk_open, us_open


def test_holidays():
    assert us_open("2026-12-07") and uk_open("2026-12-07")
    assert not us_open("2026-12-25") and not uk_open("2026-12-25")
    assert us_open("2026-12-28") and not uk_open("2026-12-28")      # UK Boxing Day moved to Monday
    assert not us_open("2026-11-26") and uk_open("2026-11-26")      # US Thanksgiving
    assert not us_open("2026-12-05")                                 # Saturday

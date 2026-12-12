from lab.orders import ORDER_COLUMNS, committee_size_pct, load_rules, make_orders, size_pct

R = load_rules()
DAY = "2026-12-07"


def card(t, hs, vol):
    return {"asof_date": DAY, "ticker": t, "house_score": hs, "vol_20d_pct": vol}


CARDS = {"LLY": card("LLY", 69.4, 28.8), "TSM": card("TSM", 77.1, 82.5), "NBIS": card("NBIS", 83.3, 169.2),
         "PFE": card("PFE", 19.5, 22.2), "BP.L": card("BP.L", 34.6, 20.8)}
MKT = {"BP.L": "LSE"}
TRADE = set(CARDS)


def test_size_examples_shown_to_armin():
    assert round(size_pct(69.4, 28.8, 3, R)[0], 1) == 1.2
    assert round(size_pct(77.1, 82.5, 3, R)[0], 1) == 1.0
    assert round(size_pct(83.3, 169.2, 3, R)[0], 1) == 1.0      # calm floor 0.5
    assert round(size_pct(69.4, 28.8, 1, R)[0], 1) == 0.4       # below minimum
    assert size_pct(100, 5, 3, R)[0] == 3.0                     # capped at 3%


def run(decisions, weights=None, cash=5000.0, nav=113757.0, book="ENGINES_ONLY"):
    return make_orders(decisions, CARDS, weights or {"PFE": 4.1, "BP.L": 5.3, "LLY": 10.1}, nav, cash,
                       MKT, TRADE, DAY, "T", book=book, rules=R)


def test_good_buy_and_trim():
    o = run([{"ticker": "LLY", "action": "ADD", "conviction": 3},
             {"ticker": "PFE", "action": "TRIM", "conviction": 2}])
    assert [x["status"] for x in o] == ["PENDING_FILL", "PENDING_FILL"]
    assert o[0]["trade_usd"] > 0 and o[1]["trade_usd"] < 0
    assert all(set(x) == set(ORDER_COLUMNS) for x in o)


def test_rejections():
    o = run([{"ticker": "LLY", "action": "ADD", "conviction": 1}])
    assert o[0]["status"] == "REJECTED" and "minimum" in o[0]["reject_reason"]
    o = run([{"ticker": "PFE", "action": "ADD", "conviction": 3}])
    assert "disagrees" in o[0]["reject_reason"]
    o = run([{"ticker": "XYZ", "action": "BUY", "conviction": 3}])
    assert "no card" in o[0]["reject_reason"]
    o = run([{"ticker": "LLY", "action": "ADD", "conviction": 3}], cash=100)
    assert "not enough cash" in o[0]["reject_reason"]
    o = run([{"ticker": "LLY", "action": "ADD", "conviction": 3}, {"ticker": "TSM", "action": "BUY", "conviction": 3},
             {"ticker": "NBIS", "action": "BUY", "conviction": 3}], cash=10000)
    assert o[2]["status"] == "REJECTED" and "more than 2" in o[2]["reject_reason"]
    o = run([{"ticker": "LLY", "action": "ADD", "conviction": 3}], weights={"LLY": 14.9})
    assert "minimum" in o[0]["reject_reason"]                    # only 0.1% room left under the 15% cap


def test_exit_sells_everything_and_pays_uk_costs():
    o = run([{"ticker": "BP.L", "action": "EXIT", "conviction": 1}])
    assert o[0]["status"] == "PENDING_FILL" and o[0]["trade_pct"] == -5.3
    assert o[0]["est_cost_usd"] == round(5.3 / 100 * 113757.0 * 0.1 / 100, 2)


# --- committee v2 (rules V3.1): conviction-led sizing, may go against the house score ---

def test_committee_size_ignores_house_score():
    assert committee_size_pct(30, 3, R)[0] == 3.0                # full base at calm 1
    assert committee_size_pct(30, 2, R)[0] == 2.0
    assert committee_size_pct(30, 1, R)[0] == 1.0
    assert committee_size_pct(120, 3, R)[0] == 1.5               # calm 0.5 for very jumpy stocks
    assert committee_size_pct(None, 2, R)[0] == 2.0              # no volatility known -> calm 1


def test_committee_can_act_against_the_score():
    o = run([{"ticker": "PFE", "action": "ADD", "conviction": 2}], book="COMMITTEE")
    assert o[0]["status"] == "PENDING_FILL" and o[0]["signal"] == 1.0
    o = run([{"ticker": "PFE", "action": "ADD", "conviction": 2}], book="ENGINES_ONLY")
    assert "disagrees" in o[0]["reject_reason"]                  # maths-only book unchanged


def test_committee_keeps_the_hard_rules():
    o = run([{"ticker": "LLY", "action": "ADD", "conviction": 3}], weights={"LLY": 14.9}, book="COMMITTEE")
    assert "minimum" in o[0]["reject_reason"]                    # 15% cap still binds
    o = run([{"ticker": "LLY", "action": "ADD", "conviction": 3}], cash=100, book="COMMITTEE")
    assert "not enough cash" in o[0]["reject_reason"]
    o = run([{"ticker": "XYZ", "action": "BUY", "conviction": 3}], book="COMMITTEE")
    assert "no card" in o[0]["reject_reason"]


def test_committee_buy_shrinks_to_cash():
    o = run([{"ticker": "LLY", "action": "ADD", "conviction": 3}], cash=1500, book="COMMITTEE")
    assert o[0]["status"] == "PENDING_FILL" and "reduced to fit cash" in o[0]["reject_reason"]
    assert o[0]["trade_usd"] + o[0]["est_cost_usd"] <= 1500
    o = run([{"ticker": "LLY", "action": "ADD", "conviction": 3}], cash=300, book="COMMITTEE")
    assert o[0]["status"] == "REJECTED" and "not enough cash" in o[0]["reject_reason"]   # under 0.5% minimum

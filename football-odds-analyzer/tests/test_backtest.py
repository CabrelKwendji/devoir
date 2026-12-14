from datetime import date

from scraper.leagues import LeagueInfo
from scraper.parsers import DatedResult, MatchResult
from tools.backtest import _standings, simulate

LEAGUE = LeagueInfo(path="x/y", name="Ligue Test", country="Testland", tier=1)


def res(day, home, hg, ag, away, odds=None, mid=None):
    return DatedResult(date.fromisoformat(day), MatchResult(mid or f"{home[:4]}{away[:4]}", "Finished", home, away, hg, ag), odds)


HISTORY = [
    res("2026-11-01", "Alpha", 3, 0, "Gamma"), res("2026-11-01", "Beta", 1, 1, "Delta"),
    res("2026-11-08", "Delta", 0, 2, "Alpha"), res("2026-11-08", "Gamma", 2, 2, "Beta"),
    res("2026-11-15", "Alpha", 1, 0, "Beta"), res("2026-11-15", "Delta", 0, 1, "Gamma"),
]


def test_standings_from_results():
    t = _standings(HISTORY)
    assert t["Alpha"]["rank"] == 1 and t["Alpha"]["pts"] == 9 and t["Alpha"]["played"] == 3
    assert t["Delta"]["rank"] == 4


def test_simulate_uses_only_past_matches_and_thresholds():
    matches = HISTORY + [
        res("2026-11-22", "Alpha", 2, 0, "Delta", [1.25, 6.0, 11.0], "AlDe0001"),   # retenu
        res("2026-11-22", "Beta", 1, 1, "Gamma", [2.10, 3.3, 3.4], "BeGa0001"),     # hors seuils
        res("2026-11-23", "Alpha", 0, 0, "Gamma", [1.30, 5.5, 9.0], "AlGa0002"),    # hors période
    ]
    rows = simulate(LEAGUE, matches, date(2026, 11, 20), date(2026, 11, 22))
    assert len(rows) == 1
    r = rows[0]
    assert r["favorite"] == "Alpha" and r["fav_result"] == "V" and r["final"] == "2-0"
    # Alpha : 1er, 9 pts, 3 victoires (6-0) ; Delta : 4e, 1 pt
    assert r["statuses"] == {"Classement": "favorable", "Forme": "favorable", "H2H": "neutre"}
    assert r["risk"] == "sûr" and r["pre"]["fav_gf3"] == 6 and r["pre"]["fav_ga3"] == 0
    assert 0.7 < r["implied"] < 0.8

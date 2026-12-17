from analysis.risk import PROFILE_MID, PROFILE_NA, PROFILE_RISKY, PROFILE_SAFE, ULTRA_LABEL, is_ultra_safe, risk_profile


def sports(fav_form, out_form, fav_rank=2, out_rank=15, h2h=None):
    return {"fav": {"rank": fav_rank, "points": 20, "played": 10, "form": fav_form},
            "out": {"rank": out_rank, "points": 8, "played": 10, "form": out_form},
            "h2h": h2h}


W, D, L = {"gf": 2, "ga": 0}, {"gf": 1, "ga": 1}, {"gf": 0, "ga": 3}


def test_safe_profile():
    r = risk_profile(1.35, sports([W, W, D], [L, D, L]))
    assert r["profile"] == PROFILE_SAFE and r["signals"] == []


def test_risky_high_odds_and_weak_defence():
    r = risk_profile(1.65, sports([L, L, W], [L, L, L]))  # 6 buts encaissés
    assert r["profile"] == PROFILE_RISKY
    assert any("encaissés" in s for s in r["signals"]) and any("cote" in s for s in r["signals"])


def test_risky_high_odds_and_outsider_in_form():
    r = risk_profile(1.62, sports([W, D, D], [W, W, D]))
    assert r["profile"] == PROFILE_RISKY and any("outsider aussi en forme" in s for s in r["signals"])


def test_intermediate_and_other_signals():
    r = risk_profile(1.45, sports([W, D, D], [W, W, D], fav_rank=7, out_rank=10,
                                  h2h=[{"fg": 0, "og": 1}, {"fg": 1, "og": 2}, {"fg": 1, "og": 1}]))
    assert r["profile"] == PROFILE_MID
    joined = " ".join(r["signals"])
    assert "7e seulement" in joined and "écart de rang de 3" in joined and "2 des 3 derniers H2H" in joined


def test_missing_form_is_na():
    assert risk_profile(1.50, None)["profile"] == PROFILE_NA


def test_ultra_safe_requires_low_odds_safe_profile_and_no_signal():
    assert risk_profile(1.35, sports([W, W, D], [L, D, L]))["ultra"] is True
    # même profil « sûr » mais cote >= 1.40
    r = risk_profile(1.45, sports([W, W, D], [L, D, L]))
    assert r["profile"] == PROFILE_SAFE and r["ultra"] is False
    # « sûr » sous 1.40 mais un signal secondaire (H2H) suffit à l'exclure
    r = risk_profile(1.20, sports([W, W, D], [L, D, L], h2h=[{"fg": 0, "og": 1}, {"fg": 1, "og": 2}]))
    assert r["profile"] == PROFILE_SAFE and r["signals"] and r["ultra"] is False
    assert risk_profile(1.20, None)["ultra"] is False


def test_ultra_group_in_summary():
    from tools.results_check import summarize
    base = {"score": 3, "verdict": "Favori confirmé", "fav_home": True, "tier": 1, "implied": 0.7,
            "statuses": {}, "kind": "championnat"}
    rows = [dict(base, fav_odds=1.25, risk=PROFILE_SAFE, risk_signals=[], fav_result="V"),
            dict(base, fav_odds=1.25, risk=PROFILE_SAFE, risk_signals=["écart de rang de 2 place(s)"], fav_result="N"),
            dict(base, fav_odds=1.50, risk=PROFILE_SAFE, risk_signals=[], fav_result="D")]
    assert is_ultra_safe(1.25, PROFILE_SAFE, []) and not is_ultra_safe(1.40, PROFILE_SAFE, [])
    g = summarize(rows)[ULTRA_LABEL]
    assert g[ULTRA_LABEL]["n"] == 1 and g[ULTRA_LABEL]["victoires"] == 1
    assert g["autres profils"]["n"] == 2


def test_h2h_unfavourable_signal_without_two_outsider_wins():
    # 0 V, 3 N, 1 D : le critère H2H est défavorable mais l'outsider n'a gagné qu'une fois
    h2h = [{"fg": 1, "og": 1}, {"fg": 0, "og": 0}, {"fg": 1, "og": 2}, {"fg": 2, "og": 2}]
    r = risk_profile(1.30, sports([W, W, D], [L, D, L], h2h=h2h))
    assert r["profile"] == PROFILE_SAFE
    assert any("H2H défavorable au favori (0 V, 3 N, 1 D sur 4)" in s for s in r["signals"])
    assert r["ultra"] is False
    # une seule confrontation : pas assez pour juger
    assert risk_profile(1.30, sports([W, W, D], [L, D, L], h2h=[{"fg": 0, "og": 1}]))["ultra"] is True


def test_ultra_excludes_unfavourable_h2h_status_for_old_rows():
    assert is_ultra_safe(1.30, PROFILE_SAFE, []) is True
    assert is_ultra_safe(1.30, PROFILE_SAFE, [], "defavorable") is False
    assert is_ultra_safe(1.30, PROFILE_SAFE, [], "neutre") is True


def test_pre_match_goals_and_attack_group():
    from analysis.risk import pre_match_goals
    from tools.results_check import summarize
    pre = pre_match_goals(sports([W, D, {"gf": 0, "ga": 0}], [L, L, L]))
    assert pre == {"fav_gf3": 3, "fav_ga3": 1, "fav_pts3": 5, "fav_n": 3,
                   "out_gf3": 0, "out_ga3": 9, "out_pts3": 0, "out_n": 3}
    assert pre_match_goals(None) is None
    base = {"score": 3, "verdict": "Favori confirmé", "fav_home": True, "tier": 1, "implied": 0.7,
            "statuses": {"H2H": "favorable"}, "kind": "championnat", "fav_odds": 1.25,
            "risk": PROFILE_SAFE, "risk_signals": []}
    rows = [dict(base, pre=pre, fav_result="N"), dict(base, pre=dict(pre, fav_gf3=8), fav_result="V"),
            dict(base, pre=None, fav_result="V")]
    s = summarize(rows)
    assert s["attaque du favori (3 derniers)"]["0–3 buts"]["n"] == 1
    assert s["attaque du favori (3 derniers)"]["7 buts et plus"]["victoires"] == 1
    assert s["ultra sécurité · attaque du favori"]["4 buts et plus"]["n"] == 1


def test_league_results_parser_and_pre_from_results():
    from datetime import date
    from pathlib import Path
    from analysis.goals import pre_from_results, team_last
    from scraper.parsers import parse_league_results
    html = (Path(__file__).parent / "fixtures" / "league_results.html").read_text(encoding="utf-8")
    res = parse_league_results(html, date(2026, 12, 13))
    assert [(x.day.isoformat(), x.result.home, x.result.home_goals) for x in res] == [
        ("2026-12-13", "Ajax", 2), ("2026-12-06", "Ajax", 4), ("2026-11-29", "Telstar", 1),
        ("2026-11-29", "Cambuur", 0), ("2026-11-22", "Ajax", 0)]  # le match reporté est ignoré
    # avant le 13 décembre : Ajax 4-0, 1-1 (à Telstar), 0-2
    assert team_last(res, "ajax", date(2026, 12, 13), 3) == [(4, 0), (1, 1), (0, 2)]
    pre = pre_from_results(res, "Ajax", "Cambuur", date(2026, 12, 13))
    assert pre["fav_gf3"] == 5 and pre["fav_ga3"] == 3 and pre["fav_pts3"] == 4 and pre["fav_n"] == 3
    assert pre["fav_n5"] == 3 and pre["out_gf3"] == 0 and pre["out_n"] == 1
    assert pre_from_results(res, "Inconnu FC", "Autre", date(2026, 12, 13)) is None


def test_league_paths_from_registry():
    from tools.goals_backfill import league_paths
    assert league_paths("Pays-Bas", "Eredivisie")[0] == "netherlands/eredivisie"
    assert league_paths("Nulle part", "Rien") == []


def test_weak_outsider_badge_and_groups():
    from analysis.goals import weak_outsider
    from tools.results_check import summarize
    assert weak_outsider({"out_n5": 5, "out_gf5": 4}) is True
    assert weak_outsider({"out_n5": 5, "out_gf5": 5}) is False
    assert weak_outsider({"out_n5": 4, "out_gf5": 2}) is False  # 5 matchs connus exigés
    assert weak_outsider(None) is False
    base = {"score": 3, "verdict": "Favori confirmé", "fav_home": True, "tier": 1, "implied": 0.75,
            "statuses": {"H2H": "favorable"}, "kind": "championnat", "fav_odds": 1.30,
            "risk": PROFILE_SAFE, "risk_signals": []}
    rows = [dict(base, pre={"out_n5": 5, "out_gf5": 3}, fav_result="V"),
            dict(base, pre={"out_n5": 5, "out_gf5": 9}, fav_result="N")]
    s = summarize(rows)
    assert s["ultra sécurité · outsider muet"]["outsider muet"]["victoires"] == 1
    assert s["attaque de l'outsider (5 derniers)"]["8 buts et plus"]["nuls"] == 1


def test_add_pre_to_snapshot_selects_threshold_matches(monkeypatch):
    import asyncio
    from datetime import date
    from pathlib import Path
    import scraper.oddsportal as op
    from scraper.parsers import parse_league_results
    from tools import goals_backfill
    html = (Path(__file__).parent / "fixtures" / "league_results.html").read_text(encoding="utf-8")
    results = parse_league_results(html, date(2026, 12, 13))

    class FakeScraper:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return None
        async def league_results(self, path, since, max_pages=3): return results

    monkeypatch.setattr(op, "OddsPortalScraper", FakeScraper)
    matches = [
        {"country": "Pays-Bas", "league": "Eredivisie", "home": "Ajax", "away": "Cambuur", "kickoff": "2026-12-13T14:00",
         "o1": 1.35, "ox": 5.6, "o2": 6.9, "kind": "championnat"},
        {"country": "Pays-Bas", "league": "Eredivisie", "home": "PSV", "away": "Ajax", "kickoff": "2026-12-13T14:00",
         "o1": 2.1, "ox": 3.4, "o2": 3.3, "kind": "championnat"},  # hors seuils : ignoré
    ]
    n = asyncio.run(goals_backfill.add_pre_to_snapshot(matches, 1.70, 4.00))
    assert n == 1 and matches[0]["pre"]["fav_gf3"] == 5 and "pre" not in matches[1]


def test_results_date_header_with_cup_stage():
    """Les pages résultats des coupes suffixent la date par la phase (« 10 Dec 2026  - League phase »)."""
    from scraper import selectors as S
    from datetime import date
    from scraper.parsers import _results_day
    for txt, want in [("10 Dec 2026  - League phase", date(2026, 12, 10)),
                      ("Today, 17 Dec  - League phase", date(2026, 12, 17)),
                      ("06 Dec 2026", date(2026, 12, 6))]:
        m = S.RESULTS_DATE_RE.match(" ".join(txt.split()))
        assert m and _results_day(m, date(2026, 12, 17)) == want

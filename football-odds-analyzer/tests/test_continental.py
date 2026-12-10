"""Coupes continentales (Ligue des champions, Ligue Europa, Ligue Conférence, AFC) : toutes phases."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from analysis.oddsportal_source import build_analysis
from scraper.filters import REJECT_CUP, REJECT_ODDS, evaluate_match
from scraper.leagues import load_leagues
from scraper.models import RawMatch
from scraper.parsers import parse_previous_matches
from tests.conftest import FIXTURES

LEAGUES = load_leagues()
TZ = ZoneInfo("America/Toronto")


def raw(path, label, odds=(1.45, 4.6, 6.5), country="Europe"):
    return RawMatch("x", None, datetime(2026, 12, 10, 12, 45, tzinfo=TZ), path, country, label, "AC Milan", "Sunderland", *odds)


@pytest.mark.parametrize("path,label", [
    ("europe/champions-league", "Champions League"),
    ("europe/champions-league", "Champions League - Qualification"),
    ("europe/champions-league", "Champions League - Play Offs"),
    ("europe/europa-league", "Europa League"),
    ("europe/conference-league", "Conference League - Knockout stage"),
    ("asia/afc-champions-league", "AFC Champions League Elite"),
    ("asia/afc-champions-league-2", "AFC Champions League 2"),
    ("asia/afc-cup", "AFC Cup"),
])
def test_continental_competitions_kept_at_every_stage(path, label):
    res = evaluate_match(raw(path, label, country="Asia" if path.startswith("asia") else "Europe"), LEAGUES)
    assert res.kept and res.league.continental


def test_continental_still_applies_odds_thresholds():
    assert evaluate_match(raw("europe/europa-league", "Europa League", odds=(2.1, 3.4, 3.3)), LEAGUES).reason_code == REJECT_ODDS


@pytest.mark.parametrize("path,label", [
    ("asia/afc-champions-league-women", "AFC Champions League Women"),
    ("europe/uefa-youth-league", "UEFA Youth League"),
    ("world/club-friendly", "Club Friendlies"),
    ("england/fa-cup", "FA Cup"),
])
def test_other_cups_still_excluded(path, label):
    assert evaluate_match(raw(path, label), LEAGUES).reason_code == REJECT_CUP


def test_parse_previous_matches_keeps_competition():
    pm = parse_previous_matches((FIXTURES / "continental_match.html").read_text(), today=date(2026, 12, 10))
    milan = pm["AC Milan"]
    assert [r.competition_path for r in milan] == ["italy/serie-a", "italy/serie-a", "europe/europa-league",
                                                   "italy/coppa-italia", "italy/serie-a"]
    assert milan[0].date == "2026-12-06" and (milan[2].home, milan[2].away_goals) == ("Olympiacos Piraeus", 4)


def test_continental_form_uses_national_league_only():
    prev = parse_previous_matches((FIXTURES / "continental_match.html").read_text(), today=date(2026, 12, 10))
    a = build_analysis(home="AC Milan", away="Sunderland", favorite_side="home", url=None,
                       odds=(1.45, 4.6, 6.5), standings=None, h2h=[], continental=True, previous=prev)
    crit = {c["name"]: c for c in a["details"]["criteria"]}
    fav = crit["Forme"]["data"]["favorite"]
    # Serie A seulement : 1-0 Parma, 1-0 à Cagliari, 5-1 Frosinone (Europa League et Coppa Italia ignorées)
    assert fav["sequence"] == "VVV" and fav["goals_for"] == 7 and fav["goals_against"] == 1
    assert crit["Forme"]["data"]["outsider"]["sequence"] == "VDD"
    assert crit["Forme"]["status"] == "favorable"
    assert crit["H2H"]["note"] == "données insuffisantes"  # jamais affrontés
    assert crit["Classement"]["status"] == "neutre"  # pas de classement (ex. qualifications)
    assert a["details"]["competition"] == "continental"
    assert any("qualifications" in n for n in a["details"]["notes"])

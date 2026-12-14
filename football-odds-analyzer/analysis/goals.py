"""Buts marqués / encaissés avant un match, lus sur les pages de résultats de saison d'OddsPortal.

Sert à compléter le bilan (`pre`) pour tester l'hypothèse « un favori qui marque peu fait plus
souvent match nul ». Seuls les matchs de championnat comptent (la page de résultats du championnat).
"""
from __future__ import annotations

from datetime import date

from scraper.parsers import DatedResult

WINDOWS = (3, 5)
# « Outsider muet » : outsider ayant marqué au plus 4 buts sur ses 5 derniers matchs de championnat.
# Backtest du 14 juin au 13 décembre 2026 : ultra sécurité + outsider muet = 69 V, 8 N, 1 D sur 78
# (88.5 %, pour 76.7 % prévus par les cotes), contre 84.4 % pour l'ultra sécurité seule.
WEAK_OUT_GOALS = 4
MUET_LABEL = "outsider muet"


def weak_outsider(pre: dict | None) -> bool:
    """Outsider ayant marqué <= WEAK_OUT_GOALS buts sur 5 matchs (5 matchs connus exigés)."""
    return bool(pre) and pre.get("out_n5") == 5 and pre.get("out_gf5", 99) <= WEAK_OUT_GOALS


def _norm(name: str) -> str:
    return " ".join(name.casefold().replace(".", " ").split())


def team_last(results: list[DatedResult], team: str, before: date, n: int) -> list[tuple[int, int]]:
    """(buts pour, buts contre) des n derniers matchs de `team` joués strictement avant `before`."""
    t = _norm(team)
    rows = []
    for x in results:
        r = x.result
        if x.day >= before:
            continue
        if _norm(r.home) == t:
            rows.append((x.day, r.home_goals, r.away_goals))
        elif _norm(r.away) == t:
            rows.append((x.day, r.away_goals, r.home_goals))
    rows.sort(key=lambda z: z[0], reverse=True)
    return [(gf, ga) for _, gf, ga in rows[:n]]


def pre_from_results(results: list[DatedResult], favorite: str, outsider: str, before: date) -> dict | None:
    """Même format que analysis.risk.pre_match_goals, fenêtres de 3 et 5 matchs ; None si aucune donnée."""
    out: dict = {}
    for side, team in (("fav", favorite), ("out", outsider)):
        last = team_last(results, team, before, max(WINDOWS))
        if not last:
            continue
        for w in WINDOWS:
            part = last[:w]
            sfx = "" if w == 3 else str(w)
            out[f"{side}_gf{w}"] = sum(gf for gf, _ in part)
            out[f"{side}_ga{w}"] = sum(ga for _, ga in part)
            out[f"{side}_pts{w}"] = sum(3 if gf > ga else 1 if gf == ga else 0 for gf, ga in part)
            out[f"{side}_n{sfx}"] = len(part)
    if out:
        out["src"] = "résultats OddsPortal"
    return out or None

"""Backtest de la méthode sur plusieurs mois, à partir des pages de résultats de saison d'OddsPortal.

Usage :
    python -m tools.backtest --start 2026-06-14 --end 2026-12-13 --out backtest.json [--max-pages 15]

Pour chaque championnat suivi (niveau <= MAX_LEAGUE_TIER, hors coupes continentales), on lit toutes
les pages « results » de la saison en cours (dates, scores, cotes 1 X 2), puis on rejoue chaque match
de la période avec uniquement ce qui était connu la veille :
  * classement recalculé à partir des matchs déjà joués (points, différence de buts, buts marqués) ;
  * forme sur les 3 derniers matchs, buts sur 3 et 5 matchs (`pre`) ;
  * seuils de cotes (favori < FAVORITE_MAX_ODDS, outsider > OUTSIDER_MIN_ODDS), profil de risque,
    profil « ultra sécurité ».
Limites, rappelées dans le fichier produit :
  * pas de H2H (il faudrait les saisons précédentes) : les signaux H2H ne jouent pas ;
  * cotes de la page de résultats = meilleures cotes de clôture, plus généreuses que celles d'un
    bookmaker courant ;
  * classement recalculé, sans les règles de départage propres à chaque ligue.
Le fichier a le format du bilan (`matches` + `summary`), pour réutiliser les mêmes analyses.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
from collections import defaultdict
from datetime import date
from pathlib import Path

import config
from analysis.criteria import implied_probability, verdict
from analysis.goals import pre_from_results
from analysis.risk import risk_profile
from scraper.leagues import default_leagues

log = logging.getLogger(__name__)


def _standings(results) -> dict[str, dict]:
    table: dict[str, dict] = defaultdict(lambda: {"pts": 0, "gf": 0, "ga": 0, "played": 0})
    for x in results:
        r = x.result
        for team, gf, ga in ((r.home, r.home_goals, r.away_goals), (r.away, r.away_goals, r.home_goals)):
            t = table[team]
            t["played"] += 1
            t["gf"] += gf
            t["ga"] += ga
            t["pts"] += 3 if gf > ga else 1 if gf == ga else 0
    order = sorted(table, key=lambda k: (-table[k]["pts"], -(table[k]["gf"] - table[k]["ga"]), -table[k]["gf"], k))
    for i, k in enumerate(order, 1):
        table[k]["rank"] = i
    return table


def _form(results, team: str, n: int = 3) -> list[dict]:
    rows = []
    for x in sorted(results, key=lambda z: z.day, reverse=True):
        r = x.result
        if r.home == team:
            rows.append({"gf": r.home_goals, "ga": r.away_goals})
        elif r.away == team:
            rows.append({"gf": r.away_goals, "ga": r.home_goals})
        if len(rows) == n:
            break
    return rows


def simulate(league, results, start: date, end: date) -> list[dict]:
    """Rejoue les matchs d'un championnat entre `start` et `end` (inclus)."""
    out = []
    results = sorted(results, key=lambda z: z.day)
    for x in results:
        if not (start <= x.day <= end) or not x.odds:
            continue
        o1, ox, o2 = x.odds
        fav_home = o1 <= o2
        fav_odds, out_odds = (o1, o2) if fav_home else (o2, o1)
        if not (fav_odds < config.FAVORITE_MAX_ODDS and out_odds > config.OUTSIDER_MIN_ODDS):
            continue
        r = x.result
        fav, outsider = (r.home, r.away) if fav_home else (r.away, r.home)
        before = [y for y in results if y.day < x.day]
        table = _standings(before)

        def side(team):
            t = table.get(team)
            return {"rank": t["rank"] if t else None, "points": t["pts"] if t else None,
                    "played": t["played"] if t else 0, "form": _form(before, team) or None}

        sports = {"fav": side(fav), "out": side(outsider), "h2h": None}
        rk = risk_profile(fav_odds, sports)
        f, o = sports["fav"], sports["out"]
        st_cl = "neutre" if None in (f["rank"], o["rank"]) else \
            "favorable" if f["rank"] < o["rank"] and f["points"] > o["points"] else "defavorable"
        fp = sum(3 if m["gf"] > m["ga"] else 1 if m["gf"] == m["ga"] else 0 for m in f["form"] or [])
        op = sum(3 if m["gf"] > m["ga"] else 1 if m["gf"] == m["ga"] else 0 for m in o["form"] or [])
        st_fo = "neutre" if not (f["form"] and o["form"]) else "favorable" if fp > op else "defavorable"
        score = (st_cl == "favorable") + (st_fo == "favorable")
        fg, og = (r.home_goals, r.away_goals) if fav_home else (r.away_goals, r.home_goals)
        out.append({
            "id": r.match_id, "kickoff": x.day.isoformat() + "T00:00", "country": league.country,
            "league": league.name, "tier": league.tier, "home": r.home, "away": r.away,
            "favorite": fav, "fav_home": fav_home, "fav_odds": fav_odds, "odds": [o1, ox, o2],
            "implied": implied_probability(fav_odds, ox, out_odds),
            "score": score, "verdict": verdict(score), "kind": "championnat",
            "statuses": {"Classement": st_cl, "Forme": st_fo, "H2H": "neutre"},
            "risk": rk["profile"], "risk_signals": rk["signals"],
            "pre": pre_from_results(before, fav, outsider, x.day),
            "final": f"{r.home_goals}-{r.away_goals}",
            "fav_result": "V" if fg > og else "N" if fg == og else "D",
        })
    return out


async def collect(max_pages: int) -> dict[str, tuple]:
    from scraper.oddsportal import OddsPortalScraper, ScrapeError
    from tools.goals_backfill import league_paths

    leagues = {}
    for path, info in default_leagues().items():
        if path == info.path and not info.continental and info.tier <= config.MAX_LEAGUE_TIER:
            leagues[path] = info
    data = {}
    async with OddsPortalScraper() as sc:
        for path, info in sorted(leagues.items()):
            res = []
            for p in league_paths(info.country, info.name):
                try:
                    res = await sc.league_results(p, None, max_pages=max_pages)
                except ScrapeError as exc:
                    log.warning("Résultats illisibles pour %s : %s", p, exc)
                if res:
                    break
            data[path] = (info, res)
    return data


def main() -> None:
    from tools.results_check import summarize

    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-pages", type=int, default=15)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    data = asyncio.run(collect(args.max_pages))
    rows, coverage = [], {}
    for path, (info, res) in data.items():
        sim = simulate(info, res, start, end)
        rows.extend(sim)
        coverage[path] = {"results": len(res), "first": min((r.day for r in res), default=None),
                          "with_odds": sum(1 for r in res if r.odds), "selected": len(sim)}
    rows.sort(key=lambda r: r["kickoff"], reverse=True)
    report = {"start": args.start, "end": args.end, "evaluated": len(rows),
              "limits": ["pas de H2H", "meilleures cotes de clôture", "classement recalculé"],
              "coverage": {k: {**v, "first": v["first"].isoformat() if v["first"] else None} for k, v in coverage.items()},
              "summary": summarize(rows) if rows else {}, "matches": rows}
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    print(f"Backtest : {len(rows)} matchs du {args.start} au {args.end} -> {args.out}")


if __name__ == "__main__":
    main()

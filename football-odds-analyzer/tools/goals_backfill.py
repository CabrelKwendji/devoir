"""Buts d'avant-match du bilan (`pre`), lus sur les pages de résultats de saison d'OddsPortal.

Usage :
    python -m tools.goals_backfill --bilan bilan.json --out bilan_complete.json [--all]

Pour chaque match du bilan (championnats seulement), on lit la page
https://www.oddsportal.com/football/<pays>/<ligue>/results/ (et les pages suivantes si besoin),
puis on calcule, pour le favori et l'outsider, buts marqués, buts encaissés et points sur leurs
3 et 5 derniers matchs de championnat joués AVANT le match. Rien n'est inventé : une équipe absente
de la page laisse `pre` inchangé.
Sans --all, seules les lignes sans fenêtre de 5 matchs sont traitées.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from analysis.goals import pre_from_results
from scraper.leagues import default_leagues

log = logging.getLogger(__name__)
LOOKBACK_DAYS = 60  # 5 matchs de championnat tiennent largement dans 60 jours


def league_paths(country: str, league: str) -> list[str]:
    """Chemins OddsPortal (principal puis alias) d'un championnat désigné par pays + nom affichés."""
    idx = default_leagues()
    main = [k for k, v in idx.items() if v.name == league and v.country == country and not v.continental and k == v.path]
    aliases = [k for k, v in idx.items() if v.name == league and v.country == country and not v.continental and k != v.path]
    return main + aliases


def needs_pre(r: dict, everything: bool) -> bool:
    return r.get("kind") != "continental" and (everything or "fav_gf5" not in (r.get("pre") or {}))


async def fill_pre(rows: list[dict], everything: bool = False) -> int:
    """Complète `pre` en place ; retourne le nombre de lignes complétées."""
    from scraper.oddsportal import OddsPortalScraper, ScrapeError

    by_league: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        if needs_pre(r, everything):
            by_league[(r["country"], r["league"])].append(r)
    done = 0
    async with OddsPortalScraper() as sc:
        for (country, league), items in sorted(by_league.items()):
            since = min(date.fromisoformat(r["kickoff"][:10]) for r in items) - timedelta(days=LOOKBACK_DAYS)
            results = []
            for path in league_paths(country, league):
                try:
                    results = await sc.league_results(path, since)
                except ScrapeError as exc:
                    log.warning("Résultats illisibles pour %s : %s", path, exc)
                if results:
                    break
            if not results:
                log.warning("Aucun résultat pour %s / %s (%d match(s))", country, league, len(items))
                continue
            for r in items:
                outsider = r["away"] if r["fav_home"] else r["home"]
                pre = pre_from_results(results, r["favorite"], outsider, date.fromisoformat(r["kickoff"][:10]))
                if pre and "fav_gf3" in pre and "out_gf3" in pre:
                    r["pre"] = pre
                    done += 1
                else:
                    log.info("Équipe introuvable dans les résultats : %s - %s (%s)", r["home"], r["away"], league)
    return done


async def add_pre_to_snapshot(matches: list[dict], fav_max: float, out_min: float) -> int:
    """Ajoute `pre` (buts sur 3 et 5 matchs avant le coup d'envoi) aux matchs à venir dans les seuils."""
    from scraper.oddsportal import OddsPortalScraper, ScrapeError

    by_league: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for m in matches:
        o1, o2 = m.get("o1"), m.get("o2")
        if not o1 or not o2 or m.get("kind") == "continental":
            continue
        fav, out = (o1, o2) if o1 <= o2 else (o2, o1)
        if fav < fav_max and out > out_min:
            by_league[(m["country"], m["league"])].append(m)
    done = 0
    since = date.today() - timedelta(days=LOOKBACK_DAYS)
    async with OddsPortalScraper() as sc:
        for (country, league), items in sorted(by_league.items()):
            results = []
            for path in league_paths(country, league):
                try:
                    results = await sc.league_results(path, since)
                except ScrapeError as exc:
                    log.warning("Résultats illisibles pour %s : %s", path, exc)
                if results:
                    break
            for m in items:
                fav_home = m["o1"] <= m["o2"]
                fav, out = (m["home"], m["away"]) if fav_home else (m["away"], m["home"])
                pre = pre_from_results(results, fav, out, date.fromisoformat(m["kickoff"][:10])) if results else None
                if pre:
                    m["pre"] = pre
                    done += 1
    return done


def main() -> None:
    from tools.results_check import summarize

    ap = argparse.ArgumentParser()
    ap.add_argument("--bilan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--all", action="store_true", help="recalculer aussi les lignes déjà complètes")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    doc = json.loads(Path(args.bilan).read_text(encoding="utf-8"))
    b = doc.get("data", doc)
    todo = sum(needs_pre(r, args.all) for r in b["matches"])
    done = asyncio.run(fill_pre(b["matches"], args.all))
    b["summary"] = summarize(b["matches"])
    Path(args.out).write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
    print(f"Buts d'avant-match : {done} ligne(s) complétée(s) sur {todo} à traiter -> {args.out}")


if __name__ == "__main__":
    main()

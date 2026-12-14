# ⚽ Football Odds Analyzer

Application web qui **détecte les matchs de football où un favori net affronte un outsider**
(cotes 1X2 OddsPortal), puis **vérifie si les indicateurs sportifs confirment le statut de favori**
(classement, forme, confrontations directes via API-Football).

> Outil d'analyse de données. Ce n'est pas un conseil de pari.

---

## 1. Fonctionnement

```
OddsPortal (Playwright, rendu JS) ──► filtres ──► SQLite ──► analyse (API-Football, cache) ──► pages web
                                         │
                                         └──► journal des rejets (motif)
```

### Module 1 : extraction OddsPortal (`scraper/`)
- Pages `/matches/football/AAAAMMJJ/` de **J à J+`DAYS_AHEAD`** (3 par défaut), marché 1X2.
- Chromium headless est lancé avec le fuseau `America/Toronto`, donc les heures affichées par OddsPortal sont déjà dans ce fuseau.
- **Cote de référence** (`ODDS_SOURCE`) :
  - `pinnacle` (défaut) : ouvre la page du match et lit la ligne Pinnacle ; si Pinnacle est absent, calcule la **moyenne des bookmakers affichés** ; si la page est illisible, garde la cote de la liste.
  - `average` : moyenne des bookmakers de la page du match.
  - `listing` : cote de la liste du jour, sans ouvrir les matchs. **Attention : OddsPortal y affiche la meilleure cote du marché, pas la moyenne.**
  - Seuls les matchs déjà proches des seuils sont ouverts, dans la limite de `SCRAPE_MAX_MATCH_PAGES`. La source réellement utilisée est enregistrée pour chaque match (`pinnacle`, `moyenne (N bookm.)`, `meilleure`).
  - Les bookmakers affichés dépendent du pays de l'adresse IP. Depuis les États-Unis, OddsPortal ne montre que des bookmakers américains, sans Pinnacle : la cote retenue est alors la moyenne.
- **Liste virtualisée** : la page du jour retire des lignes en défilant. Le scraper capture donc le HTML à chaque étape de défilement et fusionne les matchs (environ 700 matchs pour un samedi chargé).
- **Sélection** (seuils dans `config.py`) : cote du favori `< 1.70`, cote de l'outsider `> 4.00`. Le favori peut jouer à domicile ou à l'extérieur.
- **Exclusions** :
  - Coupes nationales et coupes de la ligue, compétitions européennes et internationales, amicaux, barrages (play-offs), qualifications, supercoupes. Le contrôle porte sur les mots-clés du nom et de l'URL, et sur les « pays » virtuels `world`, `europe`, etc.
  - Championnat absent de `leagues.yaml` : **exclu par défaut**.
  - Niveau > `MAX_LEAGUE_TIER` (2).
- **Bonne conduite** : délai aléatoire de 3 à 8 s entre les pages téléchargées, user-agent réaliste, cache HTML local (`data/cache/oddsportal`, TTL 90 min), 2 nouvelles tentatives en cas d'erreur, images et polices non chargées.
- **Tous les sélecteurs CSS sont dans `scraper/selectors.py`.** Si OddsPortal change son HTML, c'est le seul fichier à modifier.
- **Coupes continentales de clubs** (section `continental` de `leagues.yaml`) : Ligue des champions, Ligue Europa, Ligue Conférence, Ligue des champions AFC Élite et AFC 2. Elles sont acceptées à **toutes les phases** (qualifications, barrages, phase de ligue ou de groupes, phase finale), malgré l'exclusion générale des coupes. Les seuils de cotes s'appliquent comme pour les championnats. Toutes les autres coupes restent exclues.
- Données stockées : id, date/heure (America/Toronto), pays, ligue, niveau, domicile, extérieur, cotes 1/X/2, source des cotes, favori, outsider, horodatage d'extraction.

### Module 2 : analyse (`analysis/`)

**Source des données sportives** (`ANALYSIS_SOURCE`) :
- `oddsportal` (défaut, sans clé) : classement, matchs joués, points et derniers résultats de championnat lus sur la page `/football/<pays>/<ligue>/standings/` (une lecture par ligue et par extraction). Les confrontations directes viennent de la section « H2H Results » de la page du match, déjà ouverte pour les cotes. Les équipes sont reconnues par leur identifiant OddsPortal, sans rapprochement approximatif.
- `api-football` : données d'API-Football (clé `API_FOOTBALL_KEY` requise), avec cache et table d'alias.

| Critère | Règle | Cas neutre ⚪ |
|---|---|---|
| **Classement** | ✅ si le favori est **mieux classé ET a plus de points**. Affiche les rangs, les points, l'écart de rang et l'écart de points. | Classement N/D. Mention « échantillon faible » si moins de 5 journées jouées |
| **Forme** (3 derniers matchs de championnat) | Points V=3, N=1, D=0. ✅ si points du favori > points de l'outsider. Affiche la séquence V/N/D et les buts pour/contre. | Moins de 3 matchs disponibles |
| **H2H** (5 dernières confrontations) | ✅ si victoires du favori > victoires de l'outsider | Moins de 2 confrontations : « données insuffisantes » |

- **Score** = nombre de ✅ (0 à 3). **Verdict** : 3/3 « Favori confirmé », 2/3 « Plutôt confirmé », 0–1/3 « Favori fragile ».
- **Probabilité implicite démarginée** du favori = `(1/cote_fav) / (1/c1 + 1/cX + 1/c2)`.
- Si l'analyse est impossible (équipe non rapprochée, quota atteint, clé absente…), la carte affiche « Analyse impossible », un score « N/D » et la cause. Aucune valeur n'est inventée.

### Rapprochement des noms (`analysis/team_matching.py`)
1. **Table d'alias** (page `/aliases`), toujours prioritaire et éditable.
2. Égalité des noms normalisés (accents, `FC`, `AFC`, abréviations `Utd` → `United`, `Man` → `Manchester`…).
3. `rapidfuzz` (WRatio) avec un seuil `TEAM_MATCH_MIN_SCORE` (85). Un cas **ambigu** (deux candidats proches) est refusé plutôt que deviné.

Les rapprochements automatiques sont enregistrés dans la table d'alias (origine « automatique ») et peuvent être corrigés. Un échec est inscrit au journal des rejets avec le motif « équipe non rapprochée ».

### Pages
| URL | Contenu |
|---|---|
| `/` | Matchs détectés triés par date. Filtres date / pays / ligue / seuils de cotes, bouton « Rafraîchir », heure de la dernière extraction, bouton « Analyser » (HTMX) |
| `/analyse` | Une carte par match (Classement, Forme, H2H, score X/3, verdict). Filtre « seulement 3/3 », tri par score ou par date, **export CSV** |
| `/rejets` | Journal des matchs rejetés avec le motif : coupe, niveau > 2, non référencé, cotes hors seuils, cotes N/D, équipe non rapprochée |
| `/aliases` | Table d'alias OddsPortal ↔ API-Football |
| `/api/matches` | JSON |

Tous les matchs de championnat éligibles et cotés sont stockés, ce qui permet **d'élargir** les seuils depuis l'interface. Les seuils par défaut décident du journal « cotes hors seuils » et de l'analyse automatique.

### Extraction quotidienne vers l'artefact « Favori Confirmé »

`python -m tools.daily_snapshot --out data/snapshot.json` lance une extraction complète (J à J+3), puis écrit un instantané JSON : matchs de championnat éligibles avec cotes, rejets, analyses API-Football si une clé est configurée. Une tâche planifiée Claude Code l'exécute chaque jour et envoie le fichier dans la base de l'artefact (document `oddsportal/latest`), où la page applique les seuils et les 3 critères.

### Analyse des coupes continentales

- **Classement** : tableau de la compétition (phase de ligue ou de groupes) quand il existe. Il compte peu de journées, d'où la mention « échantillon faible ». Aux tours de qualification, il n'y a pas de tableau : le critère est neutre.
- **Forme** : 3 derniers matchs de **championnat national** de chaque club, lus dans les sections « Previous Matches » de la page du match. Les matchs de coupe et les autres matchs européens sont ignorés. Si moins de 3 matchs de championnat y figurent, le critère est neutre.
- **H2H** : 5 dernières confrontations, toutes compétitions. Les clubs de pays différents se sont souvent rarement affrontés, donc le critère sera souvent « données insuffisantes ».
- Le bilan les isole dans le regroupement « compétition » (championnat / coupe continentale).

### Bilan quotidien et profil de risque

- `analysis/risk.py` classe chaque favori en profil **« à risque »**, **« sûr »** ou **« intermédiaire »**. La règle a été tirée du bilan du 6 au 8 novembre 2026 : « à risque » signifie une cote ≥ 1.60 **et** soit un favori ayant encaissé ≥ 5 buts sur ses 3 derniers matchs, soit un outsider au moins aussi en forme. Chaque profil liste aussi ses signaux d'alerte : H2H favorable à l'outsider, favori hors du top 5, écart de rang ≤ 5. **C'est une hypothèse à confirmer**, d'où le suivi quotidien.
- Profil **« ultra sécurité »** (`is_ultra_safe`) : un favori « sûr », coté **sous 1.40**, sans **aucun** signal d'alerte. Depuis le 13 décembre, cela exclut aussi un H2H défavorable : le signal « H2H défavorable au favori » s'ajoute quand, sur au moins 2 confrontations, le favori n'a pas gagné plus souvent que l'outsider. Du 6 novembre au 12 décembre 2026, ce profil a donné 50 matchs : 45 victoires, 4 nuls et 1 défaite (90 % de victoires). C'est le seul profil dont le taux de victoire dépasse nettement celui des cotes. L'échantillon est encore petit (marge d'erreur d'environ 9 points). Le bilan le suit dans un groupe dédié, et l'artefact l'affiche par un badge vert plein, avec un filtre « Seulement ultra sécurité ».
- Chaque ligne du bilan garde aussi, dans `pre`, les buts marqués et encaissés et les points du favori et de l'outsider sur leurs 3 derniers matchs (`pre_match_goals`). Le bilan les regroupe dans « attaque du favori (3 derniers) » et « ultra sécurité · attaque du favori ». Le but est de tester si un favori qui marque peu fait plus souvent match nul. Ces buts viennent des **pages de résultats de saison d'OddsPortal** (`https://www.oddsportal.com/football/<pays>/<ligue>/results/`, lues par `parse_league_results` et `OddsPortalScraper.league_results`). `analysis/goals.py` en tire, pour chaque équipe, les 3 et 5 derniers matchs de championnat joués avant la rencontre. `tools/bilan_update.py` les ajoute à chaque nouveau match évalué. `python -m tools.goals_backfill --bilan <bilan.json> --out <nouveau.json> [--all]` complète les matchs déjà présents. Les coupes continentales ne sont pas couvertes, car leur page de résultats ne reflète pas la forme en championnat. API-Football a été écarté : son offre gratuite ne donne pas accès à la saison en cours.
- Badge **« outsider muet »** (`analysis/goals.py:weak_outsider`) : l'outsider a marqué au plus 4 buts sur ses 5 derniers matchs de championnat. Chaque matin, `tools/daily_snapshot.py` ajoute aux matchs à venir dans les seuils leurs buts sur 3 et 5 matchs (`pre`, option `--no-goals` pour s'en passer). L'artefact affiche le badge, une case « Seulement outsider muet », le détail des buts sur la fiche d'analyse et une vignette dans le Bilan. Dans le backtest de 6 mois, l'ultra sécurité seule gagne 84,4 % de ses 256 matchs. Avec un outsider muet, elle gagne 88,5 % de ses 78 matchs (69 V, 8 N, 1 D), pour 76,7 % prévus par les cotes.
- **Backtest** : `python -m tools.backtest --start AAAA-MM-JJ --end AAAA-MM-JJ --out backtest.json` rejoue la méthode sur les pages de résultats de saison (classement, forme et buts recalculés avec les seuls matchs déjà joués). Le H2H n'est pas rejoué et les cotes sont les meilleures cotes de clôture. Le résultat du 14 juin au 13 décembre 2026 se trouve dans `bilans/backtest_2026-06-14_au_2026-12-13.json`.
- `python -m tools.bilan_update --prev <instantané de la veille> --bilan <bilan actuel> --out <nouveau bilan>` lit sur OddsPortal les scores des matchs prédits la veille, puis met à jour le bilan cumulé (document `oddsportal/bilan` de l'artefact). Le bilan donne les taux de victoire et d'invincibilité du favori par score, profil de risque, critère, cote, lieu et division.
- `python -m tools.results_check` fait le même calcul en une fois sur une période choisie.

### Planification
APScheduler relance l'extraction **toutes les 2 h** (`REFRESH_INTERVAL_HOURS`), suivie de l'analyse automatique des matchs retenus. Une seule extraction peut tourner à la fois.

### Quota API-Football
Chaque réponse est mise en cache dans SQLite (table `api_cache`, TTL `API_CACHE_TTL_HOURS` = 12 h, 7 à 30 jours pour les ligues et équipes). Par match analysé, et à froid, on compte environ 7 requêtes : saison, équipes, classement, 2 × matchs, H2H. Les matchs suivants de la même ligue réutilisent la saison, les équipes et le classement. Le plan gratuit (100 requêtes/jour) suffit donc pour quelques dizaines de matchs par jour.

---

## 2. Arborescence

```
football-odds-analyzer/
├── config.py              # seuils et paramètres (surchargés par .env)
├── leagues.yaml           # ligue → pays → niveau (+ id API-Football)
├── database.py            # modèles SQLAlchemy / SQLite
├── .env.example
├── requirements.txt
├── Dockerfile
├── scraper/
│   ├── selectors.py       # TOUS les sélecteurs CSS OddsPortal
│   ├── oddsportal.py      # navigation Playwright, délais, retries
│   ├── parsers.py         # HTML rendu → RawMatch (testable hors ligne)
│   ├── filters.py         # coupes, niveaux, seuils de cotes
│   ├── leagues.py         # chargement de leagues.yaml
│   ├── cache.py           # cache HTML local
│   ├── models.py
│   └── pipeline.py        # extraction → base + journal des rejets
├── analysis/
│   ├── criteria.py        # 3 critères, score, verdict, probabilité implicite
│   ├── api_football.py    # client API-Football + cache
│   ├── team_matching.py   # rapidfuzz + alias
│   └── service.py         # orchestration de l'analyse d'un match
├── api/
│   ├── main.py            # application FastAPI
│   ├── routes.py          # pages HTML, HTMX, CSV, JSON
│   └── scheduler.py       # APScheduler
├── web/
│   ├── templates/         # Jinja2 (+ partials HTMX)
│   └── static/app.css
└── tests/                 # filtres, critères, parseurs, rapprochement, pipeline, pages
```

---

## 3. Installation locale

Prérequis : **Python 3.11+**.

```bash
cd football-odds-analyzer
python3.11 -m venv .venv
source .venv/bin/activate            # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium   # Linux : ajouter --with-deps si des bibliothèques manquent
cp .env.example .env
```

### Clé API-Football
1. Créer un compte sur <https://dashboard.api-football.com/register> (plan gratuit : 100 requêtes/jour).
2. Copier la clé depuis *Account → My Access*.
3. La coller dans `.env` : `API_FOOTBALL_KEY=...`. Elle est envoyée dans l'en-tête `x-apisports-key`.

### Lancement

```bash
uvicorn api.main:app --reload --port 8000
```

Ouvrir <http://localhost:8000>, puis cliquer **Rafraîchir** pour lancer la première extraction. Elle prend plusieurs minutes à cause des délais de politesse de 3 à 8 s par page.

Extraction ou analyse en ligne de commande :

```bash
python -c "from database import init_db; init_db(); from scraper.pipeline import run_extraction; print(run_extraction())"
python -c "from analysis.service import analyze_pending; print(analyze_pending())"
```

### Tests

```bash
pytest
```

Les tests fonctionnent **hors ligne** : fixtures HTML pour le parseur et API-Football simulée par `httpx.MockTransport`.

### Docker

```bash
docker build -t football-odds-analyzer .
docker run --rm -p 8000:8000 --env-file .env -v "$(pwd)/data:/app/data" football-odds-analyzer
```

---

## 4. Maintenance

- **L'extraction ne renvoie plus rien** : un ⚠ apparaît à côté de « Dernière extraction ». Ouvrir une page OddsPortal dans un navigateur, inspecter une ligne de match et mettre à jour `scraper/selectors.py`. Une fois Playwright lancé, le HTML rendu est conservé dans `data/cache/oddsportal/*.html` et peut servir de nouvelle fixture.
- **Nouveau championnat** : l'ajouter dans `leagues.yaml` (chemin OddsPortal, niveau et, si possible, `api_football_id`). Les ligues changent parfois de slug au gré des sponsors : utiliser `aliases`.
- **Équipe non rapprochée** : ajouter l'alias dans `/aliases` (ID visible via `GET /teams?search=nom` de l'API), puis cliquer « Réanalyser ».
- Respecter les conditions d'utilisation d'OddsPortal et d'API-Football. Le scraper est volontairement lent et met en cache ses pages.

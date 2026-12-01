#!/usr/bin/env python3
"""Erzeugt data/bl.json (Bundesliga) und data/nfl.json (NFL) für die Tippspiel-App.

Läuft per GitHub Action. Nur Python-Standardbibliothek. Quellen (frei, ohne Anmeldung):
  - OpenLigaDB (Spielplan/Ergebnisse Bundesliga)
  - football-data.co.uk (Quoten Bundesliga: Durchschnitt mehrerer Buchmacher)
  - nflverse (NFL-Spielplan mit Spread/Total/Moneyline, Verletzungsliste)

Modell Fußball: Tore je Team ~ Poisson mit Dixon-Coles-Korrektur (RHO). Erwartete Tore werden so gewählt,
dass sie zu den Quoten (1X2 + Über/Unter 2,5) passen. Ohne Quoten: Teamstärken aus allen Ergebnissen.
Die App berechnet daraus die Ergebnis-Wahrscheinlichkeiten und den Tipp mit den meisten erwarteten Punkten.
"""
import csv
import datetime as dt
import io
import json
import math
import os
import sys
import time
import unicodedata
import urllib.request

import trivia
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
RHO = -0.10
MAXG = 10
NOW = dt.datetime.now(dt.timezone.utc)
ET = ZoneInfo("America/New_York")


def fetch(url, tries=3, ua=None):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua or UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8-sig", "replace")
        except Exception:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))


def fetch_json(url):
    return json.loads(fetch(url))


def fetch_csv(url):
    return list(csv.DictReader(io.StringIO(fetch(url))))


def num(x):
    try:
        v = float(str(x).strip())
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


# ====================================================================== Fußball-Mathematik

def pois(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def matrix(lh, la, rho=RHO):
    ph = [pois(i, lh) for i in range(MAXG + 1)]
    pa = [pois(j, la) for j in range(MAXG + 1)]
    m = [[ph[i] * pa[j] for j in range(MAXG + 1)] for i in range(MAXG + 1)]
    m[0][0] *= 1 - lh * la * rho
    m[0][1] *= 1 + lh * rho
    m[1][0] *= 1 + la * rho
    m[1][1] *= 1 - rho
    s = sum(map(sum, m))
    return [[v / s for v in row] for row in m]


def outcome(m):
    h = d = a = over = 0.0
    for i, row in enumerate(m):
        for j, v in enumerate(row):
            if i > j:
                h += v
            elif i == j:
                d += v
            else:
                a += v
            if i + j > 2:
                over += v
    return h, d, a, over


def fit_lambdas(ph, pd, pa, pover=None):
    """Erwartete Tore so wählen, dass das Modell die Quoten-Wahrscheinlichkeiten trifft."""
    def loss(lh, la):
        h, d, a, o = outcome(matrix(lh, la))
        l = (h - ph) ** 2 + (d - pd) ** 2 + (a - pa) ** 2
        if pover is not None:
            l += (o - pover) ** 2
        return l

    best = None
    grid = [0.15 + 0.1 * i for i in range(40)]
    for lh in grid:
        for la in grid:
            l = loss(lh, la)
            if best is None or l < best[0]:
                best = (l, lh, la)
    _, bh, ba = best
    for step in (0.02, 0.005):
        for _ in range(3):
            cands = [(loss(bh + dx, ba + dy), bh + dx, ba + dy)
                     for dx in (-2 * step, -step, 0, step, 2 * step) for dy in (-2 * step, -step, 0, step, 2 * step)
                     if bh + dx > 0.05 and ba + dy > 0.05]
            _, bh, ba = min(cands)
    return round(bh, 3), round(ba, 3)


def implied(odds):
    inv = [1 / o for o in odds]
    s = sum(inv)
    return [v / s for v in inv]


# ====================================================================== Bundesliga

TEAM_KEYS = [
    ("gladbach", "BMG"), ("monchengladbach", "BMG"), ("bayern", "FCB"), ("dortmund", "BVB"), ("leverkusen", "B04"),
    ("leipzig", "RBL"), ("frankfurt", "SGE"), ("bremen", "SVW"), ("mainz", "M05"), ("union", "FCU"),
    ("hoffenheim", "TSG"), ("augsburg", "FCA"), ("koln", "KOE"), ("koeln", "KOE"), ("cologne", "KOE"),
    ("hamburg", "HSV"), ("hsv", "HSV"), ("freiburg", "SCF"), ("stuttgart", "VFB"), ("schalke", "S04"),
    ("paderborn", "SCP"), ("elversberg", "SVE"), ("wolfsburg", "WOB"), ("heidenheim", "HDH"), ("pauli", "STP"),
    ("bochum", "BOC"), ("kiel", "KSV"), ("darmstadt", "D98"), ("hertha", "BSC"), ("dusseldorf", "F95"),
    ("nurnberg", "FCN"), ("hannover", "H96"), ("karlsruhe", "KSC"), ("kaiserslautern", "FCK"),
    ("bielefeld", "DSC"), ("furth", "SGF"), ("magdeburg", "FCM"), ("munster", "SCM"), ("braunschweig", "EBS"),
    ("regensburg", "SSV"), ("rostock", "FCH"), ("sandhausen", "SVS"), ("dresden", "SGD"), ("ulm", "SSU"),
]


def team_key(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    for k, v in TEAM_KEYS:
        if k in s:
            return v
    return s


def bl_result(m):
    for r in m.get("matchResults") or []:
        if r.get("resultTypeID") == 2:
            return r["pointsTeam1"], r["pointsTeam2"]
    return None


def bl_strengths(hist, ref_date):
    """Teamstärken (Angriff/Abwehr, multiplikativ) aus Ergebnissen, jüngere Spiele zählen mehr."""
    games = []
    for m in hist:
        res = bl_result(m) if m.get("matchIsFinished") else None
        if not res:
            continue
        d = dt.datetime.fromisoformat(m["matchDateTimeUTC"].replace("Z", "+00:00"))
        age = (ref_date - d).days
        if age < 0:
            continue
        games.append((team_key(m["team1"]["teamName"]), team_key(m["team2"]["teamName"]), res[0], res[1], 0.5 ** (age / 240)))
    if len(games) < 30:
        return None
    teams = {g[0] for g in games} | {g[1] for g in games}
    att = {t: 1.0 for t in teams}
    dfn = {t: 1.0 for t in teams}
    tw = sum(g[4] for g in games)
    base = sum((g[2] + g[3]) * g[4] for g in games) / (2 * tw)
    hadv = (sum(g[2] * g[4] for g in games) / tw) / max(0.1, sum(g[3] * g[4] for g in games) / tw)
    hadv = math.sqrt(hadv)
    PRIOR = 4.0  # Pseudo-Spiele Richtung Durchschnitt
    for _ in range(60):
        for t in teams:
            num_ = PRIOR * base
            den = PRIOR * base
            for h, a, gh, ga, w in games:
                if h == t:
                    num_ += w * gh
                    den += w * base * hadv * dfn[a]
                elif a == t:
                    num_ += w * ga
                    den += w * base / hadv * dfn[h]
            att[t] = num_ / den
        for t in teams:
            num_ = PRIOR * base
            den = PRIOR * base
            for h, a, gh, ga, w in games:
                if h == t:
                    num_ += w * ga
                    den += w * base / hadv * att[a]
                elif a == t:
                    num_ += w * gh
                    den += w * base * hadv * att[h]
            dfn[t] = num_ / den
    return {"base": base, "hadv": hadv, "att": att, "def": dfn}


def bl_model_lambdas(st, h, a):
    # Unbekannte Teams (Aufsteiger ohne Daten): etwas schwächer als der Schnitt
    ah, dh = st["att"].get(h, 0.85), st["def"].get(h, 1.15)
    aa, da = st["att"].get(a, 0.85), st["def"].get(a, 1.15)
    return round(st["base"] * st["hadv"] * ah * da, 3), round(st["base"] / st["hadv"] * aa * dh, 3)


def odds_from_row(r, closing=False):
    c = "C" if closing else ""
    for pre in ("Avg", "Max", "B365"):
        o = [num(r.get(f"{pre}{c}{x}")) for x in "HDA"]
        if all(o) and all(v > 1 for v in o):
            ou = [num(r.get(f"{pre}{c}>2.5")), num(r.get(f"{pre}{c}<2.5"))]
            return o, (ou if all(ou) and all(v > 1 for v in ou) else None)
    return None, None


def bl_facts(finished, prev_finished, t1, t2):
    """Fakten für den Spieltext: Tabelle, Form, Serien, Heim/Auswärts, direkter Vergleich (Team-IDs von OpenLigaDB)."""
    games = []
    for m in finished:
        r = bl_result(m)
        if r:
            games.append((m["matchDateTimeUTC"], m["team1"]["teamId"], m["team2"]["teamId"], r[0], r[1]))
    games.sort()
    tab = {}
    for _, h, a, gh, ga in games:
        for t, gf, gagainst, home in ((h, gh, ga, True), (a, ga, gh, False)):
            x = tab.setdefault(t, {"p": 0, "pts": 0, "gf": 0, "ga": 0, "form": [], "home": [0, 0, 0], "away": [0, 0, 0]})
            res = 0 if gf > gagainst else 1 if gf == gagainst else 2
            x["p"] += 1; x["gf"] += gf; x["ga"] += gagainst; x["pts"] += (3, 1, 0)[res]
            x["form"].append("SUN"[res])
            x["home" if home else "away"][res] += 1
    order = sorted(tab, key=lambda t: (-tab[t]["pts"], -(tab[t]["gf"] - tab[t]["ga"]), -tab[t]["gf"]))
    attack = sorted(tab, key=lambda t: -tab[t]["gf"] / max(1, tab[t]["p"]))
    defense = sorted(tab, key=lambda t: tab[t]["ga"] / max(1, tab[t]["p"]))

    def team(t, home):
        x = tab.get(t)
        if not x:
            return None
        f = x["form"]
        def streak(cond):
            n = 0
            for c in reversed(f):
                if not cond(c):
                    break
                n += 1
            return n
        return {"pos": order.index(t) + 1, "pts": x["pts"], "p": x["p"], "gf": x["gf"], "ga": x["ga"], "form": "".join(f[-5:]),
                "win": streak(lambda c: c == "S"), "unb": streak(lambda c: c != "N"), "loss": streak(lambda c: c == "N"),
                "winless": streak(lambda c: c != "S"), "rec": x["home"] if home else x["away"],
                "att": attack.index(t) + 1, "def": defense.index(t) + 1}

    h2h = []
    for m in sorted(prev_finished + finished, key=lambda m: m["matchDateTimeUTC"], reverse=True):
        ids = {m["team1"]["teamId"], m["team2"]["teamId"]}
        r = bl_result(m)
        if ids == {t1, t2} and r:
            h2h.append({"d": m["matchDateTimeUTC"][:10], "h": m["team1"]["shortName"] or m["team1"]["teamName"],
                        "a": m["team2"]["shortName"] or m["team2"]["teamName"], "hId": m["team1"]["teamId"], "r": list(r)})
        if len(h2h) >= 3:
            break
    return {"h": team(t1, True), "a": team(t2, False), "n": len(tab), "h2h": h2h}


def build_bl():
    season = NOW.year if NOW.month >= 7 else NOW.year - 1
    cur = fetch_json(f"https://api.openligadb.de/getmatchdata/bl1/{season}")
    try:
        prev = fetch_json(f"https://api.openligadb.de/getmatchdata/bl1/{season - 1}")
    except Exception as ex:  # noqa: BLE001
        print("Vorsaison nicht geladen:", ex)
        prev = []
    print(f"OpenLigaDB: {len(cur)} Spiele Saison {season}, {len(prev)} Vorsaison")

    open_days = sorted({m["group"]["groupOrderID"] for m in cur if not m.get("matchIsFinished")})
    if not open_days:
        print("Saison beendet")
        return None
    md = open_days[0]

    # Quoten
    odds = {}
    sources = []
    try:
        for r in fetch_csv("https://www.football-data.co.uk/fixtures.csv"):
            if r.get("Div") != "D1":
                continue
            o, ou = odds_from_row(r)
            if o:
                odds[(team_key(r["HomeTeam"]), team_key(r["AwayTeam"]))] = (o, ou, r.get("Date"))
        sources.append("football-data.co.uk/fixtures")
    except Exception as ex:  # noqa: BLE001
        print("fixtures.csv Fehler:", ex)
    closing = {}
    try:
        yy = f"{season % 100:02d}{(season + 1) % 100:02d}"
        for r in fetch_csv(f"https://www.football-data.co.uk/mmz4281/{yy}/D1.csv"):
            o, ou = odds_from_row(r, closing=True)
            if not o:
                o, ou = odds_from_row(r)
            if o and r.get("HomeTeam"):
                closing[(team_key(r["HomeTeam"]), team_key(r["AwayTeam"]))] = (o, ou)
    except Exception as ex:  # noqa: BLE001
        print("D1.csv Fehler:", ex)
    print(f"Quoten: {len(odds)} offene Spiele, {len(closing)} gespielte Spiele")

    def match_entry(m, use_odds, st):
        h, a = team_key(m["team1"]["teamName"]), team_key(m["team2"]["teamName"])
        e = {
            "id": m["matchID"], "md": m["group"]["groupOrderID"], "kickoff": m["matchDateTimeUTC"],
            "home": m["team1"]["shortName"] or m["team1"]["teamName"], "away": m["team2"]["shortName"] or m["team2"]["teamName"],
            "homeFull": m["team1"]["teamName"], "awayFull": m["team2"]["teamName"],
            "homeIcon": m["team1"].get("teamIconUrl"), "awayIcon": m["team2"].get("teamIconUrl"),
        }
        res = bl_result(m) if m.get("matchIsFinished") else None
        if res:
            e["result"] = list(res)
        o = use_odds.get((h, a))
        if o:
            ox, ou = o[0], o[1]
            ph, pd, pa = implied(ox)
            pover = implied(ou)[0] if ou else None
            e["lh"], e["la"] = fit_lambdas(ph, pd, pa, pover)
            e["odds"] = ox
            if ou:
                e["ou"] = ou
            e["src"] = "odds"
        elif st:
            e["lh"], e["la"] = bl_model_lambdas(st, h, a)
            e["src"] = "model"
        return e

    st = bl_strengths(prev + [m for m in cur if m.get("matchIsFinished")], NOW)
    matches = []
    fin_cur = [m for m in cur if m.get("matchIsFinished")]
    fin_prev = [m for m in prev if m.get("matchIsFinished")]
    cache_dir = os.path.join(DATA, "cache")
    hist = trivia.load_history(fetch_json, bl_result, cache_dir, season) + trivia.compact(fin_prev, bl_result) + trivia.compact(fin_cur, bl_result)
    print(f"Historie: {len(hist)} Bundesliga-Spiele")
    S = trivia.BLSeason(fin_cur)
    md_games = [m for m in cur if m["group"]["groupOrderID"] == md]
    qids = sorted({t.get("wikidataId") for m in md_games for t in (m["team1"], m["team2"]) if t.get("wikidataId")})
    wiki = trivia.wikidata(lambda u: fetch(u, tries=1, ua="tippspiel-app/1.0 (private, non-commercial; GitHub Actions)"), cache_dir, qids)
    for m in cur:
        if m["group"]["groupOrderID"] == md:
            e = match_entry(m, odds, st)
            try:
                e["facts"] = bl_facts(fin_cur, fin_prev, m["team1"]["teamId"], m["team2"]["teamId"])
                e["hId"] = m["team1"]["teamId"]
                e["trivia"] = trivia.bl_trivia(S, hist, m["team1"]["teamId"], m["team2"]["teamId"], e["home"], e["away"], wiki,
                                               m["team1"].get("wikidataId"), m["team2"].get("wikidataId"))
            except Exception as ex:  # noqa: BLE001
                print("Fakten-Fehler", ex)
            matches.append(e)
    matches.sort(key=lambda e: e["kickoff"])
    # Saisonbilanz: gespielte Spiele mit Schlussquoten
    past = []
    for m in cur:
        if m.get("matchIsFinished") and bl_result(m):
            e = match_entry(m, closing, None)
            if "lh" in e:
                past.append({k: e[k] for k in ("md", "home", "away", "lh", "la", "result")})
    n_odds = sum(1 for e in matches if e.get("src") == "odds")
    print(f"Spieltag {md}: {len(matches)} Spiele, davon {n_odds} mit Quoten; Bilanz-Spiele: {len(past)}")
    return {"season": season, "md": md, "rho": RHO, "matches": matches, "past": past, "sources": sources}


# ====================================================================== NFL

NFL_TEAMS = {
    "ARI": "Arizona Cardinals", "ATL": "Atlanta Falcons", "BAL": "Baltimore Ravens", "BUF": "Buffalo Bills",
    "CAR": "Carolina Panthers", "CHI": "Chicago Bears", "CIN": "Cincinnati Bengals", "CLE": "Cleveland Browns",
    "DAL": "Dallas Cowboys", "DEN": "Denver Broncos", "DET": "Detroit Lions", "GB": "Green Bay Packers",
    "HOU": "Houston Texans", "IND": "Indianapolis Colts", "JAX": "Jacksonville Jaguars", "KC": "Kansas City Chiefs",
    "LA": "Los Angeles Rams", "LAR": "Los Angeles Rams", "LAC": "Los Angeles Chargers", "LV": "Las Vegas Raiders",
    "MIA": "Miami Dolphins", "MIN": "Minnesota Vikings", "NE": "New England Patriots", "NO": "New Orleans Saints",
    "NYG": "New York Giants", "NYJ": "New York Jets", "PHI": "Philadelphia Eagles", "PIT": "Pittsburgh Steelers",
    "SEA": "Seattle Seahawks", "SF": "San Francisco 49ers", "TB": "Tampa Bay Buccaneers", "TEN": "Tennessee Titans",
    "WAS": "Washington Commanders",
}
HFA = 1.5      # Heimvorteil in Punkten
SIGMA = 13.5   # Streuung des Punkteunterschieds


def ml_prob(ml):
    return -ml / (-ml + 100) if ml < 0 else 100 / (ml + 100)


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def nfl_ratings(games, season):
    """Punkte-Ratings (Offense/Defense) aus gespielten Spielen, Vorsaison schwächer gewichtet."""
    rows = []
    for g in games:
        if g["home_score"] == "" or g["game_type"] not in ("REG", "WC", "DIV", "CON", "SB"):
            continue
        s = int(g["season"])
        if s < season - 1:
            continue
        w = 1.0 if s == season else 0.35
        rows.append((g["home_team"], g["away_team"], int(g["home_score"]), int(g["away_score"]), w))
    if not rows:
        return None
    avg = sum((r[2] + r[3]) * r[4] for r in rows) / (2 * sum(r[4] for r in rows))
    teams = {r[0] for r in rows} | {r[1] for r in rows}
    off = {t: 0.0 for t in teams}
    de = {t: 0.0 for t in teams}
    PRIOR = 3.0
    for _ in range(80):
        for t in teams:
            sw = PRIOR
            s = 0.0
            for h, a, hs, as_, w in rows:
                if h == t:
                    s += w * (hs - avg - HFA / 2 + de[a])
                    sw += w
                elif a == t:
                    s += w * (as_ - avg + HFA / 2 + de[h])
                    sw += w
            off[t] = s / sw
        for t in teams:
            sw = PRIOR
            s = 0.0
            for h, a, hs, as_, w in rows:
                if h == t:
                    s += w * (avg - HFA / 2 + off[a] - as_)
                    sw += w
                elif a == t:
                    s += w * (avg + HFA / 2 + off[h] - hs)
                    sw += w
            de[t] = s / sw
    return {"avg": avg, "off": off, "def": de}


COMMON = [0, 3, 6, 7, 9, 10, 13, 14, 16, 17, 19, 20, 21, 23, 24, 26, 27, 28, 30, 31, 33, 34, 35, 37, 38, 41, 42, 45]


def nfl_score(home_pts, away_pts, home_wins):
    best = None
    for x in COMMON:
        for y in COMMON:
            if (x > y) != home_wins or x == y:
                continue
            d = (x - home_pts) ** 2 + (y - away_pts) ** 2
            if best is None or d < best[0]:
                best = (d, x, y)
    return [best[1], best[2]]


def nfl_facts(games, season, h, a, game):
    reg = [g for g in games if int(g["season"]) == season and g["home_score"] != "" and g["game_type"] == "REG"]
    reg.sort(key=lambda g: (g["gameday"], g["gametime"]))

    def team(t, home):
        w = l = tie = pf = pa = 0
        form = []
        loc = [0, 0]
        for g in reg:
            if t not in (g["home_team"], g["away_team"]):
                continue
            hs, as_ = int(g["home_score"]), int(g["away_score"])
            mine, other = (hs, as_) if g["home_team"] == t else (as_, hs)
            pf += mine; pa += other
            c = "S" if mine > other else "N" if mine < other else "U"
            form.append(c)
            if c == "S": w += 1
            elif c == "N": l += 1
            else: tie += 1
            if (g["home_team"] == t) == home:
                loc[0 if c == "S" else 1] += 1
        n = w + l + tie
        st = 0
        if form:
            last = form[-1]
            for c in reversed(form):
                if c != last:
                    break
                st += 1
        return {"w": w, "l": l, "t": tie, "pf": round(pf / n, 1) if n else None, "pa": round(pa / n, 1) if n else None,
                "form": "".join(form[-5:]), "streak": (form[-1] if form else "") + str(st), "loc": loc}

    last = None
    for g in sorted(games, key=lambda g: g["gameday"], reverse=True):
        if g["home_score"] != "" and {g["home_team"], g["away_team"]} == {h, a} and int(g["season"]) >= season - 3:
            last = {"d": g["gameday"], "h": g["home_team"], "a": g["away_team"], "r": [int(g["home_score"]), int(g["away_score"])]}
            break
    return {"h": team(h, True), "a": team(a, False), "div": g_flag(game.get("div_game")), "last": last,
            "restH": num(game.get("home_rest")), "restA": num(game.get("away_rest")), "loc": game.get("location")}


def g_flag(v):
    return str(v).strip() == "1"


def build_nfl():
    games = fetch_csv("https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv")
    open_seasons = [int(g["season"]) for g in games if g["home_score"] == ""]
    season = max(open_seasons) if open_seasons else max(int(g["season"]) for g in games)
    sg = [g for g in games if int(g["season"]) == season]
    today = NOW.astimezone(ET).date()

    def kickoff(g):
        try:
            t = dt.datetime.strptime(f"{g['gameday']} {g['gametime'] or '13:00'}", "%Y-%m-%d %H:%M").replace(tzinfo=ET)
            return t.astimezone(dt.timezone.utc)
        except ValueError:
            return None

    open_weeks = sorted({int(g["week"]) for g in sg if g["home_score"] == "" and dt.date.fromisoformat(g["gameday"]) >= today - dt.timedelta(days=2)})
    if not open_weeks:
        print("NFL: keine offenen Spiele")
        return None
    week = open_weeks[0]
    wk = sorted([g for g in sg if int(g["week"]) == week], key=lambda g: (kickoff(g) or NOW, g["game_id"]))
    rt = nfl_ratings(games, season)
    stats = trivia.nfl_stats(fetch_csv, season)

    inj = {}
    inj_ok = False
    try:
        for r in fetch_csv(f"https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{season}.csv"):
            if r.get("week") == str(week) and r.get("report_status") in ("Out", "Doubtful", "Questionable"):
                inj.setdefault(r["team"], []).append({"name": r["full_name"], "pos": r["position"], "status": r["report_status"],
                                                      "injury": r.get("report_primary_injury") or r.get("practice_primary_injury") or ""})
        inj_ok = True
        print(f"Verletzungen Woche {week}: {sum(map(len, inj.values()))} Einträge")
    except Exception as ex:  # noqa: BLE001
        print("Verletzungen nicht geladen:", ex)
    order = {"Out": 0, "Doubtful": 1, "Questionable": 2}
    for v in inj.values():
        v.sort(key=lambda x: (order[x["status"]], x["pos"] != "QB", x["name"]))

    out = []
    for g in wk:
        h, a = g["home_team"], g["away_team"]
        spread, total = num(g["spread_line"]), num(g["total_line"])
        mlh, mla = num(g["home_moneyline"]), num(g["away_moneyline"])
        src = "odds"
        model_spread = model_total = None
        if rt:
            ph_pts = rt["avg"] + HFA / 2 + rt["off"].get(h, 0) - rt["def"].get(a, 0)
            pa_pts = rt["avg"] - HFA / 2 + rt["off"].get(a, 0) - rt["def"].get(h, 0)
            model_spread, model_total = ph_pts - pa_pts, ph_pts + pa_pts
        qb_out = [f"{x['name']} ({t})" for t in (h, a) for x in inj.get(t, []) if x["pos"] == "QB" and x["status"] in ("Out", "Doubtful")]
        if spread is None:
            src = "model"
            spread = model_spread if model_spread is not None else HFA
            # Modell kennt Ausfälle nicht: Stamm-QB raus ≈ 6 Punkte
            for t, sign in ((h, -1), (a, 1)):
                if any(x["pos"] == "QB" and x["status"] == "Out" for x in inj.get(t, [])):
                    spread += sign * 6
        if total is None:
            total = model_total if model_total is not None else 44.0
        if mlh and mla and src == "odds":
            ph_ = implied([1 / ml_prob(mlh), 1 / ml_prob(mla)])[0]
        else:
            ph_ = phi(spread / SIGMA)
        home_pts, away_pts = (total + spread) / 2, (total - spread) / 2
        res = None
        if g["home_score"] != "":
            res = [int(g["home_score"]), int(g["away_score"])]
        k = kickoff(g)
        out.append({
            "id": g["game_id"], "kickoff": k.strftime("%Y-%m-%dT%H:%M:%SZ") if k else None,
            "home": h, "away": a, "homeName": NFL_TEAMS.get(h, h), "awayName": NFL_TEAMS.get(a, a),
            "spread": round(spread, 1), "total": round(total, 1), "mlH": mlh, "mlA": mla,
            "pHome": round(ph_, 4), "src": src, "score": nfl_score(home_pts, away_pts, ph_ >= 0.5),
            "pts": [round(home_pts, 1), round(away_pts, 1)], "result": res,
            "injH": inj.get(h, []), "injA": inj.get(a, []), "qbOut": qb_out,
            "stadium": g.get("stadium"), "roof": g.get("roof"), "facts": nfl_facts(games, season, h, a, g),
            "trivia": trivia.nfl_trivia(games, season, h, a, NFL_TEAMS.get(h, h), NFL_TEAMS.get(a, a), stats, g),
        })
    n_odds = sum(1 for x in out if x["src"] == "odds")
    print(f"NFL {season} Woche {week}: {len(out)} Spiele, davon {n_odds} mit Quoten")
    return {"season": season, "week": week, "injOk": inj_ok, "games": out}


# ====================================================================== Speichern

def write(name, payload):
    path = os.path.join(DATA, name)
    old = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            try:
                old = json.load(f)
            except ValueError:
                old = None
    if old and {k: v for k, v in old.items() if k != "updated"} == payload:
        print(f"{name}: unverändert")
        return
    os.makedirs(DATA, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"updated": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), **payload}, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    print(f"{name}: gespeichert")


def main():
    ok = True
    for name, fn in (("bl.json", build_bl), ("nfl.json", build_nfl)):
        try:
            p = fn()
            if p:
                write(name, p)
        except Exception as ex:  # noqa: BLE001
            ok = False
            print(f"FEHLER {name}: {ex!r}")
            import traceback
            traceback.print_exc()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

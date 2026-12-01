"""Schlaumeier-Wissen: kurze Fakten zu Spiel, Spielern und Vereinen (für Smalltalk).

Quellen: OpenLigaDB (Torschützen, frühere Saisons), Wikidata (Gründung, Stadion), nflverse (Spielplan seit 1999,
Spielerstatistik). Alle Funktionen liefern Listen deutscher Sätze. Fehlende Daten werden einfach übersprungen.
"""
import collections
import datetime as dt
import json
import os
import urllib.parse

MON = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]


def fmt_date(iso):
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.day}. {MON[d.month - 1]} {d.year}"


def siege(n):
    return f"{n} Sieg" if n == 1 else f"{n} Siege"


def dot(t):
    return t if t.endswith(".") else t + "."


def de_int(n):
    return f"{int(n):,}".replace(",", ".")


# ====================================================================== Bundesliga

def goal_events(m):
    """(team_id, Torschütze, Minute, Elfmeter, Eigentor) je Tor – Team aus dem Spielstand abgeleitet."""
    out, prev = [], (0, 0)
    goals = [g for g in (m.get("goals") or []) if g.get("scoreTeam1") is not None and g.get("scoreTeam2") is not None]
    for g in sorted(goals, key=lambda g: (g["scoreTeam1"] + g["scoreTeam2"], g.get("matchMinute") or 0)):
        s1, s2 = g["scoreTeam1"], g["scoreTeam2"]
        if s1 > prev[0]:
            tid = m["team1"]["teamId"]
        elif s2 > prev[1]:
            tid = m["team2"]["teamId"]
        else:
            continue
        prev = (s1, s2)
        out.append((tid, (g.get("goalGetterName") or "").strip(), g.get("matchMinute"), bool(g.get("isPenalty")), bool(g.get("isOwnGoal"))))
    return out


def compact(matches, result_fn):
    rows = []
    for m in matches:
        r = result_fn(m) if m.get("matchIsFinished") else None
        if r:
            rows.append([m["matchDateTimeUTC"][:10], m["team1"]["teamId"], m["team1"]["shortName"] or m["team1"]["teamName"],
                         m["team2"]["teamId"], m["team2"]["shortName"] or m["team2"]["teamName"], r[0], r[1]])
    return rows


def load_history(fetch_json, result_fn, cache_dir, season, first=2010):
    """Alle Bundesliga-Spiele ab `first` bis Vorvorsaison – einmal laden, danach aus dem Cache (ändern sich nie mehr)."""
    os.makedirs(cache_dir, exist_ok=True)
    rows = []
    for y in range(first, season - 1):
        path = os.path.join(cache_dir, f"bl1_{y}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                rows += json.load(f)
            continue
        try:
            data = compact(fetch_json(f"https://api.openligadb.de/getmatchdata/bl1/{y}"), result_fn)
            if len(data) >= 300:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
            rows += data
        except Exception as ex:  # noqa: BLE001
            print(f"Historie {y} nicht geladen: {ex}")
    return rows


def wikidata(fetch, cache_dir, qids):
    """Gründungsjahr, aktuelles Stadion, Kapazität, Spitzname – wöchentlich aufgefrischt."""
    path = os.path.join(cache_dir, "wikidata.json")
    cache = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    fresh = cache.get("_t") and (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(cache["_t"])).days < 7
    missing = [q for q in qids if q and q not in cache]
    if fresh and not missing:
        return cache
    vals = " ".join(f"wd:{q}" for q in qids if q)
    q = f"""SELECT ?team ?inception ?venueLabel ?cap ?city WHERE {{
      VALUES ?team {{ {vals} }}
      OPTIONAL {{ ?team wdt:P571 ?inception. }}
      OPTIONAL {{ ?team p:P115 ?st. ?st ps:P115 ?venue. FILTER NOT EXISTS {{ ?st pq:P582 ?end. }}
                  OPTIONAL {{ ?venue wdt:P1083 ?cap. }} OPTIONAL {{ ?venue wdt:P131 ?c. ?c rdfs:label ?city. FILTER(LANG(?city)="de") }} }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "de,en". }} }}"""
    try:
        data = json.loads(fetch("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)))
        new = {}
        for b in data["results"]["bindings"]:
            t = b["team"]["value"].rsplit("/", 1)[-1]
            x = new.setdefault(t, {})
            if "inception" in b:
                y = int(b["inception"]["value"][:4].lstrip("+") or 0)
                x["founded"] = min(x.get("founded", 9999), y) if y > 1800 else x.get("founded")
            if "venueLabel" in b and not b["venueLabel"]["value"].startswith("Q"):
                cap = int(float(b["cap"]["value"])) if "cap" in b else 0
                if cap >= x.get("cap", -1):
                    x["venue"], x["cap"] = b["venueLabel"]["value"], cap
                    if "city" in b:
                        x["city"] = b["city"]["value"]
        cache.update(new)
        cache["_t"] = dt.datetime.now(dt.timezone.utc).isoformat()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=0)
        print(f"Wikidata: {len(new)} Vereine")
    except Exception as ex:  # noqa: BLE001
        print("Wikidata nicht geladen:", ex)
    return cache


class BLSeason:
    """Auswertung der laufenden Saison (Torschützen, späte Tore, Elfmeter …) – einmal je Lauf berechnet."""

    def __init__(self, finished):
        self.scorers = collections.defaultdict(collections.Counter)   # team -> Spieler -> Tore
        self.league = collections.Counter()
        self.late = collections.Counter()      # Tore ab 80.
        self.late_against = collections.Counter()
        self.pens = collections.Counter()
        self.goals = collections.Counter()
        self.fastest = {}                      # team -> (Minute, Spieler, Datum, Gegner)
        self.biggest = {}                      # team -> (Differenz, Ergebnis, Gegner, Datum, heim)
        for m in finished:
            ids = (m["team1"]["teamId"], m["team2"]["teamId"])
            names = {ids[0]: m["team1"]["shortName"] or m["team1"]["teamName"], ids[1]: m["team2"]["shortName"] or m["team2"]["teamName"]}
            g1 = g2 = 0
            for tid, who, minute, pen, own in goal_events(m):
                opp = ids[1] if tid == ids[0] else ids[0]
                self.goals[tid] += 1
                if tid == ids[0]:
                    g1 += 1
                else:
                    g2 += 1
                if minute is not None and minute >= 80:
                    self.late[tid] += 1
                    self.late_against[opp] += 1
                if own or not who:
                    continue
                self.scorers[tid][who] += 1
                self.league[(who, tid)] += 1
                if pen:
                    self.pens[tid] += 1
                if minute is not None and (tid not in self.fastest or minute < self.fastest[tid][0]):
                    self.fastest[tid] = (minute, who, m["matchDateTimeUTC"], names[opp])
            for tid, gf, ga, home in ((ids[0], g1, g2, True), (ids[1], g2, g1, False)):
                opp = ids[1] if home else ids[0]
                if gf - ga > 0 and (tid not in self.biggest or gf - ga > self.biggest[tid][0]):
                    self.biggest[tid] = (gf - ga, f"{gf}:{ga}", names[opp], m["matchDateTimeUTC"], home)
        self.rank = [k for k, _ in self.league.most_common()]


def bl_trivia(S, hist, t1, t2, n1, n2, wiki, w1, w2):
    """Schlaumeier-Sätze für ein Bundesliga-Spiel. S = BLSeason, hist = kompakte Spiele früherer Saisons + laufende."""
    out = []
    # Torjäger
    for tid, name in ((t1, n1), (t2, n2)):
        sc = S.scorers.get(tid)
        if sc:
            (who, n), *rest = sc.most_common(2) + [(None, 0)]
            r = S.rank.index((who, tid)) + 1 if (who, tid) in S.rank else None
            extra = " – damit führt er die Torjägerliste der Liga an" if r == 1 else f" (Platz {r} der Torjägerliste)" if r and r <= 5 else ""
            second = f", dahinter {rest[0][0]} ({rest[0][1]})" if rest and rest[0][0] and rest[0][1] >= 2 else ""
            out.append(f"Bester Torschütze bei {name}: {who} mit {n} Saisontor{'en' if n != 1 else ''}{extra}{second}.")
    # Späte Tore / Elfmeter / schnellstes Tor
    if S.late:
        top_late = max(S.late.values())
        for tid, name in ((t1, n1), (t2, n2)):
            if S.late[tid] >= 3 and S.late[tid] == top_late:
                out.append(f"{name} trifft gern spät: {S.late[tid]} Tore ab der 80. Minute – Liga-Bestwert.")
        top_la = max(S.late_against.values()) if S.late_against else 0
        for tid, name in ((t1, n1), (t2, n2)):
            if S.late_against[tid] >= 3 and S.late_against[tid] == top_la:
                out.append(f"Achtung Schlussphase: {name} hat ligaweit die meisten Gegentore ab der 80. Minute kassiert ({S.late_against[tid]}).")
    if S.pens:
        top_p = max(S.pens.values())
        for tid, name in ((t1, n1), (t2, n2)):
            if S.pens[tid] >= 3 and S.pens[tid] == top_p:
                out.append(f"{name} hat schon {S.pens[tid]} Elfmetertore erzielt – Liga-Bestwert.")
    for tid, name in ((t1, n1), (t2, n2)):
        f = S.fastest.get(tid)
        if f and f[0] is not None and f[0] <= 5:
            out.append(f"Blitzstart: {f[1]} traf für {name} schon nach {f[0]} Minute{'n' if f[0] != 1 else ''} (gegen {f[3]}).")
        b = S.biggest.get(tid)
        if b and b[0] >= 3:
            out.append(f"Höchster Saisonsieg von {name}: {b[1]} {'gegen' if b[4] else 'bei'} {b[2]} ({fmt_date(b[3])}).")
    # Direkter Vergleich (Bundesliga seit 2010)
    games = [g for g in hist if {g[1], g[3]} == {t1, t2}]
    if games:
        w = d = l = 0
        best = None
        for g in games:
            mine, other = (g[5], g[6]) if g[1] == t1 else (g[6], g[5])
            if mine > other:
                w += 1
            elif mine == other:
                d += 1
            else:
                l += 1
            diff = abs(g[5] - g[6])
            if best is None or diff > best[0]:
                best = (diff, g)
        since = min(g[0] for g in games)[:4]
        out.append(f"Bundesliga-Bilanz seit {since}: {len(games)} Duelle – {n1} {siege(w)}, {d} Remis, {n2} {siege(l)}.")
        if best and best[0] >= 3:
            g = best[1]
            out.append(f"Höchster Sieg in diesem Duell: {g[2]} – {g[4]} {g[5]}:{g[6]} ({fmt_date(g[0])}).")
        away_wins = [g for g in games if g[1] == t1 and g[6] > g[5]]
        home_games = [g for g in games if g[1] == t1]
        if len(home_games) >= 4 and not away_wins:
            out.append(f"{n2} hat seit {min(g[0] for g in home_games)[:4]} kein Bundesligaspiel bei {n1} gewonnen ({len(home_games)} Versuche).")
    else:
        out.append(f"Seltenes Duell: {n1} und {n2} sind sich in der Bundesliga seit 2010 nicht begegnet.")
    # Vereine (Wikidata)
    a, b = wiki.get(w1) or {}, wiki.get(w2) or {}
    if a.get("venue"):
        cap = f" ({de_int(a['cap'])} Plätze)" if a.get("cap") else ""
        out.append(f"Gespielt wird im Stadion von {n1}: {a['venue']}{cap}.")
    if a.get("founded") and b.get("founded"):
        older, oy, younger, yy = (n1, a["founded"], n2, b["founded"]) if a["founded"] <= b["founded"] else (n2, b["founded"], n1, a["founded"])
        if oy != yy:
            out.append(f"Traditionsfrage: {older} wurde {oy} gegründet, {younger} {yy}.")
    return out[:9]


# ====================================================================== NFL

def nfl_stats(fetch_csv, season):
    """Spielerstatistik der Saison (nflverse) – mehrere mögliche Dateinamen, Wochenzeilen werden aufsummiert."""
    urls = [
        f"https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{season}.csv",
        f"https://github.com/nflverse/nflverse-data/releases/download/player_stats/player_stats_{season}.csv",
        f"https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_reg_{season}.csv",
    ]
    for url in urls:
        try:
            rows = fetch_csv(url)
        except Exception as ex:  # noqa: BLE001
            print(f"Statistik {url.rsplit('/', 1)[-1]}: {ex}")
            continue
        if not rows:
            continue
        cols = rows[0].keys()
        name_c = next((c for c in ("player_display_name", "player_name", "full_name") if c in cols), None)
        team_c = next((c for c in ("recent_team", "team") if c in cols), None)
        if not name_c or not team_c:
            continue
        agg = {}
        for r in rows:
            if r.get("season_type", "REG") not in ("REG", "") or (r.get("season") and r["season"] != str(season)):
                continue
            key = (r.get("player_id") or r[name_c], r[team_c])
            x = agg.setdefault(key, {"name": r[name_c], "team": r[team_c], "pos": r.get("position", "")})
            for c in ("passing_yards", "passing_tds", "rushing_yards", "rushing_tds", "receiving_yards", "receiving_tds", "receptions", "def_sacks", "sacks", "def_interceptions"):
                if c in r and r[c] not in ("", "NA"):
                    try:
                        x[c] = x.get(c, 0) + float(r[c])
                    except ValueError:
                        pass
        print(f"Spielerstatistik: {len(agg)} Spieler aus {url.rsplit('/', 1)[-1]}")
        return list(agg.values())
    return []


def nfl_trivia(games, season, h, a, hn, an, stats, game):
    out = []
    norm = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
    played = [dict(g, home_team=norm.get(g["home_team"], g["home_team"]), away_team=norm.get(g["away_team"], g["away_team"]))
              for g in games if g["home_score"] != ""]
    # Bilanz seit 1999
    dl = [g for g in played if {g["home_team"], g["away_team"]} == {h, a}]
    if dl:
        wa = sum(1 for g in dl if (int(g["home_score"]) > int(g["away_score"])) == (g["home_team"] == a) and g["home_score"] != g["away_score"])
        ties = sum(1 for g in dl if g["home_score"] == g["away_score"])
        wh = len(dl) - wa - ties
        out.append(f"Direkter Vergleich seit 1999: {len(dl)} Spiele – {an} {siege(wa)}, {hn} {siege(wh)}" + (f", {ties} Unentschieden." if ties else "."))
        po = [g for g in dl if g["game_type"] != "REG"]
        if po:
            g = max(po, key=lambda g: g["gameday"])
            names = {"WC": "Wildcard-Runde", "DIV": "Divisional-Runde", "CON": "Conference Finals", "SB": "Super Bowl"}
            win = g["home_team"] if int(g["home_score"]) > int(g["away_score"]) else g["away_team"]
            out.append(f"Letztes Playoff-Duell: {names.get(g['game_type'], 'Playoffs')} {g['season']}, gewonnen von {hn if win == h else an}.")
    # Super-Bowl-Siege seit 1999
    for t, n in ((a, an), (h, hn)):
        sb = [g for g in played if g["game_type"] == "SB" and ((g["home_team"] == t and int(g["home_score"]) > int(g["away_score"])) or (g["away_team"] == t and int(g["away_score"]) > int(g["home_score"])))]
        if sb:
            out.append(f"{n}: {len(sb)} Super-Bowl-Sieg{'e' if len(sb) > 1 else ''} seit 1999 (zuletzt Saison {max(g['season'] for g in sb)}).")
    # Head Coaches & Bilanz gegeneinander
    hc, ac = game.get("home_coach"), game.get("away_coach")
    if hc and ac:
        cc = [g for g in played if {g.get("home_coach"), g.get("away_coach")} == {hc, ac}]
        txt = f"Head Coaches: {ac} ({an}) gegen {hc} ({hn})."
        if len(cc) >= 2:
            wa_ = sum(1 for g in cc if g["home_score"] != g["away_score"] and (g["home_coach"] == ac) == (int(g["home_score"]) > int(g["away_score"])))
            ti = sum(1 for g in cc if g["home_score"] == g["away_score"])
            wh_ = len(cc) - wa_ - ti
            if wa_ != wh_:
                lead, a1, b1 = (ac, wa_, wh_) if wa_ > wh_ else (hc, wh_, wa_)
                txt += f" Im direkten Trainer-Duell führt {lead.split()[-1]} mit {a1}:{b1} Siegen."
            else:
                txt += f" Ihre direkten Duelle: {wa_}:{wh_} – ausgeglichen."
        out.append(txt)
    # Zuletzt startender Quarterback
    for t, n in ((a, an), (h, hn)):
        last = None
        for g in played:
            if int(g["season"]) == season and t in (g["home_team"], g["away_team"]):
                if last is None or g["gameday"] > last["gameday"]:
                    last = g
        if last:
            qb = last["home_qb_name"] if last["home_team"] == t else last["away_qb_name"]
            if qb:
                out.append(dot(f"Quarterback der {n} im letzten Spiel: {qb}"))
    # Spielerstatistik
    if stats:
        pass_rank = sorted([s for s in stats if s.get("passing_yards")], key=lambda s: -s["passing_yards"])
        for t, n in ((a, an), (h, hn)):
            mine = [s for s in stats if s["team"] == t]
            def top(col):
                c = [s for s in mine if s.get(col)]
                return max(c, key=lambda s: s[col]) if c else None
            parts = []
            p = top("passing_yards")
            if p:
                r = pass_rank.index(p) + 1
                parts.append(f"{p['name']} {de_int(p['passing_yards'])} Passing-Yards, {int(p.get('passing_tds', 0))} TDs" + (f" (Platz {r} der Liga bei den Passing-Yards)" if r <= 5 else ""))
            ru = top("rushing_yards")
            if ru and ru["rushing_yards"] >= 200:
                parts.append(f"{ru['name']} {de_int(ru['rushing_yards'])} Rushing-Yards")
            re_ = top("receiving_yards")
            if re_ and re_["receiving_yards"] >= 200:
                parts.append(f"{re_['name']} {de_int(re_['receiving_yards'])} Receiving-Yards")
            sk = max((s for s in mine if s.get("def_sacks") or s.get("sacks")), key=lambda s: s.get("def_sacks") or s.get("sacks"), default=None)
            if sk and (sk.get("def_sacks") or sk.get("sacks") or 0) >= 4:
                v = sk.get("def_sacks") or sk.get("sacks")
                parts.append(f"{sk['name']} {str(round(v, 1)).replace('.0', '').replace('.', ',')} Sacks")
            if parts:
                out.append(dot(f"Top-Spieler {n}: " + " · ".join(parts)))
    # Stadion
    if game.get("stadium"):
        roof = {"dome": "Halle", "closed": "Dach geschlossen", "retractable": "Schiebedach", "open": "offenes Dach", "outdoors": "unter freiem Himmel", "retractable": "Schiebedach"}.get(game.get("roof"), "")
        surf = "Naturrasen" if game.get("surface") == "grass" else "Kunstrasen" if game.get("surface") else ""
        extra = ", ".join(x for x in (roof, surf) if x)
        out.append(f"Spielort: {game['stadium']}" + (f" ({extra})" if extra else "") + ".")
    return out[:9]

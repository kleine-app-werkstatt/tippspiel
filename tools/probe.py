#!/usr/bin/env python3
"""Test 2: Alternativen zu ESPN."""
import json, urllib.request, csv, io

def get(url, ua="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36", origin=None):
    h = {"User-Agent": ua, "Accept": "*/*"}
    if origin: h["Origin"] = origin
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.status, r.headers.get("Access-Control-Allow-Origin"), r.read().decode("utf-8", "replace")

def show(title, url, fn, **kw):
    print("\n=====", title, "\n", url)
    try:
        st, cors, body = get(url, **kw)
        print("status", st, "| CORS:", cors, "| bytes", len(body))
        print(json.dumps(fn(body), ensure_ascii=False, default=str)[:3000])
    except Exception as ex:
        print("FEHLER", ex)

j = lambda f: (lambda b: f(json.loads(b)))
def csvtail(n=3, head=True):
    def f(b):
        rows = list(csv.reader(io.StringIO(b)))
        return {"rows": len(rows), "header": rows[0] if head else None, "last": rows[-n:]}
    return f

ev = lambda d: {"events": len(d.get("events", [])), "first": (d.get("events") or [{}])[0].get("name"),
                "odds": ((d.get("events") or [{}])[0].get("competitions") or [{}])[0].get("odds")}
show("ESPN NFL ohne Origin, Browser-UA", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard", j(ev))
show("ESPN NFL web-api", "https://site.web.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard", j(ev))
show("ESPN NFL cdn", "https://cdn.espn.com/core/nfl/scoreboard?xhr=1", lambda b: b[:300])
show("nflverse games.csv", "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv", csvtail(3))
show("nflverse injuries 2026", "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_2026.csv", csvtail(3))
show("nflverse injuries 2025", "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_2025.csv", csvtail(2))
show("football-data fixtures", "https://www.football-data.co.uk/fixtures.csv", lambda b: [r for r in csv.reader(io.StringIO(b)) if r and r[0] in ("Div", "D1")][:6])
show("football-data D1 2026/27", "https://www.football-data.co.uk/mmz4281/2627/D1.csv", csvtail(2))
show("OpenLigaDB Spieltag 12", "https://api.openligadb.de/getmatchdata/bl1/2026/12", j(lambda d: [(m["matchDateTime"], m["team1"]["shortName"], m["team2"]["shortName"]) for m in d]))

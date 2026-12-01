#!/usr/bin/env python3
"""Einmaliger Test: Welche frei zugänglichen Quellen liefern was? Gibt Struktur-Auszüge ins Log."""
import json, urllib.request

UA = "Mozilla/5.0 (compatible; tippspiel-bot; private use)"
def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Origin": "https://kleine-app-werkstatt.github.io"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.headers.get("Access-Control-Allow-Origin"), r.read().decode("utf-8", "replace")

def show(title, url, fn=None):
    print("\n=====", title, "\n", url)
    try:
        st, cors, body = get(url)
        print("status", st, "| CORS:", cors, "| bytes", len(body))
        data = json.loads(body)
        out = fn(data) if fn else data
        s = json.dumps(out, ensure_ascii=False)[:2500]
        print(s)
        return data
    except Exception as ex:
        print("FEHLER", ex)

def first_event(d):
    ev = d.get("events", [])
    if not ev: return {"events": 0, "keys": list(d)}
    e = ev[0]; c = e["competitions"][0]
    return {"events": len(ev), "week": d.get("week"), "name": e.get("name"), "date": e.get("date"),
            "status": e.get("status", {}).get("type", {}).get("name"),
            "odds": c.get("odds"), "competitors": [{k: x.get(k) for k in ("homeAway", "score", "records")} | {"team": x["team"].get("displayName")} for x in c["competitors"]]}

sb_nfl = show("ESPN NFL scoreboard", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard", first_event)
sb_bl = show("ESPN Bundesliga scoreboard", "https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/scoreboard", first_event)
show("ESPN NFL injuries", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries",
     lambda d: {"keys": list(d), "teams": len(d.get("injuries", [])), "sample": (d.get("injuries") or [{}])[0].get("injuries", [])[:2], "team": (d.get("injuries") or [{}])[0].get("displayName")})
for name, sport, sb in (("NFL", "football/nfl", sb_nfl), ("Bundesliga", "soccer/ger.1", sb_bl)):
    if sb and sb.get("events"):
        eid = sb["events"][0]["id"]
        show(f"ESPN {name} summary", f"https://site.api.espn.com/apis/site/v2/sports/{sport}/summary?event={eid}",
             lambda d: {"keys": list(d), "pickcenter": d.get("pickcenter"), "odds": d.get("odds"), "injuries": (d.get("injuries") or [])[:2]})
show("ESPN Bundesliga injuries", "https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/injuries",
     lambda d: {"keys": list(d), "sample": (d.get("injuries") or [])[:1]})
show("OpenLigaDB aktueller Spieltag", "https://api.openligadb.de/getmatchdata/bl1",
     lambda d: {"n": len(d), "first": d[0] if d else None})
show("OpenLigaDB aktuelle Gruppe", "https://api.openligadb.de/getcurrentgroup/bl1")
show("OpenLigaDB Saison 2026 (Anzahl)", "https://api.openligadb.de/getmatchdata/bl1/2026",
     lambda d: {"n": len(d), "finished": sum(1 for m in d if m.get("matchIsFinished"))})
show("OpenLigaDB Saison 2025 (Anzahl)", "https://api.openligadb.de/getmatchdata/bl1/2025",
     lambda d: {"n": len(d), "finished": sum(1 for m in d if m.get("matchIsFinished"))})

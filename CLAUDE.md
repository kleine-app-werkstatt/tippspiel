# Tippspiel-Prognosen – Projektnotizen

Private PWA (iPhone) des Nutzers: Bundesliga- und NFL-Tipps zum Übertragen in Kicktipp. Antworten auf Deutsch, kurz, Schritt für Schritt.

- Adresse: https://kleine-app-werkstatt.github.io/tippspiel/ (GitHub Pages aus `main`, root). Reines HTML/CSS/JS, localStorage `tipp.v1`.
- Daten per Action alle 3 h: `tools/update.py` → `data/bl.json` (Spieltag, lh/la je Spiel, `past` mit Schlussquoten für Bilanz) und
  `data/nfl.json` (Woche, Spread/Total/Moneyline, pHome, Score-Vorschlag, Verletzungen).
- Quellen ohne Anmeldung (Nutzerwunsch: keine API mit Registrierung): OpenLigaDB, football-data.co.uk (fixtures.csv, D1.csv), nflverse
  (games.csv: spread_line positiv = Heimteam favorisiert; injuries_{season}.csv). ESPN blockt Abrufe ohne Browser-UA; nicht genutzt.
- Fußball: Dixon-Coles-Poisson (RHO −0,10), lh/la an 1X2 + Über/Unter 2,5 angepasst; ohne Quoten Teamstärken-Modell. App wählt Tipp mit
  max. erwarteten Punkten (Regeln einstellbar, Standard 4/3/2, Remis ≠ Tordifferenz).
- NFL: exaktes Ergebnis + Sieger für alle Spiele; erstes/letztes Spiel markiert (Nutzer tippt die in Kicktipp exakt). Score = Spread/Total auf typische Scores gerundet.
- Bei Änderungen `VERSION` in `sw.js` und `APP_VERSION` in `app.js` erhöhen.
- Ehrlich bleiben: Quoten enthalten Ausfälle bereits; kein Modell sagt Ergebnisse sicher voraus.
- Spieltexte: `update.py` liefert `facts` je Spiel (Tabelle, Form, Serien, Heim/Auswärts, direkter Vergleich; NFL: Bilanz, Serie,
  Ø Punkte, Division, Pause, letztes Duell). `blText()`/`nflText()` in app.js bauen daraus regelbasiert 2–4 Sätze + Empfehlung (keine KI, keine Kosten).
- Karten: Empfehlung sichtbar, darunter aufklappbar „Analyse“, „Schlaumeier-Wissen“ (`tools/trivia.py`: Torjäger, späte Tore, Bilanz seit 2010
  aus gecachten Saisons `data/cache/`, Wikidata Stadion/Gründung (wöchentlich, 1 Versuch wegen Rate-Limit); NFL: Bilanz seit 1999, SB-Siege,
  Coaches, letzter QB, Spielerstatistik `stats_player_week_{season}.csv`), „Zahlen & Wahrscheinlichkeiten“.

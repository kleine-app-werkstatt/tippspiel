/* Tippspiel-Prognosen – Bundesliga & NFL. Daten: data/bl.json, data/nfl.json (automatisch aktualisiert). */
"use strict";

const APP_VERSION = "1.3 (01.12.2026)";
const KEY = "tipp.v1";
const MAXG = 10;

const $ = (s) => document.querySelector(s);
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (v, d = 0) => (v * 100).toLocaleString("de-DE", { maximumFractionDigits: d, minimumFractionDigits: d }) + " %";
const dec = (v, d = 1) => v.toLocaleString("de-DE", { maximumFractionDigits: d, minimumFractionDigits: d });
const WD = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
const fmtKick = (iso) => { if (!iso) return ""; const d = new Date(iso); return `${WD[d.getDay()]} ${d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" })} · ${d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })}`; };
const fmtStamp = (iso) => iso ? new Date(iso).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" }) : "–";

/* ------------------------------------------------------------ Speicher */
const DEFAULTS = { rules: { exact: 4, diff: 3, tend: 2, drawDiff: false, mode: "ev", noDraw: false }, nflExact: "firstlast", bl: null, nfl: null, view: "bl" };
let db = (() => {
  try { const r = JSON.parse(localStorage.getItem(KEY) || "null"); if (r) return { ...DEFAULTS, ...r, rules: { ...DEFAULTS.rules, ...r.rules } }; } catch (e) { /* leer */ }
  return JSON.parse(JSON.stringify(DEFAULTS));
})();
function save() { try { localStorage.setItem(KEY, JSON.stringify(db)); } catch (e) { /* voll */ } }
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove("show"), 2600); }

/* ------------------------------------------------------------ Fußball-Mathematik */
function pois(k, l) { let p = Math.exp(-l); for (let i = 1; i <= k; i++) p *= l / i; return p; }
function matrix(lh, la, rho) {
  const m = [];
  for (let i = 0; i <= MAXG; i++) { m.push([]); for (let j = 0; j <= MAXG; j++) m[i].push(pois(i, lh) * pois(j, la)); }
  m[0][0] *= 1 - lh * la * rho; m[0][1] *= 1 + lh * rho; m[1][0] *= 1 + la * rho; m[1][1] *= 1 - rho;
  let s = 0; m.forEach((r) => r.forEach((v) => (s += v)));
  return m.map((r) => r.map((v) => v / s));
}
function points(a, b, i, j, R) {
  if (a === i && b === j) return R.exact;
  if (a - b === i - j && (a !== b || R.drawDiff)) return R.diff;
  if (Math.sign(a - b) === Math.sign(i - j)) return R.tend;
  return 0;
}
function analyse(lh, la, rho, R) {
  const m = matrix(lh, la, rho);
  let h = 0, d = 0, a = 0; const cells = [];
  m.forEach((row, i) => row.forEach((v, j) => { if (i > j) h += v; else if (i === j) d += v; else a += v; cells.push([i, j, v]); }));
  cells.sort((x, y) => y[2] - x[2]);
  const tips = [];
  for (let x = 0; x <= 5; x++) for (let y = 0; y <= 5; y++) {
    let ev = 0; m.forEach((row, i) => row.forEach((v, j) => (ev += v * points(x, y, i, j, R))));
    if (R.noDraw && x === y) continue;
    tips.push({ a: x, b: y, ev, p: m[x][y] });
  }
  tips.sort((p, q) => q.ev - p.ev);
  const ml = cells.find(([i, j]) => !(R.noDraw && i === j));
  const best = R.mode === "ml" ? { a: ml[0], b: ml[1], p: ml[2], ev: tips.find((t) => t.a === ml[0] && t.b === ml[1])?.ev ?? 0 } : tips[0];
  return { h, d, a, top: cells.slice(0, 8), tips, best };
}

/* ------------------------------------------------------------ Daten laden */
async function load(manual) {
  const btn = $("#refresh"); btn.classList.add("spin");
  let ok = 0;
  for (const k of ["bl", "nfl"]) {
    try {
      const r = await fetch(`data/${k}.json?t=${Date.now()}`, { cache: "no-store" });
      if (!r.ok) throw new Error(r.status);
      db[k] = await r.json(); ok++;
    } catch (e) { /* offline: gespeicherte Daten */ }
  }
  save(); btn.classList.remove("spin"); renderAll();
  if (manual) toast(ok ? "Aktualisiert – Stand " + fmtStamp(db.bl?.updated || db.nfl?.updated) : "Keine Verbindung – zeige gespeicherte Daten");
}

/* ------------------------------------------------------------ Bundesliga */
function blTips() {
  const B = db.bl; if (!B) return [];
  return B.matches.map((m) => ({ m, x: m.lh != null ? analyse(m.lh, m.la, B.rho, db.rules) : null }));
}
function renderBL() {
  const B = db.bl, head = $("#bl-head"), list = $("#bl-list");
  if (!B) { head.innerHTML = `<div class="empty">Noch keine Daten. Oben auf ⟳ tippen.</div>`; list.innerHTML = ""; return; }
  const items = blTips();
  const nOdds = B.matches.filter((m) => m.src === "odds").length;
  const first = B.matches[0]?.kickoff, last = B.matches[B.matches.length - 1]?.kickoff;
  const evSum = items.reduce((s, t) => s + (t.x ? t.x.best.ev : 0), 0);
  head.innerHTML = `<h2>${B.md}. Spieltag ${B.season}/${String((B.season + 1) % 100).padStart(2, "0")}</h2>
    <div class="small muted">${first ? fmtKick(first).split(" · ")[0] : ""} – ${last ? fmtKick(last).split(" · ")[0] : ""} · Stand ${fmtStamp(B.updated)}</div>
    <div class="chips"><span class="chip ${nOdds === B.matches.length ? "ok" : "warn"}">Quoten für ${nOdds} von ${B.matches.length} Spielen</span>
    <span class="chip">≈ ${dec(evSum)} Punkte erwartet</span></div>
    ${nOdds < B.matches.length ? `<div class="note">Für ${B.matches.length - nOdds} Spiel${B.matches.length - nOdds === 1 ? "" : "e"} sind noch keine Quoten veröffentlicht (meist Di–Fr vor dem Spieltag). Bis dahin rechnet das Modell aus den bisherigen Ergebnissen – Ausfälle sind darin noch nicht enthalten. Am besten erst kurz vor Anpfiff endgültig tippen.</div>` : ""}`;
  list.innerHTML = "";
  for (const { m, x } of items) {
    const c = el("div", "card match");
    if (!x) { c.innerHTML = `<div class="when">${fmtKick(m.kickoff)}</div><div class="teams"><div class="team h">${esc(m.home)}</div><div class="tip">–</div><div class="team a">${esc(m.away)}</div></div>`; list.appendChild(c); continue; }
    const t = x.best;
    let resHtml = "";
    if (m.result) {
      const p = points(t.a, t.b, m.result[0], m.result[1], db.rules);
      resHtml = `<span class="chip ${p ? "ok" : "bad"}">Ergebnis ${m.result[0]}:${m.result[1]} · ${p} Punkt${p === 1 ? "" : "e"}</span>`;
    }
    c.innerHTML = `<div class="when"><span>${fmtKick(m.kickoff)}</span><span>${m.src === "odds" ? "Quoten" : "Modell"}</span></div>
      <div class="teams"><div class="team h ${t.a > t.b ? "win" : ""}">${esc(m.home)}</div>
        <div class="tip">${t.a}:${t.b}<small>TIPP</small></div>
        <div class="team a ${t.b > t.a ? "win" : ""}">${esc(m.away)}</div></div>
      <div class="probbar"><div class="h" style="width:${x.h * 100}%"></div><div class="d" style="width:${x.d * 100}%"></div><div class="a" style="width:${x.a * 100}%"></div></div>
      <div class="problbl"><span>Heimsieg <b>${pct(x.h)}</b></span><span>Remis <b>${pct(x.d)}</b></span><span>Auswärts <b>${pct(x.a)}</b></span></div>
      ${(() => { const tx = blText(m, x); return `<p class="story">${tx.lead}</p><p class="story rec">${tx.rec}</p>`; })()}
      <div class="chips"><span class="chip">Ø ${dec(t.ev, 2)} Punkte</span><span class="chip">Tore erwartet ${dec(m.lh)} : ${dec(m.la)}</span>${resHtml}</div>
      <div class="details">${blDetails(m, x)}</div><div class="more">Details ▾</div>`;
    c.addEventListener("click", () => c.classList.toggle("open"));
    list.appendChild(c);
  }
}
function blDetails(m, x) {
  const tops = x.top.slice(0, 6).map(([i, j, v]) => `<tr><td>${i}:${j}</td><td class="r">${pct(v, 1)}</td></tr>`).join("");
  const tips = x.tips.slice(0, 5).map((t, k) => `<tr class="${k === 0 ? "best" : ""}"><td>${t.a}:${t.b}</td><td class="r">${dec(t.ev, 2)}</td><td class="r">${pct(t.p, 1)}</td></tr>`).join("");
  const odds = m.odds ? `<p class="small muted">Quoten (Ø Buchmacher): 1 ${dec(m.odds[0], 2)} · X ${dec(m.odds[1], 2)} · 2 ${dec(m.odds[2], 2)}${m.ou ? ` · Über 2,5 Tore ${dec(m.ou[0], 2)} / Unter ${dec(m.ou[1], 2)}` : ""}</p>` : `<p class="small muted">Noch keine Quoten – Prognose aus Teamstärken (Tore/Gegentore, jüngere Spiele zählen mehr).</p>`;
  return `<div style="display:grid;grid-template-columns:1fr 1.3fr;gap:12px">
    <div><h3 class="small">Wahrscheinlichste Ergebnisse</h3><table>${tops}</table></div>
    <div><h3 class="small">Beste Tipps</h3><table><tr><th>Tipp</th><th class="r">Ø Pkt.</th><th class="r">exakt</th></tr>${tips}</table></div></div>${odds}
    <p class="small muted">${esc(m.homeFull)} – ${esc(m.awayFull)}</p>`;
}

/* ------------------------------------------------------------ Spieltexte (automatisch aus Fakten) */
const MON = ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."];
const monYear = (iso) => { const d = new Date(iso); return `${MON[d.getMonth()]} ${d.getFullYear()}`; };
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
function pickTop(list, n) { return list.filter(Boolean).sort((a, b) => b[0] - a[0]).slice(0, n).map((x) => x[1]); }

function blText(m, x) {
  const F = m.facts, H = esc(m.home), A = esc(m.away);
  const out = [];
  if (F?.h && F?.a) {
    out.push(`${H} (${F.h.pos}., ${F.h.pts} Pkt.) empfängt ${A} (${F.a.pos}., ${F.a.pts} Pkt.).`);
    const hl = [];
    for (const [T, N, home] of [[F.h, H, true], [F.a, A, false]]) {
      if (T.win >= 3) hl.push([T.win * 1.6, `${N} hat ${T.win} Spiele in Folge gewonnen.`]);
      else if (T.unb >= 5) hl.push([T.unb, `${N} ist seit ${T.unb} Spielen ungeschlagen.`]);
      if (T.loss >= 2) hl.push([T.loss * 2, `${N} hat die letzten ${T.loss} Spiele verloren.`]);
      else if (T.winless >= 4) hl.push([T.winless * 1.2, `${N} wartet seit ${T.winless} Spielen auf einen Sieg.`]);
      const [w, d, l] = T.rec, g = w + d + l, where = home ? "zu Hause" : "auswärts";
      if (g >= 3 && l === 0) hl.push([3 + w, `${N} ist ${where} noch ungeschlagen (${w} S, ${d} U).`]);
      else if (g >= 3 && w === 0) hl.push([3 + l, `${N} ist ${where} noch sieglos (${d} U, ${l} N).`]);
      else if (g >= 4 && w / g >= 0.75) hl.push([3, `${N} gewann ${w} von ${g} Spielen ${where}.`]);
      if (T.att === 1) hl.push([4, `${N} hat die beste Offensive der Liga (${T.gf} Tore).`]);
      if (T.def === 1) hl.push([4, `${N} hat die beste Abwehr der Liga (nur ${T.ga} Gegentore).`]);
      if (T.def >= F.n) hl.push([3.5, `${N} hat die schwächste Abwehr der Liga (${T.ga} Gegentore).`]);
      if (T.att >= F.n) hl.push([3, `${N} hat die wenigsten Tore erzielt (${T.gf}).`]);
    }
    const gap = Math.abs(F.h.pos - F.a.pos);
    if (gap >= 10) hl.push([gap / 2, `Tabellarisch trennen die beiden ${gap} Plätze.`]);
    if (F.h2h?.length) {
      const l = F.h2h[0];
      hl.push([2.5, `Letztes Duell: ${esc(l.h)} – ${esc(l.a)} ${l.r[0]}:${l.r[1]} (${monYear(l.d)}).`]);
    }
    out.push(...pickTop(hl, 2));
  }
  const fav = x.h >= x.a ? H : A, pf = Math.max(x.h, x.a), who = m.src === "odds" ? "Die Buchmacher sehen" : "Das Modell sieht";
  if (pf >= 0.6) out.push(`${who} ${fav} klar vorn (${pct(pf)} Siegchance).`);
  else if (pf >= 0.45) out.push(`${who} ${fav} leicht vorn (${pct(pf)}), Remis ${pct(x.d)}.`);
  else out.push(`${who} ein offenes Spiel (${pct(x.h)} / ${pct(x.d)} / ${pct(x.a)}).`);
  const t = x.best, tot = m.lh + m.la;
  let why;
  if (t.a === t.b) why = "ausgeglichene Partie – hier bringt ein Remis die meisten Punkte";
  else {
    const winner = t.a > t.b ? H : A, margin = Math.abs(t.a - t.b);
    why = margin >= 2 ? `deutlicher Sieg für ${winner} erwartet` : `knapper Sieg für ${winner} ist das punktbeste Szenario`;
  }
  if (tot >= 3.3) why += ", torreiches Spiel wahrscheinlich";
  else if (tot <= 2.3) why += ", eher torarm";
  return { lead: out.join(" "), rec: `<b>Empfehlung ${t.a}:${t.b}</b> – ${why}.` };
}

function nflText(g) {
  const F = g.facts, H = esc(g.homeName), A = esc(g.awayName), out = [];
  const rec = (T) => `${T.w}-${T.l}${T.t ? "-" + T.t : ""}`;
  if (F?.h && F?.a) {
    out.push(F.loc === "Neutral" ? `Die ${A} (${rec(F.a)}) treffen auf neutralem Platz auf die ${H} (${rec(F.h)}).`
      : `Die ${A} (${rec(F.a)}) sind zu Gast bei den ${H} (${rec(F.h)}).`);
    const hl = [];
    for (const [T, N] of [[F.h, H], [F.a, A]]) {
      const n = parseInt(T.streak.slice(1), 10) || 0;
      if (T.streak[0] === "S" && n >= 3) hl.push([n * 1.5, `Die ${N} haben ${n} Spiele in Folge gewonnen.`]);
      if (T.streak[0] === "N" && n >= 3) hl.push([n * 1.5, `Die ${N} haben ${n} Spiele in Folge verloren.`]);
      if (T.pf >= 27) hl.push([T.pf - 23, `Die ${N} haben eine starke Offense (Ø ${dec(T.pf)} Punkte).`]);
      if (T.pa != null && T.pa <= 17.5) hl.push([22 - T.pa, `Die ${N} haben eine starke Defense (nur Ø ${dec(T.pa)} Gegenpunkte).`]);
    }
    if (F.div) hl.push([3.5, "Divisionsduell – solche Spiele sind oft enger als erwartet."]);
    if (F.restH != null && F.restA != null && Math.abs(F.restH - F.restA) >= 3) {
      const more = F.restH > F.restA ? H : A;
      hl.push([3, `Die ${more} hatten ${Math.abs(F.restH - F.restA)} Tage mehr Pause.`]);
    }
    if (F.last) hl.push([2, `Letztes Duell: ${esc(F.last.a)} ${F.last.r[1]} @ ${esc(F.last.h)} ${F.last.r[0]} (${monYear(F.last.d)}).`]);
    out.push(...pickTop(hl, 2));
  }
  if (g.qbOut?.length) out.push(`Achtung, Quarterback betroffen: ${esc(g.qbOut.join(", "))}.`);
  const homeWin = g.pHome >= 0.5, p = homeWin ? g.pHome : 1 - g.pHome, fav = homeWin ? H : A;
  out.push(`${g.src === "odds" ? "Die Buchmacher sehen" : "Das Modell sieht"} die ${fav} ${p >= 0.75 ? "klar" : p >= 0.6 ? "" : "knapp"} vorn (${dec(Math.abs(g.spread))} Punkte, ${pct(p)}).`.replace("  ", " "));
  if (g.total >= 49) out.push(`Over/Under ${dec(g.total)} – ein punktereiches Spiel wird erwartet.`);
  else if (g.total <= 39) out.push(`Over/Under ${dec(g.total)} – eher ein Defensivspiel.`);
  const why = p >= 0.75 ? "klarer Favorit" : p >= 0.6 ? "Favorit, aber kein Selbstläufer" : "fast ein Münzwurf, knappe Entscheidung";
  return { lead: out.join(" "), rec: `<b>Empfehlung: ${fav}</b> – ${why}.` };
}

/* ------------------------------------------------------------ NFL */
function nflShowExact(i, n) { return db.nflExact === "all" || i === 0 || i === n - 1; }
function renderNFL() {
  const N = db.nfl, head = $("#nfl-head"), list = $("#nfl-list");
  if (!N) { head.innerHTML = `<div class="empty">Noch keine Daten. Oben auf ⟳ tippen.</div>`; list.innerHTML = ""; return; }
  const nOdds = N.games.filter((g) => g.src === "odds").length;
  head.innerHTML = `<h2>Woche ${N.week} · Saison ${N.season}</h2><div class="small muted">Stand ${fmtStamp(N.updated)} · Zeiten in deutscher Zeit</div>
    <div class="chips"><span class="chip ${nOdds === N.games.length ? "ok" : "warn"}">Quoten für ${nOdds} von ${N.games.length} Spielen</span>
    <span class="chip">Exakt: ${db.nflExact === "all" ? "alle Spiele" : "erstes &amp; letztes Spiel"}</span>
    ${!N.injOk ? `<span class="chip warn">Verletzungsliste gerade nicht abrufbar</span>` : !N.games.some((g) => g.injH.length || g.injA.length) ? `<span class="chip warn">Verletzungsberichte erscheinen ab Mi/Do</span>` : ""}</div>`;
  list.innerHTML = "";
  N.games.forEach((g, i) => {
    const homeWin = g.pHome >= 0.5, pw = homeWin ? g.pHome : 1 - g.pHome;
    const exact = nflShowExact(i, N.games.length);
    const c = el("div", "card match");
    const out = (arr) => arr.filter((x) => x.status === "Out").length;
    const qb = g.qbOut?.length ? `<span class="chip bad">QB fraglich/raus: ${esc(g.qbOut.join(", "))}</span>` : "";
    let res = "";
    if (g.result) {
      const hw = g.result[0] > g.result[1];
      const right = g.result[0] !== g.result[1] && hw === homeWin;
      res = `<span class="chip ${right ? "ok" : "bad"}">Ergebnis ${g.result[1]}:${g.result[0]} · Sieger ${right ? "richtig" : "falsch"}</span>`;
    }
    const tip = exact ? `${g.score[1]}:${g.score[0]}` : (homeWin ? g.home : g.away);
    c.innerHTML = `<div class="when"><span>${fmtKick(g.kickoff)}${i === 0 ? " · erstes Spiel" : i === N.games.length - 1 ? " · letztes Spiel" : ""}</span><span>${g.src === "odds" ? "Quoten" : "Modell"}</span></div>
      <div class="teams"><div class="team h ${!homeWin ? "win" : ""}">${esc(g.awayName)}<small>Auswärts</small></div>
        <div class="tip ${exact ? "" : "nfl"}">${esc(tip)}<small>${exact ? "TIPP" : "SIEGER"}</small></div>
        <div class="team a ${homeWin ? "win" : ""}">${esc(g.homeName)}<small>Heim</small></div></div>
      <div class="probbar"><div class="a" style="width:${(1 - g.pHome) * 100}%;border-radius:4px 0 0 4px;background:var(--away)"></div><div class="h" style="width:${g.pHome * 100}%;border-radius:0 4px 4px 0"></div></div>
      <div class="problbl"><span>${esc(g.away)} <b>${pct(1 - g.pHome)}</b></span><span><b>${pct(g.pHome)}</b> ${esc(g.home)}</span></div>
      ${(() => { const tx = nflText(g); return `<p class="story">${tx.lead}</p><p class="story rec">${tx.rec}</p>`; })()}
      <div class="chips"><span class="chip">Sieger: ${esc(homeWin ? g.homeName : g.awayName)} (${pct(pw)})</span>
        ${exact ? "" : `<span class="chip">Ergebnis-Idee ${g.score[1]}:${g.score[0]}</span>`}
        ${N.injOk ? `<span class="chip">Verletzt raus: ${esc(g.away)} ${out(g.injA)} · ${esc(g.home)} ${out(g.injH)}</span>` : ""}${qb}${res}</div>
      <div class="details">${nflDetails(g)}</div><div class="more">Details ▾</div>`;
    c.addEventListener("click", () => c.classList.toggle("open"));
    list.appendChild(c);
  });
}
function nflDetails(g) {
  const fav = g.spread >= 0 ? g.homeName : g.awayName;
  const inj = (arr, name) => {
    if (!arr?.length) return `<div class="inj"><b>${esc(name)}:</b> <span class="muted">keine gemeldeten Ausfälle</span></div>`;
    const cls = { Out: "st-out", Doubtful: "st-dbt", Questionable: "st-q" }, de = { Out: "raus", Doubtful: "unwahrscheinlich", Questionable: "fraglich" };
    return `<div class="inj"><b>${esc(name)}:</b> ${arr.map((x) => `${esc(x.name)} (${esc(x.pos)}) <span class="${cls[x.status]}">${de[x.status]}</span>`).join(" · ")}</div>`;
  };
  return `<p class="small">Favorit: <b>${esc(fav)}</b> mit ${dec(Math.abs(g.spread))} Punkten · Over/Under ${dec(g.total)}
    ${g.mlH && g.mlA ? `· Moneyline ${g.away} ${g.mlA > 0 ? "+" : ""}${g.mlA} / ${g.home} ${g.mlH > 0 ? "+" : ""}${g.mlH}` : ""}<br>
    Erwartete Punkte: ${esc(g.away)} ${dec(g.pts[1])} – ${esc(g.home)} ${dec(g.pts[0])} → Tipp ${g.score[1]}:${g.score[0]} (gerundet auf typische Football-Ergebnisse)</p>
    <h3 class="small" style="margin-top:8px">Verletzungsliste</h3>${db.nfl.injOk ? inj(g.injA, g.awayName) + inj(g.injH, g.homeName) : `<div class="inj muted">Gerade nicht abrufbar – wird beim nächsten Abruf erneut versucht.</div>`}
    ${g.stadium ? `<p class="small muted">${esc(g.stadium)}${g.roof === "dome" || g.roof === "closed" ? " (Halle)" : ""}</p>` : ""}`;
}

/* ------------------------------------------------------------ Bilanz */
function renderStats() {
  const B = db.bl, box = $("#st-bl");
  if (!B || !B.past?.length) { box.innerHTML = `<h2>Bilanz Bundesliga</h2><div class="empty">Noch keine gespielten Partien mit Quoten.</div>`; return; }
  const R = db.rules;
  let pts = 0, ex = 0, df = 0, tn = 0, none = 0, base = 0;
  const perMd = {};
  for (const m of B.past) {
    const t = analyse(m.lh, m.la, B.rho, R).best;
    const p = points(t.a, t.b, m.result[0], m.result[1], R);
    pts += p; perMd[m.md] = (perMd[m.md] || 0) + p;
    if (p === R.exact) ex++; else if (p === R.diff && R.diff !== R.tend) df++; else if (p > 0) tn++; else none++;
    base += points(2, 1, m.result[0], m.result[1], R);
  }
  const n = B.past.length;
  const mds = Object.keys(perMd).map(Number).sort((a, b) => a - b);
  const mx = Math.max(...Object.values(perMd), 1);
  box.innerHTML = `<h2>Bilanz Bundesliga ${B.season}/${String((B.season + 1) % 100).padStart(2, "0")}</h2>
    <p class="small muted">So viele Punkte hätte diese Methode bisher geholt – mit den Schlussquoten vor jedem Spiel und deinen Punkteregeln.</p>
    <div class="kpis"><div class="kpi"><b>${pts}</b><span>Punkte</span></div><div class="kpi"><b>${dec(pts / n, 2)}</b><span>pro Spiel</span></div><div class="kpi"><b>${n}</b><span>Spiele</span></div></div>
    <div class="bars">
      <span>Exakt</span><div class="track"><div class="fill" style="width:${ex / n * 100}%"></div></div><span class="v">${ex}× · ${pct(ex / n)}</span>
      <span>Tordifferenz</span><div class="track"><div class="fill" style="width:${df / n * 100}%"></div></div><span class="v">${df}× · ${pct(df / n)}</span>
      <span>Tendenz</span><div class="track"><div class="fill" style="width:${tn / n * 100}%"></div></div><span class="v">${tn}× · ${pct(tn / n)}</span>
      <span>Daneben</span><div class="track"><div class="fill" style="width:${none / n * 100}%"></div></div><span class="v">${none}× · ${pct(none / n)}</span>
    </div>
    <p class="small">Zum Vergleich: Wer immer <b>2:1 für das Heimteam</b> tippt, hätte <b>${base}</b> Punkte (${dec(base / n, 2)} pro Spiel).</p>
    <h3 class="small" style="margin-top:12px">Punkte je Spieltag</h3>
    <div class="bars">${mds.map((d) => `<span>${d}.</span><div class="track"><div class="fill" style="width:${perMd[d] / mx * 100}%"></div></div><span class="v">${perMd[d]}</span>`).join("")}</div>`;
}

/* ------------------------------------------------------------ Kopieren */
async function copy(txt) {
  try { await navigator.clipboard.writeText(txt); toast("Tipps kopiert"); } catch (e) { prompt("Zum Kopieren:", txt); }
}
$("#bl-copy").addEventListener("click", () => {
  const B = db.bl; if (!B) return;
  copy(`${B.md}. Spieltag\n` + blTips().map(({ m, x }) => `${m.home} – ${m.away}  ${x ? x.best.a + ":" + x.best.b : "?"}`).join("\n"));
});
$("#nfl-copy").addEventListener("click", () => {
  const N = db.nfl; if (!N) return;
  copy(`NFL Woche ${N.week}\n` + N.games.map((g, i) => {
    const w = g.pHome >= 0.5 ? g.homeName : g.awayName;
    return nflShowExact(i, N.games.length) ? `${g.awayName} ${g.score[1]} @ ${g.homeName} ${g.score[0]}  (Sieger ${w})` : `${g.awayName} @ ${g.homeName}: ${w}`;
  }).join("\n"));
});

/* ------------------------------------------------------------ Einstellungen */
function bindSettings() {
  const R = db.rules;
  for (const [id, k] of [["#r-exact", "exact"], ["#r-diff", "diff"], ["#r-tend", "tend"]]) {
    const e = $(id); e.value = R[k];
    e.addEventListener("change", () => { R[k] = Math.max(0, Math.min(20, parseInt(e.value, 10) || 0)); e.value = R[k]; save(); renderAll(); });
  }
  const nd = $("#r-nodraw"); nd.checked = R.noDraw; nd.addEventListener("change", () => { R.noDraw = nd.checked; save(); renderAll(); toast(R.noDraw ? "Remis werden nicht mehr getippt" : "Remis wieder erlaubt"); });
  const dd = $("#r-drawdiff"); dd.checked = R.drawDiff; dd.addEventListener("change", () => { R.drawDiff = dd.checked; save(); renderAll(); });
  const md = $("#r-mode"); md.value = R.mode; md.addEventListener("change", () => { R.mode = md.value; save(); renderAll(); });
  const nx = $("#n-exact"); nx.value = db.nflExact; nx.addEventListener("change", () => { db.nflExact = nx.value; save(); renderAll(); });
  $("#ver").textContent = "Version " + APP_VERSION;
}

/* ------------------------------------------------------------ Navigation */
const TITLES = { bl: "Bundesliga", nfl: "NFL", stats: "Bilanz", set: "Einstellungen" };
function show(v) {
  db.view = v; save();
  document.querySelectorAll(".view").forEach((s) => s.classList.toggle("active", s.id === "v-" + v));
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.v === v));
  $("#title").textContent = TITLES[v]; window.scrollTo(0, 0);
}
function renderAll() { renderBL(); renderNFL(); renderStats(); }

document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => show(b.dataset.v)));
$("#refresh").addEventListener("click", () => load(true));
bindSettings();
show(TITLES[db.view] ? db.view : "bl");
renderAll();
load(false);
document.addEventListener("visibilitychange", () => { if (!document.hidden) load(false); });
// Updates: neue Version sofort laden (iPhone-Home-Bildschirm-Apps laden sonst nicht neu)
if ("serviceWorker" in navigator) {
  const had = !!navigator.serviceWorker.controller; let reloaded = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (had && !reloaded) { reloaded = true; location.reload(); } });
  navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).then((reg) => {
    reg.update().catch(() => {});
    document.addEventListener("visibilitychange", () => { if (!document.hidden) reg.update().catch(() => {}); });
  }).catch(() => {});
}

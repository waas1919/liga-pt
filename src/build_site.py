"""Gera a página web (docs/index.html) a partir de data/liga.db, reports/stats/*.csv
e reports/simulacao.json. HTML estático, sem dependências externas além das fontes.

Uso: python3 src/build_site.py
"""
import csv
import html
import json
import math
import os
import sqlite3
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "data", "liga.db")
STATS = os.path.join(ROOT, "reports", "stats")
OUT = os.path.join(ROOT, "docs", "index.html")
BIG3 = ["Porto", "Benfica", "Sporting"]
COLORS = {"Porto": "var(--porto)", "Benfica": "var(--benfica)", "Sporting": "var(--sporting)"}


def e(x):
    return html.escape(str(x))


def read_csv(name):
    with open(os.path.join(STATS, name), encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def pct(x, d=0):
    return f"{100 * x:.{d}f}%".replace(".", ",")


def table(header, rows, cls="", num_cols=()):
    h = "".join(f'<th{" class=num" if i in num_cols else ""}>{e(c)}</th>' for i, c in enumerate(header))
    body = ""
    for r in rows:
        attrs = r[0] if isinstance(r, tuple) else ""
        cells = r[1] if isinstance(r, tuple) else r
        body += f"<tr{attrs}>" + "".join(
            f'<td{" class=num" if i in num_cols else ""}>{c}</td>' for i, c in enumerate(cells)) + "</tr>"
    return f'<div class="tbl {cls}"><table><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table></div>'


def race_chart(con, season):
    """Pontos acumulados jornada a jornada dos 3 grandes (SVG)."""
    data = {t: [r[0] for r in con.execute(
        "SELECT pts FROM standings WHERE season=? AND team=? ORDER BY round", (season, t))] for t in BIG3}
    n = max(len(v) for v in data.values())
    ymax = max(max(v) for v in data.values())
    ymax = (ymax // 6 + 1) * 6
    W, H, L, R, T, B = 640, 300, 40, 90, 16, 34
    x = lambda i: L + (W - L - R) * i / n
    y = lambda v: T + (H - T - B) * (1 - v / ymax)
    g = []
    for v in range(0, ymax + 1, 6):
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                 f'<text x="{L - 8}" y="{y(v) + 4:.1f}" class="ax" text-anchor="end">{v}</text>')
    for i in range(1, n + 1):
        g.append(f'<text x="{x(i):.1f}" y="{H - B + 18}" class="ax" text-anchor="middle">{i}</text>')
    g.append(f'<text x="{(L + W - R) / 2}" y="{H - 2}" class="ax" text-anchor="middle">jornada</text>')
    # rótulos finais sem sobreposição
    ends = sorted(((data[t][-1], t) for t in BIG3), reverse=True)
    label_y, last = {}, None
    for v, t in ends:
        yy = y(v)
        if last is not None and yy - last < 16:
            yy = last + 16
        label_y[t] = yy; last = yy
    for t in BIG3:
        pts = [(x(0), y(0))] + [(x(i + 1), y(v)) for i, v in enumerate(data[t])]
        d = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
        w = 3.5 if t == "Benfica" else 2.25
        g.append(f'<polyline points="{d}" fill="none" stroke="{COLORS[t]}" stroke-width="{w}" '
                 f'stroke-linejoin="round" stroke-linecap="round"/>')
        ex, ey = pts[-1]
        g.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="4.5" fill="{COLORS[t]}"/>')
        g.append(f'<text x="{ex + 10:.1f}" y="{label_y[t] + 4:.1f}" class="lbl" fill="{COLORS[t]}">'
                 f'{t} {data[t][-1]}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Pontos acumulados de Porto, Benfica e '
            f'Sporting em cada jornada de {season}">{"".join(g)}</svg>')


def leader_chart(rows):
    """% de vezes que o líder à jornada n foi campeão."""
    W, H, L, R, T, B = 640, 220, 40, 10, 14, 34
    n = len(rows)
    bw = (W - L - R) / n
    y = lambda v: T + (H - T - B) * (1 - v)
    g = []
    for v in (0, 0.25, 0.5, 0.75, 1):
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                 f'<text x="{L - 8}" y="{y(v) + 4:.1f}" class="ax" text-anchor="end">{int(v * 100)}%</text>')
    for i, r in enumerate(rows):
        j, ep, ok = int(r["jornada"]), int(r["epocas"]), int(r["lider_campeao"])
        v = ok / ep
        cls = "bar hi" if j == 11 else ("bar dim" if ep < 26 else "bar")
        x0 = L + i * bw + 1.5
        g.append(f'<rect x="{x0:.1f}" y="{y(v):.1f}" width="{bw - 3:.1f}" height="{y(0) - y(v):.1f}" class="{cls}">'
                 f'<title>Jornada {j}: {ok} em {ep} ({round(100 * v)}%)</title></rect>')
        if j in (1, 5, 10, 11, 15, 20, 25, 30, 34):
            g.append(f'<text x="{x0 + (bw - 3) / 2:.1f}" y="{H - B + 18}" class="ax" text-anchor="middle">{j}</text>')
    j11 = next(r for r in rows if r["jornada"] == "11")
    i11 = rows.index(j11)
    v11 = int(j11["lider_campeao"]) / int(j11["epocas"])
    g.append(f'<text x="{L + i11 * bw + bw / 2:.1f}" y="{y(v11) - 6:.1f}" class="lbl hi-t" '
             f'text-anchor="middle">{round(100 * v11)}%</text>')
    g.append(f'<text x="{(L + W - R) / 2}" y="{H - 2}" class="ax" text-anchor="middle">jornada</text>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Percentagem de vezes que o líder de cada '
            f'jornada foi campeão">{"".join(g)}</svg>')


def prob_chart(evol):
    """Evolução da probabilidade de título dos 3 grandes, jornada a jornada (SVG)."""
    if not evol:
        return ""
    n = evol[-1]["round"]
    W, H, L, R, T, B = 640, 280, 44, 104, 14, 34
    x = lambda r: L + (W - L - R) * (r - 1) / max(n - 1, 1)
    y = lambda v: T + (H - T - B) * (1 - v)
    g = []
    for v in (0, .25, .5, .75, 1):
        g.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                 f'<text x="{L - 8}" y="{y(v) + 4:.1f}" class="ax" text-anchor="end">{int(v * 100)}%</text>')
    for e_ in evol:
        r = e_["round"]
        g.append(f'<text x="{x(r):.1f}" y="{H - B + 18}" class="ax" text-anchor="middle">{r}</text>')
    g.append(f'<text x="{(L + W - R) / 2}" y="{H - 2}" class="ax" text-anchor="middle">jornada</text>')
    ends = sorted(((evol[-1]["probs"][t], t) for t in BIG3), reverse=True)
    label_y, last = {}, None
    for v, t in ends:
        yy = y(v)
        if last is not None and yy - last < 16:
            yy = last + 16
        label_y[t] = yy; last = yy
    for t in BIG3:
        pts = [(x(e_["round"]), y(e_["probs"][t]), e_["round"], e_["probs"][t]) for e_ in evol]
        d = " ".join(f"{a:.1f},{b:.1f}" for a, b, _, _ in pts)
        w = 3.5 if t == "Benfica" else 2.25
        g.append(f'<polyline points="{d}" fill="none" stroke="{COLORS[t]}" stroke-width="{w}" '
                 f'stroke-linejoin="round" stroke-linecap="round"/>')
        for a, b, r, v in pts:
            last_pt = r == n
            g.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="{4.5 if last_pt else 2.5}" fill="{COLORS[t]}">'
                     f'<title>{t}, jornada {r}: {pct(v)}</title></circle>')
        ex, ey = pts[-1][0], pts[-1][1]
        g.append(f'<text x="{ex + 10:.1f}" y="{label_y[t] + 4:.1f}" class="lbl" fill="{COLORS[t]}">'
                 f'{t} {pct(evol[-1]["probs"][t])}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Evolução da probabilidade de título de Porto, '
            f'Benfica e Sporting jornada a jornada">{"".join(g)}</svg>')


def main():
    con = sqlite3.connect(DB)
    sim = json.load(open(os.path.join(ROOT, "reports", "simulacao.json"), encoding="utf-8"))
    season = sim["season"]
    rnd = con.execute("SELECT MAX(mx) FROM (SELECT MAX(round) mx FROM standings WHERE season=? "
                      "AND team IN ('Benfica','Porto','Sporting') GROUP BY team)", (season,)).fetchone()[0]
    last_date = con.execute("SELECT MAX(date) FROM matches WHERE season=?", (season,)).fetchone()[0]
    table_now = con.execute("SELECT pos, team, played, w, d, l, gf, ga, pts FROM standings "
                            "WHERE season=? AND round=? ORDER BY pos", (season, rnd)).fetchall()
    T = sim["teams"]
    ben, por = T["Benfica"], T["Porto"]
    gap = por["pts"] - ben["pts"]
    goals = {r[1]: r[6] for r in table_now}
    behind = [r[1] for r in table_now if r[2] < rnd]
    behind_note = (f'<p class="note">Com jogos em atraso: {", ".join(behind)}. A simulação conta com esses jogos.</p>'
                   if behind else "")
    sims_txt = f'{sim["sims"]:,}'.replace(",", " ")

    # Factos históricos calculados para a jornada e a diferença atuais
    done = "season IN (SELECT season FROM final_table)"
    coef = read_csv("modelo_logistico_coef.csv")[0]
    z = float(coef["intercepto"]) + float(coef["coef_gap_sqrt"]) * (-gap) / math.sqrt(34 - rnd + 1)
    p_logit = 1 / (1 + math.exp(-z))
    lo, hi = max(1, (gap + 1) // 2 * 2 - 1), (gap + 1) // 2 * 2  # baldes 1-2, 3-4, 5-6...
    k, n = con.execute(f"""SELECT SUM(f.pos=1 AND f.team=s.team), COUNT(*) FROM standings s
        JOIN final_table f ON f.season=s.season AND f.team=s.team
        WHERE s.round=? AND s.team IN ('Benfica','Porto','Sporting') AND -s.gap_to_leader BETWEEN ? AND ?""",
                       (rnd, lo, hi)).fetchone()
    p_bucket = k / n if n else p_logit
    hist_lo, hist_hi = sorted((p_logit, p_bucket))
    hist_txt = (f"{round(100 * hist_lo)}–{round(100 * hist_hi)}%" if round(100 * hist_lo) != round(100 * hist_hi)
                else pct(hist_lo))
    lead_n, lead_ok = con.execute(f"""SELECT COUNT(*), SUM(f.pos=1) FROM standings s
        JOIN final_table f ON f.season=s.season AND f.team=s.team
        WHERE s.round=? AND s.pos=1 AND s.gap_to_next>=? AND s.{done}""", (rnd, gap)).fetchone()
    lead_lost = con.execute(f"""SELECT s.team || ' ' || s.season FROM standings s
        JOIN final_table f ON f.season=s.season AND f.team=s.team
        WHERE s.round=? AND s.pos=1 AND s.gap_to_next>=? AND f.pos>1 AND s.{done}""", (rnd, gap)).fetchall()
    if lead_n and not lead_lost:
        lead_txt = f"Nenhum líder com {gap} ou mais pontos de vantagem à {rnd}.ª jornada perdeu o título ({lead_n} em {lead_n})."
    else:
        lead_txt = (f"Líderes com {gap} ou mais pontos de vantagem à {rnd}.ª jornada foram campeões {lead_ok} vezes em "
                    f"{lead_n}. {'A exceção' if len(lead_lost) == 1 else 'As exceções'}: {', '.join(r[0] for r in lead_lost)}.")
    perfect = con.execute(f"""SELECT s.team || ' ' || s.season, f.pos=1 FROM standings s
        JOIN final_table f ON f.season=s.season AND f.team=s.team
        WHERE s.round=? AND s.pos=1 AND s.w=s.round AND s.{done} ORDER BY s.season""", (rnd,)).fetchall()
    if not perfect:
        leader_now = table_now[0]
        perfect_txt = (f"Desde 2000/01, nenhum líder tinha chegado à {rnd}.ª jornada só com vitórias"
                       + (f": o {leader_now[1]} é o primeiro." if leader_now[3] == rnd else "."))
    else:
        perfect_txt = (f"Líderes com 100% de vitórias à {rnd}.ª jornada: " +
                       ", ".join(f"{t} ({'campeão' if c else 'não foi campeão'})" for t, c in perfect) + ".")
    odds = round(1 / ben["title"]) if ben["title"] > 0.02 else None
    if ben["title"] >= 0.35 and ben["title"] < por["title"]:
        answer = (f"Pode, e está perto: <b>{pct(ben['title'])}</b>, "
                  f"contra {pct(por['title'])} do Porto.")
    elif odds and odds >= 2:
        answer = f"Pode, mas é o menos provável: <b>cerca de 1 hipótese em {odds}</b>."
    elif odds:
        answer = f"Sim: <b>{pct(ben['title'])}</b> de probabilidade."
    else:
        answer = "Muito dificilmente: <b>menos de 2%</b>."
    evol = sim.get("evolucao", [])
    lw, ld, ll = next((r[3], r[4], r[5]) for r in table_now if r[1] == "Porto")
    record = ("só vitórias" if lw == rnd else
              ", ".join(x for x in (f"{lw} vitórias", f"{ld} empate{'s' if ld != 1 else ''}" if ld else "",
                                   f"{ll} derrota{'s' if ll != 1 else ''}" if ll else "") if x))
    evol_note = ""
    if len(evol) >= 2:
        bp = [e_["probs"]["Benfica"] for e_ in evol]
        diffs = [(bp[i] - bp[i - 1], evol[i]["round"]) for i in range(1, len(bp))]
        dn, up = min(diffs), max(diffs)
        lastd = bp[-1] - bp[-2]
        trend = ("subiu" if lastd > 0.005 else "desceu" if lastd < -0.005 else "ficou igual")
        evol_note = (f'<p class="note">Nesta jornada a probabilidade do Benfica {trend}'
                     f'{"" if trend == "ficou igual" else f" {abs(round(100 * lastd))} pontos percentuais"}. '
                     f'Máximo da época: {pct(max(bp))} (J{evol[bp.index(max(bp))]["round"]}). '
                     f'Maior subida: J{up[1]} (+{round(100 * up[0])} p.p.). Maior queda: J{dn[1]} ({round(100 * dn[0])} p.p.). '
                     f'Os pontos antes da jornada atual usam {"10 000"} simulações cada.</p>')

    # Probabilidades
    prob_rows = ""
    for t in BIG3:
        p = T[t]["title"]
        prob_rows += (f'<div class="prob{" me" if t == "Benfica" else ""}"><span class="pn">{t}</span>'
                      f'<span class="track"><span class="fill" style="width:{100 * p:.1f}%;background:{COLORS[t]}">'
                      f'</span></span><span class="pv">{pct(p)}</span></div>')

    # Tabela atual (top 6)
    trows = []
    for pos, t, pj, w, d, l, gf, ga, pts in table_now[:6]:
        attrs = ' class="me"' if t == "Benfica" else ""
        trows.append((attrs, [pos, e(t), pj, w, d, l, f"{gf}–{ga}", f"<b>{pts}</b>",
                              pct(T[t]["title"]) if T[t]["title"] >= 0.001 else "0%"]))
    now_tbl = table(["#", "Equipa", "J", "V", "E", "D", "Golos", "Pts", "Título"], trows,
                    num_cols=(0, 2, 3, 4, 5, 6, 7, 8))

    # Estatísticas históricas
    lider = read_csv("lider_por_jornada.csv")
    segura = read_csv("vantagem_segura.csv")
    remont = read_csv("maiores_remontadas.csv")
    big_atras = read_csv("grande_atras_do_lider.csv")
    perf = read_csv("recordes_perfeitos.csv")
    champs = read_csv("campeoes.csv")
    n_seasons = len(champs)
    first, lastc = champs[0]["epoca"], champs[-1]["epoca"]

    pick = (5, 8, 11, 13, 15, 17, 20, 23, 25, 28, 30)
    seg_rows = []
    for r in segura:
        if int(r["jornada"]) in pick:
            attrs = ' class="me"' if r["jornada"] == str(rnd) else ""
            seg_rows.append((attrs, [r["jornada"], f'<b>{r["vantagem_sempre_campeao"]}+ pts</b>',
                                     r["maior_vantagem_perdida"] if r["quem"] != "nunca" else "—",
                                     e(r["quem"]) if r["quem"] != "nunca" else "nunca aconteceu"]))
    seg_tbl = table(["Jornada", "Vantagem que deu sempre título", "Maior vantagem perdida", "Quem a perdeu"],
                    seg_rows, num_cols=(0, 2))

    rem_rows = []
    for r in remont:
        if int(r["jornada"]) in pick:
            attrs = ' class="me"' if r["jornada"] == str(rnd) else ""
            rem_rows.append((attrs, [r["jornada"], f'<b>{r["pontos_atras"]}</b>', e(r["campeao"]), r["epoca"],
                                     f'{r["posicao"]}º']))
    rem_tbl = table(["Jornada", "Pontos atrás do líder", "Campeão", "Época", "Posição na altura"], rem_rows,
                    num_cols=(0, 1, 4))

    labels = ["1-2", "3-4", "5-6", "7-8", "9+"]
    ba_rows = []
    for r in big_atras:
        if int(r["jornada"]) in (5, 8, 11, 15, 17, 20, 25, 28):
            cells = [r["jornada"]]
            for l in labels:
                k, n = map(int, r[f"atras_{l}"].split("/"))
                cells.append(f'{round(100 * k / n) if n else 0}% <small>({k}/{n})</small>')
            ba_rows.append((' class="me"' if r["jornada"] == str(rnd) else "", cells))
    ba_tbl = table(["Jornada"] + [f"{l} pts atrás" for l in labels], ba_rows, num_cols=tuple(range(6)))

    # Cenário: 2º a 4-6 pts do líder à jornada rnd
    scen = con.execute("""SELECT s.season, s.team, -s.gap_to_leader, l.team, f.team
        FROM standings s JOIN standings l ON l.season=s.season AND l.round=s.round AND l.pos=1
        JOIN final_table f ON f.season=s.season AND f.pos=1
        WHERE s.round=? AND s.pos=2 AND s.gap_to_leader BETWEEN ? AND ? ORDER BY s.season""",
                       (rnd, -gap - 1, -gap + 1)).fetchall()
    scen_tbl = table(["Época", "2º classificado", "Pts atrás", "Líder", "Campeão"],
                     [[s, e(t), g, e(l), e(c)] for s, t, g, l, c in scen], num_cols=(2,))
    scen_won = sum(1 for s, t, g, l, c in scen if t == c)
    scen_rate = scen_won / len(scen) if scen else 0
    hist_head = ("A história dá alguma esperança." if scen_rate >= ben["title"] + 0.05 else
                 "A história diz quase o mesmo." if scen_rate >= ben["title"] - 0.05 else
                 "A história é pessimista.")
    small_note = " (amostra pequena)" if 0 < len(scen) < 8 else ""

    perf_rows = []
    for r in perf:
        if r["jornada"] in ("5", "8", "11"):
            perf_rows.append([r["jornada"], f'{r["campeoes"]} em {r["so_vitorias"]}',
                              e(r["quem"]).replace("*", " ✓"), r["pct_invictos_campeoes"]])
    perf_tbl = table(["Jornada", "Só vitórias → campeões", "Quem (✓ = campeão)", "Invictos → campeões"],
                     perf_rows, num_cols=(0,))

    bt = sim.get("backtest", [])
    bt_rows = []
    for b in bt:
        fav = b["top"][0][0]
        ok = fav == b["champ"]
        bt_rows.append([b["season"], e(b["champ"]), f'<b>{pct(b["p"])}</b>',
                        e(fav) + ("" if ok else ' <span class="chip">surpresa</span>')])
    bt_tbl = table(["Época", "Campeão", "Probabilidade que o modelo lhe dava à J11", "Favorito do modelo"],
                   bt_rows, cls="scroll", num_cols=(2,))
    fav_hits = sum(1 for b in bt if b["top"][0][0] == b["champ"])
    avg_p = sum(b["p"] for b in bt) / len(bt) if bt else 0

    titles = {}
    for c in champs:
        titles[c["campeao"]] = titles.get(c["campeao"], 0) + 1
    titles_txt = " · ".join(f"{t} {n}" for t, n in sorted(titles.items(), key=lambda x: -x[1]))

    d = date.fromisoformat(last_date)
    meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
             "outubro", "novembro", "dezembro"]
    updated = f"{d.day} de {meses[d.month - 1]} de {d.year}"

    page = f"""<!DOCTYPE html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>O Benfica ainda pode ser campeão?</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Source+Sans+3:wght@400;600;700&display=swap" rel="stylesheet">
<style>
:root {{
  /* Layout: coluna única de leitura, com gráficos e tabelas a toda a largura da coluna. */
  --bg: #f6f5f4; --surface: #ffffff; --ink: #1d1b1b; --muted: #6b6464; --line: #e4dfdd;
  --benfica: #d0021b; --porto: #1f5fbf; --sporting: #138a4a; --tint: #fbeaec;
  --display: "Barlow Condensed", "Arial Narrow", sans-serif;
  --body: "Source Sans 3", "Segoe UI", system-ui, sans-serif;
  color-scheme: light;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --bg: #141213; --surface: #1d1a1b; --ink: #f1eded; --muted: #a59d9d; --line: #352f30;
    --benfica: #ff4d5e; --porto: #5c96ef; --sporting: #36b871; --tint: #3a1d21; color-scheme: dark;
  }}
}}
:root[data-theme="dark"] {{
  --bg: #141213; --surface: #1d1a1b; --ink: #f1eded; --muted: #a59d9d; --line: #352f30;
  --benfica: #ff4d5e; --porto: #5c96ef; --sporting: #36b871; --tint: #3a1d21; color-scheme: dark;
}}
* {{ box-sizing: border-box; }}
html {{ -webkit-text-size-adjust: 100%; }}
body {{ margin: 0; background: var(--bg); color: var(--ink); font: 17px/1.55 var(--body); }}
main {{ max-width: 760px; margin: 0 auto; padding: 40px 20px 64px; display: grid; gap: 44px; }}
h1, h2 {{ font-family: var(--display); font-weight: 700; letter-spacing: .01em; text-wrap: balance; margin: 0; line-height: 1.05; }}
h1 {{ font-size: clamp(40px, 8vw, 64px); }}
h2 {{ font-size: 30px; }}
h3 {{ font-size: 17px; margin: 0; }}
p {{ margin: 0; max-width: 65ch; }}
section {{ display: grid; gap: 16px; }}
.kicker {{ color: var(--muted); font-size: 15px; }}
.answer {{ font-size: 21px; }}
.answer b {{ color: var(--benfica); }}
.card {{ background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 20px; display: grid; gap: 14px; }}
.probs {{ display: grid; gap: 10px; }}
.prob {{ display: grid; grid-template-columns: 84px 1fr 56px; align-items: center; gap: 12px; font-variant-numeric: tabular-nums; }}
.prob .pn {{ font-weight: 600; }}
.prob .pv {{ text-align: right; font-family: var(--display); font-size: 26px; }}
.prob.me .pv {{ color: var(--benfica); font-size: 34px; }}
.track {{ height: 14px; background: var(--line); border-radius: 7px; overflow: hidden; }}
.fill {{ display: block; height: 100%; border-radius: 7px; }}
.note {{ color: var(--muted); font-size: 15px; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
.two .card {{ border-top: 4px solid var(--muted); }}
.two .card.down {{ border-top-color: var(--porto); }}
.two .card.up {{ border-top-color: var(--benfica); }}
.big {{ font-family: var(--display); font-size: 40px; line-height: 1; }}
ul {{ margin: 0; padding-left: 20px; display: grid; gap: 6px; }}
svg {{ width: 100%; height: auto; display: block; }}
svg .grid {{ stroke: var(--line); stroke-width: 1; }}
svg .ax {{ fill: var(--muted); font: 12px var(--body); }}
svg .lbl {{ font: 700 14px var(--body); }}
svg .bar {{ fill: var(--muted); opacity: .45; }}
svg .bar.dim {{ opacity: .2; }}
svg .bar.hi {{ fill: var(--benfica); opacity: 1; }}
svg .hi-t {{ fill: var(--benfica); }}
.tbl {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); }}
.tbl.scroll {{ max-height: 420px; overflow-y: auto; }}
table {{ border-collapse: collapse; width: 100%; font-size: 15px; font-variant-numeric: tabular-nums; }}
th, td {{ padding: 8px 12px; text-align: left; border-bottom: 1px solid var(--line); white-space: nowrap; }}
th {{ font-size: 13px; color: var(--muted); font-weight: 600; position: sticky; top: 0; background: var(--surface); }}
td.num, th.num {{ text-align: right; }}
tbody tr:last-child td {{ border-bottom: 0; }}
tr.me td {{ background: var(--tint); }}
td small {{ color: var(--muted); }}
.chip {{ font-size: 12px; padding: 1px 8px; border-radius: 999px; border: 1px solid var(--muted); color: var(--muted); }}
footer {{ color: var(--muted); font-size: 14px; display: grid; gap: 8px; border-top: 1px solid var(--line); padding-top: 20px; }}
a {{ color: inherit; }}
a:focus-visible {{ outline: 2px solid var(--benfica); outline-offset: 2px; }}
@media (max-width: 600px) {{
  .two {{ grid-template-columns: 1fr; }}
  .prob {{ grid-template-columns: 72px 1fr 50px; }}
  main {{ gap: 36px; padding-top: 28px; }}
}}
</style>
</head>
<body>
<main>
<header style="display:grid;gap:14px">
  <p class="kicker">1ª Liga {season} · após a {rnd}.ª jornada · dados até {updated}</p>
  <h1>O Benfica ainda pode ser campeão?</h1>
  <p class="answer">{answer} O Porto lidera com {por["pts"]} pontos
  ({record}); o Benfica está {gap} pontos atrás.</p>
</header>

<section class="card" aria-labelledby="p-h">
  <h3 id="p-h">Probabilidade de ser campeão</h3>
  <div class="probs">{prob_rows}</div>
  <p class="note">Simulação dos {sim["remaining"]} jogos que faltam, repetida {sims_txt} vezes.
  O desempate é pelo confronto direto, como no regulamento. Pelo histórico, a estimativa para o Benfica é {"mais baixa" if hist_hi < ben["title"] else "parecida"}: {hist_txt}.</p>
</section>

<section aria-labelledby="evol-h">
  <h2 id="evol-h">Como a probabilidade foi mudando</h2>
  <p>Probabilidade de título depois de cada jornada, calculada só com os jogos disputados até essa altura.</p>
  {prob_chart(evol)}
  {evol_note}
</section>

<section aria-labelledby="race-h">
  <h2 id="race-h">A corrida até agora</h2>
  {race_chart(con, season)}
  {now_tbl}
  {behind_note}
</section>

<section aria-labelledby="why-h">
  <h2 id="why-h">Os argumentos de cada lado</h2>
  <div class="two">
    <div class="card down">
      <div class="big">{scen_won} em {len(scen)}</div>
      <p><b>{hist_head}</b> Segundos classificados a {gap - 1}–{gap + 1} pontos do líder à {rnd}.ª jornada que foram campeões desde {first}{small_note}.</p>
      <ul>
        <li>{lead_txt}</li>
        <li>O Porto ganhou 3–1 no Dragão. Em caso de empate em pontos, o Benfica tem de ganhar na Luz por 3 ou mais golos para ficar à frente.</li>
        <li>{perfect_txt}</li>
      </ul>
    </div>
    <div class="card up">
      <div class="big">{pct(ben["title"])}</div>
      <p><b>O modelo é mais otimista.</b> Em golos, o Benfica está ao nível do Porto.</p>
      <ul>
        <li>Tem mais golos marcados ({goals["Benfica"]} contra {goals["Porto"]}).</li>
        <li>Ainda recebe o Porto na Luz e vai a Alvalade.</li>
        <li>À {rnd}.ª jornada o líder só foi campeão {lider[rnd - 1]["pct"]} das vezes.</li>
        <li>Já houve remontadas de 7 pontos: Benfica 2015/16 e 2018/19, Porto 2019/20.</li>
      </ul>
    </div>
  </div>
</section>

<section aria-labelledby="hist-h">
  <h2 id="hist-h">O que dizem {n_seasons} épocas de história</h2>
  <p>Todos os jogos da 1ª Liga de {first} a {lastc}. Campeões: {titles_txt}.</p>
  <h3>O líder de cada jornada foi campeão quantas vezes?</h3>
  {leader_chart(lider)}
  <p class="note">Barras mais claras: jornadas 31–34, que só existiram nas épocas com 18 equipas. Em vermelho: a jornada atual.</p>

  <h3>Um dos 3 grandes atrás do líder por X pontos foi campeão quantas vezes?</h3>
  {ba_tbl}

  <h3>O cenário atual: 2º classificado a {gap - 1}–{gap + 1} pontos do líder à {rnd}.ª jornada</h3>
  {scen_tbl}

  <h3>A partir de que vantagem o líder foi sempre campeão?</h3>
  {seg_tbl}
  <p class="note">Por exemplo: à 28.ª jornada, nenhum líder com 3 ou mais pontos de vantagem deixou fugir o título.</p>

  <h3>Maiores remontadas: a quantos pontos estava o futuro campeão?</h3>
  {rem_tbl}

  <h3>Começos perfeitos</h3>
  {perf_tbl}
</section>

<section aria-labelledby="bt-h">
  <h2 id="bt-h">Este modelo acerta?</h2>
  <p>Testei-o nas épocas passadas, mostrando-lhe apenas os jogos até à 11.ª jornada de cada uma. O favorito do modelo foi campeão
  {fav_hits} vezes em {len(bt)}, e o campeão recebeu em média {pct(avg_p)}. Quando dava a uma equipa 20–40%, essa equipa foi
  campeã 25% das vezes, ou seja, se erra é por ser um pouco generoso com quem persegue o líder.</p>
  {bt_tbl}
</section>

<footer>
  <p><b>Como funciona.</b> Cada equipa tem uma força de ataque e de defesa, estimada a partir dos jogos dos últimos 3 anos
  (os mais recentes pesam mais). Cada jogo em falta é simulado com essas forças e um pequeno fator casa, com alguma
  incerteza adicional em cada simulação. Não entra com lesões, mercado de inverno, trocas de treinador nem o cansaço das provas europeias.</p>
  <p>Dados: <a href="https://www.football-data.co.uk/portugalm.php">football-data.co.uk</a>. «Jornada n» é a classificação
  depois de cada equipa ter feito n jogos.</p>
</footer>
</main>
</body>
</html>
"""
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"Página gerada: {OUT}")


if __name__ == "__main__":
    main()

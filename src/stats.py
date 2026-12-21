"""Estatísticas históricas "inteligentes" sobre a corrida ao título (desde 2000/01).

Lê data/liga.db (gerada por build_db.py) e escreve tabelas em reports/stats/*.csv
e um resumo em reports/estatisticas.md.

Definições:
  - "jornada n" = após cada equipa ter feito n jogos (robusto a jogos adiados)
  - "diferença" = pontos da equipa - pontos do líder (negativo = atrás)
  - só épocas completas contam para as estatísticas (a época em curso é excluída)
"""
import csv
import math
import os
import sqlite3
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "data", "liga.db")
OUT = os.path.join(ROOT, "reports", "stats")
BIG3 = ("Benfica", "Porto", "Sporting")


def load():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    champs = {r["season"]: r["team"] for r in con.execute("SELECT season, team FROM final_table WHERE pos=1")}
    st = [dict(r) for r in con.execute("SELECT * FROM standings ORDER BY season, round, pos")
          if r["season"] in champs]
    for r in st:
        r["champ"] = int(champs[r["season"]] == r["team"])
    return con, champs, st


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "—"


def write_csv(name, header, rows):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def md_table(header, rows):
    s = "| " + " | ".join(header) + " |\n|" + "|".join("---" for _ in header) + "|\n"
    for r in rows:
        s += "| " + " | ".join(str(x) for x in r) + " |\n"
    return s


def fit_logistic(X, y, iters=50, l2=1e-3):
    """Regressão logística por Newton-Raphson (sem numpy)."""
    k = len(X[0])
    b = [0.0] * k
    for _ in range(iters):
        g = [0.0] * k
        H = [[0.0] * k for _ in range(k)]
        for xi, yi in zip(X, y):
            z = sum(bj * xj for bj, xj in zip(b, xi))
            p = 1 / (1 + math.exp(-max(min(z, 30), -30)))
            for j in range(k):
                g[j] += (yi - p) * xi[j]
                for l in range(k):
                    H[j][l] -= p * (1 - p) * xi[j] * xi[l]
        for j in range(k):
            g[j] -= l2 * b[j]
            H[j][j] -= l2
        # resolver H d = g (Gauss)
        A = [H[j][:] + [g[j]] for j in range(k)]
        for c in range(k):
            piv = max(range(c, k), key=lambda r: abs(A[r][c]))
            A[c], A[piv] = A[piv], A[c]
            for r in range(k):
                if r != c:
                    f = A[r][c] / A[c][c]
                    A[r] = [a - f * bb for a, bb in zip(A[r], A[c])]
        d = [A[j][k] / A[j][j] for j in range(k)]
        b = [bj - dj for bj, dj in zip(b, d)]
    return b


def current_state(con, team="Benfica"):
    """Jornada atual (máximo de jogos dos 3 grandes; quem tiver jogos em atraso fica com menos) e diferença de `team` para o líder."""
    season = con.execute("SELECT MAX(season) FROM matches").fetchone()[0]
    rnd = con.execute("SELECT MAX(mx) FROM (SELECT MAX(round) mx FROM standings WHERE season=? "
                      "AND team IN ('Benfica','Porto','Sporting') GROUP BY team)", (season,)).fetchone()[0]
    gap = con.execute("SELECT gap_to_leader FROM standings WHERE season=? AND round=? AND team=?",
                      (season, rnd, team)).fetchone()[0]
    return rnd, gap


def main(target_team="Benfica", target_round=None, target_gap=None):
    con, champs, st = load()
    if target_round is None or target_gap is None:
        target_round, target_gap = current_state(con, target_team)
    n_seasons = len(champs)
    md = [f"# Estatísticas históricas da corrida ao título — 1ª Liga {min(champs)} a {max(champs)}\n",
          f"{n_seasons} épocas completas. \"Jornada n\" = classificação depois de cada equipa ter feito n jogos.\n"]

    idx = defaultdict(list)  # (season, round) -> linhas ordenadas
    for r in st:
        idx[(r["season"], r["round"])].append(r)

    # 1. Campeões
    cnt = defaultdict(int)
    for t in champs.values():
        cnt[t] += 1
    md.append("## 1. Campeões\n")
    md.append(md_table(["Equipa", "Títulos"], sorted(cnt.items(), key=lambda x: -x[1])))
    write_csv("campeoes.csv", ["epoca", "campeao"], sorted(champs.items()))

    # 2. Líder à jornada n -> campeão?
    rows = []
    for n in range(1, 35):
        leaders = [idx[(s, n)][0] for s in champs if (s, n) in idx]
        if not leaders:
            continue
        ok = sum(r["champ"] for r in leaders)
        rows.append([n, len(leaders), ok, pct(ok, len(leaders))])
    write_csv("lider_por_jornada.csv", ["jornada", "epocas", "lider_campeao", "pct"], rows)
    md.append("## 2. O líder à jornada n foi campeão?\n")
    md.append(md_table(["Jornada", "Épocas", "Líder foi campeão", "%"],
                       [r for r in rows if r[0] in (1, 5, 8, 10, 11, 13, 15, 17, 20, 23, 25, 28, 30, 32)]))

    # 3. Vantagem do líder sobre o 2º, por jornada
    buckets = ["0 (empate)", "1-2", "3-4", "5-6", "7+"]

    def bucket(lead):
        return buckets[0] if lead == 0 else buckets[1] if lead <= 2 else buckets[2] if lead <= 4 \
            else buckets[3] if lead <= 6 else buckets[4]

    rows, mdrows = [], []
    for n in range(1, 35):
        agg = defaultdict(lambda: [0, 0])
        for s in champs:
            if (s, n) not in idx:
                continue
            l = idx[(s, n)][0]
            b = bucket(l["gap_to_next"])
            agg[b][0] += 1
            agg[b][1] += l["champ"]
        line = [n] + [f"{agg[b][1]}/{agg[b][0]}" if agg[b][0] else "—" for b in buckets]
        rows.append(line)
        if n in (5, 8, 11, 15, 17, 20, 25, 28, 30):
            mdrows.append([n] + [f"{pct(agg[b][1], agg[b][0])} ({agg[b][1]}/{agg[b][0]})" if agg[b][0] else "—"
                                 for b in buckets])
    write_csv("vantagem_lider_por_jornada.csv", ["jornada"] + [f"vantagem_{b}" for b in buckets], rows)
    md.append("## 3. Líder com X pontos de vantagem sobre o 2º → foi campeão?\n")
    md.append(md_table(["Jornada"] + [f"Vantagem {b}" for b in buckets], mdrows))

    # 4. Vantagem "segura": maior vantagem alguma vez desperdiçada, por jornada
    rows = []
    for n in range(1, 35):
        lost = [(idx[(s, n)][0]["gap_to_next"], s, idx[(s, n)][0]["team"]) for s in champs
                if (s, n) in idx and not idx[(s, n)][0]["champ"]]
        mx = max(lost) if lost else (0, "", "")
        rows.append([n, mx[0], f"{mx[2]} {mx[1]}" if mx[1] else "nunca", mx[0] + 1])
    write_csv("vantagem_segura.csv", ["jornada", "maior_vantagem_perdida", "quem", "vantagem_sempre_campeao"], rows)
    md.append("## 4. A partir de que vantagem o líder foi *sempre* campeão?\n")
    md.append("Maior vantagem alguma vez desperdiçada por um líder a essa jornada (desde 2000/01). "
              "Qualquer vantagem maior deu sempre título.\n\n")
    md.append(md_table(["Jornada", "Maior vantagem desperdiçada", "Quem", "Vantagem que deu sempre título"],
                       [r for r in rows if r[0] in (5, 8, 11, 13, 15, 17, 20, 23, 25, 28, 30, 32)]))

    # 5. Remontadas: maior desvantagem recuperada pelo campeão, por jornada
    rows = []
    for n in range(1, 35):
        best = None
        for s in champs:
            if (s, n) not in idx:
                continue
            c = next(r for r in idx[(s, n)] if r["champ"])
            if best is None or c["gap_to_leader"] < best[0]:
                best = (c["gap_to_leader"], s, c["team"], c["pos"])
        rows.append([n, -best[0], best[2], best[1], best[3]])
    write_csv("maiores_remontadas.csv", ["jornada", "pontos_atras", "campeao", "epoca", "posicao"], rows)
    md.append("## 5. Maiores remontadas: o campeão estava a quantos pontos do líder?\n")
    md.append(md_table(["Jornada", "Pontos atrás", "Campeão", "Época", "Posição na altura"],
                       [r for r in rows if r[0] in (5, 8, 11, 13, 15, 17, 20, 23, 25, 28, 30)]))

    # 6. Equipas atrás do líder, por desvantagem e jornada (só 3 grandes)
    gaps = [(-1, -2), (-3, -4), (-5, -6), (-7, -8), (-9, -99)]
    rows, mdrows = [], []
    for n in range(1, 35):
        line = [n]
        for hi, lo in gaps:
            sel = [r for r in st if r["round"] == n and r["team"] in BIG3 and lo <= r["gap_to_leader"] <= hi]
            ok = sum(r["champ"] for r in sel)
            line.append(f"{ok}/{len(sel)}")
        rows.append(line)
        if n in (5, 8, 11, 15, 17, 20, 25, 28):
            mdrows.append([n] + [f"{pct(*map(int, x.split('/')))} ({x})" for x in line[1:]])
    labels = ["1-2", "3-4", "5-6", "7-8", "9+"]
    write_csv("grande_atras_do_lider.csv", ["jornada"] + [f"atras_{l}" for l in labels], rows)
    md.append("## 6. Um dos 3 grandes atrás do líder por X pontos → foi campeão?\n")
    md.append(md_table(["Jornada"] + [f"{l} pts atrás" for l in labels], mdrows))

    # 7. Recordes perfeitos e invencibilidade
    rows = []
    for n in (5, 8, 10, 11, 15, 17):
        perf = [r for r in st if r["round"] == n and r["w"] == n]
        unb = [r for r in st if r["round"] == n and r["l"] == 0]
        rows.append([n, len(perf), sum(r["champ"] for r in perf),
                     pct(sum(r["champ"] for r in perf), len(perf)),
                     ", ".join(f"{r['team']} {r['season']}{'*' if r['champ'] else ''}" for r in perf),
                     len(unb), pct(sum(r["champ"] for r in unb), len(unb))])
    write_csv("recordes_perfeitos.csv", ["jornada", "so_vitorias", "campeoes", "pct", "quem",
                                         "invictos", "pct_invictos_campeoes"], rows)
    md.append("## 7. Só vitórias / invencibilidade à jornada n\n")
    md.append("(\\* = foi campeão)\n\n")
    md.append(md_table(["Jornada", "Equipas só com vitórias", "Campeãs", "%", "Quem",
                        "Equipas invictas", "% invictas campeãs"], rows))

    # 8. Cenário específico: 2º lugar a |gap| pontos do líder à jornada target_round
    md.append(f"## 8. O cenário atual: 2º classificado a {-target_gap} pontos do líder à jornada {target_round}\n")
    sel = [r for r in st if r["round"] == target_round and r["pos"] == 2 and r["gap_to_leader"] <= target_gap + 1
           and r["gap_to_leader"] >= target_gap - 1]
    rows = [[r["season"], r["team"], r["gap_to_leader"], idx[(r["season"], target_round)][0]["team"],
             champs[r["season"]], "SIM" if r["champ"] else "não"] for r in sel]
    md.append(f"2º lugar entre {-target_gap - 1} e {-target_gap + 1} pontos atrás à jornada {target_round}:\n\n")
    md.append(md_table(["Época", "2º", "Diferença", "Líder", "Campeão", "2º foi campeão?"], rows))
    md.append(f"\n**{sum(r['champ'] for r in sel)} em {len(sel)}** recuperaram e foram campeões.\n\n")

    perfect_leaders = [idx[(s, target_round)][0] for s in champs
                       if idx[(s, target_round)][0]["w"] == target_round]
    md.append(f"Líderes com 100% de vitórias à jornada {target_round}: " +
              ", ".join(f"{r['team']} {r['season']} ({'campeão' if r['champ'] else 'NÃO foi campeão'})"
                        for r in perfect_leaders) + "\n\n")

    # Histórico do Benfica a recuperar
    ben = [r for r in st if r["team"] == target_team and r["round"] == target_round and r["gap_to_leader"] < 0]
    md.append(f"Épocas em que o {target_team} estava atrás à jornada {target_round}:\n\n")
    md.append(md_table(["Época", "Pos", "Pts atrás", "Campeão"],
                       [[r["season"], r["pos"], -r["gap_to_leader"], champs[r["season"]]] for r in ben]))

    # 9. Modelo logístico: P(campeão) ~ diferença / sqrt(jornadas restantes)
    X, y = [], []
    for r in st:
        if r["team"] in BIG3 and r["pos"] <= 3:
            rem = r["total_rounds"] - r["round"]
            X.append([1.0, r["gap_to_leader"] / math.sqrt(rem + 1), 1.0 if r["pos"] == 1 else 0.0])
            y.append(r["champ"])
    b = fit_logistic(X, y)
    rem = 34 - target_round

    def p(gap, rem_, lead):
        z = b[0] + b[1] * gap / math.sqrt(rem_ + 1) + b[2] * lead
        return 1 / (1 + math.exp(-z))

    md.append("## 9. Modelo estatístico (regressão logística sobre todas as jornadas)\n")
    md.append("Ajustado a todas as posições dos 3 grandes no top-3, em todas as jornadas desde 2000/01. "
              "Variáveis: diferença para o líder ÷ √(jornadas em falta + 1) e se é líder.\n\n")
    grid = []
    for g in (-1, -2, -3, -4, -5, -6, -7, -8, -10):
        grid.append([f"{g}"] + [f"{100 * p(g, 34 - n, 0):.0f}%" for n in (5, 11, 17, 22, 28, 31)])
    md.append(md_table(["Pts atrás do líder", "J5", "J11", "J17", "J22", "J28", "J31"], grid))
    p_hist = p(target_gap, rem, 0)
    md.append(f"\n**Estimativa histórica para {target_gap} pts à J{target_round}: {100 * p_hist:.1f}%**\n")
    write_csv("modelo_logistico_coef.csv", ["intercepto", "coef_gap_sqrt", "coef_lider"], [b])

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(os.path.join(ROOT, "reports", "estatisticas.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))
    print("\n".join(md))
    return p_hist


if __name__ == "__main__":
    main()
